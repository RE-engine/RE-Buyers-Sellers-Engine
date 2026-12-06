"""Ingest catalog artifacts and promote a snapshot on top of the current one when every selected release validates.

Usage: uv run python scripts/ingest.py [--source acs ...] [--release lar_2024_48453 ...] [--prefix acs1_2025 ...]
                                      [--data-dir data] [--replace] [--list]
Exit codes: 0 promoted, 1 a release failed (current snapshot unchanged), 2 another ingest is running / nothing selected.
"""
import argparse
import fcntl
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.services.jobs import JobStore  # noqa: E402
from pipelines.common.catalog import all_specs, select  # noqa: E402
from pipelines.common.download import fetch_release  # noqa: E402
from pipelines.common.snapshot import current_snapshot, promote_snapshot  # noqa: E402
from pipelines.common.validation import validate_release  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--release", action="append", default=[])
    ap.add_argument("--prefix", action="append", default=[])
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--replace", action="store_true", help="promote only the selected releases, not on top of CURRENT")
    ap.add_argument("--list", action="store_true", help="list selected releases and exit")
    args = ap.parse_args()

    specs = select(all_specs(), set(args.source), set(args.release), tuple(args.prefix))
    if args.list:
        for s in specs:
            print(s.source_id, s.release_id, s.url)
        return 0
    if not specs:
        print("no artifacts selected", file=sys.stderr)
        return 2
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)
    with open(data / ".ingest.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # single writer
        except BlockingIOError:
            print("another ingest is running", file=sys.stderr)
            return 2
        base = None if args.replace else current_snapshot(data)
        store = JobStore(data / "metadata" / "jobs.sqlite")
        job = store.start(store.create("ingest", input_snapshot_id=base).id)
        results, manifests, failed = [], [], False
        for s in specs:
            try:
                m = fetch_release(s, data)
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
        else:
            try:
                snapshot = promote_snapshot(manifests, data, base=base)
                job = store.succeed(job.id, snapshot)
            except Exception as e:
                job = store.fail(job.id, f"promotion failed: {e}")
        store.close()
    print(json.dumps({"job": job.id, "status": job.status, "current_snapshot": snapshot, "error": job.error,
                      "releases": results}, indent=2))
    return 0 if job.status == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
