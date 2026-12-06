"""School district intelligence analytics: boundary-aware change, institutional flags,
district-to-market crosswalks, enrollment vs migration comparison, and within-market
housing differential investigation.

School performance/outcome metrics (test scores, ratings, graduation rates, college admissions)
are strictly excluded pending owner decision D3 (docs/specs/school-district-migration.md).
"""
from dataclasses import dataclass
from typing import Any

import numpy as np

from backend.app.analytics import stats
from backend.app.schemas.school_districts import (
    DistrictBoundaryRelation,
    DistrictEnrollmentRecord,
    DistrictMarketLink,
    InstitutionalPopulationFlag,
)

DEFAULT_INSTITUTIONAL_THRESHOLD_PCT = 10.0


@dataclass(frozen=True)
class Unavailable:
    geo_id: str
    metric_code: str
    from_vintage: str
    to_vintage: str
    reason: str
    status: str = "unavailable"


@dataclass(frozen=True)
class DistrictChange:
    geo_id: str
    metric_code: str
    from_vintage: str
    to_vintage: str
    previous_value: float
    current_value: float
    previous_moe: float | None
    current_moe: float | None
    change: float
    percent_change: float | None
    significant_90: bool | None
    comparability_status: str
    area_change_pct: float | None
    status: str = "available"


def evaluate_institutional_flag(
    geo_id: str,
    armed_forces: float | None = None,
    pop_16_plus: float | None = None,
    group_quarters: float | None = None,
    total_pop: float | None = None,
    armed_forces_moe: float | None = None,
    pop_16_moe: float | None = None,
    group_quarters_moe: float | None = None,
    total_pop_moe: float | None = None,
    threshold_pct: float = DEFAULT_INSTITUTIONAL_THRESHOLD_PCT,
) -> InstitutionalPopulationFlag:
    """Flag districts with substantial military or group-quarters populations (proposed 10% threshold, 0004 P2 D2-a).

    Uses ACS B23025_006 / B23025_001 (armed forces share of 16+ population) and
    B26001_001 / B01003_001 (group quarters share of total population).
    """
    af_share = stats.share(armed_forces, pop_16_plus) if (armed_forces is not None and pop_16_plus and pop_16_plus > 0) else None
    af_moe_raw, _ = stats.moe_proportion(armed_forces, pop_16_plus, armed_forces_moe, pop_16_moe)
    af_moe = None if af_moe_raw is None else round(100.0 * af_moe_raw, 3)

    gq_share = stats.share(group_quarters, total_pop) if (group_quarters is not None and total_pop and total_pop > 0) else None
    gq_moe_raw, _ = stats.moe_proportion(group_quarters, total_pop, group_quarters_moe, total_pop_moe)
    gq_moe = None if gq_moe_raw is None else round(100.0 * gq_moe_raw, 3)

    reasons: list[str] = []
    if af_share is not None and af_share >= threshold_pct:
        reasons.append(f"armed_forces_share_{af_share:.1f}pct_gte_{threshold_pct:g}pct")
    if gq_share is not None and gq_share >= threshold_pct:
        reasons.append(f"group_quarters_share_{gq_share:.1f}pct_gte_{threshold_pct:g}pct")

    return InstitutionalPopulationFlag(
        geo_id=geo_id,
        armed_forces_share_pct=round(af_share, 2) if af_share is not None else None,
        armed_forces_moe_pct=af_moe,
        group_quarters_share_pct=round(gq_share, 2) if gq_share is not None else None,
        group_quarters_moe_pct=gq_moe,
        threshold_pct=threshold_pct,
        flagged=bool(reasons),
        reasons=reasons,
    )


