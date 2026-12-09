"""Market indices: transparent composites of percentile-ranked public-data components (experimental).

Each index is the mean of its components' percentile ranks among geographies of the same type (0-100, oriented so
that 100 means more of what the index names). Every component comes from one release and one period for all
geographies, respects the strict `available_from` as-of rule, and is returned with its raw value, so a score can
always be traced to the published numbers. Nothing here is a forecast, a valuation or advice; the scores rank
geographies against each other at one point in time. Weights are equal by design (no fitted or tuned weights), so
there is nothing to overfit. Status: proposed, pending the owner's scoring policy (owner decision 13).

Rules:
- Metros use the July 2023 delineation (geo_vintage cbsa2023) and counties the census vintage, so every component
  of a metro refers to the same territory.
- ACS components use one product per geography type (county: 5-year, which covers every county; metro: 1-year,
  the most recent) and drop estimates with CV > 30% (configs/quality.yaml), counted in `excluded_unreliable`.
- A component with fewer than MIN_GEOS geographies is not used. A geography gets an index score only with at least
  max(2, 60%) of the index's available components; otherwise the score is null with `insufficient_components`.
- Listing components (Realtor.com) take part only when that approval-gated source is in the snapshot.
- Uncertainty is reported as construction sensitivity: the range of the score when each component in turn is left
  out, and the spread of the component ranks. ACS sampling error enters only through the reliability filter.
"""
import math
import statistics
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, timedelta

from backend.app.analytics.scenarios import monthly_payment
from backend.app.services.store import PRODUCT_RANK

INDEX_VERSION = "1"
GEO_VINTAGE = {"county": "census", "metro": "cbsa2023"}
ACS_PRODUCT = {"county": "acs5", "metro": "acs1"}
# Where the 1-year table is published for too few metros (B07001 mover rates: 245 of 393 metros in 2025), the 5-year
# product is used for that component instead.
ACS_PRODUCT_OVERRIDE = {("mover_rate", "metro"): "acs5"}
MIN_GEOS = 30
MAX_CV = 30.0
MIN_SHARE = 0.6
DOWN_PAYMENT_PCT = 20.0
TERM_YEARS = 30


@dataclass
class Component:
    key: str
    values: dict[str, float]
    period: str
    releases: list[str]
    sources: list[str]
    available_from: date | None
    unit: str
    flags: list[str] = field(default_factory=list)
    excluded_unreliable: int = 0


# key -> (label, description of the measure)
COMPONENTS = {
    "population_growth": ("Population growth", "PEP annual population growth rate, latest vintage and year (percent)"),
    "filer_net_migration": ("Net migration (IRS filers)", "IRS SOI net migration rate of individuals on matched returns, latest year (percent)"),
    "pep_domestic_migration": ("Net domestic migration (PEP)", "PEP net domestic migration per 1,000 residents at the start of the year"),
    "pep_international_migration": ("Net international migration (PEP)", "PEP net international migration per 1,000 residents at the start of the year"),
    "employment_growth": ("Employment growth", "QCEW covered jobs, annual average, change on the previous year (percent)"),
    "price_momentum": ("Home price momentum", "FHFA all-transactions index: metros, change over four quarters to the latest quarter; counties, latest annual change (percent)"),
    "vacancy_rate": ("Vacancy rate", "ACS vacant share of housing units (percent)"),
    "permits_per_1000_units": ("New supply", "Units permitted per year over the last three BPS years, per 1,000 existing housing units (ACS)"),
    "price_to_income": ("Price-to-income ratio", "ACS median home value / median household income"),
    "payment_to_income": ("Mortgage payment-to-income", "Principal and interest on the ACS median home value (20% down, 30 years, latest Freddie Mac PMMS 30-year rate) as a percent of ACS median household income"),
    "owner_cost_burden": ("Owner cost burden", "ACS share of owner households paying 30% or more of income on housing (percent)"),
    "unemployment_rate": ("Unemployment rate", "ACS unemployment rate (percent)"),
    "household_vs_unit_growth": ("Household vs housing-unit growth", "ACS household growth minus housing-unit growth (percentage points)"),
    "population_change_per_permit": ("Population added per permitted unit", "PEP three-year population change / BPS units permitted in the three preceding calendar years"),
    "jobs_per_permit": ("Jobs added per permitted unit", "QCEW one-year change in covered jobs / BPS units permitted in the same year"),
    "price_volatility": ("Price volatility", "Standard deviation of FHFA annual price changes: metros, four-quarter log changes over the last 20 quarters; counties, annual changes over the last 10 years"),
    "purchase_turnover": ("Purchase-mortgage turnover", "HMDA first-lien home-purchase originations per 1,000 owner-occupied units (ACS)"),
    "mover_rate": ("Recent mover rate", "ACS share of residents who moved in the past year (percent)"),
    "listing_pending_ratio": ("Pending-to-active listings", "Realtor.com pending / active listings, latest month"),
    "listing_days_on_market": ("Days on market", "Realtor.com median days on market, latest month"),
    "listing_price_reduced_share": ("Price reductions", "Realtor.com share of active listings with a price cut, latest month"),
    "listing_inventory_growth": ("Inventory growth", "Realtor.com active listings, change on the same month a year earlier (percent)"),
}

