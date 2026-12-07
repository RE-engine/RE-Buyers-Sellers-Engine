"""Product precedence is explicit (store.PRODUCT_PRECEDENCE), not an accident of how release ids sort. Invented values."""
from datetime import date

from fastapi.testclient import TestClient

from backend.app.api.school_districts import _institutional_inputs_by_geo
from backend.app.main import create_app
from backend.app.services.store import Store, product_rank_sql
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance

API = "/api/v1"


def _extra(w):
    data_dir = w.path.parents[3]
    # A 5-year release whose id sorts *below* "acs1_2024", same period end and same availability as the 1-year one.
    m5 = Provenance.of([make_manifest(data_dir, "acs", "a5_2024_B25003", "p5", published_at=date(2025, 9, 11))], "a5_2024", "acs5")
    for gid, v in (("48453", 0.70), ("48491", 0.71)):
        w.add(m5, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="acs_homeownership_rate",
              period_start=date(2020, 1, 1), period_end=date(2024, 12, 31), period_label="2020-2024", value=v, moe=0.01,
              unit="proportion", observation_type="estimate")
    # District flag inputs: a later 1-year value must not leak into the 5-year view (and vice versa).
    m1 = Provenance.of([make_manifest(data_dir, "acs", "acs1_2025_gq", "g1", published_at=date(2026, 9, 10))], "acs1_2025", "acs1")
    m5b = Provenance.of([make_manifest(data_dir, "acs", "acs5_2024_gq", "g5", published_at=date(2026, 1, 29))], "acs5_2024", "acs5")
    for prov, end, v in ((m1, date(2025, 12, 31), 40.0), (m5b, date(2024, 12, 31), 2.0)):
        w.add(prov, geo_type="school_district_unified", geo_id="4808940", geo_vintage="census",
              metric_code="acs_group_quarters_share", period_start=date(end.year, 1, 1), period_end=end, period_label=str(end.year),
              value=v, moe=0.5, unit="percent", observation_type="derived")


def test_rank_sql_orders_acs5_first():
    import duckdb
    got = duckdb.sql(f"SELECT product FROM (VALUES ('acs1'), ('pep'), ('acs5')) t(product) ORDER BY {product_rank_sql()}").fetchall()
    assert [r[0] for r in got] == ["acs5", "acs1", "pep"]


def test_tie_goes_to_acs5_whatever_the_release_ids(tmp_path):
    build_fixture(tmp_path, _extra)
    c = TestClient(create_app(tmp_path))
    d = c.get(f"{API}/map/county", params={"metric": "acs_homeownership_rate"}).json()["data"]
    assert d["release_id"] == "a5_2024"  # by id order alone acs1_2024 would win
    r = c.get(f"{API}/rankings", params={"metric": "acs_homeownership_rate", "geo_type": "county"}).json()["data"]
    assert r["release_id"] == "a5_2024"
    # Explicit product still wins over precedence.
    assert c.get(f"{API}/map/county", params={"metric": "acs_homeownership_rate", "product": "acs1"}).json()["data"]["release_id"] == "acs1_2024"


def test_district_flag_inputs_use_one_product(tmp_path):
    build_fixture(tmp_path, _extra)
    snap = Store(tmp_path).get()
    assert _institutional_inputs_by_geo(snap, "school_district_unified")["4808940"]["acs_group_quarters_share"][0] == 2.0
    assert _institutional_inputs_by_geo(snap, "school_district_unified", product="acs1")["4808940"]["acs_group_quarters_share"][0] == 40.0
    assert _institutional_inputs_by_geo(snap, "school_district_unified", as_of=date(2026, 6, 1), product="acs1") == {}
