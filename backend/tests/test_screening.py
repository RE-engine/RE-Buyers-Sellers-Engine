"""Multi-indicator screening (/api/v1/screen). Invented values on the API fixture."""
import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance

API = "/api/v1"


def _extra(w):
    m = Provenance.of([make_manifest(w.path.parents[3], "acs", "acs1_2024_B25004", "v", published_at=date(2025, 9, 11))], "acs1_2024", "acs1")
    for gid, v, moe in (("48453", 5.0, 0.5), ("48491", 5.0, 5.0)):  # 48491: CV about 61%, unreliable
        w.add(m, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="acs_vacancy_rate", period_start=date(2024, 1, 1),
              period_end=date(2024, 12, 31), period_label="2024", value=v, moe=moe, unit="percent", observation_type="derived")


@pytest.fixture
def c(tmp_path):
    build_fixture(tmp_path, _extra)
    return TestClient(create_app(tmp_path))


def screen(c, *filters, **kw):
    params = [("filter", f) for f in filters] + [(k, x) for k, v in kw.items() for x in (v if isinstance(v, list) else [v])]
    return c.get(f"{API}/screen", params=[("acs_product", "acs1")] + params)


def test_thresholds_exclusions_and_sort(c):
    r = screen(c, "acs_homeownership_rate:gte:0.51", sort="acs_homeownership_rate:desc").json()
    d = r["data"]
    assert [x["geo_id"] for x in d["rows"]] == ["48491", "48453"] and d["universe"] == 3 and d["matched"] == 2
    assert d["excluded"] == {"no_value:acs_homeownership_rate": 1}  # Loving County has no value: excluded, never zero
    assert d["releases"]["acs_homeownership_rate"]["release_id"] == "acs1_2024" and r["page"]["total"] == 2
    d = screen(c, "acs_homeownership_rate:lt:0.6").json()["data"]
    assert [x["geo_id"] for x in d["rows"]] == ["48453"]
    assert d["excluded"] == {"no_value:acs_homeownership_rate": 1, "outside_threshold:acs_homeownership_rate": 1}
    assert d["config"]["filters"] == ["acs_homeownership_rate:lt:0.6"] and d["config"]["acs_product"] == "acs1"


def test_unreliable_values_fail_unless_included(c):
    d = screen(c, "acs_vacancy_rate:gte:1").json()["data"]
    assert [x["geo_id"] for x in d["rows"]] == ["48453"] and d["excluded"]["unreliable:acs_vacancy_rate"] == 1
    d = screen(c, "acs_vacancy_rate:gte:1", reliability="include_all").json()["data"]
    assert {x["geo_id"] for x in d["rows"]} == {"48453", "48491"}
    assert {x["geo_id"]: x["values"]["acs_vacancy_rate"]["reliability"] for x in d["rows"]} == {"48453": "reliable", "48491": "unreliable"}


def test_multi_filter_columns_and_pagination(c):
    r = screen(c, "acs_homeownership_rate:gt:0", "acs_vacancy_rate:gt:0", column="irs_net_migration_individuals",
               reliability="include_all", sort=["acs_vacancy_rate:asc", "acs_homeownership_rate:asc"], limit=1, offset=1).json()
    assert r["page"] == {"limit": 1, "offset": 1, "total": 2}
    row = r["data"]["rows"][0]
    assert row["geo_id"] == "48491" and row["values"]["irs_net_migration_individuals"] is None  # shown, not filtered
    assert set(r["data"]["releases"]) == {"acs_homeownership_rate", "acs_vacancy_rate", "irs_net_migration_individuals"}


def test_as_of_uses_the_release_available_then(c):
    r = screen(c, "acs_homeownership_rate:gt:0", as_of="2025-06-30").json()
    assert r["data"]["releases"]["acs_homeownership_rate"]["release_id"] == "acs1_2023"
    assert {x["values"]["acs_homeownership_rate"]["value"] for x in r["data"]["rows"]} == {0.50, 0.60}
    assert r["excluded_undated_releases"][0]["release_id"] == "irs_2122"
    assert screen(c, "acs_homeownership_rate:gt:0", as_of="2020-01-01").status_code == 404


@pytest.mark.parametrize("params,code", [
    ([], "invalid_filter"),
    ([("filter", "acs_homeownership_rate:between:1")], "invalid_filter"),
    ([("filter", "acs_homeownership_rate;drop:gt:1")], "invalid_filter"),
    ([("filter", f"acs_homeownership_rate:gt:{i}") for i in range(7)], "query_too_broad"),
    ([("filter", "acs_homeownership_rate:gt:0"), ("sort", "acs_vacancy_rate:asc")], "invalid_sort"),
    ([("filter", "acs_homeownership_rate:gt:0"), ("geo_type", "metro"), ("state", "48")], "invalid_filter"),
    ([("filter", "not_a_metric:gt:0")], "unknown_metric"),
])
def test_bad_requests_are_refused(c, params, code):
    r = c.get(f"{API}/screen", params=params)
    assert r.status_code in (404, 422) and r.json()["error"]["code"] == code


def test_csv_export_is_reproducible_and_formula_safe(c):
    r = c.get(f"{API}/screen.csv", params=[("filter", "acs_homeownership_rate:gt:0"), ("acs_product", "acs1"),
                                           ("sort", "acs_homeownership_rate:desc")])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    got = list(csv.reader(io.StringIO(r.text)))
    assert got[0][:8] == ["geo_type", "geo_id", "name", "acs_homeownership_rate_value", "acs_homeownership_rate_moe",
                          "acs_homeownership_rate_reliability", "acs_homeownership_rate_release_id", "acs_homeownership_rate_period"]
    assert got[1][1] == "48491" and got[1][2].startswith("'=")  # a name that would run as a formula is neutralised
    assert got[1][-1] == "acs_homeownership_rate:gt:0 sort=acs_homeownership_rate:desc" and len(got) == 3
