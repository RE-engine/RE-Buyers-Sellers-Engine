"""Unit tests for predictive modeling, statistical backtesting, intelligence research, and scenarios."""
from datetime import date

import numpy as np
import pytest

from backend.app.analytics.opportunity_research import correlation_cluster_weights, score_cross_section
from backend.app.analytics.scenario_suite import SCENARIO_DRIVERS, evaluate_scenario
from backend.app.analytics.scenarios import ScenarioError
from backend.app.forecasting.research_suite import (
    MASTER_12_TARGETS,
    benjamini_hochberg,
    dm_hac_test,
    evaluate_predictions,
    fit_lasso_cd,
    fit_ridge,
    fit_stump_gbm,
    split_conformal_bounds,
)
from backend.app.intelligence.expansion_research import (
    EXPANSION_EVENT_TYPES,
    classify_event_type,
    corroboration_score,
    deduplicate_articles,
    estimate_commuting_spillovers,
    extract_structured_event,
    multi_outcome_event_study,
    normalize_company_name,
)
from backend.app.intelligence.school_research import (
    boundary_discontinuity_estimate,
    matched_comparable_differential,
    project_crosswalk,
    reconcile_boundary_versions,
)


def test_forecasting_models_bh_fdr_and_conformal():
    assert len(MASTER_12_TARGETS) == 12
    rng = np.random.default_rng(42)
    X = rng.normal(size=(400, 4))
    y = 2.0 * X[:, 0] - 1.5 * X[:, 1] + rng.normal(scale=0.5, size=400)

    ridge_pred = fit_ridge(X[:300], y[:300], lam=1.0)(X[300:])
    lasso_pred = fit_lasso_cd(X[:300], y[:300], alpha=0.05)(X[300:])
    gbm_pred = fit_stump_gbm(X[:300], y[:300], n_trees=60, lr=0.12, min_leaf=15)(X[300:])
    assert np.mean(np.abs(ridge_pred - y[300:])) < 0.7
    assert np.mean(np.abs(lasso_pred - y[300:])) < 0.7
    assert np.mean(np.abs(gbm_pred - y[300:])) < 1.1

    lo, hi = split_conformal_bounds(ridge_pred[:50] - y[300:350], ridge_pred[50:], alpha=0.2)
    cov = np.mean((y[350:] >= lo) & (y[350:] <= hi))
    assert 0.55 <= cov <= 1.0

    origins = np.repeat(np.arange(10), 20)
    states = np.tile(np.array(["48", "06", "17", "36"]), 50)
    y_eval = rng.normal(size=200)
    persist = y_eval + rng.normal(scale=1.5, size=200)
    better = y_eval + rng.normal(scale=0.4, size=200)
    res = evaluate_predictions(origins, states, y_eval, {"persistence": persist, "better": better}, horizon_steps=2)
    assert res["better"]["mae"] < res["persistence"]["mae"]
    assert res["better"]["bh_significant_5pct"] is True

    bh = benjamini_hochberg([0.001, 0.04, 0.80], alpha=0.05)
    assert bh[0]["rejected"] is True and bh[2]["rejected"] is False
    st, p, n = dm_hac_test(origins, np.abs(persist - y_eval) - np.abs(better - y_eval), 2)
    assert st > 1.9 and p < 0.05 and n == 10