# index -> [(component, direction)]; direction +1 means a higher component value raises the index.
INDICES = {
    "buyer_demand": {
        "label": "Buyer demand index",
        "question": "Where is demand for housing growing fastest relative to other areas?",
        "components": [("population_growth", 1), ("filer_net_migration", 1), ("employment_growth", 1), ("price_momentum", 1),
                       ("listing_pending_ratio", 1)]},
    "seller_pressure": {
        "label": "Seller pressure index",
        "question": "Where do sellers face the most competition and softest pricing (a higher score leans toward buyers)?",
        "components": [("vacancy_rate", 1), ("permits_per_1000_units", 1), ("price_momentum", -1), ("listing_days_on_market", 1),
                       ("listing_price_reduced_share", 1), ("listing_inventory_growth", 1)]},
    "market_liquidity": {
        "label": "Market liquidity score",
        "question": "Where do homes change hands most readily?",
        "components": [("purchase_turnover", 1), ("mover_rate", 1), ("listing_days_on_market", -1), ("listing_pending_ratio", 1)]},
    "migration_momentum": {
        "label": "Migration intelligence",
        "question": "Where are people moving in, by three separately measured universes?",
        "components": [("filer_net_migration", 1), ("pep_domestic_migration", 1), ("pep_international_migration", 1)]},
    "affordability": {
        "label": "Housing affordability",
        "question": "Where is owning a home most affordable relative to local incomes?",
        "components": [("price_to_income", -1), ("payment_to_income", -1), ("owner_cost_burden", -1)]},
    "supply_demand_imbalance": {
        "label": "Supply-demand imbalance",
        "question": "Where is demand outpacing new housing supply?",
        "components": [("household_vs_unit_growth", 1), ("population_change_per_permit", 1), ("jobs_per_permit", 1), ("vacancy_rate", -1)]},
    "market_risk": {
        "label": "Market risk assessment",
        "question": "Where are prices more exposed to a correction or a weak local economy?",
        "components": [("price_volatility", 1), ("price_to_income", 1), ("unemployment_rate", 1), ("employment_growth", -1),
                       ("permits_per_1000_units", 1)]},
}
# The opportunity ranking combines index scores, not components.
OPPORTUNITY = {"label": "Geographic opportunity ranking",
               "question": "Which areas combine growing demand, tight supply and affordability with lower risk?",
               "parts": [("buyer_demand", 1), ("supply_demand_imbalance", 1), ("affordability", 1), ("market_risk", -1)],
               "min_parts": 3}
ALL_INDICES = (*INDICES, "opportunity")


# ---------- component queries ----------

def _avail(as_of):
    return (" AND available_from IS NOT NULL AND available_from <= ?", [as_of]) if as_of else ("", [])


