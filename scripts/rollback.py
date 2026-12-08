"""Point CURRENT back at an earlier snapshot, after re-verifying every artifact it names.

  uv run python scripts/rollback.py --list                 # snapshots, newest file first, CURRENT marked
  uv run python scripts/rollback.py snap-0123456789abcdef  # roll back (or forward); nothing is deleted

The processed build for that snapshot must exist (or be rebuilt with `python -m pipelines.build`) before the API serves it.
Exit 0 = done, 1 = refused (unknown snapshot or an artifact failed verification), 2 = an ingest holds the lock.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipelines.build import output_dir  # noqa: E402
from pipelines.common.snapshot import PromotionError, current_snapshot, list_snapshots, rollback  # noqa: E402
from pipelines.refresh import Busy, writer_lock  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    a = ap.parse_args()
    data = a.data_dir.resolve()
    if a.list or not a.snapshot:
        cur = current_snapshot(data)
        snaps = sorted(list_snapshots(data), key=lambda s: (data / "metadata" / "snapshots" / f"{s}.json").stat().st_mtime, reverse=True)
        print(json.dumps([{"snapshot": s, "current": s == cur, "built": (output_dir(data, s) / "build.json").is_file()} for s in snaps], indent=1))
        return 0
    try:
        with writer_lock(data):
            previous = rollback(data, a.snapshot)
    except Busy as e:
        print(e, file=sys.stderr)
        return 2
    except PromotionError as e:
        print(json.dumps({"status": "refused", "reason": str(e)}))
        return 1
    print(json.dumps({"status": "done", "current": a.snapshot, "previous": previous,
                      "built": (output_dir(data, a.snapshot) / "build.json").is_file()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