def test_expansion_research_dedup_corroboration_spillovers_and_study():
    assert len(EXPANSION_EVENT_TYPES) == 10
    assert normalize_company_name("Samsung Austin Semiconductor, Inc.") == "samsung austin semiconductor"
    assert classify_event_type("New hyperscale AI cluster data center announced") == "data_center"
    assert classify_event_type("WARN notice plant closing and workforce reduction") == "layoff_closure"

    arts, dropped = deduplicate_articles([
        {"url": "https://news.example.com/a?utm_source=x", "title": "Chip Plant Announced", "body": "Large factory built in Travis County Texas"},
        {"url": "https://news.example.com/a", "title": "Chip Plant Announced", "body": "Large factory built in Travis County Texas"},
        {"url": "https://other.example.com/b", "title": "Chip Plant Announced", "body": "Large factory built in Travis County Texas"},
        {"url": "https://other.example.com/c", "title": "Hospital Wing Opens", "body": "Regional teaching medical center expansion underway"},
    ])
    assert len(arts) == 2 and dropped == 2

    ev = extract_structured_event(
        {
            "event_id": "E1",
            "company": "Acme Corp.",
            "title": "Acme manufacturing campus under construction",
            "county_fips": "48453",
            "announced_on": "2024-02-01",
            "status": "cancelled",
            "announced_jobs": 2000,
            "sources": [{"publisher": "State Filings", "source_kind": "state_incentive_filing"}, {"publisher": "Local Paper", "source_kind": "trade_press"}],
        },
        {"48453": "12420"},
    )
    assert ev.realization_discount == 0.0 and ev.corroboration == "regulatory_corroborated"
    ev_active = extract_structured_event(
        {
            "event_id": "E2",
            "company": "Acme Corp.",
            "title": "Acme manufacturing campus under construction",
            "county_fips": "48453",
            "announced_on": "2024-02-01",
            "status": "under_construction",
            "announced_jobs": 1000,
            "sources": [{"publisher": "P1", "source_kind": "company_press"}],
        },
        {"48453": "12420"},
    )
    spill = estimate_commuting_spillovers([ev, ev_active], {"48453": {"48453": 0.8, "48491": 0.2}}, {"48453": 100000.0, "48491": 50000.0})
    assert spill["48453"]["effective_jobs"] == pytest.approx(680.0)
    assert spill["48491"]["effective_jobs"] == pytest.approx(170.0)

    rng = np.random.default_rng(1)
    panel = {f"g{i}": np.cumsum(rng.normal(0.005, 0.002, size=24)) for i in range(30)}
    study = multi_outcome_event_study({"fhfa_hpi_po_sa": panel}, [(f"g{i}", 10) for i in range(10)], pre=3, post=4, min_events=5)
    assert study["outcomes"]["fhfa_hpi_po_sa"]["causal_claim"] is False


def test_school_research_crosswalk_boundaries_and_matching():
    diffs = reconcile_boundary_versions({"D1": 100.0, "D2": 100.0}, {"D1": 101.0, "D2": 120.0}, {"D1": 99.5, "D2": 95.0}, "2020", "2023")
    assert diffs[0].comparable is True and diffs[1].comparable is False

    proj = project_crosswalk({"D1": 400000.0, "D2": 300000.0}, [
        {"district_id": "D1", "target_id": "48453", "housing_share": 0.6},
        {"district_id": "D2", "target_id": "48453", "housing_share": 0.4},
    ])
    assert proj["48453"]["weighted_value"] == pytest.approx(360000.0)

    comp = matched_comparable_differential(
        [{"geo_id": "T1", "median_income": 90000, "median_year_built": 2005, "sf_detached_share": 70, "children_hh_share": 35, "median_home_value": 450000},
         {"geo_id": "T2", "median_income": 95000, "median_year_built": 2008, "sf_detached_share": 72, "children_hh_share": 36, "median_home_value": 470000}],
        [{"geo_id": "C1", "median_income": 91000, "median_year_built": 2006, "sf_detached_share": 71, "children_hh_share": 34, "median_home_value": 420000},
         {"geo_id": "C2", "median_income": 60000, "median_year_built": 1980, "sf_detached_share": 40, "children_hh_share": 20, "median_home_value": 240000}],
    )
    assert comp["matched_pairs"] == 2 and "Decision D3" in comp["steering_and_scope_note"]
    disc = boundary_discontinuity_estimate([{"side_a_value": 520000, "side_b_value": 480000}] * 4)
    assert disc["pairs"] == 4 and disc["mean_log_gap"] > 0


def test_opportunity_correlation_deweighting_and_scenarios():
    rng = np.random.default_rng(7)
    base = rng.normal(size=100)
    indep = rng.normal(size=100)
    # Two redundant copies of `base` should receive reduced combined weight (~0.707 each unnormalized)
    cw = correlation_cluster_weights({"affordability_deterioration": base, "mortgage_sensitivity": base * 1.01 + rng.normal(scale=0.02, size=100), "employment_growth": indep})
    assert cw.weights["employment_growth"] > cw.weights["affordability_deterioration"]
    assert cw.weights["affordability_deterioration"] + cw.weights["mortgage_sensitivity"] < 2 * cw.weights["employment_growth"]

    scored = score_cross_section({"affordability_deterioration": base, "mortgage_sensitivity": base * 1.01, "employment_growth": indep}, [f"G{i}" for i in range(100)])
    assert len(scored["rows"]) == 100 and scored["rows"][0]["loo_range"] is not None

    assert len(SCENARIO_DRIVERS) == 7
    for drv in SCENARIO_DRIVERS:
        out = evaluate_scenario(drv, {}).to_dict()
        assert out["is_forecast"] is False and out["kind"] == "assumption_driven_scenario" and len(out["uncertainty_band"]) >= 1
    with pytest.raises(ScenarioError):
        evaluate_scenario("invalid_driver", {})
