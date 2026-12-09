"""Evidence classes, snapshot dates on /health and the series period filter."""
import yaml
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services.store import ROOT
from backend.tests.api_fixture import build_fixture
from backend.tests.test_api import API, api, api_series  # noqa: F401  (fixtures)

CLASSES = {"observed", "proxy", "derived", "model_estimate", "forecast", "scenario"}


def test_every_metric_has_a_valid_evidence_class():
    doc = yaml.safe_load((ROOT / "configs" / "metrics.yaml").read_text())
    ev = doc["evidence"]
    assert set(ev["classes"]) == CLASSES
    assert set(ev["overrides"]) <= set(doc["metrics"]), "override for an unknown metric"
    assert {m["source"] for m in doc["metrics"].values()} <= set(ev["source_defaults"]), "source without a default class"
    assert all(o["class"] in CLASSES for o in ev["overrides"].values())


def test_misleading_proxies_are_labelled(api):  # noqa: F811
    c, _ = api
    m = {x["metric_code"]: x for x in c.get(f"{API}/metrics").json()["data"]}
    assert set(CLASSES) >= {x["evidence_class"] for x in m.values()}
    # Gross vacancy is not liquidity; mobility is not seller activity; HMDA is not all transactions; loan amount is not price.
    for code, words in {"acs_vacancy_rate": "liquidity", "acs_moved_past_year_rate": "seller activity",
                        "hmda_purchase_originations": "all property transactions", "hmda_median_loan_amount": "sale price",
                        "housing_unit_growth_rate": "listing inventory", "acs_homeownership_rate": "buyer demand",
                        "household_growth_rate": "purchase demand", "acs_median_home_value": "recorded sale prices"}.items():
        if code in m:
            assert words in (m[code]["not_a_measure_of"] or ""), code
    for code in ("acs_vacancy_rate", "acs_moved_past_year_rate", "hmda_purchase_originations", "hmda_median_loan_amount"):
        if code in m:
            assert m[code]["evidence_class"] == "proxy", code
    assert m["pep_population"]["evidence_class"] == "model_estimate"
    assert m["acs_price_to_income"]["evidence_class"] == "derived"


def test_health_reports_snapshot_and_release_dates(tmp_path):
    sid = build_fixture(tmp_path)
    h = TestClient(create_app(tmp_path)).get(f"{API}/health").json()
    assert h["current_snapshot"] == sid and "snapshot_built_at" in h and h["releases"] >= 1
    assert h["latest_release_available"] is None or len(h["latest_release_available"]) == 10


def test_series_period_from_keeps_vintage_rule(api_series):  # noqa: F811
    c, _ = api_series
    full = c.get(f"{API}/geographies/county/48453/series", params={"metric": "pep_population"}).json()["data"]["segments"]
    cut = c.get(f"{API}/geographies/county/48453/series", params={"metric": "pep_population", "period_from": "2025-01-01"}).json()["data"]["segments"]
    # A multi-period vintage stays "latest release only" even when one period survives the filter.
    assert [s["rule"] for s in cut] == [s["rule"] for s in full] == ["latest_release_only"]
    assert [p["period_label"] for p in cut[0]["points"]] == ["2025-07-01"]
    assert {p["release_id"] for p in cut[0]["points"]} == {full[0]["points"][-1]["release_id"]}
