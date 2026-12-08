"""Assumption-driven Scenario Analysis suite across 7 macroeconomic, expansion, and policy drivers (Section H).

Every calculation here is deterministic sensitivity arithmetic with explicit user assumptions and uncertainty bands.
Nothing is a statistically validated forecast or investment recommendation.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.app.analytics.scenarios import ScenarioError, mortgage

SCENARIO_DRIVERS = (
    "corporate_expansion",
    "employment_shock",
    "mortgage_rate",
    "population_migration",
    "housing_supply",
    "infrastructure_investment",
    "school_boundary_change",
)


@dataclass(frozen=True)
class ScenarioOutput:
    driver: str
    kind: str
    is_forecast: bool
    assumptions: dict[str, Any]
    base_impact: dict[str, float]
    uncertainty_band: dict[str, tuple[float, float]]
    sensitivity_grid: list[dict[str, float]]
    caveats: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "driver": self.driver,
            "kind": self.kind,
            "is_forecast": self.is_forecast,
            "assumptions": self.assumptions,
            "base_impact": self.base_impact,
            "uncertainty_band": {k: [round(lo, 4), round(hi, 4)] for k, (lo, hi) in self.uncertainty_band.items()},
            "sensitivity_grid": self.sensitivity_grid,
            "caveats": self.caveats,
        }


def _check_finite(name: str, val: float, lo: float, hi: float) -> float:
    if not isinstance(val, (int, float)) or not lo <= float(val) <= hi:
        raise ScenarioError(f"{name} must be between {lo:g} and {hi:g}")
    return float(val)


def evaluate_scenario(driver: str, params: dict[str, Any]) -> ScenarioOutput:
    """Evaluate one of 7 assumption-driven market sensitivity scenarios with explicit uncertainty ranges."""
    if driver not in SCENARIO_DRIVERS:
        raise ScenarioError(f"Unsupported scenario driver: {driver!r}")

    if driver == "mortgage_rate":
        price = _check_finite("price", params.get("price", 400000), 1000, 1e8)
        income = _check_finite("income", params.get("income", 95000), 1000, 1e8)
        rate = _check_finite("rate_pct", params.get("rate_pct", 6.5), 0.5, 25.0)
        shock_bps = _check_finite("rate_shock_bps", params.get("rate_shock_bps", 100), -500, 500)
        base = mortgage(price, income, 20.0, rate, 30)
        shocked = mortgage(price, income, 20.0, max(0.0, rate + shock_bps / 100.0), 30)
        delta_payment = shocked["monthly"]["total"] - base["monthly"]["total"]
        grid = [
            {"rate_pct": round(max(0.5, rate + d), 2), "burden_pct": round(mortgage(price, income, 20.0, max(0.5, rate + d), 30)["burden_pct"], 2)}
            for d in (-1.5, -0.75, 0.0, 0.75, 1.5)
        ]
        return ScenarioOutput(
            driver=driver, kind="assumption_driven_scenario", is_forecast=False,
            assumptions={"price": price, "income": income, "rate_pct": rate, "rate_shock_bps": shock_bps},
            base_impact={"monthly_pi_delta_usd": round(delta_payment, 2), "burden_delta_pp": round(shocked["burden_pct"] - base["burden_pct"], 2)},
            uncertainty_band={"burden_delta_pp": (shocked["burden_pct"] - base["burden_pct"] - 0.5, shocked["burden_pct"] - base["burden_pct"] + 0.5)},
            sensitivity_grid=grid,
            caveats=["Principal-and-interest arithmetic only; assumes fixed income and excludes taxes/insurance/PMI."],
        )

    if driver in ("corporate_expansion", "employment_shock"):
        local_jobs = _check_finite("local_employment", params.get("local_employment", 120000), 500, 5e7)
        direct_jobs = _check_finite("direct_jobs_delta", params.get("direct_jobs_delta", 2500 if driver == "corporate_expansion" else -3000), -5e5, 5e5)
        mult = _check_finite("indirect_multiplier", params.get("indirect_multiplier", 1.35), 1.0, 3.0)
        elast = _check_finite("price_to_job_elasticity", params.get("price_to_job_elasticity", 0.65), 0.0, 2.5)
        total_job_pct = 100.0 * (direct_jobs * mult) / local_jobs
        price_pct = total_job_pct * elast
        grid = [
            {"multiplier": round(m, 2), "total_jobs_pct": round(100.0 * (direct_jobs * m) / local_jobs, 3),
             "assumed_hpi_impact_pct": round(100.0 * (direct_jobs * m) / local_jobs * elast, 3)}
            for m in (1.0, mult, min(3.0, mult * 1.25))
        ]
        return ScenarioOutput(
            driver=driver, kind="assumption_driven_scenario", is_forecast=False,
            assumptions={"local_employment": local_jobs, "direct_jobs_delta": direct_jobs, "indirect_multiplier": mult, "price_to_job_elasticity": elast},
            base_impact={"total_employment_pct": round(total_job_pct, 3), "assumed_housing_demand_shift_pct": round(price_pct, 3)},
            uncertainty_band={"assumed_housing_demand_shift_pct": (min(price_pct * 0.5, price_pct * 1.5), max(price_pct * 0.5, price_pct * 1.5))},
            sensitivity_grid=grid,
            caveats=["Stated multiplier arithmetic; corporate announcements often delay, scale down, or cancel before jobs materialize."],
        )

    if driver == "population_migration":
        households = _check_finite("households", params.get("households", 250000), 100, 5e7)
        net_inflow_hhs = _check_finite("net_inflow_households", params.get("net_inflow_households", 5000), -5e5, 5e5)
        supply_response = _check_finite("new_units_added", params.get("new_units_added", 2500), 0, 5e5)
        excess_pct = 100.0 * (net_inflow_hhs - supply_response) / households
        rent_shift = excess_pct * 0.9
        return ScenarioOutput(
            driver=driver, kind="assumption_driven_scenario", is_forecast=False,
            assumptions={"households": households, "net_inflow_households": net_inflow_hhs, "new_units_added": supply_response},
            base_impact={"unabsorbed_household_pressure_pct": round(excess_pct, 3), "assumed_rent_pressure_pct": round(rent_shift, 3)},
            uncertainty_band={"assumed_rent_pressure_pct": (min(rent_shift * 0.6, rent_shift * 1.4), max(rent_shift * 0.6, rent_shift * 1.4))},
            sensitivity_grid=[
                {"new_units_added": round(s), "unabsorbed_pct": round(100.0 * (net_inflow_hhs - s) / households, 3)}
                for s in (0, supply_response, max(supply_response * 1.5, net_inflow_hhs))
            ],
            caveats=["Assumes constant household formation and excludes existing vacant stock absorption."],
        )

    if driver == "housing_supply":
        units = _check_finite("housing_stock", params.get("housing_stock", 300000), 500, 5e7)
        baseline_permits = _check_finite("baseline_annual_permits", params.get("baseline_annual_permits", 6000), 10, 5e5)
        shock_pct = _check_finite("permit_shock_pct", params.get("permit_shock_pct", -30.0), -90.0, 200.0)
        unit_delta = baseline_permits * (shock_pct / 100.0)
        stock_pct = 100.0 * unit_delta / units
        return ScenarioOutput(
            driver=driver, kind="assumption_driven_scenario", is_forecast=False,
            assumptions={"housing_stock": units, "baseline_annual_permits": baseline_permits, "permit_shock_pct": shock_pct},
            base_impact={"annual_unit_delta": round(unit_delta, 1), "stock_growth_delta_pp": round(stock_pct, 3)},
            uncertainty_band={"stock_growth_delta_pp": (min(stock_pct * 0.8, stock_pct * 1.2), max(stock_pct * 0.8, stock_pct * 1.2))},
            sensitivity_grid=[
                {"permit_shock_pct": p, "annual_unit_delta": round(baseline_permits * p / 100.0, 1)}
                for p in (-50.0, -25.0, 0.0, 25.0, 50.0)
            ],
            caveats=["Permits are not completions; average 12–24 month lag and abandonment vary by market."],
        )

    if driver == "infrastructure_investment":
        commute_min = _check_finite("commute_time_saved_min", params.get("commute_time_saved_min", 12.0), 0.0, 60.0)
        value_per_min_pct = _check_finite("value_per_minute_pct", params.get("value_per_minute_pct", 0.25), 0.0, 1.5)
        base_pct = commute_min * value_per_min_pct
        return ScenarioOutput(
            driver=driver, kind="assumption_driven_scenario", is_forecast=False,
            assumptions={"commute_time_saved_min": commute_min, "value_per_minute_pct": value_per_min_pct},
            base_impact={"assumed_accessibility_shift_pct": round(base_pct, 3)},
            uncertainty_band={"assumed_accessibility_shift_pct": (round(base_pct * 0.4, 3), round(base_pct * 1.6, 3))},
            sensitivity_grid=[{"commute_min": m, "accessibility_pct": round(m * value_per_min_pct, 3)} for m in (5, 10, 15, 25)],
            caveats=["Accessibility capitalization varies by corridor and tax incidence; descriptive sensitivity only."],
        )

    # school_boundary_change
    affected_share = _check_finite("affected_housing_share_pct", params.get("affected_housing_share_pct", 15.0), 0.0, 100.0)
    turnover_delta_pp = _check_finite("assumed_turnover_shift_pp", params.get("assumed_turnover_shift_pp", 0.8), -5.0, 5.0)
    return ScenarioOutput(
        driver=driver, kind="assumption_driven_scenario", is_forecast=False,
        assumptions={"affected_housing_share_pct": affected_share, "assumed_turnover_shift_pp": turnover_delta_pp},
        base_impact={"district_weighted_turnover_delta_pp": round(turnover_delta_pp * affected_share / 100.0, 4)},
        uncertainty_band={"district_weighted_turnover_delta_pp": (
            round(turnover_delta_pp * affected_share / 100.0 * 0.5, 4),
            round(turnover_delta_pp * affected_share / 100.0 * 1.5, 4),
        )},
        sensitivity_grid=[{"affected_share_pct": s, "weighted_shift_pp": round(turnover_delta_pp * s / 100.0, 4)} for s in (5.0, 15.0, 30.0, 50.0)],
        caveats=["Pure mobility/turnover sensitivity; school quality premiums remain excluded under Owner Decision D3."],
    )
