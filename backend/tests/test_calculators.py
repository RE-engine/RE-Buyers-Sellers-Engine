"""Deterministic calculators: hand-checkable arithmetic and refusal to assume anything."""
import pytest
from fastapi.testclient import TestClient

from backend.app.analytics.calculators import remaining_balance, rent_vs_buy, seller_net_proceeds
from backend.app.analytics.scenarios import ScenarioError, monthly_payment
from backend.app.main import create_app


def test_remaining_balance():
    assert remaining_balance(120_000, 0, 10, 60) == pytest.approx(60_000)
    pay = monthly_payment(200_000, 6, 30)
    # After one month: balance grows by a month's interest and falls by the payment.
    assert remaining_balance(200_000, 6, 30, 1) == pytest.approx(200_000 * 1.005 - pay)
    assert remaining_balance(200_000, 6, 30, 360) == pytest.approx(0, abs=1e-6)


def test_rent_vs_buy_zero_rate_case_by_hand():
    # 100k, all cash (100% down), no costs, flat prices; rent 500 a month, investments earn nothing.
    r = rent_vs_buy(price=100_000, down_payment_pct=100, rate_pct=0, term_years=30, horizon_years=2, monthly_rent=500,
                    appreciation_pct=0, rent_growth_pct=0, investment_return_pct=0)
    # Owner spends 0 a year, so invests the 6,000 of rent saved each year; the renter keeps 100k and pays rent.
    assert [y["owner_net_worth"] for y in r["years"]] == pytest.approx([106_000, 112_000])
    assert [y["renter_net_worth"] for y in r["years"]] == pytest.approx([100_000, 100_000])
    assert r["break_even_year"] == 1 and "mortgage interest and property tax deductions" in r["excluded"]


def test_rent_vs_buy_selling_costs_delay_break_even():
    kw = dict(price=100_000, down_payment_pct=100, rate_pct=0, term_years=30, horizon_years=3, monthly_rent=500,
              appreciation_pct=0, rent_growth_pct=0, investment_return_pct=0)
    r = rent_vs_buy(**kw, sell_cost_pct=10)  # owner nets 90k + 6k a year: below the renter's 100k until year 2
    assert r["break_even_year"] == 2


def test_seller_net_proceeds():
    r = seller_net_proceeds(sale_price=400_000, loan_payoff=250_000, commission_pct=5, closing_costs=3_000, transfer_tax_pct=0.5)
    assert r["deductions"]["commission"] == 20_000 and r["deductions"]["transfer_tax"] == 2_000
    assert r["net_proceeds"] == 125_000 and r["net_share_of_price_pct"] == pytest.approx(31.25)
    with pytest.raises(ScenarioError):
        seller_net_proceeds(sale_price=-1)


def test_routes_require_every_market_assumption(tmp_path):
    c = TestClient(create_app(tmp_path))  # no snapshot needed: calculators read no data
    base = {"price": 300000, "monthly_rent": 2000, "rate_pct": 6.5, "horizon_years": 7}
    assert c.get("/api/v1/calculators/rent-vs-buy", params=base).status_code == 422  # appreciation etc. are never defaulted
    r = c.get("/api/v1/calculators/rent-vs-buy", params=base | {"appreciation_pct": 3, "rent_growth_pct": 3, "investment_return_pct": 5})
    assert r.status_code == 200 and r.json()["assumptions"]["appreciation_pct"] == 3 and len(r.json()["data"]["years"]) == 7
    r = c.get("/api/v1/calculators/seller-proceeds", params={"sale_price": 400000, "commission_pct": 5})
    assert r.json()["data"]["net_proceeds"] == 380_000 and r.json()["kind"] == "calculator"
