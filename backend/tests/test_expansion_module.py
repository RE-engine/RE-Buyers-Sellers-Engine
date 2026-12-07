"""Tests for corporate expansion collection, normalization, deduplication, event study and API."""
import json
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.intelligence.expansion import (
    advanced_event_study,
    event_date_to_period,
    events_to_panel_inputs,
    summarize_events,
)
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance
from pipelines.intelligence.expansion import (
    deduplicate_events,
    export_events_parquet,
    load_curated_events,
    normalize_organization,
    normalize_record,
    validate_records,
)


def test_curated_register_meets_40_event_threshold_and_validates():
    events, report = load_curated_events()
    assert report["quarantined_count"] == 0, report["quarantined"]
    assert report["deduped_count"] >= 40
    assert report["international_count"] >= 40
    assert report["metro_linked_count"] >= 35
    assert report["non_metro_county_count"] >= 1
    statuses = {e.status for e in events}
    assert {"operational", "under_construction", "confirmed", "delayed", "cancelled", "reported"} <= statuses
    types = {e.event_type for e in events}
    assert {"headquarters_relocation", "new_facility", "expansion", "regional_office"} <= types
    assert all(e.jobs_label == "company_announced_unverified" for e in events)

    s = summarize_events(events)
    assert s["total_events"] == len(events)
    assert s["delayed_or_cancelled_history_count"] >= 5
    assert s["revised_events"] >= 3
    assert s["median_days_to_operational"] is not None and s["median_days_to_operational"] > 0


def test_normalization_validation_and_deduplication(tmp_path):
    assert normalize_organization("Toyota Motor North America, Inc.") == "toyota motor north"
    assert normalize_organization("Siemens Energy AG") == "siemens energy"

    c2m = {"48491": "12420", "48453": "12420"}
    mm = {"12420": {"48453", "48491"}}
    raw = [
        {
            "event_id": "dup-news-1",
            "organization": "Example Robotics GmbH",
            "headquarters_country": "de",
            "event_type": "new_facility",
            "announced_on": "2023-05-10",
            "county": 48491,
            "status": "reported",
            "jobs_announced": "300",
            "evidence": [{"source_type": "news_report", "url": "https://news.example.org/r1", "published_on": "2023-05-10", "retrieved_on": "2023-05-11"}],
        },
        {
            "event_id": "dup-gov-1",
            "organization": "Example Robotics",
            "headquarters_country": "DE",
            "event_type": "new_facility",
            "announced_on": "2023-05-12",
            "county": "48491",
            "status": "confirmed",
            "investment_usd": 150000000,
            "evidence": [{"source_type": "government_release", "url": "https://gov.example.gov/pr1", "published_on": "2023-05-12", "retrieved_on": "2023-05-13"}],
        },
        {
            "event_id": "bad-county-mismatch",
            "organization": "Broken Corp",
            "headquarters_country": "JP",
            "event_type": "expansion",
            "announced_on": "2023-06-01",
            "county": "48491",
            "metro": "99999",
            "evidence": [{"source_type": "company_release", "url": "https://broken.example.com/1", "published_on": "2023-06-01", "retrieved_on": "2023-06-02"}],
        },
    ]
    normed = [normalize_record(r, c2m) for r in raw]
    assert normed[0]["metro"] == "12420" and normed[0]["headquarters_country"] == "DE"
    valid, quarantined = validate_records(normed, mm, c2m)
    assert len(valid) == 2 and len(quarantined) == 1
    assert quarantined[0]["event_id"] == "bad-county-mismatch"

    deduped, merges = deduplicate_events(valid)
    assert len(deduped) == 1 and len(merges) == 1
    merged = deduped[0]
    assert merged.status == "confirmed"
    assert merged.announced_on == date(2023, 5, 10)
    assert merged.jobs_announced == 300 and merged.investment_usd == 150000000.0
    assert len(merged.evidence) == 2

    out_pq = export_events_parquet(deduped, tmp_path, {"deduped_count": 1})
    assert out_pq.is_file()
    cnt = duckdb.connect().execute(f"SELECT count(*) FROM read_parquet('{out_pq}')").fetchone()[0]
    assert cnt == 1


def test_event_date_to_period_prevents_lookahead():
    periods = ["2021Q1", "2021Q2", "2021Q3", "2021Q4", "2022Q1"]
    assert event_date_to_period(date(2021, 1, 1), periods) == 1  # Jan 1 -> Q2 (strictly after)
    assert event_date_to_period(date(2021, 3, 31), periods) == 1  # Mar 31 -> Q2
    assert event_date_to_period(date(2021, 4, 1), periods) == 2  # Apr 1 -> Q3
    assert event_date_to_period(date(2022, 1, 5), periods) is None


