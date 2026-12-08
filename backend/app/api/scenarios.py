"""GET /api/v1/scenarios/mortgage: payment and cost-burden arithmetic, optionally seeded from a market's ACS medians."""
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.analytics.scenarios import ScenarioError, mortgage, sensitivity
from backend.app.api.v1 import GEO_TYPES, ApiError, AsOf, Snap, as_of_clause, attributions, check_geo, rows
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1", tags=["scenarios"])

SEED = ("acs_median_home_value", "acs_median_household_income")
NOTES = [
    "Arithmetic sensitivity on the inputs shown, not a forecast: it has no validation evidence and does not predict what any household pays.",
    "Costs that were not supplied are excluded, not assumed; they are listed as excluded.",
    "Cost burden uses the HUD convention: housing costs above 30% of gross household income.",
]
SEED_NOTES = [
    "ACS median home value is owners' own estimate of their home's value, not a sale price.",
    "ACS median household income covers all households, renters included; the pairing describes a median-income household and a median-valued home, not an actual buyer.",
    "The input range recomputes the burden at the 90% margin-of-error endpoints of both medians. It shows input uncertainty only; it is not a confidence interval.",
]


def _seed(snap, geo_type: str, geo_id: str, as_of) -> dict | None:
    """Both medians from one release and geography vintage: the latest period, current vintage first, ACS 1-year on ties."""
    clause, params = as_of_clause(as_of)
    obs = rows(snap.cursor(), f"""
        SELECT o.metric_code, o.value, o.moe, o.release_id, o.product, o.period_label, o.period_end, o.geo_vintage,
               o.available_from, o.quality_flags
        FROM observations o
        WHERE o.geo_type = ? AND o.geo_id = ? AND o.metric_code IN (?, ?) AND o.category = '' AND o.value IS NOT NULL {clause}""",
        [geo_type, geo_id, *SEED, *params])
    groups: dict[tuple, dict] = {}
    for o in obs:
        groups.setdefault((o["release_id"], o["geo_vintage"]), {})[o["metric_code"]] = o
    full = [(k, g) for k, g in groups.items() if set(g) == set(SEED)]
    if not full:
        return None
    (_, gv), g = max(full, key=lambda kg: (kg[1][SEED[0]]["period_end"], not kg[0][1].startswith("unverified"), kg[0][1],
                                           kg[1][SEED[0]]["product"] == "acs1"))
    return {"price": g[SEED[0]], "income": g[SEED[1]], "geo_vintage": gv}


@router.get("/scenarios/mortgage")
def mortgage_scenario(
    snap: Snap,
    rate_pct: Annotated[float, Query(ge=0, le=30, description="Annual interest rate in percent; required, no default rate is assumed")],
    down_payment_pct: Annotated[float, Query(ge=0, le=100)] = 20,
    term_years: Annotated[int, Query(ge=1, le=40)] = 30,
    price: Annotated[float | None, Query(gt=0, le=1e10)] = None,
    income: Annotated[float | None, Query(ge=0, le=1e10)] = None,
    tax_rate_pct: Annotated[float | None, Query(ge=0, le=10)] = None,
    insurance_annual: Annotated[float | None, Query(ge=0, le=1e7)] = None,
    hoa_monthly: Annotated[float | None, Query(ge=0, le=1e6)] = None,
    geo_type: GEO_TYPES | None = None,
    geo_id: str | None = None,
    as_of: AsOf = None,
):
    """Monthly payment, cost burden, the price at a 30% burden and a rate/price sensitivity grid."""
    seed = None
    if geo_type or geo_id:
        if not (geo_type and geo_id):
            raise ApiError(422, "invalid_request", "geo_type and geo_id go together")
        geo_id = check_geo(geo_type, geo_id)
        seed = _seed(snap, geo_type, geo_id, as_of)
        if seed is None and (price is None or income is None):
            raise ApiError(404, "no_data", f"no ACS median home value and household income from one release for {geo_type} {geo_id}")
    if price is None and seed is None:
        raise ApiError(422, "invalid_request", "give price, or a geography to use its ACS median home value")
    p = price if price is not None else seed["price"]["value"]
    inc = income if income is not None else (seed["income"]["value"] if seed else None)
    costs = {"tax_rate_pct": tax_rate_pct, "insurance_annual": insurance_annual, "hoa_monthly": hoa_monthly}
    try:
        result = mortgage(p, inc, down_payment_pct, rate_pct, term_years, **costs)
        grid = sensitivity(p, inc, down_payment_pct, rate_pct, term_years, **costs) if inc else None
        input_range = None
        if seed and price is None and income is None and seed["price"]["moe"] is not None and seed["income"]["moe"] is not None:
            pv, pm, iv, im = seed["price"]["value"], seed["price"]["moe"], seed["income"]["value"], seed["income"]["moe"]
            lo = mortgage(max(1.0, pv - pm), iv + im, down_payment_pct, rate_pct, term_years, **costs)["burden_pct"]
            hi = mortgage(pv + pm, iv - im, down_payment_pct, rate_pct, term_years, **costs)["burden_pct"] if iv - im > 0 else None
            input_range = {"low": lo, "high": hi}
    except ScenarioError as e:
        raise ApiError(422, "invalid_request", str(e)) from None
    inputs = {"price": p, "income": inc, "down_payment_pct": down_payment_pct, "rate_pct": rate_pct, "term_years": term_years, **costs,
              "price_source": "user" if price is not None else "acs_median_home_value",
              "income_source": "user" if income is not None else ("acs_median_household_income" if inc is not None else None)}
    data = {"observation_type": "scenario_arithmetic", "inputs": inputs, **result, "sensitivity": grid, "input_range": input_range,
            "seed": seed}
    used_seed = seed is not None and (price is None or income is None)
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(["acs"] if used_seed else []),
                    data=data, notes=NOTES + (SEED_NOTES if used_seed else []))


