"""Source specs, validation reports and on-disk layout of the local data root.

Layout (all under data_dir):
  raw/<source>/<release>/<sha256><suffix>                 immutable, content-addressed payloads
  metadata/manifests/<source>/<release>/<sha256>.json     first retrieval of that payload
  metadata/validation/<source>/<release>/<sha256>.json    latest ValidationReport for that payload
  metadata/snapshots/<snapshot_id>.json, CURRENT          promoted snapshots and the current pointer
"""
import hashlib
import json
import os
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.app.schemas.data import ReleaseManifest


class SourceSpec(BaseModel):
    source_id: str
    release_id: str
    url: str
    terms_url: str | None = None
    published_at: date | None = None
    publication_evidence: str | None = None
    schema_version: str = "1"
    expected_columns: list[str] | None = None  # pinned exact header; None = header not checked
    required_columns: list[str] | None = None  # case-insensitive subset of the header the transforms need
    required_members: list[str] | None = None  # zip archives: members that must exist
    delimiter: str = ","
    expected_sha256: str | None = None  # pinned payload; a revised payload is quarantined, not promoted
    attributes: dict[str, str | int | bool | None] = {}
    # POST APIs (BLS): the JSON body is part of the request identity; a credential named by key_env is added from the
    # environment at request time only, so it never reaches a URL, manifest, log or snapshot.
    method: Literal["GET", "POST"] = "GET"
    body: dict | None = None
    key_env: str | None = None
    key_field: str | None = None
    # GET APIs: the credential goes in a query parameter (key_param, FRED `api_key`) or a bearer header (key_header,
    # HUD USER `Authorization`), again only at request time: spec.url never holds it and errors are redacted.
    key_param: str | None = None
    key_header: str | None = None
    # Publishers that refuse anonymous bulk downloads (BLS download.bls.gov answers 403 without a contact in the
    # User-Agent): contact_env names the environment variable holding the owner-approved contact. It is added at
    # request time only, like key_env, and a missing value stops the download instead of sending an anonymous request.
    contact_env: str | None = None


class ValidationReport(BaseModel):
    source_id: str
    release_id: str
    sha256: str
    status: Literal["valid", "quarantined"]
    errors: list[str]
    checked_at: datetime


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _key_path(data_dir: Path, kind: str, source_id: str, release_id: str, sha: str) -> Path:
    return data_dir / "metadata" / kind / source_id / release_id / f"{sha}.json"


def manifest_path(data_dir: Path, m: ReleaseManifest) -> Path:
    return _key_path(data_dir, "manifests", m.source_id, m.release_id, m.sha256)


def report_path(data_dir: Path, m: ReleaseManifest) -> Path:
    return _key_path(data_dir, "validation", m.source_id, m.release_id, m.sha256)


def load_json_model(path: Path, model):
    return model.model_validate(json.loads(path.read_text()))
