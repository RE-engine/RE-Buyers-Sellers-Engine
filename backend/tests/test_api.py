import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture

API = "/api/v1"


@pytest.fixture
def api(tmp_path):
    sid = build_fixture(tmp_path)
    return TestClient(create_app(tmp_path)), sid


def err(r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["error"]["code"] == code
    return r.json()["error"]


def test_health_states(tmp_path):
    c = TestClient(create_app(tmp_path))
    assert c.get(f"{API}/health").json()["data_status"] == "no_snapshot"
    err(c.get(f"{API}/geographies"), 404, "snapshot_not_found")
    sid = build_fixture(tmp_path)
    h = c.get(f"{API}/health").json()
    assert (h["data_status"], h["current_snapshot"], h["built"]) == ("ready", sid, True)
    (tmp_path / "processed" / sid / "v1" / "build.json").unlink()
    c2 = TestClient(create_app(tmp_path))
    assert c2.get(f"{API}/health").json()["data_status"] == "not_built"
    err(c2.get(f"{API}/geographies"), 409, "snapshot_not_built")


def test_search_pagination_and_snapshot_id(api):
    c, sid = api
    r = c.get(f"{API}/geographies", params={"q": "Texas", "limit": 2}).json()
    assert r["snapshot_id"] == sid and r["page"] == {"limit": 2, "offset": 0, "total": 3}
    r2 = c.get(f"{API}/geographies", params={"q": "Texas", "limit": 2, "offset": 2}).json()
    assert len(r["data"]) == 2 and len(r2["data"]) == 1
    assert {g["geo_id"] for g in r["data"] + r2["data"]} == {"48453", "48491", "48301"}
    assert c.get(f"{API}/geographies", params={"q": "100%_"}).json()["page"]["total"] == 0  # wildcards are literal
    err(c.get(f"{API}/geographies", params={"limit": 0}), 422, "invalid_request")
    err(c.get(f"{API}/geographies", params={"snapshot_id": "snap-0000000000000000"}), 404, "snapshot_not_found")
    err(c.get(f"{API}/geographies", params={"snapshot_id": "../etc"}), 422, "invalid_request")


def test_known_and_unknown_market(api):
    c, _ = api
    g = c.get(f"{API}/geographies/metro/12420").json()["data"]
    assert [m["county"] for m in g["members"]] == ["48453", "48491"]
    err(c.get(f"{API}/geographies/county/99999"), 404, "geography_not_found")
    err(c.get(f"{API}/geographies/county/4845"), 422, "invalid_geography")
    err(c.get(f"{API}/geographies/tract/48453000100"), 422, "invalid_request")


def test_profile_latest_and_as_of(api):
    c, _ = api
    p = c.get(f"{API}/geographies/county/48453/profile").json()
    acs = [o for o in p["data"]["acs"] if o["metric_code"] == "acs_homeownership_rate"]
    assert [o["period_label"] for o in acs] == ["2024"]
    assert any("not endorsed" in a for a in p["attribution"])
    p = c.get(f"{API}/geographies/county/48453/profile", params={"as_of": "2025-01-01"}).json()
    assert [o["period_label"] for o in p["data"]["acs"]] == ["2023"]
    # IRS has unknown availability, so it is excluded from any as-of query but present without one.
    assert all(o["source_id"] != "irs_soi_migration" for v in p["data"].values() for o in v)
    err(c.get(f"{API}/geographies/county/48453/profile", params={"as_of": "2024-01-01"}), 404, "no_data")


def test_observations_validation_and_filters(api):
    c, _ = api
    err(c.get(f"{API}/observations"), 422, "query_too_broad")
    err(c.get(f"{API}/observations", params={"metric": "nope"}), 404, "unknown_metric")
    err(c.get(f"{API}/observations", params={"metric": "DROP TABLE"}), 422, "invalid_metric")
    err(c.get(f"{API}/observations", params={"geo_id": "48453"}), 422, "invalid_geography")
    err(c.get(f"{API}/observations", params={"metric": "acs_homeownership_rate", "period_from": "2024-01-01",
                                              "period_to": "2023-01-01"}), 422, "invalid_period")
    err(c.get(f"{API}/observations", params={"metric": "acs_homeownership_rate", "period_from": "not-a-date"}), 422, "invalid_request")
    r = c.get(f"{API}/observations", params={"metric": "irs_net_migration_filer", "geo_type": "county"}).json()
    loving = next(o for o in r["data"] if o["geo_id"] == "48301")
    assert loving["value"] is None and loving["missing_reason"] == "not_published"
    r = c.get(f"{API}/observations", params={"metric": "acs_homeownership_rate", "limit": 2, "offset": 1}).json()
    assert r["page"]["total"] == 5 and len(r["data"]) == 2
    for o in r["data"]:
        assert {"release_id", "published_at", "available_from", "quality_flags", "moe"} <= o.keys()


def test_compare_uses_one_common_release(api):
    c, _ = api
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48491"), ("metric", "acs_homeownership_rate")]).json()
    assert r["data"]["release_id"] == "acs1_2024"
    d = r["data"]["differences"][0]
    assert d["difference"] == pytest.approx(-0.09) and d["significant_90"] is True
    # The metro is only in 2023, so adding it moves the comparison to the 2023 release instead of mixing years.
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "metro:12420"), ("metric", "acs_homeownership_rate")]).json()
    assert r["data"]["release_id"] == "acs1_2023" and {v["period_label"] for v in r["data"]["values"]} == {"2023"}
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("metric", "acs_homeownership_rate")]), 422, "invalid_comparison")
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48453"), ("metric", "acs_homeownership_rate")]),
        422, "invalid_comparison")
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48301"), ("metric", "acs_homeownership_rate")]),
        404, "no_common_release")


