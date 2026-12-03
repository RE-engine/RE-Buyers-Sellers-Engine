"""Validate retained artifacts before serving or promoting them."""

import hashlib
import re
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest


class StorageError(ValueError):
    pass


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_snapshot(root: Path, snapshot: str) -> ReleaseManifest:
    try:
        if not re.fullmatch(r"[a-f0-9]{64}", snapshot):
            raise ValueError("Invalid snapshot identity")
        directory = root / "snapshots" / snapshot
        manifest = ReleaseManifest.model_validate_json((directory / "manifest.json").read_text())
        identity = f"{manifest.sha256}:{manifest.release_id}:{manifest.synthetic}:{manifest.schema_version}"
        if hashlib.sha256(identity.encode()).hexdigest() != snapshot:
            raise ValueError("Manifest identity mismatch")
        if not re.fullmatch("[a-f0-9]{64}", manifest.sha256):
            raise ValueError("Invalid raw checksum")
        extension = "csv" if manifest.source_id == "irs_soi" else "json"
        if manifest.artifact_path != f"raw/{manifest.sha256}.{extension}":
            raise ValueError("Invalid raw artifact path")
        if digest_file(root / manifest.artifact_path) != manifest.sha256:
            raise ValueError("Raw checksum mismatch")
        if (
            not manifest.parquet_sha256
            or digest_file(directory / "observations.parquet") != manifest.parquet_sha256
        ):
            raise ValueError("Processed checksum mismatch")
        return manifest
    except (OSError, ValueError, TypeError) as exc:
        raise StorageError(
            "Snapshot integrity check failed; reingest into a fresh data directory"
        ) from exc
