"""Atomic snapshot promotion. CURRENT only ever points at a snapshot whose every release validated.

Point-in-time availability of a release (`available_from`):
  strict   (default) the later of the verified publication date and the server Last-Modified of the bytes held.
           The held bytes cannot have been obtained before Last-Modified, and not before official publication.
  official the verified publication date only.
A release with no usable evidence for the policy has no availability date and never satisfies an as-of cutoff.
"""
import fcntl
import hashlib
import json
import re
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import ValidationReport, load_json_model, report_path, sha256_file, write_atomic

AvailabilityPolicy = Literal["strict", "official"]


class PromotionError(RuntimeError):
    pass


def _snapshots(data_dir: Path) -> Path:
    return data_dir / "metadata" / "snapshots"


@contextmanager
def _promotion_lock(data_dir: Path):
    _snapshots(data_dir).mkdir(parents=True, exist_ok=True)
    with open(_snapshots(data_dir) / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)  # serialize promotions across processes
        yield


def available_from(m: ReleaseManifest, policy: AvailabilityPolicy = "strict") -> date | None:
    if policy == "official":
        return m.published_at
    candidates = [d for d in (m.published_at, m.last_modified.date() if m.last_modified else None) if d]
    return max(candidates) if candidates else None


def _check_promotable(m: ReleaseManifest, data_dir: Path) -> None:
    rp = report_path(data_dir, m)
    if not rp.is_file():
        raise PromotionError(f"{m.source_id}/{m.release_id}: not validated")
    report = load_json_model(rp, ValidationReport)
    if report.status != "valid":
        raise PromotionError(f"{m.source_id}/{m.release_id}: {report.status}: {'; '.join(report.errors)}")
    path = data_dir / m.artifact_path
    if not path.is_file() or sha256_file(path) != m.sha256:
        raise PromotionError(f"{m.source_id}/{m.release_id}: artifact changed since validation")


def promote_snapshot(manifests: list[ReleaseManifest], data_dir: Path, base: str | None = None) -> str:
    """Promote `manifests`, optionally on top of the releases of snapshot `base` (incremental update).

    A release in `manifests` replaces the base release with the same source/release id. Every release that ends
    up in the new snapshot is re-checked, so a base artifact corrupted on disk also blocks promotion.
    """
    if not manifests:
        raise PromotionError("no releases to promote")
    by_key: dict[tuple[str, str], ReleaseManifest] = {}
    for m in manifests:
        prior = by_key.setdefault((m.source_id, m.release_id), m)
        if prior.sha256 != m.sha256:
            raise PromotionError(f"conflicting payloads for {m.source_id}/{m.release_id}")
    with _promotion_lock(data_dir):
        merged = {(r.source_id, r.release_id): r for r in snapshot_releases(base, data_dir)} if base else {}
        merged.update(by_key)
        for m in merged.values():
            _check_promotable(m, data_dir)
        ordered = sorted(merged.values(), key=lambda m: (m.source_id, m.release_id))
        body = json.dumps([json.loads(m.model_dump_json()) for m in ordered], indent=2, sort_keys=True)
        snapshot_id = "snap-" + hashlib.sha256(body.encode()).hexdigest()[:16]  # content identity incl. metadata
        snap_file = _snapshots(data_dir) / f"{snapshot_id}.json"
        if not snap_file.exists():
            write_atomic(snap_file, body)
        write_atomic(_snapshots(data_dir) / "CURRENT", snapshot_id + "\n")
    return snapshot_id


def rollback(data_dir: Path, snapshot_id: str) -> str:
    """Point CURRENT back at an earlier snapshot after re-checking every one of its artifacts (hash and validation).
    Returns the snapshot it replaced. Nothing is deleted: the later snapshot stays listed and can be restored the same way."""
    if snapshot_id not in list_snapshots(data_dir):
        raise PromotionError(f"unknown snapshot {snapshot_id!r}")
    with _promotion_lock(data_dir):
        for m in snapshot_releases(snapshot_id, data_dir):
            _check_promotable(m, data_dir)
        previous = current_snapshot(data_dir)
        write_atomic(_snapshots(data_dir) / "CURRENT", snapshot_id + "\n")
    return previous


def current_snapshot(data_dir: Path) -> str | None:
    p = _snapshots(data_dir) / "CURRENT"
    return p.read_text().strip() if p.is_file() else None


def list_snapshots(data_dir: Path) -> list[str]:
    d = _snapshots(data_dir)
    return sorted(p.stem for p in d.glob("snap-*.json")) if d.is_dir() else []


def snapshot_releases(
    snapshot_id: str,
    data_dir: Path,
    available_as_of: date | None = None,
    policy: AvailabilityPolicy = "strict",
) -> list[ReleaseManifest]:
    """Releases in a snapshot; with a cutoff, releases without availability evidence are excluded."""
    if not re.fullmatch(r"snap-[0-9a-f]{16}", snapshot_id or ""):
        raise KeyError(f"invalid snapshot id {snapshot_id!r}")
    path = _snapshots(data_dir) / f"{snapshot_id}.json"
    if not path.is_file():
        raise KeyError(f"unknown snapshot {snapshot_id!r}")
    releases = [ReleaseManifest.model_validate(r) for r in json.loads(path.read_text())]
    if available_as_of is None:
        return releases
    return [r for r in releases if (a := available_from(r, policy)) is not None and a <= available_as_of]
