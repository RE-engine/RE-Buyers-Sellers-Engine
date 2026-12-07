"""Ingest catalog artifacts and promote a snapshot on top of the current one when every selected release validates.

Usage: uv run python scripts/ingest.py [--source acs ...] [--release lar_2024_48453 ...] [--prefix acs1_2025 ...]
                                      [--data-dir data] [--replace] [--list]
Exit codes: 0 promoted, 1 a release failed (current snapshot unchanged), 2 another ingest is running / nothing selected.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines.common.catalog import all_specs, select  # noqa: E402
from pipelines.common.snapshot import current_snapshot  # noqa: E402
from pipelines.refresh import Busy, ingest, writer_lock  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def dry_run(specs, data: Path) -> dict:
    """Per release: the manifest already held, if any, and what a real run would do. Reads local metadata only."""
    from pipelines.common.download import _latest_manifest
    rows = []
    for s in specs:
        m = _latest_manifest(data, s)
        action = "download" if m is None else "post_and_compare_hash" if s.method == "POST" else \
            "conditional_get" if m.last_modified else "download_and_compare_hash"
        rows.append({"release": f"{s.source_id}/{s.release_id}", "url": s.url, "action": action,
                     "held": None if m is None else {"sha256": m.sha256[:12], "bytes": m.bytes, "retrieved_at": m.retrieved_at,
                                                     "last_modified": m.last_modified}})
    return {"dry_run": True, "data_dir": str(data), "current_snapshot": current_snapshot(data), "releases": rows,
            "held": sum(r["held"] is not None for r in rows), "to_download": sum(r["held"] is None for r in rows),
            "note": "A real run downloads (or conditionally re-checks) each release, validates all of them, and promotes a "
                    "snapshot only if every one is valid; CURRENT is unchanged otherwise."}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--release", action="append", default=[])
    ap.add_argument("--prefix", action="append", default=[])
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--replace", action="store_true", help="promote only the selected releases, not on top of CURRENT")
    ap.add_argument("--list", action="store_true", help="list selected releases and exit")
    ap.add_argument("--dry-run", action="store_true", help="say what an ingest would fetch and reuse; no network, no writes")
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
    if args.dry_run:
        print(json.dumps(dry_run(specs, data), indent=2, default=str))
        return 0
    try:
        with writer_lock(data):
            out = ingest(specs, data, None if args.replace else current_snapshot(data))
    except Busy as e:
        print(e, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0 if out["status"] == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
