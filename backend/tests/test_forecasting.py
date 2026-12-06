"""Forecasting tests. All series are synthetic and labeled as such."""
import math
from datetime import date, timedelta

import duckdb
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.forecasting.backtest import (Cases, empirical_intervals, metrics, ridge_walk_forward, select_model, status,
                                              walk_forward)
from backend.app.forecasting.baselines import FEATURES, features
from backend.app.forecasting.targets import TARGETS, _qend, population_cases, quarterly_cases
from backend.app.schemas.forecasts import ForecastRecord


def synthetic_cases(n_geo=40, n_t=60, horizons=(1, 2), seed=0) -> Cases:
    rng = np.random.default_rng(seed)
    rows = []
    for g in range(n_geo):
        d = 0.01 + 0.005 * rng.standard_normal(n_t + 5)
        ll = np.concatenate([[0.0], np.cumsum(d)])
        for t in range(6, n_t):
            for h in horizons:
                f = features(ll[: t + 1], h, 4, 6, None)
                rows.append({"geo": f"county:{g:05d}:census", "geo_type": "county", "stratum": "all", "origin_t": t, "h": h,
                             "y": ll[t + h] - ll[t] if t + h <= n_t else math.nan, "level0": math.exp(ll[t]), **f, "scale": 1.0,
                             "origin_period": date(2000, 1, 1) + timedelta(days=91 * t), "target_period": date(2000, 1, 1),
                             "origin_date": date(2000, 1, 1), "flags": ""})
    return Cases.from_rows(rows)


def test_features_and_naive_baseline():
    ll = np.log(np.array([100, 110, 121, 133.1, 146.41, 161.051]))
    f = features(ll, 2, 3, 5, None)
    assert f["g1"] == pytest.approx(math.log(1.1)) and f["g_short"] == pytest.approx(math.log(1.1))
    assert f["g_long"] == pytest.approx(math.log(1.1)) and math.isnan(f["seasonal"])
    assert math.isnan(features(ll[:3], 1, 3, 5, None)["g_short"])  # too little history is unavailable, not zero
    c = synthetic_cases(n_geo=2, n_t=10)
    p = walk_forward(c, [0, 1], seasonal=False)
    assert (p["naive"] == 0).all()  # naive repeats the last level: zero change
    np.testing.assert_allclose(p["drift_short"], c.h * c.X[:, 1])


def test_seasonal_feature_uses_same_quarters_last_year():
    ll = np.log(np.array([100, 120, 100, 80, 100, 120, 100, 80, 100.0]))  # Q1..Q1, pattern repeats
    assert features(ll, 1, 4, 4, 4)["seasonal"] == pytest.approx(math.log(1.2))
    assert features(ll, 3, 4, 4, 4)["seasonal"] == pytest.approx(math.log(0.8))


def test_future_and_revised_truths_cannot_alter_past_folds():
    c = synthetic_cases()
    base = ridge_walk_forward(c, [0, 1, 2], min_train=50)
    lo, hi = empirical_intervals(c, base, window=None, min_n=20)
    cutoff = 30
    future_truth = c.truth_t > cutoff
    c.y[future_truth] = c.y[future_truth] * 5 + 1  # a revision or outlier that arrives after the cutoff
    c.X[c.origin_t > cutoff] *= -3  # later features (and their standardization stats) change too
    again = ridge_walk_forward(c, [0, 1, 2], min_train=50)
    lo2, hi2 = empirical_intervals(c, again, window=None, min_n=20)
    past = c.origin_t <= cutoff
    assert np.isfinite(base[past]).sum() > 100
    np.testing.assert_array_equal(base[past], again[past])
    np.testing.assert_array_equal(lo[past], lo2[past])
    np.testing.assert_array_equal(hi[past], hi2[past])
    assert not np.allclose(base[~past], again[~past], equal_nan=True)