def _section(cur, metric, geo_type, as_of, product=None, category="", period_end=None, min_geos=None):
    """Latest (release, period) of `metric` with at least min_geos values, or the given period. Returns
    (meta, {geo_id: (value, moe, flags)})."""
    extra, params = _avail(as_of)
    if product:
        extra += " AND product = ?"
        params.append(product)
    base = [metric, geo_type, GEO_VINTAGE[geo_type], category]
    where = "metric_code = ? AND geo_type = ? AND geo_vintage = ? AND category = ? AND value IS NOT NULL"
    if period_end is not None:
        where += " AND period_end = ?"
        base.append(period_end)
    pick = cur.execute(f"""SELECT release_id, period_end, any_value(period_label), max(available_from), any_value(source_id), any_value(unit)
                           FROM observations_by_metric WHERE {where}{extra} GROUP BY 1, 2 HAVING count(*) >= ?
                           ORDER BY period_end DESC, max(available_from) DESC NULLS LAST, min({PRODUCT_RANK}), release_id DESC LIMIT 1""",
                       base + params + [MIN_GEOS if min_geos is None else min_geos]).fetchone()
    if pick is None:
        return None, {}
    rel, pend, label, avail, src, unit = pick
    vals = cur.execute(f"""SELECT geo_id, value, moe, quality_flags FROM observations_by_metric WHERE {where}{extra}
                           AND release_id = ? AND period_end = ?""", base + params + [rel, pend]).fetchall()
    meta = {"release_id": rel, "period_end": pend, "period_label": label, "available_from": avail, "source_id": src, "unit": unit}
    return meta, {g: (v, m, f or []) for g, v, m, f in vals}


def _acs(cur, metric, geo_type, as_of, key, unit=None):
    meta, vals = _section(cur, metric, geo_type, as_of, product=ACS_PRODUCT_OVERRIDE.get((key, geo_type), ACS_PRODUCT[geo_type]))
    if meta is None:
        return None
    keep, dropped = {}, 0
    for g, (v, moe, _) in vals.items():
        cv = None if moe is None or v == 0 else moe / 1.645 / abs(v) * 100
        if cv is not None and cv > MAX_CV:
            dropped += 1
            continue
        keep[g] = v
    return Component(key, keep, meta["period_label"], [meta["release_id"]], ["acs"], meta["available_from"], unit or meta["unit"],
                     excluded_unreliable=dropped)


def _simple(cur, metric, geo_type, as_of, key, flags=()):
    meta, vals = _section(cur, metric, geo_type, as_of)
    if meta is None:
        return None
    return Component(key, {g: v for g, (v, _, _) in vals.items()}, meta["period_label"], [meta["release_id"]], [meta["source_id"]],
                     meta["available_from"], meta["unit"], list(flags))


def _annual_pair(cur, metric, geo_type, as_of):
    """Latest annual section and the one a year earlier (each its own release for QCEW and BPS)."""
    m1, v1 = _section(cur, metric, geo_type, as_of)
    if m1 is None:
        return None
    m0, v0 = _section(cur, metric, geo_type, as_of, period_end=date(m1["period_end"].year - 1, 12, 31))
    return (m1, v1, m0, v0) if m0 else None


def _employment_growth(cur, geo_type, as_of):
    p = _annual_pair(cur, "qcew_employment", geo_type, as_of)
    if p is None:
        return None
    m1, v1, m0, v0 = p
    vals = {g: 100 * (v1[g][0] / v0[g][0] - 1) for g in v1.keys() & v0.keys() if v0[g][0]}
    return Component("employment_growth", vals, f"{m0['period_label']}-{m1['period_label']}", [m0["release_id"], m1["release_id"]],
                     ["bls_qcew"], max(m1["available_from"], m0["available_from"]), "percent", ["place_of_work"])


def _permits(cur, geo_type, as_of, years=3, last_year=None):
    """{geo: units summed over `years` consecutive BPS years ending at last_year (or the latest available)}."""
    m, v = _section(cur, "bps_units_total", geo_type, as_of, period_end=date(last_year, 12, 31) if last_year else None)
    if m is None:
        return None
    end = m["period_end"].year
    total, metas = {g: x[0] for g, x in v.items()}, [m]
    for y in range(end - 1, end - years, -1):
        my, vy = _section(cur, "bps_units_total", geo_type, as_of, period_end=date(y, 12, 31))
        if my is None:
            return None
        metas.append(my)
        total = {g: t + vy[g][0] for g, t in total.items() if g in vy}
    return total, metas


def _permits_per_units(cur, geo_type, as_of):
    p = _permits(cur, geo_type, as_of)
    hu = _acs(cur, "acs_housing_units", geo_type, as_of, "units")
    if p is None or hu is None:
        return None
    total, metas = p
    vals = {g: 1000 * total[g] / 3 / hu.values[g] for g in total.keys() & hu.values.keys() if hu.values[g]}
    return Component("permits_per_1000_units", vals, f"{metas[-1]['period_label']}-{metas[0]['period_label']}",
                     [m["release_id"] for m in metas] + hu.releases, ["building_permits", "acs"],
                     max([m["available_from"] for m in metas] + [hu.available_from]), "units_per_1000_units_per_year",
                     ["permits_not_completions", "includes_imputation"])