def test_migration_and_coverage(api):
    c, _ = api
    m = c.get(f"{API}/geographies/county/48453/migration").json()["data"]
    assert m["irs_filer_migration"][0]["value"] == -9351
    err(c.get(f"{API}/geographies/county/48491/migration"), 404, "no_data")
    cov = c.get(f"{API}/coverage", params={"metric": "irs_net_migration_filer"}).json()["data"]
    assert cov["known_geographies"] == 3 and cov["releases"][0]["available"] == 1 and cov["releases"][0]["missing_reasons"] == ["not_published"]


def test_export_csv_neutralizes_formulas(api):
    c, sid = api
    r = c.get(f"{API}/export.csv", params={"metric": "acs_homeownership_rate"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    names = {x["geo_name"] for x in rows}
    assert "'=HYPERLINK(\"x\") County, Texas" in names and not any(n.startswith("=") for n in names)
    assert all(x["snapshot_id"] == sid for x in rows)


def test_snapshots_releases_hide_paths(api):
    c, sid = api
    s = c.get(f"{API}/snapshots").json()["data"]
    assert s[0]["snapshot_id"] == sid and s[0]["current"] and s[0]["built"]
    rel = c.get(f"{API}/snapshots/{sid}/releases").json()["data"]
    assert len(rel) == 3 and all("artifact_path" not in r for r in rel)
    irs = next(r for r in rel if r["source_id"] == "irs_soi_migration")
    assert irs["available_from"] is None


def test_error_shape_and_headers(api):
    c, _ = api
    r = c.get(f"{API}/does-not-exist")
    assert r.status_code == 404 and set(r.json()["error"]) == {"code", "message", "details"}
    assert c.get(f"{API}/health").headers["x-content-type-options"] == "nosniff"
    assert c.get(f"{API}/openapi.json").status_code == 200


def test_foreign_host_rejected_and_internal_errors_hidden(api, monkeypatch):
    c, _ = api
    assert c.get(f"{API}/health", headers={"host": "evil.example"}).status_code == 400
    assert c.get(f"{API}/health", headers={"host": "127.0.0.1:8000"}).status_code == 200
    import backend.app.api.v1 as v1
    monkeypatch.setattr(v1, "attributions", lambda *_: 1 / 0)
    c2 = TestClient(create_app(c.app.state.store.data_dir), raise_server_exceptions=False)
    r = c2.get(f"{API}/observations", params={"metric": "acs_homeownership_rate"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error" and "ZeroDivision" not in r.text
