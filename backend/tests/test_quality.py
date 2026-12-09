"""Data quality monitor (/api/v1/data/quality). Invented values on the API fixture."""
from datetime import date

from fastapi.testclient import TestClient

from backend.app.api.quality import classify
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance

LIMITS = {"unreliable_share": 0.2, "published_null_share": 0.1}


def _s(**kw):
    return {"with_value": 10, "available_from": date(2025, 1, 1), "graded": 0, "unreliable": 0, "published_rows": 10, "source_id": "acs"} | kw


def test_classify_each_state():
    assert classify(_s(), LIMITS, set()) == []
    assert classify(_s(with_value=0, published_rows=5), LIMITS, set()) == ["unavailable", "incomplete"]
    assert classify(_s(available_from=None), LIMITS, set()) == ["undated"]
    assert classify(_s(graded=10, unreliable=3), LIMITS, set()) == ["unreliable"]
    assert classify(_s(graded=10, unreliable=2), LIMITS, set()) == []  # at the threshold is not over it
    assert classify(_s(), LIMITS, {"acs"}) == ["stale"]


def _extra(w):
    m = Provenance.of([make_manifest(w.path.parents[3], "acs", "acs1_2024_x", "q", published_at=date(2025, 9, 11))], "acs1_2024", "acs1")
    for gid in ("48453", "48491"):
        w.add(m, geo_type="metro" if gid == "48453" else "county", geo_id=gid, geo_vintage="census", metric_code="irs_inflow_individuals",
              period_start=date(2024, 1, 1), period_end=date(2024, 12, 31), period_label="2024", value=None, unit="persons",
              observation_type="count", missing_reason="unaggregatable")


def test_route_reports_states_gates_and_undated(tmp_path):
    build_fixture(tmp_path, _extra)
    c = TestClient(create_app(tmp_path))
    d = c.get("/api/v1/data/quality", params={"checked_on": "2025-10-01"}).json()["data"]
    by = {(s["metric_code"], s["geo_type"]): s for s in d["series"]}
    irs = by[("irs_net_migration_individuals", "county")]
    assert "undated" in irs["states"] and irs["availability_basis"] == "unknown"
    assert by[("acs_homeownership_rate", "county")]["states"] == ["ok"]
    gross = by[("irs_inflow_individuals", "metro")]
    assert gross["states"][0] == "unavailable" and gross["by_design"] is True
    assert d["undated_releases"][0]["release_id"] == "irs_2122"
    assert {r["source_id"] for r in d["restricted"]["sources"]} >= {"realtor_inventory", "school_districts"}
    assert sum(d["summary"].values()) >= d["series_total"]
    only = c.get("/api/v1/data/quality", params={"state": "undated"}).json()["data"]["series"]
    assert only and all("undated" in s["states"] for s in only)