def _price_momentum(cur, geo_type, as_of):
    if geo_type == "county":
        return _simple(cur, "fhfa_hpi_county_annual_change", geo_type, as_of, "price_momentum",
                       ["revised_each_release", "developmental_index"])
    m1, v1 = _section(cur, "fhfa_hpi_at_nsa", geo_type, as_of, category="quarterly")
    if m1 is None:
        return None
    q0 = m1["period_end"]
    prior = date(q0.year - 1, q0.month, q0.day)
    m0, v0 = _section(cur, "fhfa_hpi_at_nsa", geo_type, as_of, category="quarterly", period_end=prior)
    if m0 is None:
        return None
    vals = {g: 100 * (v1[g][0] / v0[g][0] - 1) for g in v1.keys() & v0.keys() if v0[g][0]}
    return Component("price_momentum", vals, f"{m0['period_label']}-{m1['period_label']}", [m1["release_id"]], ["fhfa_hpi"],
                     m1["available_from"], "percent", ["revised_each_release"])


def _price_volatility(cur, geo_type, as_of):
    extra, params = _avail(as_of)
    if geo_type == "county":
        metric, cat, lag, window, need = "fhfa_hpi_county_annual_change", "", None, 10, 8
    else:
        metric, cat, lag, window, need = "fhfa_hpi_at_nsa", "quarterly", 4, 24, 16
    rows = cur.execute(f"""SELECT geo_id, period_end, value, release_id, available_from FROM observations_by_metric WHERE metric_code = ?
                           AND geo_type = ? AND geo_vintage = ? AND category = ? AND value IS NOT NULL{extra}
                           ORDER BY geo_id, period_end""", [metric, geo_type, GEO_VINTAGE[geo_type], cat] + params).fetchall()
    if not rows:
        return None
    last = max(r[1] for r in rows)
    series: dict[str, list] = {}
    for g, pe, v, _, _ in rows:
        series.setdefault(g, []).append((pe, v))
    vals = {}
    for g, s in series.items():
        if geo_type == "county":
            changes = [v for pe, v in s if pe.year > last.year - window]
        else:
            s = [(pe, v) for pe, v in s if (last - pe).days < 366 * 7]
            changes = [100 * math.log(s[i][1] / s[i - lag][1]) for i in range(lag, len(s))
                       if s[i][1] > 0 and s[i - lag][1] > 0 and (s[i][0] - s[i - lag][0]).days < 380][-(window - lag):]
        if len(changes) >= need - (lag or 0) and len(changes) >= 2:
            vals[g] = statistics.stdev(changes)
    return Component("price_volatility", vals, f"to {last}", sorted({r[3] for r in rows}), ["fhfa_hpi"],
                     max((r[4] for r in rows if r[4]), default=None), "percentage_points", ["revised_each_release"])


def _pep_rate(cur, geo_type, as_of, metric, key):
    extra, params = _avail(as_of)
    extra = extra.replace("available_from", "m.available_from")
    rel = cur.execute(f"""SELECT m.release_id, m.period_end, any_value(m.period_label), max(m.available_from) FROM observations_by_metric m
                          WHERE m.metric_code = ? AND m.geo_type = ? AND m.geo_vintage = ? AND m.value IS NOT NULL{extra}
                          GROUP BY 1, 2 HAVING count(*) >= ? ORDER BY m.period_end DESC, max(m.available_from) DESC NULLS LAST,
                          m.release_id DESC LIMIT 1""", [metric, geo_type, GEO_VINTAGE[geo_type]] + params + [MIN_GEOS]).fetchone()
    if rel is None:
        return None
    vals = dict(cur.execute("""SELECT m.geo_id, 1000 * m.value / p.value FROM observations_by_metric m JOIN observations_by_metric p
                               ON p.geo_type = m.geo_type AND p.geo_id = m.geo_id AND p.release_id = m.release_id
                               AND p.period_end = m.period_start AND p.metric_code = 'pep_population'
                               WHERE m.metric_code = ? AND m.geo_type = ? AND m.geo_vintage = ? AND m.release_id = ? AND m.period_end = ?
                               AND m.value IS NOT NULL AND p.value > 0""",
                            [metric, geo_type, GEO_VINTAGE[geo_type], rel[0], rel[1]]).fetchall())
    return Component(key, vals, rel[2], [rel[0]], ["population_estimates"], rel[3], "per_1000_residents", ["residual_based_estimate"])