# Calculators: arithmetic on the user's own assumptions only. They read no data, so they answer without a snapshot.
CALC_NOTES = ["Arithmetic on the assumptions you entered, all echoed in `assumptions`; nothing is taken from data or "
              "assumed for you. It is not a forecast, an appraisal or financial advice.",
              "Items listed in `excluded` are not modelled."]
Pct = Annotated[float, Query(ge=-50, le=50)]


def _calc(fn, assumptions: dict) -> dict:
    try:
        return {"kind": "calculator", "assumptions": assumptions, "data": fn(**assumptions), "notes": CALC_NOTES}
    except ScenarioError as e:
        raise ApiError(422, "invalid_request", str(e)) from None


@router.get("/calculators/rent-vs-buy")
def rent_vs_buy_calculator(
    price: Annotated[float, Query(gt=0, le=1e10)], monthly_rent: Annotated[float, Query(ge=0, le=1e7)],
    rate_pct: Annotated[float, Query(ge=0, le=30)], appreciation_pct: Pct, rent_growth_pct: Pct, investment_return_pct: Pct,
    horizon_years: Annotated[int, Query(ge=1, le=40)], down_payment_pct: Annotated[float, Query(ge=0, le=100)] = 20,
    term_years: Annotated[int, Query(ge=1, le=40)] = 30, property_tax_rate_pct: Annotated[float, Query(ge=0, le=10)] = 0,
    insurance_annual: Annotated[float, Query(ge=0, le=1e7)] = 0, maintenance_pct: Annotated[float, Query(ge=0, le=10)] = 0,
    hoa_monthly: Annotated[float, Query(ge=0, le=1e6)] = 0, buy_closing_pct: Annotated[float, Query(ge=0, le=20)] = 0,
    sell_cost_pct: Annotated[float, Query(ge=0, le=20)] = 0,
):
    """Buying against renting over a horizon: year-by-year net worth and the break-even year. Rates of appreciation,
    rent growth and investment return are required: the engine never supplies them."""
    from backend.app.analytics.calculators import rent_vs_buy
    return _calc(rent_vs_buy, dict(price=price, monthly_rent=monthly_rent, rate_pct=rate_pct, appreciation_pct=appreciation_pct,
                                   rent_growth_pct=rent_growth_pct, investment_return_pct=investment_return_pct,
                                   horizon_years=horizon_years, down_payment_pct=down_payment_pct, term_years=term_years,
                                   property_tax_rate_pct=property_tax_rate_pct, insurance_annual=insurance_annual,
                                   maintenance_pct=maintenance_pct, hoa_monthly=hoa_monthly, buy_closing_pct=buy_closing_pct,
                                   sell_cost_pct=sell_cost_pct))


@router.get("/calculators/seller-proceeds")
def seller_proceeds_calculator(
    sale_price: Annotated[float, Query(gt=0, le=1e10)], loan_payoff: Annotated[float, Query(ge=0, le=1e10)] = 0,
    commission_pct: Annotated[float, Query(ge=0, le=20)] = 0, closing_costs: Annotated[float, Query(ge=0, le=1e9)] = 0,
    transfer_tax_pct: Annotated[float, Query(ge=0, le=10)] = 0, concessions: Annotated[float, Query(ge=0, le=1e9)] = 0,
    other_liens: Annotated[float, Query(ge=0, le=1e10)] = 0,
):
    """A seller's net proceeds before income tax. Commission and costs are the user's; zero when not given."""
    from backend.app.analytics.calculators import seller_net_proceeds
    return _calc(seller_net_proceeds, dict(sale_price=sale_price, loan_payoff=loan_payoff, commission_pct=commission_pct,
                                           closing_costs=closing_costs, transfer_tax_pct=transfer_tax_pct, concessions=concessions,
                                           other_liens=other_liens))
