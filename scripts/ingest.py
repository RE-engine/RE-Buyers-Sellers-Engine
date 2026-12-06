"""Ingest verified artifacts from configs/sources.yaml and promote one snapshot if every release validates.

Usage: uv run python scripts/ingest.py [--source irs_soi_migration ...] [--artifact countyinflow1819 ...] [--data-dir data]
Exit codes: 0 promoted, 1 a release failed (current snapshot unchanged), 2 another ingest is running / nothing selected.
"""
import argparse
import fcntl
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.services.jobs import JobStore  # noqa: E402
from pipelines.common.download import fetch_release  # noqa: E402
from pipelines.common.manifest import SourceSpec  # noqa: E402
from pipelines.common.snapshot import current_snapshot, promote_snapshot  # noqa: E402
from pipelines.common.validation import validate_release  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HEADER = re.compile(r"^\w+(,\w+)+$")


def load_specs(config: Path, sources: set[str], artifacts: set[str]) -> list[SourceSpec]:
    doc = yaml.safe_load(config.read_text())
    specs = []
    for source_id, src in doc["sources"].items():
        if sources and source_id not in sources:
            continue
        ev = src.get("evidence") or {}
        for a in ev.get("artifacts", []) if isinstance(ev, dict) else ev:
            if a.get("status") != "verified" or not a.get("url") or not a.get("sha256"):
                continue
            if artifacts and a["artifact"] not in artifacts:
                continue
            schema = a.get("schema_observed")
            specs.append(SourceSpec(
                source_id=source_id,
                release_id=a["artifact"],
                url=a["url"],
                terms_url=src.get("terms_url"),
                published_at=None,  # publication_evidence is unverified in M0; unknown dates never pass as-of cutoffs
                expected_columns=schema.split(",") if isinstance(schema, str) and HEADER.match(schema) else None,
                expected_sha256=a["sha256"],
            ))
    return specs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--artifact", action="append", default=[])
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "sources.yaml")
    args = ap.parse_args()

    specs = load_specs(args.config, set(args.source), set(args.artifact))
    if not specs:
        print("no verified artifacts selected", file=sys.stderr)
        return 2
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)
    with open(data / ".ingest.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # single writer
        except BlockingIOError:
            print("another ingest is running", file=sys.stderr)
            return 2
        store = JobStore(data / "metadata" / "jobs.sqlite")
        job = store.start(store.create("ingest", input_snapshot_id=current_snapshot(data)).id)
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
        if failed:
            job = store.fail(job.id, json.dumps([r for r in results if r["status"] != "valid"]))
            snapshot = current_snapshot(data)
        else:
            snapshot = promote_snapshot(manifests, data)
            job = store.succeed(job.id, snapshot)
        store.close()
    print(json.dumps({"job": job.id, "status": job.status, "current_snapshot": snapshot, "releases": results}, indent=2))
    return 0 if job.status == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
