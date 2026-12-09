import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.build import TRANSFORM_VERSION
from pipelines.common.observations import Provenance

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
    (tmp_path / "processed" / sid / f"v{TRANSFORM_VERSION}" / "build.json").unlink()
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
    r = c.get(f"{API}/observations", params={"metric": "irs_net_migration_individuals", "geo_type": "county"}).json()
    loving = next(o for o in r["data"] if o["geo_id"] == "48301")
    assert loving["value"] is None and loving["missing_reason"] == "not_published"
    r = c.get(f"{API}/observations", params={"metric": "acs_homeownership_rate", "limit": 2, "offset": 1}).json()
    assert r["page"]["total"] == 5 and len(r["data"]) == 2
    for o in r["data"]:
        assert {"release_id", "published_at", "available_from", "quality_flags", "moe"} <= o.keys()


def test_compare_csv_matches_the_selected_release(api):
    c, sid = api
    params = [("geo", "county:48453"), ("geo", "county:48491"), ("metric", "acs_homeownership_rate"),
              ("product", "acs1"), ("as_of", "2025-01-01"), ("snapshot_id", sid)]
    view = c.get(f"{API}/compare", params=params).json()
    export = c.get(f"{API}/compare/export.csv", params=params)
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    assert f"comparison_{sid}.csv" in export.headers["content-disposition"]
    records = list(csv.DictReader(io.StringIO(export.text)))
    assert len(records) == 2
    assert {r["release_id"] for r in records} == {view["data"]["release_id"]} == {"acs1_2023"}
    assert {r["snapshot_id"] for r in records} == {sid}
    assert {r["available_as_of"] for r in records} == {"2025-01-01"}
    assert {r["unit"] for r in records} == {"proportion"}
    assert [float(r["value"]) for r in records] == [item["value"] for item in view["data"]["values"]]
    assert [float(r["moe"]) for r in records] == [item["moe"] for item in view["data"]["values"]]
    assert all("Census Bureau" in r["attribution"] for r in records)
    assert records[1]["geo_name"].startswith("'=HYPERLINK")
    params[1] = ("geo", "county:48301")
    err(c.get(f"{API}/compare/export.csv", params=params), 404, "no_common_release")


def test_compare_uses_one_common_release(api):
    c, _ = api
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48491"), ("metric", "acs_homeownership_rate")]).json()
    assert r["data"]["release_id"] == "acs1_2024"
    d = r["data"]["differences"][0]
    assert d["difference"] == pytest.approx(-0.09) and d["significant_90"] is True and d["overlap"] is False
    # The metro is only in 2023, so adding it moves the comparison to the 2023 release instead of mixing years.
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "metro:12420"), ("metric", "acs_homeownership_rate")]).json()
    assert r["data"]["release_id"] == "acs1_2023" and {v["period_label"] for v in r["data"]["values"]} == {"2023"}
    d = r["data"]["differences"][0]  # Travis County lies inside the Austin metro: not independent samples, so no test
    assert d["overlap"] is True and d["significant_90"] is None and d["difference"] is not None
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("metric", "acs_homeownership_rate")]), 422, "invalid_comparison")
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48453"), ("metric", "acs_homeownership_rate")]),
        422, "invalid_comparison")
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48301"), ("metric", "acs_homeownership_rate")]),
        404, "no_common_release")


def test_compare_and_csv_use_latest_shared_period_within_a_release(tmp_path):
    def add(w):
        manifest = make_manifest(tmp_path, "population_estimates", "co_est2025", "fixture", published_at=date(2026, 3, 26))
        prov = Provenance.of([manifest], "pep_v2025", "pep")
        for gid, year, value in (("48453", 2024, 1000), ("48453", 2025, 1200), ("48491", 2024, 800), ("48301", 2025, 50)):
            day = date(year, 7, 1)
            w.add(prov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="pep_population",
                  period_start=day, period_end=day, period_label=str(year), value=value, unit="persons", observation_type="estimate")

    build_fixture(tmp_path, extra=add)
    c = TestClient(create_app(tmp_path))
    params = [("geo", "county:48453"), ("geo", "county:48491"), ("metric", "pep_population")]
    data = c.get(f"{API}/compare", params=params).json()["data"]
    assert data["release_id"] == "pep_v2025"
    assert {row["period_end"] for row in data["values"]} == {"2024-07-01"}
    assert data["differences"][0]["difference"] == 200
    export = c.get(f"{API}/compare/export.csv", params=params)
    assert export.status_code == 200
    assert {row["period_end"] for row in csv.DictReader(io.StringIO(export.text))} == {"2024-07-01"}
    params[0] = ("geo", "county:48301")
    for path in ("compare", "compare/export.csv"):
        err(c.get(f"{API}/{path}", params=params), 404, "no_common_release")


