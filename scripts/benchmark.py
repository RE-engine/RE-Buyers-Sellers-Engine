"""Measure API latency against the current (or given) snapshot, in process, warm cache.

Usage: uv run python scripts/benchmark.py [--runs 20] [--data-dir data]
Prints p50/p95/max per route and the process peak RSS. Results depend on hardware; record them with it.
"""
import argparse
import os
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

from backend.app.main import create_app

ROUTES = [
    "/api/v1/health",
    "/api/v1/geographies?q=Austin",
    "/api/v1/geographies/metro/12420/profile",
    "/api/v1/geographies/county/48453/profile?as_of=2024-06-30",
    "/api/v1/compare?geo=metro:12420&geo=metro:19100&geo=metro:26420&metric=acs_median_household_income",
    "/api/v1/observations?metric=pep_population&geo_type=county&limit=500",
    "/api/v1/geographies/metro/12420/migration",
    "/api/v1/geographies/metro/12420/signals",
    "/api/v1/rankings?metric=acs_moved_from_different_state_rate&geo_type=school_district_unified&state=48&product=acs5",
    "/api/v1/forecasts/targets",
    "/api/v1/geographies/metro/12420/forecasts",
    "/api/v1/export.csv?geo_type=metro&geo_id=12420",
    "/api/v1/boundaries/county",
    "/api/v1/metrics",
    "/api/v1/geographies/metro/12420/series?metric=fhfa_hpi_po_sa&category=quarterly",
    "/api/v1/map/county?metric=acs_median_home_value&product=acs5",
    "/api/v1/geographies/county/48453/segment",
    "/api/v1/reports/market/metro/12420?format=html",
    # Intelligence modules. Expansion routes need RE_RESEARCH_PREVIEW=1 (owner decision D5); this script sets it.
    "/api/v1/intelligence/expansion/events?limit=50",
    "/api/v1/intelligence/expansion/event-study",
    "/api/v1/intelligence/school-districts/rankings?state=48",
    "/api/v1/intelligence/school-districts/school_district_unified/4808940/detail",
    "/api/v1/indices/buyer_demand?geo_type=metro",
    "/api/v1/indices/opportunity?geo_type=county&as_of=2024-06-30",
    "/api/v1/geographies/metro/12420/indices",
    "/api/v1/data/freshness",
    "/api/v1/data/quality",
    "/api/v1/coverage/diagnostics",
    "/api/v1/analytics/distribution?metric=acs_median_home_value",
    "/api/v1/analytics/relationship?x=acs_median_home_value&y=acs_median_household_income",
    "/api/v1/screen?geo_type=county&filter=acs_median_home_value:lt:400000&filter=pep_population:gte:50000&sort=acs_median_home_value:asc",
    "/api/v1/screen?geo_type=metro&filter=acs_median_household_income:gt:60000&column=acs_median_home_value&as_of=2025-06-30",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", Path(__file__).resolve().parents[1] / "data")))
    a = ap.parse_args()
    t = time.perf_counter()
    os.environ.setdefault("RE_RESEARCH_PREVIEW", "1")  # benchmark only; the served app keeps the owner gate
    c = TestClient(create_app(a.data_dir.resolve()))
    __import__("logging").getLogger("re").setLevel("WARNING")  # no per-request access lines in the report
    first = c.get(ROUTES[0])
    print(f"# {platform.platform()} {platform.machine()} python {platform.python_version()}; cold start {1000 * (time.perf_counter() - t):.0f} ms;"
          f" snapshot {first.json().get('current_snapshot')}; {a.runs} warm runs per route")
    print(f"{'route':<112} {'status':>6} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8} {'bytes':>9}")
    for r in ROUTES:
        c.get(r)  # warm
        times, resp = [], None
        for _ in range(a.runs):
            s = time.perf_counter()
            resp = c.get(r)
            times.append(1000 * (time.perf_counter() - s))
        times.sort()
        print(f"{r:<112} {resp.status_code:>6} {statistics.median(times):>8.1f} {times[int(0.95 * (len(times) - 1))]:>8.1f} "
              f"{times[-1]:>8.1f} {len(resp.content):>9}")
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(f"# peak RSS {rss / (1 << 20) if sys.platform == 'darwin' else rss / 1024:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
