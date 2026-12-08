"""Market indices: ranking arithmetic, component rules (one release, as-of, ACS reliability, gated sources) and the
API contract. Panels here are synthetic."""
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from backend.app.analytics import indices as ix
from backend.app.analytics.scenarios import monthly_payment
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from pipelines.common.observations import Provenance

N = 40  # metros in the synthetic panel (>= MIN_GEOS)
GEOS = [f"{10000 + 20 * i}" for i in range(N)]


def prov(source, release, avail, product=None):
    return Provenance(source_id=source, release_id=release, product=product or release, published_at=avail, available_from=avail,
                      retrieved_at=datetime(2026, 12, 6, tzinfo=UTC), lineage="synthetic")


def panel(w, n=N):
    """Metro i gets component values increasing in i (except where noted), so its demand rank rises with i."""
    pep = prov("population_estimates", "pep_v2025", date(2026, 3, 26))
    irs = prov("irs_soi_migration", "irs_2223_county", date(2026, 3, 19))
    q24, q25 = prov("bls_qcew", "qcew_2024_annual", date(2025, 9, 2)), prov("bls_qcew", "qcew_2025_annual", date(2026, 8, 21))
    acs = prov("acs", "acs1_2025", date(2026, 10, 29), "acs1")
    rate = prov("freddie_pmms", "pmms_x", date(2026, 12, 3))
    w.add(rate, geo_type="nation", geo_id="1", geo_vintage="census", metric_code="pmms_30yr_fixed_rate", period_start=date(2026, 12, 3),
          period_end=date(2026, 12, 3), period_label="2026-12-03", value=7.0, unit="percent", observation_type="observed")
    for i, g in enumerate(GEOS[:n]):
        common = dict(geo_type="metro", geo_id=g, geo_vintage="cbsa2023", observation_type="observed")
        w.add(pep, metric_code="pep_population_growth_rate", period_start=date(2024, 7, 1), period_end=date(2025, 7, 1),
              period_label="2024->2025", value=0.1 * i, unit="percent", **common)
        w.add(pep, metric_code="pep_population", period_start=date(2025, 7, 1), period_end=date(2025, 7, 1), period_label="2025",
              value=5000.0 if i == 0 else 100000.0 + i, unit="persons", **common)
        w.add(irs, metric_code="irs_net_migration_rate_filer", period_start=date(2022, 1, 1), period_end=date(2023, 12, 31),
              period_label="2022-2023", value=0.2 * i, unit="percent", **common)
        w.add(q24, metric_code="qcew_employment", period_start=date(2024, 1, 1), period_end=date(2024, 12, 31), period_label="2024",
              value=1000.0, unit="jobs", **common)
        w.add(q25, metric_code="qcew_employment", period_start=date(2025, 1, 1), period_end=date(2025, 12, 31), period_label="2025",
              value=1000.0 + i, unit="jobs", **common)
        for code, v, moe in (("acs_median_home_value", 200000.0 + 1000 * i, 1000.0), ("acs_median_household_income", 50000.0, 500.0),
                             ("acs_price_to_income", 4.0 + 0.01 * i, 0.01),
                             # metro 0's vacancy MOE gives CV > 30%: excluded as unreliable
                             ("acs_vacancy_rate", 10.0, 10.0 if i == 0 else 0.1)):
            w.add(acs, metric_code=code, period_start=date(2025, 1, 1), period_end=date(2025, 12, 31), period_label="2025",
                  value=v, moe=moe, unit="x", **common)


def table(tmp_path, as_of=None, n=N):
    from backend.tests.conftest import run_transform
    con = run_transform(tmp_path, lambda w: panel(w, n))
    con.execute("CREATE VIEW observations_by_metric AS SELECT * FROM observations")
    return ix.IndexTable(con.cursor(), "metro", as_of)


def test_percentile_ranks_ties_and_direction():
    assert ix.percentile_ranks({"a": 1, "b": 2, "c": 3}, 1) == {"a": 0.0, "b": 50.0, "c": 100.0}
    assert ix.percentile_ranks({"a": 1, "b": 2, "c": 3}, -1) == {"a": 100.0, "b": 50.0, "c": 0.0}
    assert ix.percentile_ranks({"a": 1, "b": 1, "c": 3}, 1) == {"a": 25.0, "b": 25.0, "c": 100.0}


def test_score_needs_enough_components_and_reports_sensitivity():
    assert ix._score({"x": 50.0}, 2)["missing_reason"] == "insufficient_components"
    s = ix._score({"x": 0.0, "y": 60.0, "z": 90.0}, 2)
    assert s["score"] == 50.0 and s["component_spread"] == 90.0 and s["sensitivity_range"] == [30.0, 75.0]
    assert ix._needed(5) == 3 and ix._needed(1) == 2


def test_buyer_demand_orders_by_components_and_lists_gaps(tmp_path):
    t = table(tmp_path)
    ranked = t.ranked("buyer_demand")
    assert ranked[0][0] == GEOS[-1] and ranked[-1][0] == GEOS[0]
    assert ranked[0][1]["score"] == 100.0 and ranked[0][1]["components_used"] == 3
    assert "listing_pending_ratio" in t.unavailable and "approval-gated" in t.unavailable["listing_pending_ratio"]
    assert "price_momentum" in t.unavailable  # no FHFA rows in this panel
    eg = t.components["employment_growth"]
    assert eg.values[GEOS[5]] == pytest.approx(0.5) and eg.releases == ["qcew_2024_annual", "qcew_2025_annual"]