@pytest.mark.parametrize(("geo_type", "geo_id"), [("school_district_unified", "4808940"), ("metro", "99999")])
def test_compare_withholds_significance_when_overlap_is_unknown(tmp_path, geo_type, geo_id):
    def add(w):
        manifest = make_manifest(tmp_path, "acs", "comparison-fixture", "fixture", published_at=date(2025, 9, 11))
        w.add(Provenance.of([manifest], "acs1_2024", "acs1"), geo_type=geo_type, geo_id=geo_id,
              geo_vintage="census", metric_code="acs_homeownership_rate", period_start=date(2024, 1, 1),
              period_end=date(2024, 12, 31), period_label="2024", value=0.8, moe=0.01, unit="proportion", observation_type="estimate")

    build_fixture(tmp_path, extra=add)
    c = TestClient(create_app(tmp_path))
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", f"{geo_type}:{geo_id}"), ("metric", "acs_homeownership_rate")])
    assert r.status_code == 200
    pair = r.json()["data"]["differences"][0]
    assert pair["overlap"] is None
    assert pair["significant_90"] is None
    assert pair["difference"] == pytest.approx(-0.28)


def test_migration_and_coverage(api):
    c, _ = api
    m = c.get(f"{API}/geographies/county/48453/migration").json()["data"]
    assert m["irs_filer_migration"][0]["value"] == -9351
    err(c.get(f"{API}/geographies/county/48491/migration"), 404, "no_data")
    cov = c.get(f"{API}/coverage", params={"metric": "irs_net_migration_individuals"}).json()["data"]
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
    assert r.json()["error"]["details"]["request_id"]  # the server log carries the traceback under this ID


def test_request_id_etag_and_operator_routes(api):
    c, _ = api
    r = c.get(f"{API}/metrics", headers={"x-request-id": "abc-123"})
    assert r.status_code == 200 and r.headers["x-request-id"] == "abc-123"
    assert len(c.get(f"{API}/metrics", headers={"x-request-id": "bad id!"}).headers["x-request-id"]) == 32
    tag = r.headers["etag"]
    assert tag.startswith('W/"') and r.headers["cache-control"] == "no-cache"
    again = c.get(f"{API}/metrics", headers={"if-none-match": tag})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == tag
    assert c.get(f"{API}/metrics", headers={"if-none-match": 'W/"other"'}).status_code == 200
    assert c.get(f"{API}/does-not-exist").headers["cache-control"] == "no-store"  # errors are never cached
    assert c.get(f"{API}/jobs/1").headers["cache-control"] == "no-store"


