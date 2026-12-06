"""Atomic snapshot promotion. CURRENT only ever points at a snapshot whose every release validated."""
import hashlib
import json
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import ValidationReport, load_json_model, report_path, sha256_file, write_atomic


class PromotionError(RuntimeError):
    pass


def _snapshots(data_dir: Path) -> Path:
    return data_dir / "metadata" / "snapshots"


def promote_snapshot(manifests: list[ReleaseManifest], data_dir: Path) -> str:
    if not manifests:
        raise PromotionError("no releases to promote")
    by_key: dict[tuple[str, str], ReleaseManifest] = {}
    for m in manifests:
        prior = by_key.setdefault((m.source_id, m.release_id), m)
        if prior.sha256 != m.sha256:
            raise PromotionError(f"conflicting payloads for {m.source_id}/{m.release_id}")
    for m in by_key.values():
        rp = report_path(data_dir, m)
        if not rp.is_file():
            raise PromotionError(f"{m.source_id}/{m.release_id}: not validated")
        report = load_json_model(rp, ValidationReport)
        if report.status != "valid":
            raise PromotionError(f"{m.source_id}/{m.release_id}: {report.status}: {'; '.join(report.errors)}")
        path = data_dir / m.artifact_path
        if not path.is_file() or sha256_file(path) != m.sha256:
            raise PromotionError(f"{m.source_id}/{m.release_id}: artifact changed since validation")

    ordered = sorted(by_key.values(), key=lambda m: (m.source_id, m.release_id))
    identity = json.dumps([[m.source_id, m.release_id, m.sha256] for m in ordered])
    snapshot_id = "snap-" + hashlib.sha256(identity.encode()).hexdigest()[:16]
    snap_file = _snapshots(data_dir) / f"{snapshot_id}.json"
    if not snap_file.exists():
        write_atomic(snap_file, json.dumps([json.loads(m.model_dump_json()) for m in ordered], indent=2))
    write_atomic(_snapshots(data_dir) / "CURRENT", snapshot_id + "\n")
    return snapshot_id


def current_snapshot(data_dir: Path) -> str | None:
    p = _snapshots(data_dir) / "CURRENT"
    return p.read_text().strip() if p.is_file() else None


def snapshot_releases(snapshot_id: str, data_dir: Path, available_as_of: date | None = None) -> list[ReleaseManifest]:
    """Releases in a snapshot; with a cutoff, unknown publication dates are excluded rather than assumed."""
    releases = [ReleaseManifest.model_validate(r) for r in json.loads((_snapshots(data_dir) / f"{snapshot_id}.json").read_text())]
    if available_as_of is None:
        return releases
    return [r for r in releases if r.published_at is not None and r.published_at <= available_as_of]