def test_acs_reliability_filter_and_payment_to_income(tmp_path):
    t = table(tmp_path)
    vac = t.components["vacancy_rate"]
    assert GEOS[0] not in vac.values and vac.excluded_unreliable == 1
    pti = t.components["payment_to_income"].values[GEOS[2]]
    expected = 100 * 12 * monthly_payment(202000.0 * 0.8, 7.0, 30) / 50000.0
    assert pti == pytest.approx(expected)
    # affordability: lower payment and price-to-income rank higher
    assert t.ranked("affordability")[0][0] == GEOS[0]


def test_as_of_hides_later_releases(tmp_path):
    t = table(tmp_path, as_of=date(2026, 4, 1))
    assert "employment_growth" in t.unavailable  # QCEW 2025 available 2026-08-21
    assert "payment_to_income" in t.unavailable and "filer_net_migration" not in t.unavailable
    assert all(c.available_from <= date(2026, 4, 1) for c in t.components.values())


def test_too_few_geographies_drop_a_component(tmp_path):
    t = table(tmp_path, n=10)
    assert t.unavailable["population_growth"] == "no_release_available"
    assert t.ranked("buyer_demand") == []


# ---------- API ----------
API = "/api/v1"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(ix, "MIN_GEOS", 30)
    ix._CACHE.clear()
    sid = build_fixture(tmp_path, extra=panel)
    return TestClient(create_app(tmp_path)), sid


def test_index_catalog_route():
    r = TestClient(create_app()).get(f"{API}/indices").json()
    assert r["status"] == "experimental" and {d["index"] for d in r["data"]} == set(ix.ALL_INDICES)
    demand = next(d for d in r["data"] if d["index"] == "buyer_demand")
    assert {"component": "population_growth", "direction": 1} .items() <= demand["components"][0].items()
    assert all(d["kind"] == "descriptive_indicator" and d["limitations"] and d["methodology"] for d in r["data"])
    assert demand["validation"]["status"] == "experimental_evidence" and demand["validation"]["horizon_months"] < 12
    assert {"mean", "n_origins"} <= demand["validation"]["spearman"].keys() and demand["validation"]["baseline_momentum"]
    assert next(d for d in r["data"] if d["index"] == "affordability")["validation"]["status"] == "not_validated"


def test_index_validation_missing_report(monkeypatch, tmp_path):
    from backend.app.api import indices as api_ix
    monkeypatch.setattr(api_ix, "VALIDATION_REPORT", tmp_path / "none.json")
    assert api_ix._validation("buyer_demand") == {"status": "not_available"}


def test_index_rankings_route(api):
    c, sid = api
    r = c.get(f"{API}/indices/buyer_demand", params={"geo_type": "metro", "limit": 5})
    assert r.status_code == 200, r.text
    body = r.json()
    rows = body["data"]["rows"]
    assert body["snapshot_id"] == sid and body["data"]["status"] == "experimental"
    assert rows[0]["geo_id"] == GEOS[-1] and rows[0]["rank"] == 1 and rows[0]["of"] == N
    assert body["page"]["total"] == N and len(rows) == 5
    cov = body["data"]["coverage"]
    assert cov["scored"] == N and cov["geographies_with_inputs"] >= N and 0 < cov["scored_share"] <= 1
    assert "listing_pending_ratio" in body["data"]["unavailable_components"]
    small = c.get(f"{API}/indices/buyer_demand", params={"geo_type": "metro", "min_population": 10000}).json()
    assert small["page"]["total"] == N - 1  # metro 0 has 5,000 residents
    assert c.get(f"{API}/indices/nope").status_code == 404
    assert c.get(f"{API}/indices/buyer_demand", params={"geo_type": "metro", "state": "48"}).status_code == 422
    assert c.get(f"{API}/indices/market_risk", params={"geo_type": "county"}).status_code == 404


def test_geography_indices_route(api):
    c, _ = api
    body = c.get(f"{API}/geographies/metro/{GEOS[0]}/indices").json()
    d = body["data"]
    assert "small_population" in d["flags"]
    demand = next(i for i in d["indices"] if i["index"] == "buyer_demand")
    assert demand["score"] == 0.0 and demand["rank"] == N
    pg = next(x for x in demand["components"] if x["component"] == "population_growth")
    assert pg["value"] == 0.0 and pg["percentile"] == 0.0 and pg["releases"] == ["pep_v2025"]
    gated = next(x for x in demand["components"] if x["component"] == "listing_pending_ratio")
    assert "approval-gated" in gated["unavailable"]
    assert c.get(f"{API}/geographies/metro/99999/indices").status_code == 404
    r = c.get(f"{API}/geographies/metro/{GEOS[3]}/indices", params={"as_of": "2026-04-01"}).json()
    emp = next(x for i in r["data"]["indices"] if i["index"] == "buyer_demand" for x in i["components"] if x["component"] == "employment_growth")
    assert "unavailable" in emp


def test_concurrent_first_requests_build_the_index_table_once(monkeypatch):
    import threading
    import time

    built = []

    class Slow:
        def __init__(self, cur, geo_type, as_of):
            built.append(geo_type)
            time.sleep(0.05)

    monkeypatch.setattr(ix, "IndexTable", Slow)
    key = ("snap-concurrency-test", "metro", None)
    ix._CACHE.pop(key, None)
    out = []
    threads = [threading.Thread(target=lambda: out.append(ix.table(key[0], None, "metro", None))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1 and len(out) == 4 and all(o is out[0] for o in out)
    ix._CACHE.pop(key, None)