def test_rate_limit(api, monkeypatch):
    c, _ = api
    monkeypatch.setenv("RE_RATE_LIMIT_PER_MINUTE", "2")
    c2 = TestClient(create_app(c.app.state.store.data_dir))
    assert [c2.get(f"{API}/health").status_code for _ in range(3)] == [200, 200, 429]
    r = c2.get(f"{API}/health")
    assert r.json()["error"]["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1
    assert c2.get("/").status_code != 429  # only the API is limited


def test_rate_limiter_refills_and_bounds_memory():
    from backend.app.services.http import RateLimiter
    lim = RateLimiter(60, max_clients=2)
    assert lim.take("a", 0.0) == 0 and not RateLimiter(0).enabled
    for _ in range(59):
        lim.take("a", 0.0)
    assert lim.take("a", 0.0) > 0 and lim.take("a", 2.0) == 0  # one token a second
    lim.take("b", 100.0)
    lim.take("c", 100.0)  # a and b are full again by then and are forgotten
    assert set(lim.buckets) <= {"a", "b", "c"} and len(lim.buckets) <= 2


def _series_fixture(w):
    """PEP-like vintages that overlap in time, and a metro whose delineation changed between ACS releases."""
    from datetime import date

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance
    data_dir = w.path.parents[3]
    for vintage, years, base in ((2024, (2022, 2023, 2024), 1000), (2025, (2023, 2024, 2025), 2000)):
        m = make_manifest(data_dir, "population_estimates", f"pep_v{vintage}", f"v{vintage}", published_at=date(vintage + 1, 3, 1))
        prov = Provenance.of([m], f"pep_v{vintage}", "pep")
        for y in years:
            w.add(prov, geo_type="county", geo_id="48453", geo_vintage="census", metric_code="pep_population",
                  period_start=date(y, 7, 1), period_end=date(y, 7, 1), period_label=f"{y}-07-01", value=base + y, unit="persons",
                  observation_type="observed")
    for year, vintage in ((2022, "cbsa2020"), (2024, "cbsa2023")):
        m = make_manifest(data_dir, "acs", f"acs1_{year}_x", f"m{year}", published_at=date(year + 1, 9, 1))
        w.add(Provenance.of([m], f"acs1_{year}", "acs1"), geo_type="metro", geo_id="12420", geo_vintage=vintage,
              metric_code="acs_homeownership_rate", period_start=date(year, 1, 1), period_end=date(year, 12, 31),
              period_label=str(year), value=0.5, moe=0.01, unit="proportion", observation_type="estimate")


@pytest.fixture
def api_series(tmp_path):
    sid = build_fixture(tmp_path, _series_fixture)
    return TestClient(create_app(tmp_path)), sid


def test_metrics_carry_display_names(api):
    c, _ = api
    for m in c.get(f"{API}/metrics").json()["data"]:
        assert m["name"] and m["name"] != m["metric_code"], m["metric_code"]


def test_series_never_splices_vintages_or_boundaries(api_series):
    c, _ = api_series
    s = c.get(f"{API}/geographies/county/48453/series", params={"metric": "pep_population"}).json()["data"]["segments"]
    assert len(s) == 1 and s[0]["rule"] == "latest_release_only"
    assert [(p["period_label"], p["value"], p["release_id"]) for p in s[0]["points"]] == [
        ("2023-07-01", 4023, "pep_v2025"), ("2024-07-01", 4024, "pep_v2025"), ("2025-07-01", 4025, "pep_v2025")]
    # As of mid-2025 only vintage 2024 was published, so it is the series.
    s = c.get(f"{API}/geographies/county/48453/series", params={"metric": "pep_population", "as_of": "2025-06-01"}).json()["data"]["segments"]
    assert [p["release_id"] for p in s[0]["points"]] == ["pep_v2024"] * 3
    # ACS 1-year releases chain by period, one segment per geography vintage.
    s = c.get(f"{API}/geographies/metro/12420/series", params={"metric": "acs_homeownership_rate"}).json()["data"]["segments"]
    assert [(x["geo_vintage"], [p["period_label"] for p in x["points"]]) for x in s] == [
        ("cbsa2020", ["2022"]), ("cbsa2023", ["2023", "2024"])]
    assert all(x["rule"] == "one_release_per_period" for x in s)
    err(c.get(f"{API}/geographies/county/48491/series", params={"metric": "pep_population"}), 404, "no_data")
    err(c.get(f"{API}/geographies/county/48453/series", params={"metric": "x;"}), 422, "invalid_metric")


def test_map_values_single_release_with_missing_reasons(api):
    c, _ = api
    d = c.get(f"{API}/map/county", params={"metric": "acs_homeownership_rate"}).json()["data"]
    assert d["release_id"] == "acs1_2024" and {v["geo_id"] for v in d["values"]} == {"48453", "48491"}
    assert d["breaks"] == [] and d["published"] == 2  # too few values for quintiles
    assert all(v["reliability"] == "reliable" for v in d["values"])
    d = c.get(f"{API}/map/county", params={"metric": "irs_net_migration_individuals"}).json()["data"]
    loving = next(v for v in d["values"] if v["geo_id"] == "48301")
    assert loving["value"] is None and loving["missing_reason"] == "not_published" and d["null_values"] == 1
    err(c.get(f"{API}/map/state", params={"metric": "acs_homeownership_rate"}), 404, "no_data")
    err(c.get(f"{API}/map/tract", params={"metric": "acs_homeownership_rate"}), 422, "invalid_request")


def test_built_ui_is_served_with_csp_and_api_errors_stay_json(tmp_path):
    build_fixture(tmp_path)
    ui = tmp_path / "ui"
    (ui / "_next" / "static").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html><title>ui</title>")
    (ui / "_next" / "static" / "a.js").write_text("1")
    c = TestClient(create_app(tmp_path, ui_dir=ui))
    r = c.get("/")
    assert r.status_code == 200 and "<title>ui" in r.text
    assert "connect-src 'self'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY"
    assert "immutable" in c.get("/_next/static/a.js").headers["cache-control"]
    r = c.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    h = c.get(f"{API}/health")
    assert h.headers["cache-control"] == "no-store" and "content-security-policy" not in h.headers
    assert TestClient(create_app(tmp_path, ui_dir=tmp_path / "missing")).get("/").status_code == 404


def test_geography_lists_current_vintage_first(api):
    c, _ = api
    v = c.get(f"{API}/geographies/metro/12420").json()["data"]["vintages"]
    assert [x["geo_vintage"] for x in v] == ["cbsa2023", "cbsa2020", "unverified_2018"]
    assert v[0]["name"] == "Austin-Round Rock-San Marcos, TX"


def test_overlap_of_geography_pairs():
    from backend.app.api.v1 import overlap
    m = {"12420": {"48453", "48491"}, "99999": None}
    assert overlap(("county", "48453"), ("metro", "12420"), m) is True
    assert overlap(("metro", "12420"), ("county", "48001"), m) is False
    assert overlap(("state", "48"), ("county", "48453"), m) is True and overlap(("county", "06001"), ("state", "48"), m) is False
    assert overlap(("state", "48"), ("metro", "12420"), m) is True and overlap(("state", "06"), ("metro", "12420"), m) is False
    assert overlap(("nation", "1"), ("county", "06001"), m) is True
    assert overlap(("county", "48453"), ("county", "48491"), m) is False
    assert overlap(("state", "48"), ("metro", "99999"), m) is None  # members unknown
    assert overlap(("state", "48"), ("school_district_unified", "4800001"), m) is True
    assert overlap(("county", "48453"), ("school_district_unified", "4800001"), m) is None
    assert overlap(("county", "06001"), ("school_district_unified", "4800001"), m) is False


def test_request_validation_branches(api):
    c, sid = api
    err(c.get(f"{API}/geographies/nation/2"), 422, "invalid_geography")
    assert c.get(f"{API}/geographies/nation/US").status_code in (200, 404)  # "US" is accepted as the nation id
    err(c.get(f"{API}/snapshots/snap-0000000000000000/releases"), 404, "snapshot_not_found")
    err(c.get(f"{API}/export.csv", params={"geo_id": "48453"}), 422, "invalid_geography")
    err(c.get(f"{API}/export.csv"), 422, "query_too_broad")
    err(c.get(f"{API}/boundaries/metro"), 404, "no_boundaries")
    r = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48491"), ("metric", "acs_homeownership_rate"),
                                        ("product", "acs1")]).json()
    assert r["data"]["product"] == "acs1"
    err(c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48491"), ("metric", "acs_homeownership_rate"),
                                        ("product", "acs5")]), 404, "no_common_release")