def test_advanced_event_study_statistical_rigor_and_no_leakage():
    rng = np.random.default_rng(123)
    n, T = 140, 48
    panel = {f"{10000 + i}": np.cumsum(0.008 + 0.003 * (i % 4) + 0.008 * rng.standard_normal(T)) for i in range(n)}
    geo_states = {f"{10000 + i}": f"{10 + (i % 5)}" for i in range(n)}
    events = [{"event_id": f"ev-{i}", "geo": f"{10000 + i}", "t0": 18 + (i % 12)} for i in range(30)]

    # Null check: no injected effect
    null_res = advanced_event_study(panel, events, pre=4, post=4, matching="multi_pre_covariate", seed=7)
    assert null_res["n_events"] == 30
    assert abs(null_res["mean_abnormal"]) < 0.015
    assert null_res["p_value"] > 0.05
    assert null_res["pre_trend_p_value"] > 0.05
    # Calendar-clustered p uses Student t with G - 1 df (12 event periods here), not the normal reference.
    from backend.app.forecasting.backtest import t_sf
    g = null_res["calendar_clusters"]
    z = null_res["mean_abnormal"] / null_res["calendar_clustered_se"]
    assert g == 12 and abs(null_res["calendar_clustered_p_value"] - round(2 * t_sf(abs(z), g - 1), 4)) <= 2e-4

    # Monte Carlo null size check: false-positive rate stays well-calibrated across draws
    fp = 0
    for s in range(20):
        r_mc = np.random.default_rng(1000 + s)
        p_mc = {f"{10000 + i}": np.cumsum(0.01 + 0.008 * r_mc.standard_normal(T)) for i in range(100)}
        ev_mc = [{"event_id": f"m-{i}", "geo": f"{10000 + i}", "t0": 18 + (i % 10)} for i in range(25)]
        res_mc = advanced_event_study(p_mc, ev_mc, pre=4, post=4, matching="multi_pre_covariate", placebo_draws=199, seed=s)
        fp += int(res_mc["p_value"] < 0.05)
    assert fp / 20 <= 0.15

    # Temporal leakage test: perturb control post-outcomes and ensure selected controls stay identical
    panel_pert = {k: v.copy() for k, v in panel.items()}
    treated_geos = {e["geo"] for e in events}
    for g in panel_pert:
        if g not in treated_geos:
            panel_pert[g][29:] += np.linspace(0.05, 0.5, T - 29)
    res_pert = advanced_event_study(panel_pert, events, pre=4, post=4, matching="multi_pre_covariate", seed=7)
    assert [e["controls"] for e in null_res["per_event"]] == [e["controls"] for e in res_pert["per_event"]]

    # Effect recovery check (+5 log points from t0 onward)
    panel_eff = {k: v.copy() for k, v in panel.items()}
    for e in events:
        panel_eff[e["geo"]][e["t0"]:] += 0.05
    eff_res = advanced_event_study(
        panel_eff, events, pre=4, post=4, matching="multi_pre_covariate",
        geo_states=geo_states, exclude_same_state=True, seed=7,
    )
    assert eff_res["mean_abnormal"] == pytest.approx(0.05, abs=0.015)
    assert eff_res["p_value"] < 0.01
    assert eff_res["ci_95"][0] <= 0.05 <= eff_res["ci_95"][1]
    assert len(eff_res["dynamic_profile"]) == 8
    assert eff_res["dynamic_profile"][-1]["abnormal_mean"] == pytest.approx(eff_res["mean_abnormal"], abs=1e-4)
    assert eff_res["predictive_usefulness"]["evaluated_events"] >= 10
    assert eff_res["predictive_usefulness"]["mae_improvement_pct"] > 0
    assert any("association only" in w for w in eff_res["warnings"])


def test_overlapping_events_exclusion_in_mapper():
    events, _ = load_curated_events()
    periods = [f"{y}Q{q}" for y in range(2014, 2027) for q in range(1, 5)]
    mapped, excl = events_to_panel_inputs(events, periods, geo_type="metro", scope="international", min_gap_same_geo=8)
    assert len(mapped) >= 20
    assert any(x["reason"] == "overlapping_same_geo_event" for x in excl)


