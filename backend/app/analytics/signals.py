"""Descriptive market signals for one geography. Each signal states what was compared, how, and with which caveats.

Signals describe measured change and peer rank only: they do not score a market, predict an outcome or imply cause.
"""
from datetime import date

from backend.app.analytics.stats import significant_difference
from backend.app.services.store import PRODUCT_RANK

# ACS estimates compared across years. Consecutive ACS 1-year releases, or non-overlapping 5-year windows
# (Census advises against comparing overlapping 5-year windows).
ACS_CHANGE = ("acs_population", "acs_households", "acs_housing_units", "acs_homeownership_rate", "acs_vacancy_rate",
              "acs_median_household_income", "acs_median_home_value", "acs_price_to_income", "acs_owner_cost_burden_share",
              "acs_renter_cost_burden_share", "acs_unemployment_rate", "acs_moved_from_different_state_rate",
              "acs_moved_from_abroad_rate")
NOMINAL = {"acs_median_household_income", "acs_median_home_value"}
# Latest value, previous value in the same series, and rank among peers of the same geography type and period.
TRENDS = {
    "pep_population_growth_rate": "population_momentum",
    "irs_net_migration_rate_filer": "filer_net_migration",
    "demand_pressure": "household_vs_housing_unit_growth",
    "hmda_purchase_origination_growth": "purchase_mortgage_activity",
}


def _rows(cur, sql, params):
    res = cur.execute(sql, params)
    cols = [d[0] for d in res.description]
    return [dict(zip(cols, r)) for r in res.fetchall()]


def _avail(as_of: date | None, col: str = "available_from") -> tuple[str, list]:
    return (f" AND {col} IS NOT NULL AND {col} <= ?", [as_of]) if as_of else ("", [])


