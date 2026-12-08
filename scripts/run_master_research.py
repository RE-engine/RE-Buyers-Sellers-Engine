"""Run empirical V13 modeling reproduction, 12-target feasibility audit, and correlation-cluster opportunity test."""
import json
from pathlib import Path

import duckdb
import numpy as np

from backend.app.analytics.opportunity_research import score_cross_section
from backend.app.forecasting.research_suite import build_target_feasibility_matrix, run_v13_employment_audit

ROOT = Path(__file__).resolve().parents[1]
SNAP = Path("/Users/alexpark/Projects/RE-Nationwide-Backend/data/processed/snap-b7fce948a2a9c8ba/v13")


def main() -> None:
    emp_audit = run_v13_employment_audit(SNAP)
    matrix = build_target_feasibility_matrix(SNAP)

    # Test 11-pillar correlation cluster de-weighting & incremental R^2 / correlation against future 2Q job growth
    con = duckdb.connect()
    rows = con.execute(f"""
        WITH latest AS (
            SELECT geo_id,
                   max(value) FILTER (WHERE feature='purchase_appraisals_change') AS buyer_demand_momentum,
                   max(value) FILTER (WHERE feature='homeowner_vacancy_rate') AS seller_pressure,
                   max(value) FILTER (WHERE feature='employment_change') AS employment_growth,
                   max(value) FILTER (WHERE feature='price_to_income') AS affordability_deterioration,
                   max(value) FILTER (WHERE feature='loan_to_income') AS mortgage_sensitivity,
                   max(value) FILTER (WHERE feature='filer_net_migration_rate') AS population_migration,
                   max(value) FILTER (WHERE feature='permits_change') AS housing_supply
            FROM read_parquet('{SNAP / "feature_panel.parquet"}')
            WHERE as_of = DATE '2026-09-30'
            GROUP BY 1
        )
        SELECT * FROM latest ORDER BY 1
    """).fetchall()
    geos = [r[0] for r in rows]
    cols = ["buyer_demand_momentum", "seller_pressure", "employment_growth", "affordability_deterioration", "mortgage_sensitivity", "population_migration", "housing_supply"]
    mat = {c: np.array([np.nan if r[i + 1] is None else float(r[i + 1]) for r in rows]) for i, c in enumerate(cols)}
    opp = score_cross_section(mat, geos)

    out = {
        "snapshot_id": "snap-b7fce948a2a9c8ba",
        "v13_employment_audit": emp_audit,
        "target_feasibility_matrix": matrix,
        "opportunity_cluster_weights": {
            "weights": opp["weights"],
            "clusters": opp["correlation_clusters"],
            "max_pairwise_abs_corr": opp["max_pairwise_abs_corr"],
            "scored_counties": sum(1 for r in opp["rows"] if r["score"] is not None),
        },
    }
    (ROOT / "docs" / "research" / "v13-backtest-matrix.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({
        "full_window_models": {k: (v.get("mae"), v.get("mae_skill_vs_persistence"), v.get("bh_q_value"), v.get("conformal_80_coverage"))
                              for k, v in emp_audit["full_test_window"]["metrics"].items()},
        "frozen_window_models": {k: (v.get("mae"), v.get("mae_skill_vs_persistence"), v.get("bh_q_value"), v.get("conformal_80_coverage"))
                                for k, v in emp_audit["frozen_post_tuning_window"]["metrics"].items()},
        "feasibility_counts": {st: sum(1 for m in matrix if m["feasibility"] == st) for st in ("validated", "partially_supported", "unsupported")},
        "opp_weights": opp["weights"],
        "opp_clusters": opp["correlation_clusters"],
    }, indent=2))


if __name__ == "__main__":
    main()
