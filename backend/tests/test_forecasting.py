"""Forecasting tests. All series are synthetic and labeled as such."""
import math
from datetime import date, timedelta

import duckdb
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.forecasting.backtest import (
    Cases,
    empirical_intervals,
    metrics,
    ridge_walk_forward,
    select_model,
    status,
    walk_forward,
)
from backend.app.forecasting.baselines import features
from backend.app.forecasting.targets import RESEARCH_TARGETS, TARGETS, _mend, _qend, population_cases, quarterly_cases
from backend.app.schemas.forecasts import ForecastRecord
from pipelines.build import TRANSFORM_VERSION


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


def test_selection_window_sees_no_outcome_from_the_test_period():
    """A case whose origin precedes the test window but whose truth falls inside it must not inform the choice of model
    or interval method; it is in neither window."""
    from backend.app.forecasting.run import split_windows
    t = TARGETS["property_value_change"]
    rows = []
    for oi in range(_qi(t.test_from) - 4, _qi(t.test_from) + 2):
        for h in t.horizons:
            f = features(np.linspace(0, 0.1, 30), h, t.short, t.long, t.season)
            rows.append({"geo": "metro:1:x", "geo_type": "metro", "stratum": "metro", "origin_t": oi, "h": h, "y": 0.01,
                         "level0": 1.0, **f, "scale": 1.0, "origin_period": _qend(oi), "target_period": _qend(oi + h),
                         "origin_date": _qend(oi), "flags": ""})
    c = Cases.from_rows(rows)
    w = split_windows(c, t)
    test_from = np.datetime64(t.test_from)
    assert (c.target_period[w["selection"]] < test_from).all()
    assert (c.origin_period[w["test"]] >= test_from).all()
    assert not (w["selection"] & w["test"]).any()
    gap = ~w["selection"] & ~w["test"]
    assert gap.any() and (c.origin_period[gap] < test_from).all() and (c.target_period[gap] >= test_from).all()


def test_coverage_se_reflects_shared_shocks_within_origins():
    from backend.app.forecasting.backtest import coverage_se
    rng = np.random.default_rng(3)
    origin = np.repeat(np.arange(40), 50)
    indep = rng.random(len(origin)) < 0.8
    se_indep = coverage_se(origin, indep, 1)
    binom = math.sqrt(0.8 * 0.2 / len(origin))
    assert 0.6 * binom < se_indep < 1.6 * binom
    shared = np.repeat(rng.random(40) < 0.8, 50)  # every case at an origin hits or misses together
    se_shared = coverage_se(origin, shared, 1)
    assert se_shared > 4 * se_indep  # about sqrt(50) times the binomial error
    assert coverage_se(origin[:100], shared[:100], 1) is None  # two origins: no estimate
    assert coverage_se(origin, shared, 3) > 0


def _qi(d: date) -> int:
    return d.year * 4 + (d.month - 1) // 3


def test_status_rules():
    from backend.app.forecasting.backtest import Metrics
    ok = Metrics(n=100, n_origins=10, skill_vs_naive=0.2, interval_coverage=0.78)
    assert status("ridge", ok, 0.8, dm_pvalue=0.01) == "passes_backtest_pending_approval"
    assert status("ridge", ok, 0.8, revised=True, dm_pvalue=0.01) == "passes_retrospective_backtest_pending_approval"
    assert status("ridge", ok, 0.8, dm_pvalue=0.2) == "skill_not_significant"
    assert status("ridge", ok, 0.8) == "skill_not_significant"  # no test result is no evidence
    assert status("naive", ok, 0.8) == "baseline_only"
    assert status("ridge", Metrics(n=100, n_origins=10, skill_vs_naive=-0.1, interval_coverage=0.8), 0.8, dm_pvalue=0.01) == "baseline_only"
    assert status("ridge", Metrics(n=100, n_origins=10, skill_vs_naive=0.2, interval_coverage=0.6), 0.8, dm_pvalue=0.01) == "poor_calibration"
    assert status("ridge", Metrics(n=100, n_origins=2, skill_vs_naive=0.2, interval_coverage=0.8), 0.8) == "insufficient_test_origins"
    assert status("ridge", Metrics(n=0, n_origins=0), 0.8) == "insufficient_history"


