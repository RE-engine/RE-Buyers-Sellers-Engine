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


def _fetch_all(specs: list[SourceSpec], data: Path, client: httpx.Client | None, max_hosts: int = 4):
    """Fetch and validate every spec: hosts in parallel (up to max_hosts), each host's releases one after another
    so no server gets more than one request at a time. Yields (spec, manifest, report, error) in spec order."""
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import urlsplit

    def one(s):
        try:
            m = fetch_release(s, data, client=client)
            return s, m, validate_release(m, s, data), None
        except Exception as e:
            return s, None, None, e

    def host_batch(batch):
        return [one(s) for s in batch]

    by_host: dict[str, list] = {}
    for s in specs:
        by_host.setdefault(urlsplit(s.url).netloc, []).append(s)
    if len(by_host) <= 1:
        done = [one(s) for s in specs]
    else:
        with ThreadPoolExecutor(max_workers=min(max_hosts, len(by_host))) as ex:
            done = [x for batch in ex.map(host_batch, by_host.values()) for x in batch]
    order = {id(s): i for i, s in enumerate(specs)}
    yield from sorted(done, key=lambda x: order[id(x[0])])


def ingest(specs: list[SourceSpec], data: Path, base: str | None, job_id: int | None = None,
           client: httpx.Client | None = None, finish: bool = True) -> dict:
    """Fetch and validate every spec; promote on top of `base` only if all are valid. Caller holds writer_lock.

    With finish=False a successful job stays running for the caller to complete (refresh still has to build)."""
    store = JobStore(data / "metadata" / "jobs.sqlite")
    try:
        job = store.start(job_id if job_id is not None else store.create("ingest", input_snapshot_id=base).id)
        results, manifests, failed = [], [], False
        for s, m, r, e in _fetch_all(specs, data, client):
            if e is None:
                manifests.append(m)
                failed |= r.status != "valid"
                results.append({"release": f"{s.source_id}/{s.release_id}", "sha256": m.sha256, "bytes": m.bytes,
                                "status": r.status, "errors": r.errors})
            else:  # record and continue so one outage does not hide other results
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