def _panel_fixture(w):
    data_dir = w.path.parents[3]
    m = make_manifest(data_dir, "fhfa_hpi", "hpi_master", "hpi", published_at=date(2026, 11, 1))
    prov = Provenance.of([m], "hpi_master", "fhfa_hpi")
    rng = np.random.default_rng(11)
    metros = ["12420", "19100", "26420", "38060", "12060", "39580", "20500", "16740", "24660",
              "16700", "17900", "26900", "28140", "45060", "18140", "34980", "31080", "37980", "49660", "29200"]
    for idx, cbsa in enumerate(metros):
        level = 100.0
        for yr in range(2016, 2027):
            for q in range(1, 5):
                if yr == 2026 and q > 3:
                    continue
                level *= float(np.exp(0.012 + 0.005 * rng.standard_normal()))
                pend = date(yr, q * 3, 28)
                w.add(prov, geo_type="metro", geo_id=cbsa, geo_vintage="cbsa2023", metric_code="fhfa_hpi_at_nsa",
                      category="quarterly", period_start=date(yr, (q - 1) * 3 + 1, 1), period_end=pend,
                      period_label=f"{yr}Q{q}", value=round(level, 2), unit="index", observation_type="observed",
                      first_available_from=pend + timedelta(days=63))


def test_expansion_api_endpoints(tmp_path, monkeypatch):
    sid = build_fixture(tmp_path, _panel_fixture)
    client = TestClient(create_app(tmp_path))
    # Owner decision D5: without the operator's research preview every route refuses.
    monkeypatch.delenv("RE_RESEARCH_PREVIEW", raising=False)
    for route in ("events", "summary", "event-study", "power", "events/x"):
        r = client.get(f"/api/v1/intelligence/expansion/{route}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "owner_approval_pending", route
    monkeypatch.setenv("RE_RESEARCH_PREVIEW", "1")

    r = client.get("/api/v1/intelligence/expansion/events", params={"international_only": True, "limit": 20})
    assert r.status_code == 200
    body = r.json()
    assert body["snapshot_id"] == sid
    assert body["page"]["total"] >= 40
    assert body["data"]["research_only"] is True
    assert all(e["international"] for e in body["data"]["events"])

    # Status filter & detail route
    canc = client.get("/api/v1/intelligence/expansion/events", params={"international_only": False, "status": "cancelled"}).json()
    assert len(canc["data"]["events"]) >= 2
    eid = canc["data"]["events"][0]["event_id"]
    det = client.get(f"/api/v1/intelligence/expansion/events/{eid}")
    assert det.status_code == 200 and det.json()["data"]["cancelled_on"] is not None
    assert client.get("/api/v1/intelligence/expansion/events/does-not-exist").status_code == 404

    # Summary route
    sm = client.get("/api/v1/intelligence/expansion/summary").json()["data"]
    assert sm["summary"]["total_events"] >= 50
    assert "D1" in sm["owner_decisions_pending"]

    # Event study route on real snapshot parquet panel
    es = client.get("/api/v1/intelligence/expansion/event-study", params={"panel_name": "fhfa_metro_quarterly", "scope": "international"})
    assert es.status_code == 200
    es_data = es.json()["data"]
    assert es_data["kind"] == "empirical_research_only"
    assert es_data["n_events"] >= 1
    assert any("association only" in w for w in es_data["warnings"])

    # Power route (labeled simulation)
    pw = client.get("/api/v1/intelligence/expansion/power", params={"trials": 10})
    assert pw.status_code == 200 and pw.json()["data"]["kind"] == "simulation_synthetic_effects_only"


def test_event_study_as_of_uses_only_outcomes_available_then(tmp_path, monkeypatch):
    build_fixture(tmp_path, _panel_fixture)
    client = TestClient(create_app(tmp_path))
    monkeypatch.setenv("RE_RESEARCH_PREVIEW", "1")
    full = client.get("/api/v1/intelligence/expansion/event-study", params={"scope": "all"}).json()["data"]
    assert full["panel_periods"][-1] == "2026Q3"
    # The only release is published on 2026-11-01 and revises every quarter. As of 2022 its 2021 values are later
    # revisions, so nothing is available then, although 2021Q3 was first published in late 2021.
    past = client.get("/api/v1/intelligence/expansion/event-study", params={"scope": "all", "as_of": "2022-01-01"})
    assert past.status_code == 404 and past.json()["error"]["code"] == "no_panel_data"
    after = client.get("/api/v1/intelligence/expansion/event-study", params={"scope": "all", "as_of": "2026-11-01"}).json()["data"]
    assert after["panel_periods"][-1] == "2026Q3"


@pytest.mark.parametrize("url,specific", [
    ("https://www.toyota.com/usa/news", False),
    ("https://www.intel.com/content/www/us/en/newsroom/home.html", False),
    ("https://www.infosys.com/newsroom/press-releases.html", False),
    ("https://gov.georgia.gov/press-releases", False),
    ("https://www.example.com/news/2023/05/company-opens-new-plant-in-ohio.html", True),
    ("https://www.example.com/news-details.html?id=167150", True),
])
def test_evidence_link_specificity(url, specific):
    from backend.app.api.expansion import _specific
    assert _specific(url) is specific


def test_panel_specs_match_production_observation_schema():
    from backend.app.api.expansion import PANEL_SPECS
    assert PANEL_SPECS["fhfa_county_annual"][0:4] == ("fhfa_hpi_county_2000_base", "county", "", None)
    assert PANEL_SPECS["pep_metro_v2025"][0:4] == ("pep_population", "metro", "", "pep_v2025")
    assert PANEL_SPECS["pep_metro_v2019"][0:4] == ("pep_population", "metro", "", "pep_v2019")
    assert PANEL_SPECS["fhfa_metro_quarterly"][0:4] == ("fhfa_hpi_at_nsa", "metro", "quarterly", None)


def test_audited_register_provenance_specificity_and_closure_separation():
    from backend.app.api.expansion import _specific
    from backend.app.intelligence.expansion import events_to_panel_inputs, summarize_events
    from pipelines.intelligence.expansion import load_curated_events

    events, report = load_curated_events()
    assert len(events) >= 87
    assert report["primary_verified_count"] >= 78
    assert report["closure_count"] >= 1
    assert all(
        any(_specific(item.url, item.url_granularity) for item in ev.evidence)
        for ev in events
    )
    assert all(
        all(item.url_granularity != "news_index" for item in ev.evidence)
        for ev in events
    )

    periods = [f"{y}Q{q}" for y in range(2014, 2028) for q in range(1, 5)]
    mapped, excluded = events_to_panel_inputs(events, periods, geo_type="metro", scope="all", exclude_cancelled=True)
    assert any(item["event_id"] == "sk-siltron-bay-city-closure-2026" and item["reason"] == "excluded_event_type_closure" for item in excluded)
    assert all(item["event_type"] != "closure" for item in mapped)

    summary = summarize_events(events)
    assert summary["jobs_announced_disclaimer"] == "company_announced_unverified"
    assert summary["closure_events"] >= 1
    assert summary["jobs_realized_verified_count"] >= 1
    assert summary["accessible_evidence_count"] >= 120


def test_contamination_blocking_geo_missing_distinction_and_cluster_p():
    from backend.app.intelligence.expansion import advanced_event_study

    rng = np.random.default_rng(123)
    periods = 30
    panel = {"M_TRT": np.linspace(0.0, 0.3, periods) + rng.normal(0, 0.001, periods)}
    panel["M_DOM"] = panel["M_TRT"].copy()  # identical trajectory to tempt nearest-neighbor matching
    for i in range(12):
        panel[f"M_CTL_{i}"] = np.linspace(0.0, 0.25, periods) + rng.normal(0, 0.005, periods)

    events = [{"event_id": "e1", "geo": "M_TRT", "t0": 15}, {"event_id": "e_missing", "geo": "99999", "t0": 15}]
    contaminated = [("M_DOM", 15)]
    res = advanced_event_study(
        panel, events, pre=4, post=4, n_controls=5,
        matching="multi_pre_covariate", placebo_draws=49, seed=1,
        contaminated_events=contaminated,
    )
    assert res["n_events"] == 1
    assert "M_DOM" not in res["per_event"][0]["controls"]
    assert res["contaminated_controls_filtered"] >= 1
    assert any(item["geo"] == "99999" and item["reason"] == "geo_not_in_panel" for item in res["excluded"])


def test_specific_url_handles_query_ids_pdfs_and_project_pages():
    from backend.app.api.expansion import _specific

    assert _specific("https://www.westfieldin.gov/CivicAlerts.asp?AID=129") is True
    assert _specific("https://www.kentucky.gov/Pages/Activity-stream.aspx?n=GovernorBeshear&prId=981") is True
    assert _specific("https://businessintexas.com/success-stories/daikin/") is True
    assert _specific("https://www.volvocars.com/us/media/press-releases/7A9263C1A7ECB097/") is True
    assert _specific("https://www.example.com/news", "news_index") is False



def _events_as_of(client, as_of, **params):
    r = client.get("/api/v1/intelligence/expansion/events", params={"international_only": False, "limit": 200, "as_of": as_of, **params})
    assert r.status_code == 200, r.text
    return {e["event_id"]: e for e in r.json()["data"]["events"]}


def test_as_of_event_views_show_only_what_was_known_then(tmp_path, monkeypatch):
    """Audit finding: with as_of the routes returned today's status, later milestones, revised figures and realized
    outcomes for events announced before as_of."""
    build_fixture(tmp_path, _panel_fixture)
    client = TestClient(create_app(tmp_path))
    monkeypatch.setenv("RE_RESEARCH_PREVIEW", "1")
    early = _events_as_of(client, "2015-01-01")
    toyota = early["toyota-na-hq-plano-2014"]  # confirmed 2014-04-28, operational 2017-07-01
    assert toyota["status"] == "confirmed" and toyota["operational_on"] is None
    assert toyota["status_history"] == [["confirmed", "2014-04-28"]]
    assert _events_as_of(client, "2018-01-01")["toyota-na-hq-plano-2014"]["status"] == "operational"
    # The status filter uses the status in force at as_of.
    assert "toyota-na-hq-plano-2014" not in _events_as_of(client, "2015-01-01", status="operational")
    # Foxconn was revised on 2021-04-20 (13,000 -> 1,454 jobs); before then only the initial announcement was known.
    fox = _events_as_of(client, "2019-06-01")["foxconn-mount-pleasant-2017"]
    assert fox["status"] == "delayed" and fox["jobs_announced"] == 13000 and fox["investment_usd"] == 1e10
    assert fox["revised_on"] is None and fox["revision_notes"] is None and fox["opened_on"] is None
    assert all(e["published_on"] <= "2019-06-01" for e in fox["evidence"])
    # Realized figures are reported as of 2026-08-27; earlier views must not carry them.
    rr = _events_as_of(client, "2026-06-01")["rolls-royce-indianapolis-2026"]
    assert rr["investment_realized_usd"] is None and rr["realized_as_of"] is None and rr["status"] == "confirmed"
    # An undated current status is known only from the register's verification date.
    assert _events_as_of(client, "2025-01-01")["lg-energy-holland-mi-2022"]["status"] == "reported"
    # Summary counts statuses and realized outcomes as of the date.
    s = client.get("/api/v1/intelligence/expansion/summary", params={"as_of": "2026-06-01"}).json()["data"]["summary"]
    assert s["investment_realized_verified_count"] == 0 and s["jobs_realized_verified_count"] == 0
    s15 = client.get("/api/v1/intelligence/expansion/summary", params={"as_of": "2015-01-01"}).json()["data"]["summary"]
    assert s15["by_status"].get("operational", 0) == 0 and s15["observations_with_operational_date"] == 0


def test_event_study_as_of_uses_historical_status_and_anchor_dates(tmp_path, monkeypatch):
    """With as_of, a cancellation that happened later does not exclude the event, and an anchor date after as_of
    is not eligible."""
    from backend.app.api import expansion as api
    from backend.app.schemas.intelligence import ExpansionEvent

    ev = {"source_type": "company_release", "url": "https://example.test/release-1", "published_on": date(2018, 3, 1),
          "retrieved_on": date(2026, 12, 1)}

    def mk(eid, metro, **kw):
        return ExpansionEvent(event_id=eid, organization=f"Synthetic {eid} AG", headquarters_country="DE", event_type="new_facility",
                              announced_on=date(2018, 3, 1), metro=metro, evidence=[ev], **kw)

    events = [mk("later-cancelled", "19100", status="cancelled", cancelled_on=date(2026, 11, 20),
                 status_history=[("confirmed", date(2018, 3, 1)), ("cancelled", date(2026, 11, 20))]),
              mk("later-operational", "26420", status="operational", operational_on=date(2026, 11, 20),
                 status_history=[("confirmed", date(2018, 3, 1)), ("operational", date(2026, 11, 20))])]
    monkeypatch.setattr(api, "_load_events", lambda *a, **k: (events, {}, "x"))
    build_fixture(tmp_path, _panel_fixture)
    client = TestClient(create_app(tmp_path))
    monkeypatch.setenv("RE_RESEARCH_PREVIEW", "1")
    url = "/api/v1/intelligence/expansion/event-study"
    then = client.get(url, params={"scope": "all", "as_of": "2026-11-10"}).json()["data"]
    reasons = {x.get("event_id"): x["reason"] for x in then["excluded"]}
    assert reasons.get("later-cancelled") != "excluded_status_cancelled"  # not yet cancelled on 2026-11-10
    now = client.get(url, params={"scope": "all"}).json()["data"]
    assert {x.get("event_id"): x["reason"] for x in now["excluded"]}["later-cancelled"] == "excluded_status_cancelled"
    anchored = client.get(url, params={"scope": "all", "anchor": "operational_on", "as_of": "2026-11-10"}).json()["data"]
    assert {x.get("event_id"): x["reason"] for x in anchored["excluded"]}["later-operational"] == "missing_operational_on"