def test_geo_holdout_never_trains_on_the_predicted_geography():
    c = synthetic_cases(n_geo=10)
    me = c.geo == "county:00003:census"
    clean_pooled = ridge_walk_forward(c, [0, 1], min_train=20)
    clean_held = ridge_walk_forward(c, [0, 1], min_train=20, folds=5)
    c.y[me] += 10  # poison only this geography's own outcomes
    pooled = ridge_walk_forward(c, [0, 1], min_train=20)
    held = ridge_walk_forward(c, [0, 1], min_train=20, folds=5)
    assert not np.allclose(pooled[me], clean_pooled[me], equal_nan=True)  # pooled model learned from its own past
    np.testing.assert_array_equal(held[me], clean_held[me])  # held-out model never saw it


def test_intervals_are_ordered_and_roughly_calibrated():
    c = synthetic_cases(n_geo=60, n_t=80, horizons=(1,))
    p = c.h * c.X[:, 1]
    lo, hi = empirical_intervals(c, p, level=0.8, min_n=50)
    ok = np.isfinite(lo)
    assert ok.sum() > 1000 and (lo[ok] <= hi[ok]).all()
    m = metrics(c, p, np.zeros(len(c)), lo, hi, np.ones(len(c), bool))
    assert 0.7 < m.interval_coverage < 0.9


def test_undefined_metrics_have_reasons():
    c = synthetic_cases(n_geo=2, n_t=12)
    c.mase_scale[:] = 0
    c.level0[:] = 0
    m = metrics(c, np.full(len(c), 0.01), np.zeros(len(c)), np.full(len(c), np.nan), np.full(len(c), np.nan), np.ones(len(c), bool))
    assert m.mase is None and m.mase_undefined == "zero_or_missing_scale"
    assert m.wape is None and m.wape_undefined == "zero_denominator"
    assert m.interval_coverage is None and m.interval_n == 0
    assert metrics(c, np.full(len(c), np.nan), np.zeros(len(c)), lo := np.zeros(len(c)), lo, np.ones(len(c), bool)).n == 0


def test_selection_prefers_simpler_model_without_clear_gain():
    c = synthetic_cases(n_geo=5, n_t=30, horizons=(1,))
    rows = np.isfinite(c.y)
    truth = c.y.copy()
    truth[~rows] = 0
    preds = {"naive": np.zeros(len(c)), "drift_short": truth * 0.5, "ridge": truth * 0.505}
    assert select_model(c, preds, rows) == "drift_short"  # ridge is better by less than the margin
    preds["ridge"] = truth
    assert select_model(c, preds, rows) == "ridge"
    preds["drift_short"] = np.where(c.origin_t < 25, np.nan, truth)  # too few rows to be eligible
    preds["ridge"] = np.full(len(c), np.nan)
    assert select_model(c, preds, rows) == "naive"


def test_status_rules():
    from backend.app.forecasting.backtest import Metrics
    ok = Metrics(n=100, n_origins=10, skill_vs_naive=0.2, interval_coverage=0.78)
    assert status("ridge", ok, 0.8) == "passes_backtest_pending_approval"
    assert status("ridge", ok, 0.8, revised=True) == "passes_retrospective_backtest_pending_approval"
    assert status("naive", ok, 0.8) == "baseline_only"
    assert status("ridge", Metrics(n=100, n_origins=10, skill_vs_naive=-0.1, interval_coverage=0.8), 0.8) == "baseline_only"
    assert status("ridge", Metrics(n=100, n_origins=10, skill_vs_naive=0.2, interval_coverage=0.6), 0.8) == "poor_calibration"
    assert status("ridge", Metrics(n=100, n_origins=2, skill_vs_naive=0.2, interval_coverage=0.8), 0.8) == "insufficient_test_origins"
    assert status("ridge", Metrics(n=0, n_origins=0), 0.8) == "insufficient_history"


