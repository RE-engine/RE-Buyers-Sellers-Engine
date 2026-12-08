"""Verified HTTPS retrieval into immutable, content-addressed raw storage."""
import hashlib
import os
import tempfile
import time
from datetime import UTC, datetime
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import SourceSpec, load_json_model, manifest_path, sha256_file, write_atomic


class DownloadError(RuntimeError):
    pass


class NotModified(Exception):
    pass


# API (POST) requests to one host are spaced at least this far apart. BLS allows 50 requests per 10 seconds; a keyed
# LAUS refresh sends about 300 in a row, so a fast server could otherwise trip that limit.
API_MIN_INTERVAL = 0.25
_last_api_call: dict[str, float] = {}


def _redact(message: str, secret: str | None) -> str:
    """An error message without the credential (httpx errors quote the full request URL, query included)."""
    return message.replace(secret, "***") if secret else message


def _pace(host: str, interval: float) -> None:
    wait = _last_api_call.get(host, -interval) + interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_api_call[host] = time.monotonic()


def _download_to_temp(client: httpx.Client, url: str, tmp_dir: Path, headers: dict | None = None, method: str = "GET",
                      body: dict | None = None, params: dict | None = None) -> tuple[Path, str, int, datetime | None]:
    fd, tmp = tempfile.mkstemp(dir=tmp_dir, prefix=".part-")
    h, n = hashlib.sha256(), 0
    target = httpx.URL(url).copy_merge_params(params) if params else url  # keep the URL's own query (series_id, ...)
    try:
        with os.fdopen(fd, "wb") as f, client.stream(method, target, headers=headers or {}, json=body) as r:
            if r.status_code == 304:
                raise NotModified()
            r.raise_for_status()
            for chunk in r.iter_bytes():
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
            declared = r.headers.get("content-length")
            if declared is not None and "content-encoding" not in r.headers and int(declared) != n:
                raise DownloadError(f"truncated download: {n} of {declared} bytes")
            f.flush()
            os.fsync(f.fileno())
            lm = r.headers.get("last-modified")
        try:
            last_modified = parsedate_to_datetime(lm) if lm else None
        except (TypeError, ValueError):
            last_modified = None
        return Path(tmp), h.hexdigest(), n, last_modified
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def fetch_release(
    spec: SourceSpec,
    data_dir: Path,
    client: httpx.Client | None = None,
    retries: int = 3,
    timeout: float = 60.0,
    backoff: float = 1.0,
) -> ReleaseManifest:
    """Download spec.url and return its manifest. A payload already stored keeps its first manifest.

    When a verified copy from the same URL with a Last-Modified date is already stored, the request is conditional
    (If-Modified-Since); a 304 reuses the stored payload after re-hashing it instead of downloading it again.
    """
    if urlsplit(spec.url).scheme != "https":
        raise DownloadError("only https sources are allowed")
    own = client is None
    client = client or httpx.Client(timeout=timeout, follow_redirects=True, verify=True)
    release_dir = data_dir / "raw" / spec.source_id / spec.release_id
    release_dir.mkdir(parents=True, exist_ok=True)
    prior = _latest_manifest(data_dir, spec)
    headers = {"If-Modified-Since": format_datetime(prior.last_modified, usegmt=True)} if prior and prior.last_modified else {}
    body = None
    if spec.method == "POST":
        headers = {}  # POST responses are not cached by date; the payload hash decides whether anything changed
        body = dict(spec.body or {})
        if spec.key_env and spec.key_field and os.environ.get(spec.key_env):
            body[spec.key_field] = os.environ[spec.key_env]
    params, secret = None, None
    if spec.method == "GET" and spec.key_env and (spec.key_param or spec.key_header):
        secret = os.environ.get(spec.key_env) or None
        if secret is None:
            raise DownloadError(f"{spec.source_id}/{spec.release_id}: {spec.key_env} is not set (see .env.example)")
        if spec.key_param:
            params = {spec.key_param: secret}
        else:
            headers = {**headers, spec.key_header: f"Bearer {secret}"}
    elif spec.method == "POST" and spec.key_env and spec.key_field:
        secret = os.environ.get(spec.key_env) or None
    ua = {}
    if spec.contact_env:
        contact = os.environ.get(spec.contact_env) or None
        if contact is None:
            raise DownloadError(f"{spec.source_id}/{spec.release_id}: {spec.contact_env} is not set (owner-approved contact "
                                "for the publisher's User-Agent rule)")
        ua = {"User-Agent": f"re-engine/1.0 ({contact})"}
    if spec.attributes.get("fetcher"):
        try:
            return _fetch_paged(spec, data_dir, release_dir, client)
        finally:
            if own:
                client.close()
    try:
        tmp, last = None, None
        for attempt in range(retries):
            try:
                if spec.method == "POST" or secret:  # keyed APIs (BLS, FRED, HUD) are paced per host
                    _pace(urlsplit(spec.url).netloc, API_MIN_INTERVAL)
                tmp, sha, n, last_modified = _download_to_temp(client, spec.url, release_dir, {**headers, **ua}, spec.method, body,
                                                               params)
                break
            except NotModified:
                stored = data_dir / prior.artifact_path
                if stored.is_file() and sha256_file(stored) == prior.sha256:
                    return _record(spec, data_dir, prior.sha256, prior.bytes, prior.last_modified, stored)
                headers = {}  # stored copy unusable: fetch unconditionally
            except (httpx.TransportError, httpx.HTTPStatusError, DownloadError) as e:
                last = e
                status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
                if status is not None and status < 500 and status != 429:
                    break  # client errors will not succeed on retry
                if attempt + 1 < retries:
                    time.sleep(backoff * 2**attempt)
        if tmp is None:
            raise DownloadError(_redact(f"{spec.source_id}/{spec.release_id}: {type(last).__name__}: {last}", secret)) from (None if secret else last)
    finally:
        if own:
            client.close()

    final = release_dir / f"{sha}{PurePosixPath(urlsplit(spec.url).path).suffix}"
    if final.exists():
        tmp.unlink()
        if sha256_file(final) != sha:
            raise DownloadError(f"stored artifact {final} is corrupt; refusing to overwrite raw data")
    else:
        os.replace(tmp, final)
    return _record(spec, data_dir, sha, n, last_modified, final)