def _point(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {k: r.get(k) for k in ("period_label", "period_end", "value", "moe", "release_id", "product", "available_from", "quality_flags")}


MIN_PEERS = 10


def _rank(p, group: str) -> dict:
    """Percentile among peers (100 = highest), withheld when the peer group is too small to mean anything."""
    n = None if p is None else p[1]
    return {"percentile": round(p[0] * 100, 1) if n and n >= MIN_PEERS else None, "peers": n, "peer_group": group,
            **({"percentile_withheld": f"fewer than {MIN_PEERS} peers"} if n is not None and n < MIN_PEERS else {})}


def _percentile(cur, geo_type, geo_id, r) -> dict:
    p = cur.execute("""SELECT pr, n FROM (SELECT geo_id, percent_rank() OVER (ORDER BY value) AS pr, count(*) OVER () AS n
                       FROM observations_by_metric WHERE metric_code = ? AND geo_type = ? AND geo_vintage = ? AND release_id = ?
                       AND period_end = ? AND category = ? AND value IS NOT NULL) WHERE geo_id = ?""",
                    [r["metric_code"], geo_type, r["geo_vintage"], r["release_id"], r["period_end"], r["category"], geo_id]).fetchone()
    return _rank(p, f"{geo_type} geographies ({r['geo_vintage']}) in {r['release_id']} for {r['period_label']}")


def _direction(change, significant):
    if change is None:
        return "unknown"
    if significant is False:
        return "no_significant_change"
    return "up" if change > 0 else "down" if change < 0 else "unchanged"


def acs_changes(cur, geo_type, geo_id, as_of=None) -> list[dict]:
    extra, params = _avail(as_of)
    obs = _rows(cur, f"""SELECT metric_code, geo_vintage, product, period_label, period_start, period_end, value, moe, release_id, available_from,
                         quality_flags, category FROM observations WHERE geo_type = ? AND geo_id = ? AND source_id = 'acs'
                         AND metric_code IN ({', '.join('?' * len(ACS_CHANGE))}) AND value IS NOT NULL {extra}
                         ORDER BY metric_code, product, period_end DESC""", [geo_type, geo_id, *ACS_CHANGE, *params])
    out, seen = [], set()
    for r in obs:
        key = (r["metric_code"], r["product"])
        if key in seen:
            continue
        seen.add(key)
        step = 1 if r["product"] == "acs1" else 5
        # Same geography vintage only (decision 0002): re-delineated metros and re-drawn districts are not compared.
        prev = next((o for o in obs if (o["metric_code"], o["product"]) == key and o["geo_vintage"] == r["geo_vintage"]
                     and o["period_end"].year == r["period_end"].year - step), None)
        if prev is None:
            continue
        sig = significant_difference(r["value"], prev["value"], r["moe"], prev["moe"])
        change = r["value"] - prev["value"]
        flags = sorted(set(r["quality_flags"] or []) | set(prev["quality_flags"] or []))
        if r["metric_code"] in NOMINAL:
            flags.append("nominal_dollars_not_inflation_adjusted")
        out.append({"signal": "acs_estimate_change", "metric_code": r["metric_code"], "product": r["product"],
                    "latest": _point(r), "previous": _point(prev), "change": change,
                    "percent_change": None if not prev["value"] else round(100 * change / prev["value"], 2),
                    "significant_90": sig, "direction": _direction(change, sig), "flags": flags,
                    "method": "consecutive 1-year estimates" if step == 1 else "non-overlapping 5-year windows"})
    return out


def trends(cur, geo_type, geo_id, as_of=None) -> list[dict]:
    extra, params = _avail(as_of)
    out = []
    every = _rows(cur, f"""SELECT metric_code, geo_vintage, category, product, period_label, period_end, value, moe, release_id, available_from,
                           quality_flags FROM observations WHERE geo_type = ? AND geo_id = ? AND metric_code IN ({', '.join('?' * len(TRENDS))})
                           AND value IS NOT NULL {extra} ORDER BY period_end DESC, available_from DESC NULLS LAST, {PRODUCT_RANK}, release_id DESC""",
                  [geo_type, geo_id, *TRENDS, *params])  # one read for every trend metric; each keeps this order
    for metric, name in TRENDS.items():
        # Latest period of the latest release, then the previous period, preferring the same release (one vintage).
        obs = [o for o in every if o["metric_code"] == metric]
        if not obs:
            continue
        r = obs[0]
        prev = next((o for o in obs if o["period_end"] < r["period_end"] and o["release_id"] == r["release_id"]), None) or \
            next((o for o in obs if o["period_end"] < r["period_end"]), None)
        out.append({"signal": name, "metric_code": metric, "latest": _point(r), "previous": _point(prev),
                    "change": None if prev is None else r["value"] - prev["value"], **_percentile(cur, geo_type, geo_id, r),
                    "flags": sorted(set(r["quality_flags"] or []))})
    return out


def international_migration(cur, geo_type, geo_id, as_of=None) -> dict | None:
    """PEP net international migration per 1,000 residents, latest vintage and period, with a peer rank."""
    extra, params = _avail(as_of, "m.available_from")
    rows = _rows(cur, f"""SELECT m.geo_id, m.release_id, m.period_label, m.period_end, m.value AS migrants, p.value AS population,
                          1000 * m.value / p.value AS per_1000, m.available_from FROM observations m JOIN observations p
                          ON p.geo_type = m.geo_type AND p.geo_id = m.geo_id AND p.release_id = m.release_id AND p.period_end = m.period_start
                          AND p.metric_code = 'pep_population' WHERE m.metric_code = 'pep_international_migration' AND m.geo_type = ?
                          AND m.geo_id = ? AND m.value IS NOT NULL AND p.value > 0 {extra}
                          ORDER BY m.available_from DESC NULLS LAST, m.period_end DESC LIMIT 1""", [geo_type, geo_id, *params])
    if not rows:
        return None
    r = rows[0]
    peer = cur.execute("""SELECT pr, n FROM (SELECT m.geo_id, percent_rank() OVER (ORDER BY m.value / p.value) AS pr, count(*) OVER () AS n
                          FROM observations_by_metric m JOIN observations_by_metric p ON p.geo_type = m.geo_type AND p.geo_id = m.geo_id
                          AND p.release_id = m.release_id AND p.period_end = m.period_start AND p.metric_code = 'pep_population'
                          WHERE m.metric_code = 'pep_international_migration' AND m.geo_type = ? AND m.release_id = ?
                          AND m.period_end = ? AND m.value IS NOT NULL AND p.value > 0) WHERE geo_id = ?""",
                       [geo_type, r["release_id"], r["period_end"], geo_id]).fetchone()
    return {"signal": "international_migration", "metric_code": "pep_international_migration", "latest": r,
            **_rank(peer, f"{geo_type} geographies in {r['release_id']} for {r['period_label']}"),
            "flags": ["residual_based_estimate"],
            "method": "PEP net international migration (estimated components of change) per 1,000 residents at the start of the period (same vintage)"}


def price_momentum(cur, geo_type, geo_id, as_of=None) -> dict | None:
    """Four-quarter FHFA HPI change at the latest quarter (purchase-only SA where published, else all-transactions).

    FHFA revises its whole history with each release, so an older quarter's value here is today's revision, not what
    was published then. With as_of, only releases available by that date count (strict `available_from`, as in every
    other route); first-publication timing (`first_available_from`) would show revised values as if known earlier."""
    extra, params = _avail(as_of)
    for metric in ("fhfa_hpi_po_sa", "fhfa_hpi_at_nsa"):
        # One release per geography, subject and peers alike: each FHFA release re-states the whole history, so two
        # releases' quarters never mix. Each geography uses its latest available release, as everywhere else.
        rel = cur.execute(f"""SELECT release_id FROM observations WHERE geo_type = ? AND geo_id = ? AND metric_code = ? AND category = 'quarterly'
                              AND value IS NOT NULL {extra} ORDER BY available_from DESC NULLS LAST, period_end DESC, release_id DESC LIMIT 1""",
                          [geo_type, geo_id, metric, *params]).fetchone()
        if rel is None:
            continue
        extra_r, params_r = extra + " AND release_id = ?", [*params, rel[0]]
        rows = _rows(cur, f"""SELECT period_end, value, observation_type FROM observations WHERE geo_type = ? AND geo_id = ? AND metric_code = ?
                              AND category = 'quarterly' AND value IS NOT NULL {extra_r} ORDER BY period_end DESC LIMIT 5""",
                     [geo_type, geo_id, metric, *params_r])
        if len(rows) == 5 and (rows[0]["period_end"] - rows[4]["period_end"]).days < 380:
            change = rows[0]["value"] / rows[4]["value"] - 1
            peer = cur.execute(f"""WITH v AS (SELECT geo_id, release_id, period_end, value, available_from FROM observations_by_metric
                                   WHERE metric_code = ? AND geo_type = ? AND category = 'quarterly' AND value IS NOT NULL {extra}),
                                   r AS (SELECT geo_id, release_id FROM v QUALIFY row_number() OVER (PARTITION BY geo_id
                                         ORDER BY available_from DESC NULLS LAST, period_end DESC, release_id DESC) = 1),
                                   x AS (SELECT v.geo_id, v.period_end, v.value FROM v JOIN r USING (geo_id, release_id)
                                         WHERE v.period_end IN (?, ?) AND v.value > 0)
                                   SELECT pr, n FROM (SELECT a.geo_id, percent_rank() OVER (ORDER BY a.value / b.value) AS pr, count(*) OVER () AS n
                                   FROM x a JOIN x b ON a.geo_id = b.geo_id AND a.period_end = ? AND b.period_end = ?) WHERE geo_id = ?""",
                               [metric, geo_type, *params, rows[0]["period_end"], rows[4]["period_end"], rows[0]["period_end"],
                                rows[4]["period_end"], geo_id]).fetchone()
            return {"signal": "home_price_momentum", "metric_code": metric, "period_end": rows[0]["period_end"],
                    "compared_with": rows[4]["period_end"], "four_quarter_change": change,
                    **_rank(peer, f"{geo_type} geographies with a {metric} index"),
                    "flags": ["revised_each_release", *(["derived_from_metropolitan_divisions"]
                                                        if any(r["observation_type"] == "derived" for r in rows) else [])]}
    return None


def market_signals(cur, geo_type, geo_id, as_of=None) -> dict:
    return {"trends": trends(cur, geo_type, geo_id, as_of),
            "international_migration": international_migration(cur, geo_type, geo_id, as_of),
            "home_price_momentum": price_momentum(cur, geo_type, geo_id, as_of),
            "acs_changes": acs_changes(cur, geo_type, geo_id, as_of)}
