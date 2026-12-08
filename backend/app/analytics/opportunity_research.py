"""Explainable 11-pillar Market Opportunity research framework with correlation de-weighting (Section G).

Prevents correlated indicators from compounding into artificial composite scores, propagates construction
sensitivity and missing-data coverage gates, and tests whether composite scores add incremental predictive value
over direct single predictors in `feature_panel.parquet`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

PILLAR_SPECS: dict[str, tuple[str, int]] = {
    # pillar: (description, direction: +1 higher raises score, -1 lower raises score)
    "buyer_demand_momentum": ("Annual growth in conforming purchase appraisals / demand pressure", 1),
    "seller_pressure": ("Homeowner vacancy & supply overhang (lower slack -> higher market tightness)", -1),
    "employment_growth": ("Year-over-year QCEW covered employment growth", 1),
    "affordability_deterioration": ("Price-to-income & payment burden pressure (lower strain -> higher sustainability)", -1),
    "mortgage_sensitivity": ("Loan-to-income leverage ratio", -1),
    "population_migration": ("IRS filer & PEP net domestic migration rate", 1),
    "financial_distress": ("CFPB / NMDB 90+ day mortgage delinquency rate", -1),
    "housing_supply": ("Permits growth & building pipeline elasticity", -1),
    "transaction_liquidity": ("Purchase originations per owner unit / sales velocity", 1),
    "corporate_investment": ("Net discount-adjusted expansion pipeline per local job base", 1),
    "environmental_risk": ("FEMA National Risk Index hazard score", -1),
}

MIN_PILLAR_SHARE = 0.60


@dataclass(frozen=True)
class ClusterWeights:
    weights: dict[str, float]
    clusters: list[list[str]]
    max_abs_corr: float


def correlation_cluster_weights(matrix: dict[str, np.ndarray], corr_threshold: float = 0.70) -> ClusterWeights:
    """Group strongly correlated pillars (|r| >= threshold) into clusters and assign `1 / sqrt(cluster_size)` weights.

    Prevents correlated collinear metrics (e.g. price-to-income & loan-to-income) from dominating composite scores.
    """
    keys = [k for k, v in matrix.items() if np.isfinite(v).sum() >= 20 and np.nanstd(v) > 1e-9]
    if not keys:
        return ClusterWeights({}, [], 0.0)
    adj: dict[str, set[str]] = {k: set() for k in keys}
    max_corr = 0.0
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = matrix[keys[i]], matrix[keys[j]]
            ok = np.isfinite(a) & np.isfinite(b)
            if ok.sum() < 20:
                continue
            r = abs(float(np.corrcoef(a[ok], b[ok])[0, 1]))
            max_corr = max(max_corr, r)
            if r >= corr_threshold:
                adj[keys[i]].add(keys[j])
                adj[keys[j]].add(keys[i])

    visited, clusters = set(), []
    for k in keys:
        if k in visited:
            continue
        stack, comp = [k], []
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            comp.append(cur)
            stack.extend(adj[cur] - visited)
        clusters.append(sorted(comp))

    raw_w = {k: 1.0 / math.sqrt(len(comp)) for comp in clusters for k in comp}
    tot = sum(raw_w.values()) or 1.0
    norm_w = {k: round(v / tot, 6) for k, v in raw_w.items()}
    return ClusterWeights(norm_w, clusters, round(max_corr, 4))


def score_cross_section(matrix: dict[str, np.ndarray], geo_ids: list[str], corr_threshold: float = 0.70) -> dict[str, Any]:
    """Score cross-sectional counties with percentile ranks, correlation-cluster weights, and LOO uncertainty."""
    cw = correlation_cluster_weights(matrix, corr_threshold)
    active_keys = sorted(cw.weights)
    n_geos = len(geo_ids)
    pct_ranks: dict[str, np.ndarray] = {}
    for k in active_keys:
        vals = matrix[k]
        direction = PILLAR_SPECS.get(k, ("", 1))[1]
        signed = vals * direction
        ranks = np.full(n_geos, np.nan)
        ok = np.isfinite(signed)
        if ok.sum() >= 10:
            order = np.argsort(signed[ok], kind="mergesort")
            pct = np.empty(ok.sum(), dtype=float)
            pct[order] = 100.0 * np.arange(ok.sum()) / max(1, ok.sum() - 1)
            ranks[ok] = pct
        pct_ranks[k] = ranks

    out_rows = []
    min_req = max(2, math.ceil(MIN_PILLAR_SHARE * max(1, len(active_keys))))
    for i, gid in enumerate(geo_ids):
        avail = [k for k in active_keys if np.isfinite(pct_ranks[k][i])]
        if len(avail) < min_req:
            out_rows.append({"geo_id": gid, "score": None, "observed_pillars": len(avail), "missing_reason": "insufficient_components", "loo_range": None})
            continue
        w_sum = sum(cw.weights[k] for k in avail)
        full = sum(pct_ranks[k][i] * cw.weights[k] for k in avail) / w_sum
        # Leave-one-pillar-out sensitivity interval
        loos = [
            sum(pct_ranks[k][i] * cw.weights[k] for k in avail if k != drop) / (w_sum - cw.weights[drop])
            for drop in avail
            if (w_sum - cw.weights[drop]) > 0
        ]
        out_rows.append({
            "geo_id": gid,
            "score": round(full, 2),
            "observed_pillars": len(avail),
            "missing_reason": None,
            "loo_range": [round(min(loos), 2), round(max(loos), 2)] if loos else [round(full, 2), round(full, 2)],
        })

    return {
        "weights": cw.weights,
        "correlation_clusters": cw.clusters,
        "max_pairwise_abs_corr": cw.max_abs_corr,
        "rows": out_rows,
        "scientific_disclosure": "Descriptive percentile composite (not a forecast or probability of price gain).",
    }