def _population_change_per_permit(cur, geo_type, as_of):
    """Three-year PEP change within one vintage, over units permitted in the three calendar years before its end."""
    meta, now = _section(cur, "pep_population", geo_type, as_of)
    if meta is None:
        return None
    pe = meta["period_end"]
    then = dict(cur.execute("""SELECT geo_id, value FROM observations_by_metric WHERE metric_code = 'pep_population' AND geo_type = ?
                               AND geo_vintage = ? AND release_id = ? AND period_end = ? AND value IS NOT NULL""",
                            [geo_type, GEO_VINTAGE[geo_type], meta["release_id"], date(pe.year - 3, pe.month, pe.day)]).fetchall())
    p = _permits(cur, geo_type, as_of, 3, pe.year - 1)
    if not then or p is None:
        return None
    total, metas = p
    vals = {g: (now[g][0] - then[g]) / total[g] for g in now.keys() & then.keys() & total.keys() if total[g] > 0}
    return Component("population_change_per_permit", vals, f"{pe.year - 3}-{pe.year} vs permits {pe.year - 3}-{pe.year - 1}",
                     [meta["release_id"]] + [m["release_id"] for m in metas], ["population_estimates", "building_permits"],
                     max([meta["available_from"]] + [m["available_from"] for m in metas]), "persons_per_unit",
                     ["permits_not_completions"])


def _jobs_per_permit(cur, geo_type, as_of):
    p = _annual_pair(cur, "qcew_employment", geo_type, as_of)
    if p is None:
        return None
    m1, v1, m0, v0 = p
    permits = _permits(cur, geo_type, as_of, 1, m1["period_end"].year)
    if permits is None:
        return None
    total, metas = permits
    vals = {g: (v1[g][0] - v0[g][0]) / total[g] for g in v1.keys() & v0.keys() & total.keys() if total[g] > 0}
    return Component("jobs_per_permit", vals, m1["period_label"], [m0["release_id"], m1["release_id"], metas[0]["release_id"]],
                     ["bls_qcew", "building_permits"], max(m1["available_from"], metas[0]["available_from"]), "jobs_per_unit",
                     ["place_of_work", "permits_not_completions"])


def _payment_to_income(cur, geo_type, as_of):
    extra, params = _avail(as_of)
    rate = cur.execute(f"""SELECT value, period_end, release_id, available_from FROM observations_by_metric WHERE metric_code = 'pmms_30yr_fixed_rate'
                           AND geo_type = 'nation' AND value IS NOT NULL{extra} ORDER BY period_end DESC LIMIT 1""", params).fetchone()
    value = _acs(cur, "acs_median_home_value", geo_type, as_of, "v")
    income = _acs(cur, "acs_median_household_income", geo_type, as_of, "i")
    if rate is None or value is None or income is None or value.releases != income.releases:
        return None
    pmt = monthly_payment(1.0, rate[0], TERM_YEARS) * (1 - DOWN_PAYMENT_PCT / 100)
    vals = {g: 100 * 12 * pmt * value.values[g] / income.values[g] for g in value.values.keys() & income.values.keys() if income.values[g] > 0}
    return Component("payment_to_income", vals, f"ACS {value.period}, rate of week {rate[1]} ({rate[0]}%)", value.releases + [rate[2]],
                     ["acs", "freddie_pmms"], max(value.available_from, rate[3]), "percent_of_income",
                     ["current_rate_on_latest_acs_values", "principal_and_interest_only", "nominal_dollars"],
                     value.excluded_unreliable + income.excluded_unreliable)


def _realtor_latest(cur, metric, geo_type, as_of, key):
    return _simple(cur, metric, geo_type, as_of, key, ["listing_based", "revised_each_release"])


