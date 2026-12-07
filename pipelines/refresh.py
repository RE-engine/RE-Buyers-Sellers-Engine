"""Refresh: ingest, promote, build and forecast as one idempotent step under the single-writer ingest lock.

Ingest promotes a new snapshot only when every fetched release validates; otherwise CURRENT is unchanged. Snapshot ids
are content-addressed, so a refresh that downloads nothing new promotes nothing new, and an already built snapshot
is not rebuilt. scripts/ingest.py, scripts/refresh.py and the API's refresh job all go through here.
"""
import fcntl
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import yaml

from backend.app.services.jobs import JobStore
from pipelines.common.download import _latest_manifest, fetch_release
from pipelines.common.manifest import SourceSpec
from pipelines.common.snapshot import current_snapshot, promote_snapshot
from pipelines.common.validation import validate_release

ROOT = Path(__file__).resolve().parents[1]


class Busy(RuntimeError):
    """Another ingest or refresh holds the lock."""


@contextmanager
def writer_lock(data: Path):
    data.mkdir(parents=True, exist_ok=True)
    with open(data / ".ingest.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # single writer
        except BlockingIOError:
            raise Busy("another ingest or refresh is running") from None
        yield


def policy() -> dict[str, dict]:
    return yaml.safe_load((ROOT / "configs" / "refresh.yaml").read_text())["sources"]


def due(specs: list[SourceSpec], data: Path, intervals: dict[str, float], now: datetime | None = None) -> list[SourceSpec]:
    """Specs whose last download is older than their source's minimum interval (or that were never downloaded).
    A key "source/release_prefix" overrides the source's interval for matching releases (longest prefix wins)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for s in specs:
        prior = _latest_manifest(data, s)
        hours = intervals.get(s.source_id, 0)
        prefixes = [k.split("/", 1)[1] for k in intervals if k.startswith(s.source_id + "/") and s.release_id.startswith(k.split("/", 1)[1])]
        if prefixes:
            hours = intervals[f"{s.source_id}/{max(prefixes, key=len)}"]
        if prior is None or now - prior.retrieved_at >= timedelta(hours=hours):
            out.append(s)
    return out


def ingest(specs: list[SourceSpec], data: Path, base: str | None, job_id: int | None = None,
           client: httpx.Client | None = None, finish: bool = True) -> dict:
    """Fetch and validate every spec; promote on top of `base` only if all are valid. Caller holds writer_lock.

    With finish=False a successful job stays running for the caller to complete (refresh still has to build)."""
    store = JobStore(data / "metadata" / "jobs.sqlite")
    try:
        job = store.start(job_id if job_id is not None else store.create("ingest", input_snapshot_id=base).id)
        results, manifests, failed = [], [], False
        for s in specs:
            try:
                m = fetch_release(s, data, client=client)
                r = validate_release(m, s, data)
                manifests.append(m)
                failed |= r.status != "valid"
                results.append({"release": f"{s.source_id}/{s.release_id}", "sha256": m.sha256, "bytes": m.bytes,
                                "status": r.status, "errors": r.errors})
            except Exception as e:  # record and continue so one outage does not hide other results
                failed = True
                results.append({"release": f"{s.source_id}/{s.release_id}", "status": "failed", "errors": [str(e)]})
        snapshot = current_snapshot(data)
        if failed:
            job = store.fail(job.id, json.dumps([r for r in results if r["status"] != "valid"]))
        elif manifests:
            try:
                snapshot = promote_snapshot(manifests, data, base=base)
                if finish:
                    job = store.succeed(job.id, snapshot)
            except Exception as e:
                job = store.fail(job.id, f"promotion failed: {e}")
        elif finish:
            job = store.succeed(job.id, snapshot)  # nothing due: CURRENT stays as it is
    finally:
        store.close()
    return {"job": job.id, "status": job.status if job.status != "running" else "ingested", "current_snapshot": snapshot,
            "error": job.error, "releases": results}


def refresh(data: Path, specs: list[SourceSpec], intervals: dict[str, float], job_id: int | None = None,
            client: httpx.Client | None = None) -> dict:
    """Ingest what is due, then build and forecast the resulting CURRENT snapshot if that has not been done yet."""
    from backend.app.analytics.segments import run as run_segments
    from backend.app.forecasting.run import run as run_forecasts
    from pipelines.build import build, output_dir

    with writer_lock(data):
        if job_id is None:
            js = JobStore(data / "metadata" / "jobs.sqlite")
            job_id = js.create("refresh", input_snapshot_id=current_snapshot(data)).id
            js.close()
        selected = due(specs, data, intervals)
        out = ingest(selected, data, current_snapshot(data), job_id, client, finish=False)
        out["skipped_recent"] = sorted(f"{s.source_id}/{s.release_id}" for s in specs if s not in selected)
        if out["status"] != "ingested":
            return out
        snap = out["current_snapshot"]
        js = JobStore(data / "metadata" / "jobs.sqlite")
        try:
            if snap:
                built = output_dir(data, snap)
                out["built"] = not (built / "build.json").is_file()
                build(snap, data)
                out["forecast"] = not (built / "forecast_run.json").is_file()
                if out["forecast"]:
                    run_forecasts(snap, data)
                out["segments"] = not (built / "segments_run.json").is_file()
                if out["segments"]:
                    run_segments(snap, data)
            job = js.succeed(job_id, snap)
        except Exception as e:  # CURRENT now names an unbuilt or forecast-less snapshot; the API reports that state
            job = js.fail(job_id, f"{type(e).__name__}: {e}")
        finally:
            js.close()
        out.update(status=job.status, error=job.error)
        return out