def districts_in_market(
    geo_type: str,
    geo_id: str,
    vintage: str | None,
    links: list[DistrictMarketLink],
    metro_members: dict[str, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Return overlapping school districts for a county or OMB 2023 metro without double counting."""
    if geo_type not in ("county", "metro"):
        raise ValueError(f"market type must be county or metro, got {geo_type!r}")
    direct = [
        x for x in links
        if x.market_type == geo_type and x.market_id == geo_id and (vintage is None or x.geo_vintage == vintage)
    ]
    if not direct and geo_type == "metro" and metro_members and geo_id in metro_members:
        # Roll up county links across member counties of the metro.
        counties = metro_members[geo_id]
        agg: dict[tuple[str, str], dict[str, Any]] = {}
        for x in links:
            if x.market_type == "county" and x.market_id in counties and (vintage is None or x.geo_vintage == vintage):
                k = (x.geo_id, x.geo_vintage)
                b = agg.setdefault(k, {
                    "geo_id": x.geo_id,
                    "geo_type": x.geo_type,
                    "district_name": x.district_name,
                    "market_type": "metro",
                    "market_id": geo_id,
                    "overlap_land_sqmi": 0.0,
                    "district_land_share": 0.0,
                    "population_weight": 0.0 if x.population_weight is not None else None,
                    "weight_basis": x.weight_basis,
                    "geo_vintage": x.geo_vintage,
                    "member_counties_spanned": [],
                })
                b["overlap_land_sqmi"] += x.overlap_land_sqmi
                b["district_land_share"] = min(1.0, b["district_land_share"] + x.district_land_share)
                if b["population_weight"] is not None and x.population_weight is not None:
                    b["population_weight"] = min(1.0, b["population_weight"] + x.population_weight)
                b["member_counties_spanned"].append(x.market_id)
        rows = sorted(agg.values(), key=lambda d: (-d["district_land_share"], d["geo_id"]))
        tot_land = sum(r["overlap_land_sqmi"] for r in rows)
        for r in rows:
            r["overlap_land_sqmi"] = round(r["overlap_land_sqmi"], 6)
            r["district_land_share"] = round(r["district_land_share"], 6)
            r["market_land_share"] = round(r["overlap_land_sqmi"] / tot_land, 6) if tot_land > 0 else 0.0
        return rows

    return sorted(
        [
            {
                "geo_id": x.geo_id,
                "geo_type": x.geo_type,
                "district_name": x.district_name,
                "market_type": x.market_type,
                "market_id": x.market_id,
                "market_name": x.market_name,
                "overlap_land_sqmi": x.overlap_land_sqmi,
                "district_land_share": x.district_land_share,
                "market_land_share": x.market_land_share,
                "population_weight": x.population_weight,
                "weight_basis": x.weight_basis,
                "geo_vintage": x.geo_vintage,
            }
            for x in direct
        ],
        key=lambda d: (-d["market_land_share"], -d["district_land_share"], d["geo_id"]),
    )


def district_change(
    observations: list[dict[str, Any]],
    geoid: str,
    metric: str,
    from_vintage: str,
    to_vintage: str,
    comparability: list[DistrictBoundaryRelation],
    product: str = "acs5",
) -> DistrictChange | Unavailable:
    """Compute cross-vintage change only if boundaries between `from_vintage` and `to_vintage` are certified comparable."""
    rel = next(
        (c for c in comparability if c.geo_id == geoid and c.from_vintage == from_vintage and c.to_vintage == to_vintage),
        None,
    )
    if rel is None:
        return Unavailable(geoid, metric, from_vintage, to_vintage, reason="comparability_unverified")
    if not rel.comparable:
        return Unavailable(geoid, metric, from_vintage, to_vintage, reason=rel.reason or rel.status)

    prev_obs = next(
        (o for o in observations if o["geo_id"] == geoid and o["metric_code"] == metric
         and o.get("geo_vintage") == from_vintage and o.get("product") == product and o.get("value") is not None),
        None,
    )
    cur_obs = next(
        (o for o in observations if o["geo_id"] == geoid and o["metric_code"] == metric
         and o.get("geo_vintage") == to_vintage and o.get("product") == product and o.get("value") is not None),
        None,
    )
    if prev_obs is None or cur_obs is None:
        return Unavailable(geoid, metric, from_vintage, to_vintage, reason="not_published")

    # Enforce non-overlapping ACS 5-year windows when period_end is present.
    if product == "acs5" and prev_obs.get("period_end") and cur_obs.get("period_end"):
        if cur_obs["period_end"].year - prev_obs["period_end"].year < 5:
            return Unavailable(geoid, metric, from_vintage, to_vintage, reason="overlapping_acs5_windows")

    p_val, c_val = float(prev_obs["value"]), float(cur_obs["value"])
    p_moe = float(prev_obs["moe"]) if prev_obs.get("moe") is not None else None
    c_moe = float(cur_obs["moe"]) if cur_obs.get("moe") is not None else None
    chg = c_val - p_val
    pct = stats.growth_rate(c_val, p_val)
    sig = stats.significant_difference(c_val, p_val, c_moe, p_moe)
    return DistrictChange(
        geo_id=geoid,
        metric_code=metric,
        from_vintage=from_vintage,
        to_vintage=to_vintage,
        previous_value=round(p_val, 4),
        current_value=round(c_val, 4),
        previous_moe=p_moe,
        current_moe=c_moe,
        change=round(chg, 4),
        percent_change=round(pct, 2) if pct is not None else None,
        significant_90=sig,
        comparability_status=rel.status,
        area_change_pct=rel.area_change_pct,
    )


def compare_enrollment_and_migration(
    enrollment: list[DistrictEnrollmentRecord],
    acs_metrics: dict[str, dict[str, Any]],
    comparability_rows: list[DistrictBoundaryRelation] | None = None,
) -> dict[str, Any]:
    """Align historical NCES enrollment trends with ACS household mobility metrics, keeping universes separate."""
    ordered = sorted(enrollment, key=lambda r: r.fall_year)
    valid_enr = [r for r in ordered if r.total_enrollment is not None]
    yoy = []
    for prev, cur in zip(ordered, ordered[1:]):
        if prev.total_enrollment and cur.total_enrollment is not None and cur.fall_year - prev.fall_year == 1:
            g = stats.growth_rate(cur.total_enrollment, prev.total_enrollment)
            yoy.append({
                "from_school_year": prev.school_year,
                "to_school_year": cur.school_year,
                "previous": prev.total_enrollment,
                "current": cur.total_enrollment,
                "change": cur.total_enrollment - prev.total_enrollment,
                "growth_pct": round(g, 2) if g is not None else None,
            })

    multi_year_growth = None
    if len(valid_enr) >= 2 and valid_enr[0].total_enrollment and valid_enr[0].total_enrollment > 0:
        first, last = valid_enr[0], valid_enr[-1]
        g = stats.growth_rate(last.total_enrollment, first.total_enrollment)
        multi_year_growth = {
            "from_school_year": first.school_year,
            "to_school_year": last.school_year,
            "change": last.total_enrollment - first.total_enrollment,
            "growth_pct": round(g, 2) if g is not None else None,
        }

    boundary_warnings = [
        f"{c.from_vintage}->{c.to_vintage}: {c.status} ({c.reason})"
        for c in (comparability_rows or [])
        if not c.comparable
    ]

    return {
        "nces_enrollment": {
            "universe": "public_school_students_fall_membership",
            "series": [r.model_dump(mode="json") for r in ordered],
            "yoy_changes": yoy,
            "cumulative_change": multi_year_growth,
            "caveats": [
                "NCES CCD captures public LEA fall membership only; enrollment shifts also reflect charter, private and homeschooling changes.",
            ] + (["Boundary change caveat: " + "; ".join(boundary_warnings)] if boundary_warnings else []),
        },
        "acs_household_mobility": {
            "universe": "acs_survey_residents_and_households",
            "metrics": acs_metrics,
        },
        "universe_warning": "Public school student enrollment (NCES CCD) and residential mobility (Census ACS) measure distinct universes; do not combine or divide one by the other.",
    }


def _hc1_se(X: np.ndarray, resid: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Heteroskedasticity-robust (HC1) standard errors for WLS/OLS."""
    n, k = X.shape
    Xw = X * w[:, None]
    XtWX = Xw.T @ X
    XtWX_inv = np.linalg.pinv(XtWX)
    meat = (Xw * (resid[:, None] ** 2)).T @ Xw
    scale = n / max(1, n - k)
    cov = scale * (XtWX_inv @ meat @ XtWX_inv)
    return np.sqrt(np.maximum(0.0, np.diag(cov)))


def _cluster_se(X: np.ndarray, resid: np.ndarray, w: np.ndarray, groups: list[str]) -> np.ndarray:
    """Market-clustered CR1 standard errors accounting for within-market error correlation."""
    n, k = X.shape
    Xw = X * w[:, None]
    XtWX = Xw.T @ X
    XtWX_inv = np.linalg.pinv(XtWX)
    by_g: dict[str, list[int]] = {}
    for idx, g in enumerate(groups):
        by_g.setdefault(g, []).append(idx)
    G = len(by_g)
    if G < 2:
        return _hc1_se(X, resid, w)
    meat = np.zeros((k, k), dtype=float)
    scores = Xw * resid[:, None]
    for idxs in by_g.values():
        sg = scores[idxs].sum(axis=0)
        meat += np.outer(sg, sg)
    dof = max(1, n - G - k)
    scale = (G / (G - 1)) * ((n - 1) / dof)
    cov = scale * (XtWX_inv @ meat @ XtWX_inv)
    return np.sqrt(np.maximum(0.0, np.diag(cov)))


def _fit_within_market_fe(
    rows: list[dict[str, Any]],
    market_col: str,
    covariates: list[str],
    weighted: bool,
) -> dict[str, Any]:
    """Within-market fixed-effects regression of log(median_home_value) on covariates."""
    # Group by market and demean outcome & covariates (exact within-estimator).
    by_mkt: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_mkt.setdefault(r[market_col], []).append(r)

    y_raw = np.array([np.log(r["median_home_value"]) for r in rows], dtype=float)
    X_raw = np.array([[float(r[c]) for c in covariates] for r in rows], dtype=float)

    if weighted:
        # Weight by inverse sampling variance of log(home_value): SE(log V) ~= (MOE / 1.645) / V.
        se_log = np.array([
            max(0.01, (r["median_home_value_moe"] / stats.Z90) / r["median_home_value"])
            if r.get("median_home_value_moe") and r["median_home_value"] > 0
            else 0.15
            for r in rows
        ], dtype=float)
        w = 1.0 / (se_log ** 2 + 0.0025)  # floor variance prevents single ultra-low-MOE district from dominating
    else:
        w = np.ones(len(rows), dtype=float)

    y_dm = np.zeros_like(y_raw)
    X_dm = np.zeros_like(X_raw)
    mkt_means_y: dict[str, float] = {}
    mkt_means_X: dict[str, np.ndarray] = {}

    idx_map = {id(r): i for i, r in enumerate(rows)}
    for mkt, mrows in by_mkt.items():
        idxs = [idx_map[id(r)] for r in mrows]
        wm = w[idxs]
        wsum = wm.sum()
        my = float(np.sum(wm * y_raw[idxs]) / wsum)
        mX = np.sum(wm[:, None] * X_raw[idxs], axis=0) / wsum
        mkt_means_y[mkt] = my
        mkt_means_X[mkt] = mX
        for i in idxs:
            y_dm[i] = y_raw[i] - my
            X_dm[i] = X_raw[i] - mX

    sw = np.sqrt(w)
    Xw = X_dm * sw[:, None]
    yw = y_dm * sw
    beta, *_ = np.linalg.lstsq(Xw, yw, rcond=None)
    resid_dm = y_dm - X_dm @ beta
    se = _hc1_se(X_dm, resid_dm, w)
    cse = _cluster_se(X_dm, resid_dm, w, [str(r[market_col]) for r in rows])

    # Compute within-R^2 and predictions (market FE + X @ beta).
    sst_within = float(np.sum(w * (y_dm ** 2)))
    sse_within = float(np.sum(w * (resid_dm ** 2)))
    within_r2 = 1.0 - sse_within / sst_within if sst_within > 0 else 0.0

    preds = np.array([mkt_means_y[r[market_col]] + float((X_raw[i] - mkt_means_X[r[market_col]]) @ beta) for i, r in enumerate(rows)])
    residuals = y_raw - preds
    rmse_log = float(np.sqrt(np.mean(residuals ** 2)))
    dof_fe = max(1, len(rows) - len(by_mkt) - len(covariates))
    dof_rmse_log = float(np.sqrt(np.sum(residuals ** 2) / dof_fe))

    coefs = []
    for j, name in enumerate(covariates):
        b = float(beta[j])
        s = float(se[j])
        cs = float(cse[j])
        t_stat = b / s if s > 0 else None
        ct_stat = b / cs if cs > 0 else None
        coefs.append({
            "feature": name,
            "coef": round(b, 5),
            "robust_se": round(s, 5),
            "t_stat": round(t_stat, 2) if t_stat is not None else None,
            "cluster_se": round(cs, 5),
            "cluster_t_stat": round(ct_stat, 2) if ct_stat is not None else None,
        })

    return {
        "beta": beta,
        "coefs": coefs,
        "within_r2": round(within_r2, 4),
        "rmse_log": round(rmse_log, 4),
        "dof_adjusted_rmse_log": round(dof_rmse_log, 4),
        "predictions_log": preds,
        "residuals_log": residuals,
        "residual_se_log": rmse_log,
    }


def investigate_housing_premium(
    district_rows: list[dict[str, Any]],
    market_col: str = "market_id",
    include_institutional: bool = False,
    min_districts_per_market: int = 3,
) -> dict[str, Any]:
    """Statistically defensible within-market school district housing value differential investigation.

    Controls for available non-protected housing and geographic characteristics (market fixed effects,
    log household income, homeownership rate, vacancy rate, households-with-children share, district type,
    and optional enrollment growth / boundary stability). Explicitly accounts for ACS MOEs via WLS,
    top/bottom-coded medians, CV > 30% unreliability, institutional districts, and missing data.

    Does NOT use school performance/test scores (deferred pending D3) or claim causal school premiums.
    """
    excluded = {
        "missing_home_value": 0,
        "censored_home_value": 0,
        "unreliable_home_value_cv30": 0,
        "missing_or_censored_income": 0,
        "institutional_flagged": 0,
        "missing_required_controls": 0,
        "small_market_lt_min": 0,
    }

    candidates: list[dict[str, Any]] = []
    for r in district_rows:
        hv = r.get("median_home_value")
        hv_moe = r.get("median_home_value_moe")
        inc = r.get("median_household_income")
        if hv is None or hv <= 0:
            excluded["missing_home_value"] += 1
            continue
        if r.get("home_value_censored") or hv >= 2000001 or hv <= 9999:
            excluded["censored_home_value"] += 1
            continue
        hv_cv = stats.cv(hv, hv_moe)
        if hv_cv is not None and hv_cv > 30.0:
            excluded["unreliable_home_value_cv30"] += 1
            continue
        if inc is None or inc <= 0 or r.get("income_censored") or inc >= 250001 or inc <= 2499:
            excluded["missing_or_censored_income"] += 1
            continue
        if not include_institutional and r.get("institutional_flagged"):
            excluded["institutional_flagged"] += 1
            continue
        if r.get("homeownership_rate") is None or r.get("vacancy_rate") is None or not r.get(market_col):
            excluded["missing_required_controls"] += 1
            continue

        row = dict(r)
        row["log_median_household_income"] = float(np.log(inc))
        row["is_elementary"] = 1.0 if r.get("geo_type") == "school_district_elementary" else 0.0
        row["is_secondary"] = 1.0 if r.get("geo_type") == "school_district_secondary" else 0.0
        row["boundary_unstable_flag"] = 1.0 if r.get("boundary_unstable") else 0.0
        candidates.append(row)

    # Require >= min_districts_per_market districts per market so within-market FE is meaningful.
    by_mkt: dict[str, list[dict[str, Any]]] = {}
    for r in candidates:
        by_mkt.setdefault(r[market_col], []).append(r)
    usable = []
    for mkt, mrows in by_mkt.items():
        if len(mrows) < min_districts_per_market:
            excluded["small_market_lt_min"] += len(mrows)
        else:
            usable.extend(mrows)

    if len(usable) < 6:
        return {
            "status": "insufficient_comparable_districts",
            "research_only": True,
            "school_performance_deferred": True,
            "causal_premium_not_identified": True,
            "protected_characteristics_excluded": True,
            "usable_districts": len(usable),
            "markets_count": len({r[market_col] for r in usable}),
            "excluded_counts": excluded,
            "warnings": ["Fewer than 6 districts remain after market-grouping, censoring, reliability and institutional filters."],
        }

    # Select controls supported by complete data across usable rows (avoid dropping observations unnecessarily).
    optional_controls = [
        ("households_with_children_share", lambda x: x is not None),
        ("enrollment_growth_pct", lambda x: x is not None),
        ("boundary_unstable_flag", lambda _: any(r["boundary_unstable_flag"] > 0 for r in usable)),
    ]
    covariates = ["log_median_household_income", "homeownership_rate", "vacancy_rate"]
    if any(r["is_elementary"] > 0 for r in usable):
        covariates.append("is_elementary")
    if any(r["is_secondary"] > 0 for r in usable):
        covariates.append("is_secondary")
    for cname, check in optional_controls:
        if all(check(r.get(cname)) for r in usable) and np.std([float(r[cname]) for r in usable]) > 1e-8:
            covariates.append(cname)

    wls = _fit_within_market_fe(usable, market_col, covariates, weighted=True)
    ols = _fit_within_market_fe(usable, market_col, covariates, weighted=False)

    # Sensitivity: check max absolute coefficient shift between MOE-WLS and OLS.
    max_diff = float(np.max(np.abs(wls["beta"] - ols["beta"]))) if len(wls["beta"]) else 0.0

    district_results = []
    for i, r in enumerate(usable):
        pred_log = float(wls["predictions_log"][i])
        act_log = float(np.log(r["median_home_value"]))
        resid_log = act_log - pred_log
        moe_se_log = (
            (r["median_home_value_moe"] / stats.Z90) / r["median_home_value"]
            if r.get("median_home_value_moe") and r["median_home_value"] > 0
            else None
        )
        # Total uncertainty combines model residual RMSE and survey sampling SE of median home value.
        comb_se = float(np.sqrt(wls["residual_se_log"] ** 2 + (moe_se_log or 0.0) ** 2))
        district_results.append({
            "geo_id": r["geo_id"],
            "geo_type": r.get("geo_type", "school_district_unified"),
            "district_name": r.get("district_name"),
            market_col: r[market_col],
            "actual_home_value_usd": r["median_home_value"],
            "actual_home_value_moe_usd": r.get("median_home_value_moe"),
            "expected_home_value_usd": round(float(np.exp(pred_log)), 0),
            "residual_log": round(resid_log, 4),
            "residual_pct": round((np.exp(resid_log) - 1.0) * 100.0, 2),
            "uncertainty_90_pct": [
                round((np.exp(resid_log - 1.645 * comb_se) - 1.0) * 100.0, 2),
                round((np.exp(resid_log + 1.645 * comb_se) - 1.0) * 100.0, 2),
            ],
            "institutional_flagged": bool(r.get("institutional_flagged")),
            "boundary_unstable": bool(r.get("boundary_unstable")),
        })

    district_results.sort(key=lambda d: d["residual_pct"], reverse=True)

    return {
        "status": "completed_descriptive_only",
        "research_only": True,
        "school_performance_deferred": True,
        "causal_premium_not_identified": True,
        "protected_characteristics_excluded": True,
        "market_fixed_effects": market_col,
        "include_institutional": include_institutional,
        "usable_districts": len(usable),
        "markets_count": len({r[market_col] for r in usable}),
        "excluded_counts": excluded,
        "covariates_used": covariates,
        "wls_within_r2": wls["within_r2"],
        "ols_within_r2": ols["within_r2"],
        "wls_rmse_log": wls["rmse_log"],
        "wls_dof_adjusted_rmse_log": wls["dof_adjusted_rmse_log"],
        "within_market_clustered_se": True,
        "acs_top_code_thresholds": {"home_value_2023": 2000001, "home_value_2025": 3000001, "income": 250001},
        "wls_vs_ols_max_coef_diff": round(max_diff, 4),
        "wls_coefficients": wls["coefs"],
        "ols_coefficients": ols["coefs"],
        "districts": district_results,
        "limitations": [
            "School performance, test scores and ratings are deferred pending owner decision D3 and excluded from this model.",
            "Aggregate ACS district medians lack dwelling-level attributes (square footage, bedrooms, lot size, building age), so residual differentials cannot identify a causal school price premium.",
            "Median household income is jointly determined with housing prices via residential sorting; coefficients reflect descriptive within-market associations only.",
            "Boundary-discontinuity identification is blocked because national public school attendance-zone boundaries are unavailable (B3).",
        ],
    }
