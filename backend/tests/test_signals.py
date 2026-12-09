"""Descriptive signals over the synthetic API fixture (invented values)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture

API = "/api/v1"


def _extra(w):
    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance
    data_dir = w.path.parents[3]
    pm = make_manifest(data_dir, "population_estimates", "co_est2025", "pep", published_at=date(2026, 3, 26))
    prov = Provenance.of([pm], "pep_v2025", "pep")
    hm = make_manifest(data_dir, "hmda", "lar_2025_48453", "hmda", published_at=date(2026, 3, 31))
    hprov = Provenance.of([hm], "hmda_2025", "hmda_lar")
    for i in range(12):
        gid = f"{48001 + 2 * i:05d}" if i else "48453"
        for y, g in ((2024, 1.0 + i / 10), (2025, 2.0 + i / 10 if i else 9.9)):
            w.add(prov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="pep_population_growth_rate",
                  period_start=date(y - 1, 7, 1), period_end=date(y, 7, 1), period_label=f"{y - 1}->{y}", value=g, unit="percent",
                  observation_type="derived")
        w.add(prov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="pep_population", period_start=date(2024, 7, 1),
              period_end=date(2024, 7, 1), period_label="2024-07-01", value=100_000, unit="persons", observation_type="estimate")
        w.add(prov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="pep_international_migration",
              period_start=date(2024, 7, 1), period_end=date(2025, 6, 30), period_label="2024-07-01..2025-06-30",
              value=100 * (i + 1), unit="persons", observation_type="estimate")
    am = make_manifest(data_dir, "acs", "acs1_2022_B25003", "acs22", published_at=date(2023, 9, 14))
    w.add(Provenance.of([am], "acs1_2022", "acs1"), geo_type="metro", geo_id="12420", geo_vintage="cbsa2020",
          metric_code="acs_homeownership_rate", period_start=date(2022, 1, 1), period_end=date(2022, 12, 31), period_label="2022",
          value=0.40, moe=0.005, unit="proportion", observation_type="estimate")
    vprov = Provenance.of([make_manifest(data_dir, "acs", "acs1_2024_B25002", "vac", published_at=date(2025, 9, 11))], "acs1_2024", "acs1")
    for gid, v, moe in (("48453", 5.0, 0.5), ("48491", 7.0, 4.0), ("06001", 9.0, 0.9)):  # 48491: CV ~ 35%, unreliable
        w.add(vprov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="acs_vacancy_rate", period_start=date(2024, 1, 1),
              period_end=date(2024, 12, 31), period_label="2024", value=v, moe=moe, unit="percent", observation_type="estimate")
    w.add(hprov, geo_type="county", geo_id="48453", geo_vintage="census", metric_code="hmda_purchase_origination_growth",
          period_start=date(2024, 1, 1), period_end=date(2025, 12, 31), period_label="2024->2025", value=-7.0, unit="percent",
          observation_type="derived")


@pytest.fixture
def client(tmp_path):
    build_fixture(tmp_path, extra=_extra)
    return TestClient(create_app(tmp_path))


def test_acs_change_uses_margins_of_error(client):
    d = client.get(f"{API}/geographies/county/48453/signals").json()["data"]
    a = next(s for s in d["acs_changes"] if s["metric_code"] == "acs_homeownership_rate")
    assert (a["previous"]["period_label"], a["latest"]["period_label"]) == ("2023", "2024")
    assert a["significant_90"] is True and a["direction"] == "up" and a["method"] == "consecutive 1-year estimates"
    d = client.get(f"{API}/geographies/county/48491/signals").json()["data"]
    a = next(s for s in d["acs_changes"] if s["metric_code"] == "acs_homeownership_rate")
    assert a["significant_90"] is False and a["direction"] == "no_significant_change"  # 0.01 change inside the MOEs


def test_as_of_hides_later_releases(client):
    r = client.get(f"{API}/geographies/county/48453/signals", params={"as_of": "2025-01-01"})
    assert r.status_code == 404  # only the 2023 ACS was available: nothing to compare yet
    d = client.get(f"{API}/geographies/county/48453/signals", params={"as_of": "2026-01-01"}).json()["data"]
    assert d["trends"] == [] and d["acs_changes"]  # PEP 2025 (available 2026-03-26) is excluded


def test_trend_percentile_and_small_peer_groups(client):
    d = client.get(f"{API}/geographies/county/48453/signals").json()["data"]
    pop = next(s for s in d["trends"] if s["signal"] == "population_momentum")
    assert pop["latest"]["value"] == 9.9 and pop["change"] == pytest.approx(8.9)
    assert pop["percentile"] == 100.0 and pop["peers"] == 12
    hm = next(s for s in d["trends"] if s["signal"] == "purchase_mortgage_activity")
    assert hm["percentile"] is None and hm["peers"] == 1 and "fewer than" in hm["percentile_withheld"]
    im = d["international_migration"]
    assert im["latest"]["per_1000"] == pytest.approx(1.0) and im["percentile"] == 0.0 and im["peers"] == 12


def test_signals_unknown_inputs(client):
    r = client.get(f"{API}/geographies/state/06/signals")
    assert r.status_code == 404 and r.json()["error"]["code"] == "no_data"


def test_acs_change_never_crosses_geography_vintages(client):
    r = client.get(f"{API}/geographies/metro/12420/signals")  # 2022 (cbsa2020) vs 2023 (cbsa2023) is not a comparison
    assert r.status_code == 404 and r.json()["error"]["code"] == "no_data"


def test_rankings_single_period_reliability_and_state(client):
    r = client.get(f"{API}/rankings", params={"metric": "acs_vacancy_rate"}).json()
    assert [x["geo_id"] for x in r["data"]["rows"]] == ["06001", "48453"] and r["data"]["excluded_unreliable"] == 1
    assert r["data"]["rows"][0]["reliability"] == "reliable" and r["page"]["total"] == 2
    r = client.get(f"{API}/rankings", params={"metric": "acs_vacancy_rate", "state": "48", "include_unreliable": "true", "order": "asc"}).json()
    assert [(x["geo_id"], x["rank"]) for x in r["data"]["rows"]] == [("48453", 1), ("48491", 2)]
    assert r["data"]["rows"][1]["reliability"] == "unreliable"
    r = client.get(f"{API}/rankings", params={"metric": "pep_population_growth_rate"}).json()
    assert r["data"]["period_end"] == "2025-07-01" and r["page"]["total"] == 12  # one period of a multi-year vintage
    e = client.get(f"{API}/rankings", params={"metric": "acs_vacancy_rate", "geo_type": "metro", "state": "48"})
    assert e.status_code == 422 and e.json()["error"]["code"] == "invalid_filter"
    assert client.get(f"{API}/rankings", params={"metric": "acs_vacancy_rate", "state": "99"}).status_code == 404


def test_price_momentum_as_of_never_shows_later_revisions(tmp_path):
    """FHFA's master file revises every quarter in each release. A quarter first published in 2019 but held only in a
    2026 release must not appear for as_of 2020: that value is the 2026 revision."""
    from datetime import timedelta

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance

    def extra(w):
        data_dir = w.path.parents[3]
        m = make_manifest(data_dir, "fhfa_hpi", "fhfa_hpi_master", "fhfa", published_at=date(2026, 11, 25))
        prov = Provenance.of([m], "fhfa_hpi_master", "fhfa_hpi", ["revised_each_release"])
        for q in range(8):
            y, qq = 2018 + q // 4, q % 4 + 1
            end = date(y + (qq == 4), (3 * qq) % 12 + 1, 1) - timedelta(days=1)
            w.add(prov, geo_type="metro", geo_id="12420", geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
                  period_start=date(y, 3 * qq - 2, 1), period_end=end, period_label=f"{y}Q{qq}", value=100 + q, unit="index",
                  observation_type="index", first_available_from=end + timedelta(days=63))

    build_fixture(tmp_path, extra=extra)
    c = TestClient(create_app(tmp_path))
    now = c.get(f"{API}/geographies/metro/12420/signals").json()["data"]["home_price_momentum"]
    assert now["period_end"] == "2019-12-31" and abs(now["four_quarter_change"] - (107 / 103 - 1)) < 1e-12
    r = c.get(f"{API}/geographies/metro/12420/signals", params={"as_of": "2020-06-30"})
    assert r.status_code == 404 or r.json()["data"]["home_price_momentum"] is None
    later = c.get(f"{API}/geographies/metro/12420/signals", params={"as_of": "2026-12-01"}).json()["data"]["home_price_momentum"]
    assert later["period_end"] == "2019-12-31"


def test_price_momentum_peers_obey_as_of(tmp_path):
    """Peers come from the same available set as the subject: a metro whose index is in a release published after
    as_of is not counted as a peer."""
    from datetime import timedelta

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance

    def extra(w):
        data_dir = w.path.parents[3]
        early = make_manifest(data_dir, "fhfa_hpi", "fhfa_hpi_master", "fhfa-a", published_at=date(2026, 11, 25))
        late = make_manifest(data_dir, "fhfa_hpi", "fhfa_hpi_late", "fhfa-b", published_at=date(2026, 12, 3))
        for m, gid in ((early, "12420"), (late, "26420")):
            prov = Provenance.of([m], m.release_id, "fhfa_hpi", ["revised_each_release"])
            for q in range(8):
                y, qq = 2018 + q // 4, q % 4 + 1
                end = date(y + (qq == 4), (3 * qq) % 12 + 1, 1) - timedelta(days=1)
                w.add(prov, geo_type="metro", geo_id=gid, geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
                      period_start=date(y, 3 * qq - 2, 1), period_end=end, period_label=f"{y}Q{qq}", value=100 + q, unit="index",
                      observation_type="index", first_available_from=end + timedelta(days=63))

    build_fixture(tmp_path, extra=extra)
    c = TestClient(create_app(tmp_path))
    now = c.get(f"{API}/geographies/metro/12420/signals").json()["data"]["home_price_momentum"]
    assert now["peers"] == 2
    then = c.get(f"{API}/geographies/metro/12420/signals", params={"as_of": "2026-12-01"}).json()["data"]["home_price_momentum"]
    assert then["peers"] == 1  # 26420's index was published on 2026-12-03


def test_price_momentum_of_a_derived_metro_says_so(tmp_path):
    """A metro index derived from FHFA's metropolitan divisions is labeled as such in the signal."""
    from datetime import timedelta

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance

    def extra(w):
        m = make_manifest(w.path.parents[3], "fhfa_hpi", "fhfa_hpi_master", "fhfa", published_at=date(2026, 11, 25))
        prov = Provenance.of([m], "fhfa_hpi_master", "fhfa_hpi", ["revised_each_release"])
        for gid, ot in (("12420", "observed"), ("19100", "derived")):
            for q in range(8):
                y, qq = 2018 + q // 4, q % 4 + 1
                end = date(y + (qq == 4), (3 * qq) % 12 + 1, 1) - timedelta(days=1)
                w.add(prov, geo_type="metro", geo_id=gid, geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
                      period_start=date(y, 3 * qq - 2, 1), period_end=end, period_label=f"{y}Q{qq}", value=100 + q, unit="index",
                      observation_type=ot, first_available_from=end + timedelta(days=63))

    build_fixture(tmp_path, extra=extra)
    c = TestClient(create_app(tmp_path))
    flags = {g: c.get(f"{API}/geographies/metro/{g}/signals").json()["data"]["home_price_momentum"]["flags"] for g in ("12420", "19100")}
    assert flags["12420"] == ["revised_each_release"]
    assert flags["19100"] == ["revised_each_release", "derived_from_metropolitan_divisions"]


