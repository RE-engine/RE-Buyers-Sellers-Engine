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