def _fetch_paged(spec: SourceSpec, data_dir: Path, release_dir: Path, client: httpx.Client) -> ReleaseManifest:
    """ArcGIS/Socrata query APIs (pipelines/common/paged.py): one gzip CSV of the selected columns per release.

    The release id names its retrieval month, so a release already held with an intact artifact is that month's copy
    and is reused, not fetched again: a rerun after a failure resumes with the releases that are still missing."""
    from pipelines.common import paged
    prior = _latest_manifest(data_dir, spec)
    if prior is not None:
        stored = data_dir / prior.artifact_path
        if stored.is_file() and sha256_file(stored) == prior.sha256:
            return _record(spec, data_dir, prior.sha256, prior.bytes, prior.last_modified, stored)
    a = spec.attributes
    fd, name = tempfile.mkstemp(dir=release_dir, prefix=".part-")
    os.close(fd)
    tmp = Path(name)
    try:
        paged.fetch_to(tmp, client, str(a["fetcher"]), spec.url, str(a["fields"]).split(","), a.get("where") or None,
                       int(a["page"]) if a.get("page") else None, f"{spec.source_id}/{spec.release_id}")
    except BaseException as e:
        tmp.unlink(missing_ok=True)
        if isinstance(e, (paged.PagedError, httpx.HTTPError)):
            raise DownloadError(f"{spec.source_id}/{spec.release_id}: {e}") from e
        raise
    sha, n = sha256_file(tmp), tmp.stat().st_size
    final = release_dir / f"{sha}.csv.gz"
    if final.is_file() and sha256_file(final) == sha:
        tmp.unlink()
    else:  # absent, or a damaged copy under the same name
        os.replace(tmp, final)
    return _record(spec, data_dir, sha, n, None, final)


def _latest_manifest(data_dir: Path, spec: SourceSpec) -> ReleaseManifest | None:
    d = data_dir / "metadata" / "manifests" / spec.source_id / spec.release_id
    found = [load_json_model(p, ReleaseManifest) for p in d.glob("*.json")] if d.is_dir() else []
    found = [m for m in found if m.source_url == spec.url]
    return max(found, key=lambda m: m.retrieved_at) if found else None


def _record(spec: SourceSpec, data_dir: Path, sha: str, n: int, last_modified: datetime | None, final: Path) -> ReleaseManifest:
    manifest = ReleaseManifest(
        source_id=spec.source_id,
        release_id=spec.release_id,
        source_url=spec.url,
        sha256=sha,
        retrieved_at=datetime.now(UTC),
        published_at=spec.published_at,
        availability_status="available",
        schema_version=spec.schema_version,
        artifact_path=str(final.relative_to(data_dir)),
        terms_url=spec.terms_url,
        bytes=n,
        last_modified=last_modified,
        publication_evidence=spec.publication_evidence,
        attributes=spec.attributes,
    )
    mp = manifest_path(data_dir, manifest)
    if mp.exists():
        # Identical bytes keep their first retrieval time and first observed Last-Modified, so a repeat ingest
        # reproduces the same manifest. Only a catalog metadata change writes a revised manifest.
        old = load_json_model(mp, ReleaseManifest)
        manifest = manifest.model_copy(update={"retrieved_at": old.retrieved_at, "last_modified": old.last_modified or manifest.last_modified})
        if manifest == old:
            return old
    write_atomic(mp, manifest.model_dump_json(indent=2))
    return manifest
