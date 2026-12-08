"""School district crosswalks, boundary-version reconciliation, matched comps, and discontinuity research (Section F).

Strictly honors `docs/specs/school-district-migration.md`:
- Academic test scores, graduation outcomes, and college admission metrics stay blocked pending Owner Decision D3.
- Crosswalks remain approval-gated (P2 D1) in production; offline research functions preserve full uncertainty reporting.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

CROSSWALK_GRANULARITIES = ("district", "tract", "zcta", "county", "metro")


@dataclass(frozen=True)
class BoundaryVersionDiff:
    geo_id: str
    from_vintage: str
    to_vintage: str
    area_overlap_share: float
    area_change_pct: float
    comparable: bool
    status: str


def reconcile_boundary_versions(
    vint_from: dict[str, float],
    vint_to: dict[str, float],
    overlap_area: dict[str, float],
    from_label: str,
    to_label: str,
    max_change_pct: float = 2.0,
) -> list[BoundaryVersionDiff]:
    """Track district boundary stability across vintages before multi-period comparison."""
    out = []
    for gid in sorted(set(vint_from) | set(vint_to)):
        a0, a1 = vint_from.get(gid, 0.0), vint_to.get(gid, 0.0)
        ov = overlap_area.get(gid, 0.0)
        if a0 <= 0 or a1 <= 0:
            out.append(BoundaryVersionDiff(gid, from_label, to_label, 0.0, 100.0, False, "created_or_dissolved"))
            continue
        union = a0 + a1 - ov
        iou = ov / union if union > 0 else 0.0
        chg = 100.0 * abs(a1 - a0) / a0
        comp = chg <= max_change_pct and iou >= (1.0 - max_change_pct / 100.0)
        out.append(BoundaryVersionDiff(gid, from_label, to_label, round(iou, 4), round(chg, 3), comp, "comparable" if comp else "boundary_split_or_annexation"))
    return out


def project_crosswalk(
    values_by_source: dict[str, float],
    links: list[dict[str, Any]],
    source_key: str = "district_id",
    target_key: str = "target_id",
    weight_key: str = "housing_share",
) -> dict[str, dict[str, Any]]:
    """Allocate metrics between districts, tracts, ZCTAs, counties, and metros using housing/land weights."""
    acc: dict[str, float] = {}
    w_sum: dict[str, float] = {}
    parts: dict[str, int] = {}
    for link in links:
        src = link.get(source_key)
        tgt = link.get(target_key)
        w = float(link.get(weight_key) or 0.0)
        if src in values_by_source and w > 0 and tgt:
            acc[tgt] = acc.get(tgt, 0.0) + values_by_source[src] * w
            w_sum[tgt] = w_sum.get(tgt, 0.0) + w
            parts[tgt] = parts.get(tgt, 0) + 1
    return {
        tgt: {"weighted_value": round(acc[tgt] / w_sum[tgt], 4), "weight_covered": round(w_sum[tgt], 4), "constituent_links": parts[tgt]}
        for tgt in sorted(acc)
        if w_sum[tgt] > 0
    }


def matched_comparable_differential(
    treated: list[dict[str, Any]],
    controls: list[dict[str, Any]],
    covariate_keys: tuple[str, ...] = ("median_income", "median_year_built", "sf_detached_share", "children_hh_share"),
    outcome_key: str = "median_home_value",
    caliper: float = 1.5,
) -> dict[str, Any]:
    """Covariate-matched housing differential between comparable school districts (controls for neighborhood/housing traits)."""
    if not treated or not controls:
        return {"matched_pairs": 0, "mean_log_diff": None, "warning": "insufficient_pool"}
    pool = treated + controls
    X_all = np.array([[float(r[k]) for k in covariate_keys] for r in pool], dtype=float)
    mu, sd = X_all.mean(0), np.where(X_all.std(0) < 1e-9, 1.0, X_all.std(0))
    Xt = np.array([[float(r[k]) for k in covariate_keys] for r in treated], dtype=float)
    Xc = np.array([[float(r[k]) for k in covariate_keys] for r in controls], dtype=float)
    Zt, Zc = (Xt - mu) / sd, (Xc - mu) / sd

    diffs, max_dist, pair_details = [], 0.0, []
    for i, rt in enumerate(treated):
        dists = np.sqrt(np.mean((Zc - Zt[i]) ** 2, axis=1))
        j = int(np.argmin(dists))
        if dists[j] > caliper or rt.get(outcome_key, 0) <= 0 or controls[j].get(outcome_key, 0) <= 0:
            continue
        ld = math.log(float(rt[outcome_key])) - math.log(float(controls[j][outcome_key]))
        diffs.append(ld)
        max_dist = max(max_dist, float(dists[j]))
        pair_details.append({"treated_id": rt["geo_id"], "control_id": controls[j]["geo_id"], "distance_sd": round(float(dists[j]), 3), "log_diff": round(ld, 4)})
    if len(diffs) < 2:
        return {"matched_pairs": len(diffs), "mean_log_diff": None, "se": None, "warning": "insufficient_matched_pairs"}
    arr = np.array(diffs)
    se = float(arr.std(ddof=1) / math.sqrt(len(arr)))
    return {
        "matched_pairs": len(arr),
        "mean_log_diff": round(float(arr.mean()), 4),
        "se": round(se, 4),
        "ci_95": [round(float(arr.mean() - 1.96 * se), 4), round(float(arr.mean() + 1.96 * se), 4)],
        "max_standardized_distance": round(max_dist, 3),
        "pairs": pair_details[:20],
        "steering_and_scope_note": "Descriptive demographic/housing comparison only; excludes school test/admission outcomes per Decision D3.",
    }


def boundary_discontinuity_estimate(border_pairs: list[dict[str, float | str]]) -> dict[str, Any]:
    """Estimate housing price/rent discontinuity across adjacent tracts/parcels straddling one district boundary."""
    valid = [p for p in border_pairs if p.get("side_a_value", 0) > 0 and p.get("side_b_value", 0) > 0]
    if len(valid) < 3:
        return {"pairs": len(valid), "mean_log_gap": None, "warning": "below_minimum_border_pairs"}
    gaps = np.array([math.log(float(p["side_a_value"])) - math.log(float(p["side_b_value"])) for p in valid])
    se = float(gaps.std(ddof=1) / math.sqrt(len(gaps)))
    return {
        "pairs": len(gaps),
        "mean_log_gap": round(float(gaps.mean()), 4),
        "se": round(se, 4),
        "ci_95": [round(float(gaps.mean() - 1.96 * se), 4), round(float(gaps.mean() + 1.96 * se), 4)],
        "confounder_warning": "Cross-boundary gaps reflect municipal tax, zoning, housing age, and demographic sorting; never pure school quality.",
    }