def test_price_momentum_never_mixes_two_fhfa_releases(tmp_path):
    """Two FHFA releases re-state the same quarters. The four-quarter change and the peer set use one release per
    geography (its latest available), never one release's latest quarter against another's base quarter."""
    from datetime import timedelta

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance

    def extra(w):
        data_dir = w.path.parents[3]
        old = make_manifest(data_dir, "fhfa_hpi", "fhfa_2026q2", "fhfa-old", published_at=date(2026, 8, 26))
        new = make_manifest(data_dir, "fhfa_hpi", "fhfa_2026q3", "fhfa-new", published_at=date(2026, 11, 25))
        # The old release stops a quarter earlier and has different (pre-revision) levels.
        for m, n_q, base in ((old, 7, 200), (new, 8, 100)):
            prov = Provenance.of([m], m.release_id, "fhfa_hpi", ["revised_each_release"])
            for gid in ("12420", "26420"):
                for q in range(n_q):
                    y, qq = 2018 + q // 4, q % 4 + 1
                    end = date(y + (qq == 4), (3 * qq) % 12 + 1, 1) - timedelta(days=1)
                    w.add(prov, geo_type="metro", geo_id=gid, geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
                          period_start=date(y, 3 * qq - 2, 1), period_end=end, period_label=f"{y}Q{qq}", value=base + q, unit="index",
                          observation_type="index")

    build_fixture(tmp_path, extra=extra)
    c = TestClient(create_app(tmp_path))
    now = c.get(f"{API}/geographies/metro/12420/signals").json()["data"]["home_price_momentum"]
    assert now["period_end"] == "2019-12-31" and abs(now["four_quarter_change"] - (107 / 103 - 1)) < 1e-12 and now["peers"] == 2
    then = c.get(f"{API}/geographies/metro/12420/signals", params={"as_of": "2026-09-30"}).json()["data"]["home_price_momentum"]
    assert then["period_end"] == "2019-09-30" and abs(then["four_quarter_change"] - (206 / 202 - 1)) < 1e-12 and then["peers"] == 2
