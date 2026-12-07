"""Task 10 reports: content matches the API, escaping, determinism and point-in-time rules. Invented fixture data."""
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture

URL = "/api/v1/reports/market/county/{}"


def client(tmp_path):
    build_fixture(tmp_path)
    return TestClient(create_app(tmp_path))


def test_report_values_match_the_profile_and_render_deterministically(tmp_path):
    c = client(tmp_path)
    j = c.get(URL.format("48453"), params={"format": "json"}).json()
    prof = c.get("/api/v1/geographies/county/48453/profile").json()["data"]["acs"]
    home = next(m for m in j["key_measures"] if m["metric_code"] == "acs_homeownership_rate")
    want = next(o for o in prof if o["metric_code"] == "acs_homeownership_rate")
    assert (home["value"], home["release_id"], home["moe"]) == (want["value"], want["release_id"], want["moe"])
    a, b = c.get(URL.format("48453")), c.get(URL.format("48453"))
    assert a.text == b.text and "default-src 'none'" in a.headers["content-security-policy"]
    assert "Limitations" in a.text and "experimental" in a.text.lower()


def test_report_escapes_names_and_hides_forecasts_for_past_dates(tmp_path):
    c = client(tmp_path)
    r = c.get(URL.format("48491"))  # fixture name is a spreadsheet formula with quotes
    assert "<script" not in r.text and "&quot;" in r.text
    j = c.get(URL.format("48453"), params={"format": "json", "as_of": "2025-01-01"}).json()
    assert j["forecasts"] == [] and j["forecast_note"] and j["as_of"] == "2025-01-01"
    assert c.get(URL.format("99999")).status_code == 404
    assert c.get(URL.format("4845")).status_code == 422


def test_formatting_and_narrative_cover_every_unit_and_sentence():
    from backend.app.reporting.render import fmt, narrative
    assert fmt(None, "percent") == "Unavailable" and fmt(12.345, "percent") == "12.3%" and fmt(0.5, "proportion") == "50.0%"
    assert fmt(250000, "USD") == "$250,000" and fmt(85.5, "thousand USD") == "$85,500"
    assert fmt(4.256, "ratio") == "4.26" and fmt(312.44, "index") == "312.4"
    assert fmt(1234.0, "persons") == "1,234" and fmt(0.125, "persons") == "0.12"

    def m(code, value, unit, label="2024", moe=None, cat="", flags=None, rel="acs1_2024"):
        return {"metric_code": code, "category": cat, "value": value, "unit": unit, "moe": moe, "period_label": label,
                "release_id": rel, "quality_flags": flags}
    key = [m("pep_population", 1_000_000, "persons", "2025-07-01", rel="pep_v2025"),
           m("acs_homeownership_rate", 0.6, "proportion", moe=0.01), m("acs_median_home_value", 400000, "USD", moe=5000),
           m("acs_median_household_income", 90000, "USD", moe=2000), m("acs_price_to_income", 4.44, "ratio"),
           m("bls_unemployment_rate", 3.9, "percent", "2026-10", cat="monthly", flags=["preliminary"])]
    text = " ".join(narrative(key, []))
    assert "1,000,000" in text and "pep_v2025" in text and "60.0% (±1.0%)" in text
    assert "value-to-income ratio of 4.44" in text and "3.9% in 2026-10 (BLS, not seasonally adjusted, preliminary)" in text
    assert narrative([m("acs_median_home_value", None, "USD")], []) == []  # missing values are never mentioned