def _obs_con(rows):
    con = duckdb.connect()
    con.execute("""CREATE TABLE observations (geo_type VARCHAR, geo_id VARCHAR, geo_vintage VARCHAR, metric_code VARCHAR,
                   category VARCHAR, release_id VARCHAR, period_end DATE, value DOUBLE, available_from DATE, first_available_from DATE)""")
    con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return con


def test_quarterly_series_gap_is_never_spanned():
    t = TARGETS["property_value_change"]
    qs = [i for i in range(2000 * 4, 2014 * 4) if i != 2005 * 4 + 1]  # 2005Q2 missing
    con = _obs_con([("state", "48", "census", t.metric, "quarterly", "fhfa_hpi_master", _qend(i), 100 + i % 7, None,
                     _qend(i) + timedelta(days=63)) for i in qs])
    c = quarterly_cases(con, t)
    gap = 2005 * 4 + 1
    before = c.origin_t < gap
    assert before.any() and (c.origin_t > gap).any()
    assert np.isnan(c.y[before & (c.truth_t >= gap)]).all()  # a truth across the gap is unobserved, never bridged
    assert not ((c.origin_t > gap) & (c.origin_t - t.long <= gap)).any()  # features never reach back across it
    assert all(str(d) == str(_qend(o) + timedelta(days=63)) for d, o in zip(c.origin_date[:3], c.origin_t[:3]))


def test_population_truth_is_first_published_vintage():
    t = TARGETS["population_growth"]
    vint = {2020: {2017: 90, 2018: 95, 2019: 100, 2020: 110}, 2021: {2020: 111, 2021: 121}, 2022: {2020: 111, 2021: 130, 2022: 140}}
    con = _obs_con([("county", "48453", "census", "pep_population", "", f"pep_v{v}", date(y, 7, 1), val, date(v + 1, 3, 1), None)
                    for v, s in vint.items() for y, val in s.items()])
    c = population_cases(con, t)
    r = (c.origin_t == 2020) & (c.h == 1)
    assert c.y[r][0] == pytest.approx(math.log(121 / 110))  # not the later revision (130)
    assert c.level0[r][0] == 110  # origin level comes from the origin vintage, not a revised one
    r2 = (c.origin_t == 2021) & (c.h == 1)
    assert c.y[r2][0] == pytest.approx(math.log(140 / 121))
    assert math.isnan(c.X[(c.origin_t == 2021) & (c.h == 1)][0, 1])  # vintage 2021 has one change: no 3-year drift


def _fixture_series(w):
    """Synthetic FHFA-like quarterly indexes and PEP vintages, written through the production writer."""
    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance
    data_dir = w.path.parents[3]
    rng = np.random.default_rng(1)
    fm = make_manifest(data_dir, "fhfa_hpi", "hpi_master", "synthetic", attributes={})
    prov = Provenance.of([fm], "fhfa_hpi_master", "fhfa_hpi", ["revised_each_release"])
    for g in range(30):
        gid = f"{10000 + g * 20}"
        drift, ll, d = 0.004 + 0.002 * (g % 5), 4.6, 0.0
        for i in range(1995 * 4, 2024 * 4 + 3):
            d = 0.6 * d + 0.4 * drift + 0.01 * rng.standard_normal()
            ll += d
            w.add(prov, geo_type="metro", geo_id=gid, geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
                  period_start=_qend(i - 1) + timedelta(days=1), period_end=_qend(i), period_label=str(_qend(i)), value=math.exp(ll),
                  unit="index", observation_type="index", first_available_from=_qend(i) + timedelta(days=63))
    for v in range(2011, 2026):
        pm = make_manifest(data_dir, "population_estimates", f"co_est{v}", f"pep{v}", published_at=date(v + 1, 3, 15))
        pp = Provenance.of([pm], f"pep_v{v}", "pep")
        base = 2010 if v < 2021 else 2020
        for g in range(80):
            for y in range(base, v + 1):
                val = 20000 * (1 + g) * (1.01 + 0.0002 * g) ** (y - 2010) * (1 + 0.002 * math.sin(v + g))
                w.add(pp, geo_type="county", geo_id=f"{48001 + 2 * g:05d}", geo_vintage="census", metric_code="pep_population",
                      period_start=date(y, 7, 1), period_end=date(y, 7, 1), period_label=str(date(y, 7, 1)), value=round(val),
                      unit="persons", observation_type="estimate")