def _inventory_growth(cur, geo_type, as_of):
    m1, v1 = _section(cur, "rdc_active_listing_count", geo_type, as_of)
    if m1 is None:
        return None
    pe = m1["period_end"]
    prior = date(pe.year - 1 + (pe.month == 12), pe.month % 12 + 1, 1) - timedelta(days=1)
    m0, v0 = _section(cur, "rdc_active_listing_count", geo_type, as_of, period_end=prior)
    if m0 is None:
        return None
    vals = {g: 100 * (v1[g][0] / v0[g][0] - 1) for g in v1.keys() & v0.keys() if v0[g][0]}
    return Component("listing_inventory_growth", vals, f"{m0['period_label']}-{m1['period_label']}", [m1["release_id"]],
                     ["realtor_inventory"], m1["available_from"], "percent", ["listing_based", "revised_each_release"])


def _fetchers():
    return {
        "population_growth": lambda c, g, a: _simple(c, "pep_population_growth_rate", g, a, "population_growth"),
        "filer_net_migration": lambda c, g, a: _simple(c, "irs_net_migration_rate_filer", g, a, "filer_net_migration", ["filer_universe"]),
        "pep_domestic_migration": lambda c, g, a: _pep_rate(c, g, a, "pep_domestic_migration", "pep_domestic_migration"),
        "pep_international_migration": lambda c, g, a: _pep_rate(c, g, a, "pep_international_migration", "pep_international_migration"),
        "employment_growth": _employment_growth,
        "price_momentum": _price_momentum,
        "vacancy_rate": lambda c, g, a: _acs(c, "acs_vacancy_rate", g, a, "vacancy_rate"),
        "permits_per_1000_units": _permits_per_units,
        "price_to_income": lambda c, g, a: _acs(c, "acs_price_to_income", g, a, "price_to_income"),
        "payment_to_income": _payment_to_income,
        "owner_cost_burden": lambda c, g, a: _acs(c, "acs_owner_cost_burden_share", g, a, "owner_cost_burden"),
        "unemployment_rate": lambda c, g, a: _acs(c, "acs_unemployment_rate", g, a, "unemployment_rate"),
        "household_vs_unit_growth": lambda c, g, a: _acs(c, "demand_pressure", g, a, "household_vs_unit_growth"),
        "population_change_per_permit": _population_change_per_permit,
        "jobs_per_permit": _jobs_per_permit,
        "price_volatility": _price_volatility,
        "purchase_turnover": _purchase_turnover,
        "mover_rate": lambda c, g, a: _acs(c, "acs_moved_past_year_rate", g, a, "mover_rate"),
        "listing_pending_ratio": lambda c, g, a: _realtor_latest(c, "rdc_pending_ratio", g, a, "listing_pending_ratio"),
        "listing_days_on_market": lambda c, g, a: _realtor_latest(c, "rdc_median_days_on_market", g, a, "listing_days_on_market"),
        "listing_price_reduced_share": lambda c, g, a: _realtor_latest(c, "rdc_price_reduced_share", g, a, "listing_price_reduced_share"),
        "listing_inventory_growth": _inventory_growth,
    }


def _purchase_turnover(cur, geo_type, as_of):
    m, v = _section(cur, "hmda_purchase_originations", geo_type, as_of)
    owners = _acs(cur, "acs_owner_occupied_units", geo_type, as_of, "o")
    if m is None or owners is None:
        return None
    vals = {g: 1000 * v[g][0] / owners.values[g] for g in v.keys() & owners.values.keys() if owners.values[g]}
    return Component("purchase_turnover", vals, f"HMDA {m['period_label']}, ACS {owners.period}", [m["release_id"]] + owners.releases,
                     ["hmda", "acs"], max(m["available_from"], owners.available_from), "loans_per_1000_owner_units",
                     ["excludes_cash_purchases"], owners.excluded_unreliable)


# ---------- scoring ----------

def percentile_ranks(values: dict[str, float], direction: int) -> dict[str, float]:
    """Average-rank percentile in [0, 100] of direction * value (ties share their mean rank); n >= 2."""
    items = sorted(values.items(), key=lambda kv: direction * kv[1])
    n = len(items)
    out, i = {}, 0
    while i < n:
        j = i
        while j + 1 < n and direction * items[j + 1][1] == direction * items[i][1]:
            j += 1
        pct = 100 * ((i + j) / 2) / (n - 1)
        for k in range(i, j + 1):
            out[items[k][0]] = round(pct, 2)
        i = j + 1
    return out


def _needed(available: int) -> int:
    return max(2, math.ceil(MIN_SHARE * available))


