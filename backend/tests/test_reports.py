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
    assert j["forecasts"] == [] and "postdates" in j["forecast_note"] and j["as_of"] == "2025-01-01"
    assert c.get(URL.format("99999")).status_code == 404
    assert c.get(URL.format("4845")).status_code == 422
