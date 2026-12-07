"""Task 10 scenarios: mortgage arithmetic and the /scenarios/mortgage route. Invented fixture values."""
import math
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.analytics.scenarios import ScenarioError, monthly_payment, mortgage, price_at_burden, sensitivity
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture

API = "/api/v1/scenarios/mortgage"


def test_payment_known_values_and_zero_rate():
    assert monthly_payment(360_000, 0, 30) == pytest.approx(1000)  # L / 360
    assert monthly_payment(300_000, 6, 30) == pytest.approx(1798.65, abs=0.01)
    assert monthly_payment(100_000, 3.5, 15) == pytest.approx(714.88, abs=0.01)
    assert monthly_payment(0, 7, 30) == 0


@pytest.mark.parametrize("args", [(-1, 6, 30), (1e5, -0.1, 30), (1e5, 31, 30), (1e5, 6, 0), (1e5, 6, 41), (1e5, 6, 2.5),
                                  (math.nan, 6, 30), (1e5, math.inf, 30), (1e5, None, 30)])
def test_invalid_inputs_are_rejected(args):
    with pytest.raises(ScenarioError):
        monthly_payment(*args)


def test_costs_burden_and_exclusions():
    r = mortgage(400_000, 120_000, 20, 6, 30, tax_rate_pct=1.8, insurance_annual=2400)
    m = r["monthly"]
    assert r["loan_amount"] == 320_000 and m["property_tax"] == pytest.approx(600) and m["insurance"] == 200 and m["hoa"] is None
    assert m["total"] == pytest.approx(m["principal_interest"] + 800)
    assert r["burden_pct"] == pytest.approx(100 * 12 * m["total"] / 120_000) and r["cost_burdened"] is False  # 27%
    assert "HOA or condo fees" in r["excluded_costs"] and "property tax" not in r["excluded_costs"]
    assert "mortgage insurance (PMI/MIP)" in r["excluded_costs"]
    bare = mortgage(400_000, None, 20, 6, 30)
    assert bare["burden_pct"] is None and bare["cost_burdened"] is None and bare["price_at_threshold"] is None
    assert mortgage(400_000, 0, 20, 6, 30)["burden_pct"] is None  # zero income: undefined, not infinite


def test_price_at_threshold_round_trips():
    costs = {"tax_rate_pct": 1.2, "insurance_annual": 1800, "hoa_monthly": 50}
    p = price_at_burden(90_000, 10, 6.5, 30, **costs)
    assert mortgage(p, 90_000, 10, 6.5, 30, **costs)["burden_pct"] == pytest.approx(30)
    assert price_at_burden(10_000, 10, 6.5, 30, 1.2, 12_000, 0) == 0  # fixed costs alone exceed the budget
    assert price_at_burden(60_000, 100, 6, 30, None, None, None) == math.inf  # all cash, no included costs


def test_sensitivity_grid_is_monotone_and_centered():
    g = sensitivity(350_000, 100_000, 20, 1.0, 30)
    assert g["rates_pct"] == [0.0, 1.0, 2.0, 3.0]  # floored at zero, duplicates dropped
    assert g["burden_pct"][1][1] == pytest.approx(mortgage(350_000, 100_000, 20, 1.0, 30)["burden_pct"])
    for row in g["burden_pct"]:
        assert row == sorted(row)
    for col in zip(*g["burden_pct"]):
        assert list(col) == sorted(col)


def _seed(w):
    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance
    data_dir = w.path.parents[3]
    for year, product, pub, vals in ((2023, "acs5", date(2024, 12, 12), (300_000, 5_000, 80_000, 1_500)),
                                     (2024, "acs1", date(2025, 9, 11), (420_000, 9_000, 95_000, 2_500))):
        m = make_manifest(data_dir, "acs", f"{product}_{year}_med", f"{product}{year}", published_at=pub)
        prov = Provenance.of([m], f"{product}_{year}", product)
        for code, v, moe in (("acs_median_home_value", vals[0], vals[1]), ("acs_median_household_income", vals[2], vals[3])):
            w.add(prov, geo_type="county", geo_id="48453", geo_vintage="census", metric_code=code, period_start=date(year, 1, 1),
                  period_end=date(year, 12, 31), period_label=str(year), value=v, moe=moe, unit="dollars", observation_type="estimate")


@pytest.fixture
def api(tmp_path):
    build_fixture(tmp_path, _seed)
    return TestClient(create_app(tmp_path))


def test_route_seeds_from_one_release_and_labels_the_result(api):
    d = api.get(API, params={"geo_type": "county", "geo_id": "48453", "rate_pct": 6.5}).json()
    data = d["data"]
    assert data["observation_type"] == "scenario_arithmetic"
    assert data["inputs"]["price"] == 420_000 and data["inputs"]["income"] == 95_000
    assert data["seed"]["price"]["release_id"] == data["seed"]["income"]["release_id"] == "acs1_2024"
    assert data["input_range"]["low"] < data["burden_pct"] < data["input_range"]["high"]
    assert any("not a forecast" in n for n in d["notes"]) and any("not a sale price" in n for n in d["notes"]) and d["attribution"]
    # Point in time: before the 2024 release only the 5-year 2023 medians were available.
    old = api.get(API, params={"geo_type": "county", "geo_id": "48453", "rate_pct": 6.5, "as_of": "2025-01-01"}).json()["data"]
    assert old["inputs"]["price"] == 300_000 and old["seed"]["price"]["release_id"] == "acs5_2023"


def test_route_user_inputs_and_errors(api):
    d = api.get(API, params={"price": 360_000, "rate_pct": 0, "down_payment_pct": 0}).json()
    assert d["data"]["monthly"]["principal_interest"] == pytest.approx(1000) and d["data"]["burden_pct"] is None
    assert d["attribution"] == [] and d["data"]["seed"] is None
    assert api.get(API, params={"price": 300_000}).status_code == 422  # no rate is ever assumed
    assert api.get(API, params={"rate_pct": 6}).json()["error"]["code"] == "invalid_request"
    assert api.get(API, params={"rate_pct": 6, "price": 1, "geo_type": "county"}).status_code == 422
    assert api.get(API, params={"rate_pct": 6, "geo_type": "county", "geo_id": "48301"}).json()["error"]["code"] == "no_data"
    assert api.get(API, params={"rate_pct": 99, "price": 1}).status_code == 422