def _obs_con(rows):
    con = duckdb.connect()
    con.execute("""CREATE TABLE observations (geo_type VARCHAR, geo_id VARCHAR, geo_vintage VARCHAR, metric_code VARCHAR,
                   category VARCHAR, release_id VARCHAR, period_end DATE, value DOUBLE, available_from DATE, first_available_from DATE,
                   observation_type VARCHAR DEFAULT 'observed')""")
    con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, DEFAULT)", rows)
    return con


def test_cases_of_a_derived_metro_say_so():
    """Metros FHFA publishes only as divisions have a derived index; their forecast cases carry the flag."""
    t = TARGETS["property_value_change"]
    rows = [(gt, gid, "cbsa2023", t.metric, "quarterly", "fhfa_hpi_master", _qend(i), 100 + i % 5, None, _qend(i) + timedelta(days=63))
            for gid, gt in (("12420", "metro"), ("19100", "metro")) for i in range(2000 * 4, 2010 * 4)]
    con = _obs_con(rows)
    con.execute("UPDATE observations SET observation_type = 'derived' WHERE geo_id = '19100'")
    c = quarterly_cases(con, t)
    flags = {g: f for g, f in zip(c.geo, c.flags)}
    assert "derived_from_metropolitan_divisions" in flags["metro:19100:cbsa2023"].split(";")
    assert "derived_from_metropolitan_divisions" not in flags["metro:12420:cbsa2023"].split(";")


def test_monthly_cases_stay_under_twelve_months():
    t = TARGETS["property_value_change_monthly"]
    assert t.horizon_unit == "month" and max(t.horizons) < 12
    ms = range(1995 * 12, 2010 * 12)
    con = _obs_con([("nation", "1", "census", t.metric, "monthly", "fhfa_hpi_master", _mend(i), 100 + i % 9, None,
                     _mend(i) + timedelta(days=60)) for i in ms])
    c = quarterly_cases(con, t)
    assert set(c.h) == set(t.horizons)
    span = (c.target_period - c.origin_period).astype("timedelta64[D]").astype(float) / 30.4375
    assert span.max() < 9.5
    i = int(np.flatnonzero((c.h == 3) & np.isfinite(c.y))[0])
    o = int(c.origin_t[i])
    assert str(c.origin_period[i])[:10] == str(_mend(o)) and str(c.target_period[i])[:10] == str(_mend(o + 3))
    assert abs(c.y[i] - (np.log(100 + (o + 3) % 9) - np.log(100 + o % 9))) < 1e-12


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
    t = RESEARCH_TARGETS["population_growth"]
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
    # Vintage 2020 is the last 2010-based series: its forecasts of 2021+ cross the estimates base change.
    assert "estimates_base_change" in c.flags[r][0] and "estimates_base_change" not in c.flags[r2][0]



def test_population_cases_across_a_code_preserving_boundary_change_are_break_cases():
    t = RESEARCH_TARGETS["population_growth"]
    rows = [("county", g, "census", "pep_population", "", f"pep_v{v}", date(y, 7, 1), 100 + y - 2010 + (6 if g == "51019" and v >= 2014 else 0),
             date(v + 1, 3, 1), None) for g in ("51019", "48453") for v in range(2011, 2017) for y in range(2010, v + 1)]
    con = _obs_con(rows)
    con.execute("CREATE TABLE series_breaks AS SELECT '51019' AS geo_id, 'boundary_changed' AS event, 'pep_v2013' AS after, "
                "'pep_v2014' AS before, 'census_change_list' AS family")
    c = population_cases(con, t)

    def flagged(g, v, h):
        return "boundary_change" in c.flags[(c.geo == f"county:{g}:census") & (c.origin_t == v) & (c.h == h)][0]
    assert flagged("51019", 2013, 1) and flagged("51019", 2013, 3)  # old-boundary origin, new-boundary truth
    assert not flagged("51019", 2014, 1) and not flagged("48453", 2013, 1)
    assert "boundary_change" in t.regime_flags  # so they never select, calibrate or decide the status
    assert ("boundary_change" in [f for fl in population_cases(_obs_con(rows), t).flags for f in fl.split(";")]) is False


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
    ll = 4.6
    for i in range(1991 * 12, 2024 * 12 + 9):  # national monthly purchase-only index
        ll += 0.003 + 0.004 * rng.standard_normal()
        w.add(prov, geo_type="nation", geo_id="1", geo_vintage="census", metric_code="fhfa_hpi_po_sa", category="monthly",
              period_start=_mend(i - 1) + timedelta(days=1), period_end=_mend(i), period_label=str(_mend(i)), value=math.exp(ll),
              unit="index", observation_type="index", first_available_from=_mend(i) + timedelta(days=60))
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


