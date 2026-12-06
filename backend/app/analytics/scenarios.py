"""Mortgage payment and cost-burden arithmetic (Task 10 scenarios).

This is sensitivity arithmetic on stated inputs. It is not a forecast, carries no validation evidence and makes no
claim about what any household will pay or afford. Costs not supplied are listed as excluded, never assumed.
"""
import math

MAX_RATE_PCT = 30.0
TERMS = range(1, 41)
BURDEN_THRESHOLD_PCT = 30.0  # HUD cost-burden convention: housing costs above 30% of gross income
ALWAYS_EXCLUDED = ["mortgage insurance (PMI/MIP)", "maintenance and repairs", "utilities", "closing costs"]


class ScenarioError(ValueError):
    pass


def _num(name: str, v: float, lo: float, hi: float) -> float:
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ScenarioError(f"{name} must be a number from {lo:g} to {hi:g}")
    return float(v)


def monthly_payment(principal: float, annual_rate_pct: float, term_years: int) -> float:
    """Level principal-and-interest payment; a zero rate gives principal / months."""
    principal = _num("principal", principal, 0, 1e12)
    rate = _num("rate_pct", annual_rate_pct, 0, MAX_RATE_PCT)
    if term_years not in TERMS:
        raise ScenarioError("term_years must be a whole number from 1 to 40")
    n, r = term_years * 12, rate / 1200
    return principal / n if r == 0 else principal * r / (1 - (1 + r) ** -n)


def mortgage(price: float, income: float | None, down_payment_pct: float, rate_pct: float, term_years: int,
             tax_rate_pct: float | None = None, insurance_annual: float | None = None, hoa_monthly: float | None = None) -> dict:
    price = _num("price", price, 1, 1e10)
    down = _num("down_payment_pct", down_payment_pct, 0, 100)
    if income is not None:
        income = _num("income", income, 0, 1e10)
    loan = price * (1 - down / 100)
    pi = monthly_payment(loan, rate_pct, term_years)
    parts = {
        "principal_interest": pi,
        "property_tax": None if tax_rate_pct is None else price * _num("tax_rate_pct", tax_rate_pct, 0, 10) / 100 / 12,
        "insurance": None if insurance_annual is None else _num("insurance_annual", insurance_annual, 0, 1e7) / 12,
        "hoa": None if hoa_monthly is None else _num("hoa_monthly", hoa_monthly, 0, 1e6),
    }
    total = sum(v for v in parts.values() if v is not None)
    excluded = [{"property_tax": "property tax", "insurance": "homeowners insurance", "hoa": "HOA or condo fees"}[k]
                for k, v in parts.items() if v is None] + ALWAYS_EXCLUDED
    return {
        "loan_amount": loan,
        "monthly": {**parts, "total": total},
        "burden_pct": None if not income else 100 * 12 * total / income,
        "burden_threshold_pct": BURDEN_THRESHOLD_PCT,
        "cost_burdened": None if not income else 100 * 12 * total / income > BURDEN_THRESHOLD_PCT,
        "price_at_threshold": None if not income else price_at_burden(income, down, rate_pct, term_years, tax_rate_pct,
                                                                      insurance_annual, hoa_monthly),
        "excluded_costs": excluded,
    }


def price_at_burden(income: float, down_payment_pct: float, rate_pct: float, term_years: int, tax_rate_pct: float | None,
                    insurance_annual: float | None, hoa_monthly: float | None, burden_pct: float = BURDEN_THRESHOLD_PCT) -> float:
    """Highest price whose included monthly costs equal burden_pct of income (0 if fixed costs already exceed it)."""
    budget = income * burden_pct / 100 / 12 - (insurance_annual or 0) / 12 - (hoa_monthly or 0)
    per_dollar = monthly_payment(1.0, rate_pct, term_years) * (1 - down_payment_pct / 100) + (tax_rate_pct or 0) / 100 / 12
    return max(0.0, budget / per_dollar) if per_dollar > 0 else math.inf


def sensitivity(price: float, income: float, down_payment_pct: float, rate_pct: float, term_years: int, **costs) -> dict:
    """Burden on a grid of rates (±1 and ±2 points, floored at 0) and prices (±10%)."""
    rates = sorted({max(0.0, min(MAX_RATE_PCT, rate_pct + d)) for d in (-2, -1, 0, 1, 2)})
    scales = [0.9, 1.0, 1.1]
    grid = [[mortgage(price * s, income, down_payment_pct, r, term_years, **costs)["burden_pct"] for r in rates] for s in scales]
    return {"rates_pct": rates, "price_scales": scales, "burden_pct": grid}