def test_end_to_end_forecasts_and_api(tmp_path):
    from backend.app.forecasting.run import run
    from backend.app.main import create_app
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    c = TestClient(create_app(tmp_path))
    assert c.get(f"/api/v1/forecasts/targets").json()["error"]["code"] == "no_forecasts"
    report = run(sid, tmp_path)
    assert set(report["targets"]) == set(TARGETS)
    out = tmp_path / "processed" / sid / "v1"
    recs = duckdb.connect().execute(f"SELECT * FROM '{out / 'forecasts.parquet'}'").fetchall()
    cols = [d[0] for d in duckdb.connect().execute(f"DESCRIBE SELECT * FROM '{out / 'forecasts.parquet'}'").fetchall()]
    parsed = [ForecastRecord(**{k: (None if isinstance(v, float) and v != v else v) for k, v in zip(cols, r)}) for r in recs]
    prop = [p for p in parsed if p.target == "property_value_change"]
    assert prop and all(p.months_ahead < 12 and p.horizon in (1, 2, 3) for p in prop)
    assert {p.horizon for p in parsed if p.target == "population_growth"} == {1, 2, 3, 4, 5}
    assert all("revised_vintage_values" in p.flags for p in prop)
    assert all(p.validation_status != "passes_backtest_pending_approval" for p in prop)  # revised data is retrospective only
    c = TestClient(create_app(tmp_path))  # a new process picks up the forecast files
    t = c.get("/api/v1/forecasts/targets").json()
    assert t["snapshot_id"] == sid and all(r["status_meaning"] for r in t["data"])
    g = c.get("/api/v1/geographies/metro/10000/forecasts", params={"target": "property_value_change", "role": "all"}).json()
    assert {r["role"] for r in g["data"]} <= {"published", "baseline"} and g["data"][0]["test_mae"] is not None
    assert c.get("/api/v1/geographies/metro/10000/forecasts", params={"target": "nope"}).json()["error"]["code"] == "unknown_target"
    # Point in time: before the newest data the models used, no forecast existed; on or after it they are shown.
    newest = duckdb.connect().execute(f"SELECT max(origin_date) FROM '{out / 'forecasts.parquet'}'").fetchone()[0].date()
    early = c.get("/api/v1/geographies/metro/10000/forecasts", params={"as_of": str(newest - timedelta(days=1))}).json()
    assert early["error"]["code"] == "forecasts_postdate_as_of"
    assert c.get("/api/v1/forecasts/targets", params={"as_of": str(newest - timedelta(days=1))}).status_code == 404
    assert c.get("/api/v1/geographies/metro/10000/forecasts", params={"as_of": str(newest)}).status_code == 200
    ev = c.get("/api/v1/forecasts/evaluations", params={"target": "population_growth", "split": "test", "limit": 5}).json()
    assert ev["page"]["total"] > 5 and len(ev["data"]) == 5


def test_forecast_run_is_reproducible(tmp_path):
    from backend.app.forecasting.run import run
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    out = tmp_path / "processed" / sid / "v1"
    digest = lambda: [duckdb.connect().execute(f"SELECT md5(string_agg(t::VARCHAR, '|' ORDER BY t::VARCHAR)) FROM '{out / f}' t").fetchone()[0]  # noqa: E731
                      for f in ("forecasts.parquet", "forecast_evaluations.parquet", "forecast_backtests.parquet")]
    run(sid, tmp_path)
    first = digest()
    run(sid, tmp_path)
    assert digest() == first