def _score(parts: dict[str, float], needed: int) -> dict:
    if len(parts) < needed:
        return {"score": None, "missing_reason": "insufficient_components", "components_used": len(parts), "components_needed": needed}
    vals = list(parts.values())
    score = statistics.fmean(vals)
    loo = [statistics.fmean([v for k, v in parts.items() if k != drop]) for drop in parts] if len(parts) >= 3 else []
    return {"score": round(score, 1), "components_used": len(parts), "components_needed": needed,
            "component_spread": round(max(vals) - min(vals), 1),
            "sensitivity_range": [round(min(loo), 1), round(max(loo), 1)] if loo else None}


class IndexTable:
    """Every index for every geography of one type, as of one date."""

    def __init__(self, cur, geo_type: str, as_of: date | None):
        self.geo_type, self.as_of = geo_type, as_of
        fetch = _fetchers()
        needed = {c for spec in INDICES.values() for c, _ in spec["components"]}
        self.components: dict[str, Component] = {}
        self.unavailable: dict[str, str] = {}
        for key in sorted(needed):
            comp = fetch[key](cur, geo_type, as_of)
            if comp is None:
                self.unavailable[key] = "no_release_available" + ("" if not key.startswith("listing_") else ": approval-gated source not in snapshot")
            elif len(comp.values) < MIN_GEOS:
                self.unavailable[key] = f"fewer_than_{MIN_GEOS}_geographies"
            else:
                self.components[key] = comp
        self.ranks = {}
        for spec in INDICES.values():
            for key, direction in spec["components"]:
                if key in self.components and (key, direction) not in self.ranks:
                    self.ranks[(key, direction)] = percentile_ranks(self.components[key].values, direction)
        _, pop = _section(cur, "pep_population", geo_type, as_of)
        self.population = {g: v[0] for g, v in pop.items()}
        geos = sorted({g for c in self.components.values() for g in c.values})
        self.scores: dict[str, dict[str, dict]] = {name: {} for name in ALL_INDICES}
        for name, spec in INDICES.items():
            active = [(k, d) for k, d in spec["components"] if k in self.components]
            need = _needed(len(active)) if active else 2
            for g in geos:
                parts = {k: self.ranks[(k, d)][g] for k, d in active if g in self.ranks[(k, d)]}
                self.scores[name][g] = {**_score(parts, need), "parts": parts}
        for g in geos:
            parts = {}
            for idx, d in OPPORTUNITY["parts"]:
                s = self.scores[idx][g]["score"]
                if s is not None:
                    parts[idx] = s if d > 0 else 100 - s
            res = _score(parts, OPPORTUNITY["min_parts"])
            self.scores["opportunity"][g] = {**res, "parts": parts}

    def ranked(self, index: str) -> list[tuple[str, dict]]:
        scored = [(g, s) for g, s in self.scores[index].items() if s["score"] is not None]
        scored.sort(key=lambda gs: (-gs[1]["score"], gs[0]))
        return scored

    def active_components(self, index: str) -> list[tuple[str, int]]:
        if index == "opportunity":
            return []
        return [(k, d) for k, d in INDICES[index]["components"] if k in self.components]

    def sources(self) -> set[str]:
        return {s for c in self.components.values() for s in c.sources}


_CACHE: "OrderedDict[tuple, IndexTable]" = OrderedDict()
_LOCK = threading.Lock()
_BUILDING: dict[tuple, threading.Lock] = {}


def table(snapshot_id: str, cur, geo_type: str, as_of: date | None) -> IndexTable:
    """Computed once per snapshot, geography type and as-of date (snapshots are immutable). Concurrent first requests
    for one key wait for a single build instead of each computing the table (the map and profile ask in parallel)."""
    key = (snapshot_id, geo_type, as_of)
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
        build = _BUILDING.setdefault(key, threading.Lock())
    with build:
        with _LOCK:
            if key in _CACHE:
                return _CACHE[key]
        t = IndexTable(cur, geo_type, as_of)
        with _LOCK:
            _CACHE[key] = t
            _BUILDING.pop(key, None)
            while len(_CACHE) > 16:
                _CACHE.popitem(last=False)
    return t


def component_meta(c: Component) -> dict:
    label, desc = COMPONENTS[c.key]
    return {"component": c.key, "label": label, "definition": desc, "period": c.period, "releases": c.releases,
            "sources": c.sources, "available_from": c.available_from, "unit": c.unit, "flags": c.flags,
            "geographies": len(c.values), "excluded_unreliable": c.excluded_unreliable}
