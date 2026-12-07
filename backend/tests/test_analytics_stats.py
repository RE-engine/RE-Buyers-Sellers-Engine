"""Distribution and association statistics (backend/app/analytics/distributions.py) and their API. Invented values."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.analytics import distributions as dist
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance

API = "/api/v1/analytics"


def test_describe_matches_hand_computed_values():
    d = dist.describe([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], bins=5)
    assert d["n"] == 10 and d["mean"] == 5.5 and d["percentiles"]["p50"] == 5.5 and d["percentiles"]["p25"] == 3.25
    assert d["sd"] == pytest.approx(3.0276504) and d["skewness"] == pytest.approx(0.0)
    assert [b["count"] for b in d["histogram"]] == [2, 2, 2, 2, 2]


def test_ranks_and_association():
    assert list(dist.rankdata(dist.np.array([10, 20, 20, 5]))) == [2.0, 3.5, 3.5, 1.0]
    a = dist.association([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
    assert a["pearson_r"] == pytest.approx(1.0) and a["spearman_rho"] == pytest.approx(1.0)
    # Monotone but not linear: Spearman stays 1, Pearson drops below it.
    a = dist.association([1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 100])
    assert a["spearman_rho"] == pytest.approx(1.0) and a["pearson_r"] < 0.8 and a["pearson_ci95"][0] < a["pearson_r"] < a["pearson_ci95"][1]
    assert dist.association([1, 1, 1, 1], [1, 2, 3, 4])["pearson_r"] is None  # no spread, no correlation


def test_robust_z_flags_the_extreme_value_only():
    z = dist.robust_z([10, 11, 9, 10, 12, 10, 50])
    assert [i for i, v in enumerate(z) if abs(v) > dist.OUTLIER_Z] == [6]
    assert dist.robust_z([5, 5, 5, 5]) == [None] * 4


def _many(w):
    data_dir = w.path.parents[3]
    m = Provenance.of([make_manifest(data_dir, "population_estimates", "pep_v2025_t", "t", published_at=date(2026, 3, 1))], "pep_v2025", "pep")
    a = Provenance.of([make_manifest(data_dir, "acs", "acs5_2024_t", "a", published_at=date(2026, 1, 29))], "acs5_2024", "acs5")
    for i in range(40):
        gid = f"48{i:03d}"
        w.add(m, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="pep_population", period_start=date(2025, 7, 1),
              period_end=date(2025, 7, 1), period_label="2025-07-01", value=1000.0 * (i + 1) if i < 39 else 1e7, unit="persons",
              observation_type="observed")
        w.add(a, geo_type="county", geo_id=gid, geo_vintage="census", metric_code="acs_median_household_income",
              period_start=date(2020, 1, 1), period_end=date(2024, 12, 31), period_label="2020-2024", value=40000.0 + 500 * i,
              moe=1000.0 if i else 40000.0, unit="dollars", observation_type="survey")
    # A capped median ("$250,000+"): a code, not a value, so it never enters the statistics.
    w.add(m, geo_type="county", geo_id="48040", geo_vintage="census", metric_code="pep_population", period_start=date(2025, 7, 1),
          period_end=date(2025, 7, 1), period_label="2025-07-01", value=5000.0, unit="persons", observation_type="observed")
    w.add(a, geo_type="county", geo_id="48040", geo_vintage="census", metric_code="acs_median_household_income",
          period_start=date(2020, 1, 1), period_end=date(2024, 12, 31), period_label="2020-2024", value=250001.0, moe=None,
          unit="dollars", observation_type="survey", flags=["top_coded"])


@pytest.fixture
def c(tmp_path):
    build_fixture(tmp_path, _many)
    return TestClient(create_app(tmp_path))


def test_distribution_route(c):
    d = c.get(f"{API}/distribution", params={"metric": "pep_population"}).json()["data"]
    assert d["n"] == 41 and d["release"]["release_id"] == "pep_v2025" and d["statistics"]["percentiles"]["p50"] == 20000.0
    assert [o["geo_id"] for o in d["outliers"]] == ["48039"] and d["outliers_total"] == 1
    # Too few geographies: statistics withheld, never computed on a handful.
    d = c.get(f"{API}/distribution", params={"metric": "acs_homeownership_rate", "acs_product": "acs1"}).json()["data"]
    assert d["n"] == 2 and d["statistics"] is None and "fewer than 30" in d["withheld"]


def test_relationship_route_excludes_unreliable_and_reports_it(c):
    r = c.get(f"{API}/relationship", params={"x": "pep_population", "y": "acs_median_household_income"}).json()
    d = r["data"]
    assert d["n"] == 39 and d["excluded_unreliable"] == {"x": 0, "y": 1} and len(d["points"]) == 39
    assert d["excluded_censored"] == {"x": 0, "y": 1} and "48040" not in {p["geo_id"] for p in d["points"]}
    dd = c.get(f"{API}/distribution", params={"metric": "acs_median_household_income"}).json()["data"]
    assert dd["n"] == 39 and dd["excluded_censored"] == 1 and dd["statistics"]["max"] < 250001
    assert d["association"]["spearman_rho"] == pytest.approx(1.0)
    assert d["period_mismatch"] == "x is for 2025-07-01, y for 2020-2024"
    assert any("cause" in n for n in r["notes"])
    assert c.get(f"{API}/relationship", params={"x": "pep_population", "y": "pep_population"}).status_code == 422
    assert c.get(f"{API}/distribution", params={"metric": "x;y"}).status_code == 422
