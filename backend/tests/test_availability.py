"""Availability basis per observation and the as-of disclosure of undated releases. Invented values."""
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance, availability_basis

API = "/api/v1"


def test_basis_names_the_evidence(tmp_path):
    lm = lambda y, m, d: datetime(y, m, d, tzinfo=timezone.utc)  # noqa: E731
    pub = make_manifest(tmp_path, "acs", "a", "1", published_at=date(2025, 9, 11), last_modified=lm(2025, 9, 10))
    repost = make_manifest(tmp_path, "acs", "b", "2", published_at=date(2025, 9, 11), last_modified=lm(2026, 2, 1))
    lm_only = make_manifest(tmp_path, "bls_laus", "c", "3", last_modified=lm(2026, 3, 1))
    none = make_manifest(tmp_path, "hmda", "d", "4")
    assert [availability_basis(m) for m in (pub, repost, lm_only, none)] == [
        "publication_date", "republished_file", "file_last_modified", "unknown"]
    # A release combining files takes the weakest basis, as its availability is their latest date.
    assert Provenance.of([pub, lm_only], "x", "p").availability_basis == "file_last_modified"
    assert Provenance.of([pub, none], "x", "p").availability_basis == "unknown"


def test_api_serves_basis_and_discloses_undated_releases(tmp_path):
    build_fixture(tmp_path)
    c = TestClient(create_app(tmp_path))
    rows = c.get(f"{API}/observations", params={"metric": "acs_homeownership_rate", "geo_type": "county"}).json()["data"]
    assert {r["availability_basis"] for r in rows} == {"publication_date"}
    # Without as_of nothing is excluded, so nothing is disclosed.
    r = c.get(f"{API}/geographies/county/48453/profile").json()
    assert r.get("excluded_undated_releases") is None
    # With as_of the IRS release (no publication date, no Last-Modified) cannot appear, and the response says so.
    r = c.get(f"{API}/geographies/county/48453/profile", params={"as_of": "2026-01-01"}).json()
    assert r["excluded_undated_releases"] == [
        {"source_id": "irs_soi_migration", "release_id": "irs_2122", "availability_basis": "unknown", "observations": 2}]
    assert all(v["source_id"] != "irs_soi_migration" for vals in r["data"].values() for v in (vals if isinstance(vals, list) else []))