def test_health_reports_unreadable_data_as_invalid(tmp_path):
    sid = build_fixture(tmp_path)
    (tmp_path / "processed" / sid / f"v{TRANSFORM_VERSION}" / "observations.parquet").write_bytes(b"not parquet")
    h = TestClient(create_app(tmp_path)).get(f"{API}/health").json()
    assert (h["data_status"], h["built"]) == ("invalid", False) and "parquet" not in (h.get("detail") or "").lower()


def test_metric_in_data_but_not_in_catalog_is_not_served(tmp_path):
    """A code without a catalog entry has no definition or status gate, so it is refused even when the snapshot holds it."""
    from datetime import date

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance

    def extra(w):
        m = Provenance.of([make_manifest(w.path.parents[3], "acs", "acs1_2024_X", "q", published_at=date(2025, 9, 11))], "acs1_2024", "acs1")
        w.add(m, geo_type="county", geo_id="48453", geo_vintage="census", metric_code="uncatalogued_code",
              period_start=date(2024, 1, 1), period_end=date(2024, 12, 31), period_label="2024", value=1.0, unit="count",
              observation_type="estimate")

    build_fixture(tmp_path, extra)
    c = TestClient(create_app(tmp_path))
    for path in ("/observations", "/rankings", "/map/county", "/coverage"):
        err(c.get(f"{API}{path}", params={"metric": "uncatalogued_code"}), 404, "unknown_metric")


def test_coverage_diagnostics_by_source_and_vintage(api):
    c, sid = api
    r = c.get("/api/v1/coverage/diagnostics")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["sources"], "every ingested source has a row"
    for s in d["sources"]:
        assert s["observations"] >= s["missing_observations"] >= s["suppressed_observations"] >= 0
        assert sum(s["missing_by_reason"].values()) <= s["missing_observations"]
        for v in s["boundary_vintages"]:  # a vintage's coverage is measured against that vintage's own geography list
            assert v["coverage_share"] is None or 0 <= v["coverage_share"] <= 1
            assert v["geographies_with_value_latest"] <= v["geographies_with_value"]
        assert s["headline_vintage"] in {v["geo_vintage"] for v in s["boundary_vintages"]}
        assert set(s["usage"]) >= {"category", "status", "credentials", "commercial_use", "redistribution"}
    present = {s["source_id"] for s in d["sources"]}
    assert all(a["source_id"] not in present for a in d["not_in_snapshot"])
    for s in d["sources"]:
        g = s["county_gaps"]
        if g is None:
            continue
        assert s["geo_type"] == "county" and 0 <= g["current_50_dc_with_value"] <= g["current_50_dc_expected"]
        missing_current = sum(n for k, n in g["missing_by_class"].items()
                              if k in ("published_without_value", "newer_code_absent", "absent_from_source"))
        assert g["current_50_dc_with_value"] + missing_current == g["current_50_dc_expected"]
    assert c.get("/api/v1/coverage/diagnostics").json() == r.json()  # cached per immutable snapshot
