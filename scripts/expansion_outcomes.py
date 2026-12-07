"""Descriptive comparison of announced corporate expansions with later county jobs and permits (retrospective).

For each event with a county in the register, from the year before the announcement (baseline) to the latest year:
- the change in QCEW covered jobs in the county (all industries, place of work);
- annual BPS units permitted in the baseline year and the latest year.

The announced jobs are shown beside the county's job change. This is not attribution. County job change has many
causes, and a project's hires may live and work elsewhere. Closures and cancellations are listed with the rest. The
event study (backend/app/intelligence/expansion.py) is the place for matched-control inference.

Usage: uv run python scripts/expansion_outcomes.py [--data-dir data] [--snapshot snap-...] --out file.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.services.store import Store  # noqa: E402

REGISTER = ROOT / "configs" / "intelligence" / "corporate_expansion_events.json"


def outcomes(cur, events: list[dict]) -> list[dict]:
    series: dict[tuple[str, str], dict[int, float]] = {}
    for metric, g, y, v in cur.execute("""SELECT metric_code, geo_id, year(period_end), value FROM observations_by_metric
                                          WHERE metric_code IN ('qcew_employment', 'bps_units_total') AND geo_type = 'county' AND category = ''
                                          AND value IS NOT NULL""").fetchall():
        series.setdefault((metric, g), {})[y] = v
    out = []
    for e in events:
        c = e.get("county")
        year = int(e["announced_on"][:4])
        base = year - 1
        jobs = series.get(("qcew_employment", c), {})
        permits = series.get(("bps_units_total", c), {})
        latest = max(jobs) if jobs else None
        row = {"event_id": e["event_id"], "organization": e["organization"], "event_type": e["event_type"], "status": e["status"],
               "county": c, "announced_year": year, "jobs_announced": e.get("jobs_announced"), "baseline_year": base,
               "latest_year": latest}
        if c and base in jobs and latest and latest > base:
            row.update({"county_jobs_baseline": jobs[base], "county_jobs_latest": jobs[latest],
                        "county_job_change": jobs[latest] - jobs[base],
                        "county_job_change_pct": round(100 * (jobs[latest] / jobs[base] - 1), 2),
                        "announced_jobs_share_of_baseline_pct": None if not e.get("jobs_announced") else
                        round(100 * e["jobs_announced"] / jobs[base], 2)})
        else:
            row["missing_reason"] = "no_county" if not c else "baseline_year_not_in_qcew" if base not in jobs else "no_later_year"
        if c and base in permits and latest in permits:
            row.update({"permits_baseline": permits[base], "permits_latest": permits[latest]})
        out.append(row)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--snapshot")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    snap = Store(a.data_dir.resolve()).get(a.snapshot)
    rows = outcomes(snap.cursor(), json.loads(REGISTER.read_text())["events"])
    done = [r for r in rows if "county_job_change" in r]
    report = {"snapshot_id": snap.snapshot_id, "events": len(rows), "with_job_comparison": len(done),
              "flags": ["descriptive_not_causal", "announced_jobs_unverified", "place_of_work"], "results": rows}
    a.out.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({k: v for k, v in report.items() if k != "results"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
