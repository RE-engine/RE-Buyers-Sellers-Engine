"""Benchmark ingestion, normalization, deduplication, crosswalk, and statistical analytics performance
for the Corporate Expansion and School District intelligence modules.

Usage:
  uv run python scripts/benchmark_intelligence.py
"""
import csv
import json
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from backend.app.intelligence.expansion import advanced_event_study
from backend.app.intelligence.school_districts import investigate_housing_premium
from pipelines.intelligence.expansion import export_events_parquet, load_curated_events
from pipelines.intelligence.school_districts import (
    build_boundary_comparability,
    export_school_district_artifacts,
    parse_ccd_membership_csv,
    parse_edge_grf_county,
)


def _measure(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    res = fn()
    dt = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return res, round(dt * 1000, 2), round(peak / (1024 * 1024), 2)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # 1. Corporate expansion curated register (76 verified events) -> validate, dedup, parquet export
        (evs, rep), t_load_ms, rss_load_mb = _measure(lambda: load_curated_events())
        _, t_pq_ms, rss_pq_mb = _measure(lambda: export_events_parquet(evs, tmp_path / "exp", rep))

        # 2. Event study on 150-metro x 48-quarter panel with 40 treated events (999 placebo draws)
        rng = np.random.default_rng(20261205)
        panel = {f"{10000 + i}": np.cumsum(0.01 + 0.01 * rng.standard_normal(48)) for i in range(150)}
        events = [{"event_id": f"ev-{i}", "geo": f"{10000 + i}", "t0": 18 + (i % 12)} for i in range(40)]
        es_res, t_es_ms, rss_es_mb = _measure(
            lambda: advanced_event_study(panel, events, pre=4, post=4, matching="multi_pre_covariate", placebo_draws=999, seed=1)
        )

        # 3. School district national-scale benchmark (13,000 districts across 3,100 counties & 380 metros)
        grf_csv = tmp_path / "grf_13k.csv"
        ccd_csv = tmp_path / "ccd_13k.csv"
        v1, v2 = [], []
        metro_members = {f"{10000 + m}": set() for m in range(380)}
        with open(grf_csv, "w", newline="") as fg, open(ccd_csv, "w", newline="") as fc:
            wg = csv.DictWriter(fg, fieldnames=["LEAID", "NAME_LEA23", "STATEFP", "COUNTYFP", "LANDAREA"])
            wc = csv.DictWriter(fc, fieldnames=["SCHOOL_YEAR", "LEAID", "GRADE", "STUDENT_COUNT", "TOTAL_INDICATOR"])
            wg.writeheader()
            wc.writeheader()
            for i in range(13000):
                leaid = f"{1 + (i % 50):02d}{i:05d}"
                st = f"{1 + (i % 50):02d}"
                co = f"{1 + (i % 60):03d}"
                metro_members[f"{10000 + (i % 380)}"].add(st + co)
                wg.writerow({"LEAID": leaid, "NAME_LEA23": f"District {i}", "STATEFP": st, "COUNTYFP": co, "LANDAREA": "45.5"})
                wc.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": leaid, "GRADE": "TOTAL", "STUDENT_COUNT": str(500 + (i % 5000)), "TOTAL_INDICATOR": "Education Unit Total"})
                v1.append({"LEAID": leaid, "LANDAREA": "45.5"})
                v2.append({"LEAID": leaid, "LANDAREA": "45.5" if i % 50 else "52.0"})

        links, t_grf_ms, rss_grf_mb = _measure(lambda: parse_edge_grf_county(grf_csv, "sd2023", metro_members=metro_members))
        comp, t_cmp_ms, rss_cmp_mb = _measure(lambda: build_boundary_comparability("sd2022", v1, "sd2023", v2))
        enr, t_ccd_ms, rss_ccd_mb = _measure(lambda: parse_ccd_membership_csv(ccd_csv))
        _, t_sd_pq_ms, rss_sd_pq_mb = _measure(lambda: export_school_district_artifacts(tmp_path / "sd", links, comp, enr))

        # 4. Within-market housing differential regression (1,000 districts across 50 metros)
        prem_rows = []
        for m in range(50):
            for d in range(20):
                inc = 55000 + 3000 * d + float(rng.normal(0, 1500))
                own = 50.0 + 1.5 * d
                vac = 4.0 + 0.2 * (d % 5)
                hv = float(np.exp(1.8 + 0.8 * np.log(inc) + 0.004 * own - 0.01 * vac + rng.normal(0, 0.05)))
                prem_rows.append({
                    "geo_id": f"48{m:02d}{d:03d}",
                    "geo_type": "school_district_unified",
                    "district_name": f"D-{m}-{d}",
                    "market_id": f"{10000 + m}",
                    "median_home_value": hv,
                    "median_home_value_moe": hv * 0.06,
                    "median_household_income": inc,
                    "homeownership_rate": own,
                    "vacancy_rate": vac,
                    "households_with_children_share": 30.0,
                    "institutional_flagged": False,
                })
        prem_res, t_prem_ms, rss_prem_mb = _measure(lambda: investigate_housing_premium(prem_rows))

        report = {
            "corporate_expansion": {
                "load_normalize_validate_dedup_76_events": {"time_ms": t_load_ms, "peak_py_alloc_mb": rss_load_mb, "events": len(evs)},
                "export_events_parquet": {"time_ms": t_pq_ms, "peak_py_alloc_mb": rss_pq_mb},
                "advanced_event_study_150_metros_40_events_999_placebos": {
                    "time_ms": t_es_ms, "peak_py_alloc_mb": rss_es_mb, "evaluated": es_res["n_events"]
                },
            },
            "school_districts": {
                "parse_edge_grf_13k_districts_with_metro_rollup": {"time_ms": t_grf_ms, "peak_py_alloc_mb": rss_grf_mb, "links": len(links)},
                "build_boundary_comparability_13k_districts": {"time_ms": t_cmp_ms, "peak_py_alloc_mb": rss_cmp_mb, "rows": len(comp)},
                "parse_ccd_membership_13k_districts": {"time_ms": t_ccd_ms, "peak_py_alloc_mb": rss_ccd_mb, "rows": len(enr)},
                "export_school_district_parquets_13k": {"time_ms": t_sd_pq_ms, "peak_py_alloc_mb": rss_sd_pq_mb},
                "within_market_wls_ols_1000_districts_50_metros": {
                    "time_ms": t_prem_ms, "peak_py_alloc_mb": rss_prem_mb, "usable": prem_res["usable_districts"], "wls_r2": prem_res["wls_within_r2"]
                },
            },
        }
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