def test_adaptive_intervals_use_no_future_truth_and_react_to_a_shift():
    from backend.app.forecasting.backtest import adaptive_intervals, interval_score
    c = synthetic_cases(n_geo=60, n_t=80, horizons=(1,))
    p = c.h * c.X[:, 1]
    lo, hi = adaptive_intervals(c, p, level=0.8, min_n=50)
    cutoff = 50
    shocked = c.truth_t > cutoff
    c.y[shocked] += 0.03 * c.h[shocked]  # a common shock to every geography after the cutoff
    lo2, hi2 = adaptive_intervals(c, p, level=0.8, min_n=50)
    past = c.origin_t <= cutoff
    np.testing.assert_array_equal(lo[past], lo2[past])  # nothing after the cutoff reaches earlier intervals
    late = c.origin_t > cutoff + 5
    assert np.nanmean(hi2[late] - lo2[late]) > np.nanmean(hi[late] - lo[late])  # misses observed after the shock widen
    lo_e, hi_e = empirical_intervals(c, p, level=0.8, min_n=50)
    m = late & np.isfinite(lo_e) & np.isfinite(lo2)
    assert interval_score(c.y, lo2, hi2, 0.8, m) < interval_score(c.y, lo_e, hi_e, 0.8, m)


def test_interval_score_is_width_plus_miss_penalty():
    from backend.app.forecasting.backtest import interval_score
    y = np.array([0.0, 2.0, -1.0, np.nan])
    lo, hi = np.full(4, -0.5), np.full(4, 0.5)
    # widths 1 each; misses of 1.5 and 0.5 cost 2/0.2 = 10 per unit; the NaN truth is ignored
    assert interval_score(y, lo, hi, 0.8, np.ones(4, bool)) == pytest.approx((3 + 10 * 1.5 + 10 * 0.5) / 3)
    assert interval_score(y, lo, hi, 0.8, np.zeros(4, bool)) is None


def test_ledger_scores_first_issue_against_later_truth():
    from backend.app.forecasting import ledger
    g = "metro:10000:cbsa2023"
    entries = [  # (geo, origin, h, role, point, lower, upper, issued_at)
        (g, "2025-03-31", 1, "published", 0.02, 0.00, 0.04, "2025-06-01"),
        (g, "2025-03-31", 1, "baseline", 0.00, -0.03, 0.03, "2025-06-01"),
        (g, "2025-06-30", 1, "published", 0.01, 0.00, 0.02, "2025-09-01"),
        (g, "2025-06-30", 1, "baseline", 0.01, -0.02, 0.04, "2025-09-01"),
        (g, "2025-09-30", 1, "published", 0.01, 0.00, 0.02, "2025-12-01"),  # truth not yet observed
    ]
    truth = {(g, "2025-03-31", 1): 0.03, (g, "2025-06-30", 1): 0.05}
    (h1,) = ledger.score(entries, truth)
    assert h1["matured"] == 2 and h1["interval_coverage"] == 0.5
    assert h1["mae_log"] == pytest.approx((0.01 + 0.04) / 2)
    assert h1["skill_vs_naive"] == pytest.approx(1 - 0.025 / 0.035)
    assert ledger.score(entries, {}) == []


def test_ledger_is_written_once_and_excludes_its_own_snapshot(tmp_path):
    from backend.app.forecasting import ledger
    from backend.app.forecasting.run import run
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    run(sid, tmp_path)
    files = sorted(ledger.ledger_dir(tmp_path).glob("*.parquet"))
    assert files and all(f.name.startswith(sid) for f in files)
    stamp = [f.stat().st_mtime_ns for f in files]
    report = run(sid, tmp_path)  # a rerun neither rewrites history nor scores itself
    assert [f.stat().st_mtime_ns for f in files] == stamp
    assert all(v == [] for v in report["prospective"].values())
    assert ledger.load(tmp_path, "property_value_change", sid) == []
    assert ledger.load(tmp_path, "property_value_change", "snap-other")  # another snapshot would score them
