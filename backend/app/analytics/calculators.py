"""Deterministic housing calculators on user-stated assumptions (docs/specs/calculators.md).

Every input is the user's: no appreciation, rent growth, return, rate or cost is defaulted or taken from data, and no
property-specific value is ever filled in. Results are arithmetic on those assumptions, not forecasts or advice.
Income taxes, deductions and mortgage insurance are not modelled and are listed as excluded.
"""
from backend.app.analytics.scenarios import ScenarioError, _num, monthly_payment

RENT_VS_BUY_EXCLUDED = ["income tax on investment gains or home sale", "mortgage interest and property tax deductions",
                        "mortgage insurance (PMI/MIP)", "renter's insurance", "moving costs"]


def remaining_balance(principal: float, rate_pct: float, term_years: int, months_paid: int) -> float:
    n, r = term_years * 12, rate_pct / 1200
    k = min(months_paid, n)
    if r == 0:
        return principal * (1 - k / n)
    pay = monthly_payment(principal, rate_pct, term_years)
    return max(0.0, principal * (1 + r) ** k - pay * ((1 + r) ** k - 1) / r)


def rent_vs_buy(*, price: float, down_payment_pct: float, rate_pct: float, term_years: int, horizon_years: int,
                monthly_rent: float, appreciation_pct: float, rent_growth_pct: float, investment_return_pct: float,
                property_tax_rate_pct: float = 0.0, insurance_annual: float = 0.0, maintenance_pct: float = 0.0,
                hoa_monthly: float = 0.0, buy_closing_pct: float = 0.0, sell_cost_pct: float = 0.0) -> dict:
    """Net worth of buying against renting over the horizon, year by year. Whichever side spends less in a year invests
    the difference at investment_return_pct; the renter invests the buyer's upfront cash at the start."""
    price = _num("price", price, 1, 1e10)
    dp = _num("down_payment_pct", down_payment_pct, 0, 100)
    if horizon_years not in range(1, 41):
        raise ScenarioError("horizon_years must be a whole number from 1 to 40")
    rent = _num("monthly_rent", monthly_rent, 0, 1e7)
    g_home, g_rent, g_inv = (_num(n, v, -50, 50) / 100 for n, v in
                             (("appreciation_pct", appreciation_pct), ("rent_growth_pct", rent_growth_pct),
                              ("investment_return_pct", investment_return_pct)))
    tax = _num("property_tax_rate_pct", property_tax_rate_pct, 0, 10) / 100
    ins, hoa = _num("insurance_annual", insurance_annual, 0, 1e7), _num("hoa_monthly", hoa_monthly, 0, 1e6)
    maint = _num("maintenance_pct", maintenance_pct, 0, 10) / 100
    close_b, close_s = _num("buy_closing_pct", buy_closing_pct, 0, 20) / 100, _num("sell_cost_pct", sell_cost_pct, 0, 20) / 100
    loan = price * (1 - dp / 100)
    pay = monthly_payment(loan, rate_pct, term_years)
    upfront = price * dp / 100 + price * close_b
    value, rent_y, owner_inv, renter_inv = price, rent * 12, 0.0, upfront
    years, break_even = [], None
    for y in range(1, horizon_years + 1):
        mortgage_paid = pay * 12 * (y <= term_years)
        own_cost = mortgage_paid + value * (tax + maint) + ins + hoa * 12
        diff = own_cost - rent_y
        owner_inv = owner_inv * (1 + g_inv) + max(0.0, -diff)
        renter_inv = renter_inv * (1 + g_inv) + max(0.0, diff)
        value *= 1 + g_home
        balance = remaining_balance(loan, rate_pct, term_years, 12 * y)
        owner = value * (1 - close_s) - balance + owner_inv
        years.append({"year": y, "home_value": value, "loan_balance": balance, "owner_cost": own_cost, "rent": rent_y,
                      "owner_net_worth": owner, "renter_net_worth": renter_inv, "buy_minus_rent": owner - renter_inv})
        if break_even is None and owner >= renter_inv:
            break_even = y
        rent_y *= 1 + g_rent
    return {"monthly_principal_interest": pay, "loan_amount": loan, "upfront_cash": upfront, "years": years,
            "break_even_year": break_even, "final": years[-1], "excluded": RENT_VS_BUY_EXCLUDED}


def seller_net_proceeds(*, sale_price: float, loan_payoff: float = 0.0, commission_pct: float = 0.0, closing_costs: float = 0.0,
                        transfer_tax_pct: float = 0.0, concessions: float = 0.0, other_liens: float = 0.0) -> dict:
    """What a seller keeps before income tax: price less payoff, commission, transfer tax, closing costs and concessions."""
    p = _num("sale_price", sale_price, 1, 1e10)
    items = {"loan_payoff": _num("loan_payoff", loan_payoff, 0, 1e10),
             "commission": p * _num("commission_pct", commission_pct, 0, 20) / 100,
             "transfer_tax": p * _num("transfer_tax_pct", transfer_tax_pct, 0, 10) / 100,
             "closing_costs": _num("closing_costs", closing_costs, 0, 1e9),
             "concessions": _num("concessions", concessions, 0, 1e9),
             "other_liens": _num("other_liens", other_liens, 0, 1e10)}
    net = p - sum(items.values())
    return {"sale_price": p, "deductions": items, "total_deductions": p - net, "net_proceeds": net,
            "net_share_of_price_pct": 100 * net / p, "excluded": ["capital gains or other income tax", "prorated property taxes and dues",
                                                                     "repairs agreed after inspection"]}
