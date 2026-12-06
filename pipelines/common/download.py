"""Verified HTTPS retrieval into immutable, content-addressed raw storage."""
import hashlib
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import SourceSpec, load_json_model, manifest_path, sha256_file, write_atomic


class DownloadError(RuntimeError):
    pass


def _download_to_temp(client: httpx.Client, url: str, tmp_dir: Path) -> tuple[Path, str, int]:
    fd, tmp = tempfile.mkstemp(dir=tmp_dir, prefix=".part-")
    h, n = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as f, client.stream("GET", url) as r:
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
        return Path(tmp), h.hexdigest(), n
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
    """Download spec.url and return its manifest. A payload already stored keeps its first manifest."""
    if urlsplit(spec.url).scheme != "https":
        raise DownloadError("only https sources are allowed")
    own = client is None
    client = client or httpx.Client(timeout=timeout, follow_redirects=True, verify=True)
    release_dir = data_dir / "raw" / spec.source_id / spec.release_id
    release_dir.mkdir(parents=True, exist_ok=True)
    try:
        tmp, last = None, None
        for attempt in range(retries):
            try:
                tmp, sha, n = _download_to_temp(client, spec.url, release_dir)
                break
            except (httpx.TransportError, httpx.HTTPStatusError, DownloadError) as e:
                last = e
                status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
                if status is not None and status < 500 and status != 429:
                    break  # client errors will not succeed on retry
                if attempt + 1 < retries:
                    time.sleep(backoff * 2**attempt)
        if tmp is None:
            raise DownloadError(f"{spec.source_id}/{spec.release_id}: {type(last).__name__}: {last}") from last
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

    manifest = ReleaseManifest(
        source_id=spec.source_id,
        release_id=spec.release_id,
        source_url=spec.url,
        sha256=sha,
        retrieved_at=datetime.now(timezone.utc),
        published_at=spec.published_at,
        availability_status="available",
        schema_version=spec.schema_version,
        artifact_path=str(final.relative_to(data_dir)),
        terms_url=spec.terms_url,
        bytes=n,
    )
    mp = manifest_path(data_dir, manifest)
    if mp.exists():
        return load_json_model(mp, ReleaseManifest)  # repeat ingest: identical release identity
    write_atomic(mp, manifest.model_dump_json(indent=2))
    return manifest