def test_forecast_run_without_evaluable_history_explains_unavailability(tmp_path):
    from backend.app.forecasting.run import run
    from backend.app.main import create_app
    from backend.tests.api_fixture import build_fixture

    sid = build_fixture(tmp_path)
    run(sid, tmp_path)
    response = TestClient(create_app(tmp_path)).get("/api/v1/forecasts/targets")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "no_forecasts"
    assert "insufficient comparable history" in error["message"]
    assert "scripts/ingest.py" in error["message"]


def test_end_to_end_forecasts_and_api(tmp_path):
    from backend.app.forecasting.run import run
    from backend.app.main import create_app
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    c = TestClient(create_app(tmp_path))
    assert c.get("/api/v1/forecasts/targets").json()["error"]["code"] == "no_forecasts"
    report = run(sid, tmp_path)
    assert set(report["targets"]) == set(TARGETS)
    out = tmp_path / "processed" / sid / f"v{TRANSFORM_VERSION}"
    recs = duckdb.connect().execute(f"SELECT * FROM '{out / 'forecasts.parquet'}'").fetchall()
    cols = [d[0] for d in duckdb.connect().execute(f"DESCRIBE SELECT * FROM '{out / 'forecasts.parquet'}'").fetchall()]
    parsed = [ForecastRecord(**{k: (None if isinstance(v, float) and v != v else v) for k, v in zip(cols, r)}) for r in recs]
    prop = [p for p in parsed if p.target == "property_value_change"]
    monthly = [p for p in parsed if p.target == "property_value_change_monthly"]
    assert {p.horizon for p in monthly} == {1, 3, 6, 9} and {p.horizon_unit for p in monthly} == {"month"}
    assert prop and all(p.months_ahead < 12 and p.horizon in (1, 2, 3) for p in prop)
    assert not [p for p in parsed if p.target == "population_growth"]  # research only: 12 months or more ahead
    span = [(p.target_period - p.origin_period).days / 30.4375 for p in parsed]
    assert all(p.months_ahead < 12 for p in parsed) and max(span) < 11.5
    assert all("revised_vintage_values" in p.flags for p in prop)
    assert all(p.validation_status != "passes_backtest_pending_approval" for p in prop)  # revised data is retrospective only
    c = TestClient(create_app(tmp_path))  # a new process picks up the forecast files
    t = c.get("/api/v1/forecasts/targets").json()
    assert t["snapshot_id"] == sid and all(r["status_meaning"] for r in t["data"])
    assert all("test_dm_pvalue_vs_naive" in r for r in t["data"])
    # Published models carry a significant gain; the naive baseline has no test against itself.
    for r in t["data"]:
        if r["model"] != "naive" and r["validation_status"].startswith("passes"):
            assert r["test_dm_pvalue_vs_naive"] < 0.05
    sb = c.get("/api/v1/forecasts/evaluations", params={"slice": "status_basis", "split": "test"}).json()
    assert sb["page"]["total"] > 0
    g = c.get("/api/v1/geographies/metro/10000/forecasts", params={"target": "property_value_change", "role": "all"}).json()
    assert {r["role"] for r in g["data"]} <= {"published", "baseline"} and g["data"][0]["test_mae"] is not None
    assert c.get("/api/v1/geographies/metro/10000/forecasts", params={"target": "nope"}).json()["error"]["code"] == "unknown_target"
    # Point in time: before the newest data the models used, no forecast existed; on or after it they are shown.
    newest = duckdb.connect().execute(f"SELECT max(origin_date) FROM '{out / 'forecasts.parquet'}'").fetchone()[0].date()
    early = c.get("/api/v1/geographies/metro/10000/forecasts", params={"as_of": str(newest - timedelta(days=1))}).json()
    assert early["error"]["code"] == "forecasts_postdate_as_of"
    assert c.get("/api/v1/forecasts/targets", params={"as_of": str(newest - timedelta(days=1))}).status_code == 404
    assert c.get("/api/v1/geographies/metro/10000/forecasts", params={"as_of": str(newest)}).status_code == 200
    ev = c.get("/api/v1/forecasts/evaluations", params={"target": "property_value_change", "split": "test", "limit": 5}).json()
    assert ev["page"]["total"] > 5 and len(ev["data"]) == 5
    # Coverage carries its clustered standard error wherever the test window has three origins.
    assert all(r["test_interval_coverage_se"] is not None for r in t["data"] if (r["test_origins"] or 0) >= 3 and r["test_interval_coverage"] is not None)
    # The real-time record: this snapshot's own forecasts are never scored against it, so nothing has matured.
    pr = c.get("/api/v1/forecasts/prospective").json()["data"]
    assert pr["ledger_files"] == sum(1 for v in report["targets"].values() if v["cases"]) and pr["first_snapshot"] == sid and pr["integrity_problems"] == []
    assert set(pr["targets"]) == {v.target for v in parsed if v.role == "published"}
    assert all(hs for hs in pr["targets"].values())
    assert all(h["matured"] == 0 and h["pending"] > 0 and h["next_target_period"]
               for hs in pr["targets"].values() for h in hs)


