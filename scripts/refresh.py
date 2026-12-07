"""Refresh the sources in configs/refresh.yaml (or --source ...): ingest what is due, build, forecast.

Usage: uv run python scripts/refresh.py [--source bls_laus ...] [--force] [--data-dir data]
Exit codes: 0 succeeded (including nothing new), 1 failed (CURRENT unchanged unless the build failed), 2 busy.
Schedule it with cron or launchd; it is safe to run repeatedly.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines.common.catalog import all_specs, select  # noqa: E402
from pipelines.refresh import Busy, policy, refresh  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="append", default=[], help="override the policy's source list")
    ap.add_argument("--force", action="store_true", help="ignore min_interval_hours")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    a = ap.parse_args()
    pol = policy()
    sources = set(a.source) or set(pol)
    specs = select(all_specs(), sources, set(), ())
    intervals = {} if a.force else {k: v.get("min_interval_hours", 0) for k, v in pol.items()}
    try:
        out = refresh(a.data_dir.resolve(), specs, intervals)
    except Busy as e:
        print(e, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0 if out["status"] == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
