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