def test_forecast_cli(tmp_path, monkeypatch, capsys):
    import json as _json
    import sys as _sys

    from backend.app.forecasting import run as run_mod
    from backend.tests.api_fixture import build_fixture
    monkeypatch.setattr(_sys, "argv", ["run", "--data-dir", str(tmp_path / "empty")])
    assert run_mod.main() == 2 and "no current snapshot" in capsys.readouterr().err
    sid = build_fixture(tmp_path, extra=_fixture_series)
    monkeypatch.setattr(_sys, "argv", ["run", "--data-dir", str(tmp_path), "--target", "population_growth"])
    assert run_mod.main() == 0
    out = _json.loads(capsys.readouterr().out)
    assert out["snapshot_id"] == sid and list(out["targets"]) == ["population_growth"] and out["forecast_version"] == run_mod.FORECAST_VERSION
    built = tmp_path / "processed" / sid / f"v{TRANSFORM_VERSION}"
    assert (built / "research_forecast_evaluations.parquet").is_file() and not (built / "forecasts.parquet").exists()
    with pytest.raises(ValueError):
        run_mod.run(sid, tmp_path, ["population_growth", "property_value_change"])


def test_forecast_run_is_reproducible(tmp_path):
    from backend.app.forecasting.run import run
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    out = tmp_path / "processed" / sid / f"v{TRANSFORM_VERSION}"
    digest = lambda: [duckdb.connect().execute(f"SELECT md5(string_agg(t::VARCHAR, '|' ORDER BY t::VARCHAR)) FROM '{out / f}' t").fetchone()[0]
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
    from datetime import date as d

    from backend.app.forecasting import ledger
    g = "metro:10000:cbsa2023"
    entries = [  # (geo, origin, h, role, point, lower, upper, issued_at, target_period, origin date)
        (g, "2025-03-31", 1, "published", 0.02, 0.00, 0.04, "2025-06-01", "2025-06-30", d(2025, 3, 31)),
        (g, "2025-03-31", 1, "baseline", 0.00, -0.03, 0.03, "2025-06-01", "2025-06-30", d(2025, 3, 31)),
        (g, "2025-06-30", 1, "published", 0.01, 0.00, 0.02, "2025-09-01", "2025-09-30", d(2025, 6, 30)),
        (g, "2025-06-30", 1, "baseline", 0.01, -0.02, 0.04, "2025-09-01", "2025-09-30", d(2025, 6, 30)),
        (g, "2025-09-30", 1, "published", 0.01, 0.00, 0.02, "2025-12-01", "2025-12-31", d(2025, 9, 30)),  # not yet observed
    ]
    truth = {(g, "2025-03-31", 1): 0.03, (g, "2025-06-30", 1): 0.05}
    (h1,) = ledger.score(entries, truth)
    assert h1["matured"] == 2 and h1["interval_coverage"] == 0.5
    assert h1["mae_log"] == pytest.approx((0.01 + 0.04) / 2)
    assert h1["skill_vs_naive"] == pytest.approx(1 - 0.025 / 0.035)
    assert h1["pending"] == 1 and h1["next_target_period"] == "2025-12-31"
    assert h1["matured_origins"] == 2 and h1["dm_pvalue_vs_naive"] is None  # fewer than three origins: no test
    (none,) = ledger.score(entries, {})
    assert none["matured"] == 0 and none["pending"] == 3 and none["mae_log"] is None and none["next_target_period"] == "2025-06-30"


def test_ledger_detects_rewritten_and_missing_files(tmp_path):
    from backend.app.forecasting import ledger
    from backend.app.forecasting.run import run
    from backend.tests.api_fixture import build_fixture
    sid = build_fixture(tmp_path, extra=_fixture_series)
    run(sid, tmp_path)
    ok, problems = ledger.verify(tmp_path)
    assert ok and problems == []
    s = ledger.summary(tmp_path)
    assert s["first_snapshot"] == sid and s["integrity_problems"] == [] and s["ledger_files"] == len(ok)
    # A rewritten file is reported and no longer scored; a deleted one is reported as missing.
    f, gone = ok[0], ok[1]
    data = f.read_bytes()
    f.write_bytes(data[:-8] + bytes(8))
    gone.unlink()
    ok2, problems = ledger.verify(tmp_path)
    assert f not in ok2 and {p["problem"] for p in problems} == {"hash_mismatch", "missing"}
    assert ledger.load(tmp_path, "population_growth", "snap-other", files=[]) == []
    # A file nobody indexed is adopted once (trust on first use) and verified from then on.
    stray = f.with_name("snap-0000000000000000-f3-population_growth.parquet")
    stray.write_bytes(data)
    assert stray in ledger.verify(tmp_path)[0]
    assert {e["file"] for e in map(__import__("json").loads, (ledger.ledger_dir(tmp_path) / "index.jsonl").read_text().splitlines())} >= {stray.name}
    assert not any(p["problem"] == "not_indexed" for p in ledger.verify(tmp_path, adopt=False)[1])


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


def _dm_cases(n_origins=20, n_geo=40, seed=0):
    from backend.app.forecasting.backtest import Cases
    rng = np.random.default_rng(seed)
    o = np.repeat(np.arange(n_origins), n_geo)
    shock = rng.normal(0, 0.02, n_origins)[o]  # common shock per origin: cases within an origin are not independent
    y = 0.01 + shock + rng.normal(0, 0.01, len(o))
    nan = np.full(len(o), np.nan)
    c = Cases(geo=np.array([f"county:{g}:census" for g in np.tile(np.arange(n_geo), n_origins)], object), geo_type=np.full(len(o), "county", object),
              stratum=np.full(len(o), "s", object), origin_t=o.astype(np.int64), h=np.ones(len(o), np.int64), y=y, level0=np.ones(len(o)),
              X=np.zeros((len(o), 4)), scale=np.ones(len(o)), mase_scale=np.ones(len(o)), origin_period=nan.astype("datetime64[D]"),
              target_period=nan.astype("datetime64[D]"), origin_date=nan.astype("datetime64[D]"), flags=np.full(len(o), "", object))
    return c, shock


def test_diebold_mariano_works_on_origins_and_detects_real_gains_only():
    from backend.app.forecasting.backtest import diebold_mariano
    c, shock = _dm_cases()
    allrows = np.ones(len(c), bool)
    naive = np.zeros(len(c))
    good = 0.01 + shock  # sees each origin's common movement: clearly better than no change
    st, p, n = diebold_mariano(c, good, naive, allrows, 1)
    assert n == 20 and st > 2 and p < 0.01
    _, p_mean, _ = diebold_mariano(c, np.full(len(c), 0.01), naive, allrows, 1)
    assert p_mean > p  # knowing only the mean is a much weaker gain against large common shocks
    st, p, _ = diebold_mariano(c, naive, naive, allrows, 1)
    assert p is None or p >= 0.5  # identical forecasts: no evidence
    # A model that only helps in a few origins is not significant even with many cases per origin.
    lucky = np.where(c.origin_t < 2, c.y, 0.0)
    _, p, _ = diebold_mariano(c, lucky, naive, allrows, 1)
    assert p > 0.05
    assert diebold_mariano(c, good, naive, c.origin_t < 2, 1)[:2] == (None, None)  # under 3 origins: no test


def test_interval_pools_can_exclude_break_cases():
    from backend.app.forecasting.backtest import empirical_intervals
    c, _ = _dm_cases(n_origins=12, n_geo=60, seed=2)
    pred = np.full(len(c), 0.01)
    brk = c.origin_t == 3
    c.y[brk] += 0.5  # a one-off break: huge residuals at one origin
    lo_all, hi_all = empirical_intervals(c, pred, 0.8)
    lo_reg, hi_reg = empirical_intervals(c, pred, 0.8, pool_ok=~brk)
    later = c.origin_t == 11
    assert (hi_reg[later] - lo_reg[later]).mean() < (hi_all[later] - lo_all[later]).mean()
    assert np.isfinite(lo_reg[brk]).all() or np.isnan(lo_reg[brk]).all()  # break cases still get (or lack) intervals like any case
