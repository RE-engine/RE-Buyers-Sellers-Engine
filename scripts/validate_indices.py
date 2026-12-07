"""Out-of-sample check of the market indices against later metro house-price change (experimental evidence only).

For each origin date (June 30 of each year), the indices are rebuilt with `as_of` = origin, so every input was
available on that date (strict `available_from`). FHFA has no verified availability date, so no FHFA value enters an
as-of index: price momentum and volatility drop out, and the outcome cannot leak into the score.

Outcome: log change of the FHFA all-transactions index (NSA) from the quarter ending on the origin date to three
quarters later (9 months, under the 12-month limit). FHFA history is today's revision (flag revised_vintage_values).

Baselines, scored the same way:
- momentum: trailing four-quarter change ending at the latest quarter FHFA would have published by the origin
  (period end + 63 days), using revised values (which flatters this baseline);
- population growth alone (PEP, latest vintage available);
- no skill: a correlation of zero.

Weighting comparison, for each index with components (scored the same way, on the metros the index scores):
- equal: the published index (mean of directional percentile ranks);
- each component alone;
- pca: weights of the first principal component of the components' ranks at that origin (unsupervised, uses only
  that origin's inputs; sign chosen so the weights sum to a positive number);
- validated: ridge weights (lambda 1, standardized ranks) fitted on earlier origins only, and only those whose outcome
  was published by this origin (outcome quarter end + 63 days <= origin). Needs two such origins.

Statistic: Spearman rank correlation across metros at each origin, with a Fisher-z 95% interval; across origins,
the mean with a t interval on the origin values (origins are the independent units), and the paired mean difference
from the momentum baseline.

Usage: uv run python scripts/validate_indices.py [--data-dir data] [--snapshot snap-...] [--json out.json]
"""
import argparse
import json
import math
import os
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.analytics import indices as ix  # noqa: E402
from backend.app.services.store import Store  # noqa: E402

HORIZON_QUARTERS = 3
LAG = timedelta(days=63)  # FHFA release lag (configs/catalog.yaml)
import numpy as np  # noqa: E402

T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23, 11: 2.20}


def spearman(a: dict[str, float], b: dict[str, float]) -> tuple[float | None, int]:
    keys = sorted(a.keys() & b.keys())
    if len(keys) < 30:
        return None, len(keys)
    ra = ix.percentile_ranks({k: a[k] for k in keys}, 1)
    rb = ix.percentile_ranks({k: b[k] for k in keys}, 1)
    x, y = [ra[k] for k in keys], [rb[k] for k in keys]
    return statistics.correlation(x, y), len(keys)


def fisher_ci(r: float, n: int) -> list[float]:
    z, se = math.atanh(max(min(r, 0.999999), -0.999999)), 1 / math.sqrt(n - 3)
    return [round(math.tanh(z - 1.96 * se), 3), round(math.tanh(z + 1.96 * se), 3)]


def mean_ci(vals: list[float]) -> dict:
    n = len(vals)
    if n == 0:
        return {"n_origins": 0}
    m = statistics.fmean(vals)
    if n < 2:
        return {"mean": round(m, 3), "n_origins": n}
    half = T95.get(n - 1, 2.0) * statistics.stdev(vals) / math.sqrt(n)
    return {"mean": round(m, 3), "ci95": [round(m - half, 3), round(m + half, 3)], "n_origins": n}


def pca_scores(M: np.ndarray) -> np.ndarray:
    Z = (M - M.mean(0)) / np.where(M.std(0) > 0, M.std(0), 1)
    w = np.linalg.eigh(np.cov(Z, rowvar=False))[1][:, -1]
    return Z @ (w if w.sum() >= 0 else -w)


def validated_scores(history: list[tuple[np.ndarray, np.ndarray]], M: np.ndarray, lam: float = 1.0) -> np.ndarray | None:
    """Ridge of outcome rank on component ranks, pooled over earlier origins (each standardized within its origin)."""
    if len(history) < 2:
        return None
    std = lambda A: (A - A.mean(0)) / np.where(A.std(0) > 0, A.std(0), 1)  # noqa: E731
    X = np.vstack([std(h[0]) for h in history])
    y = np.concatenate([(h[1] - h[1].mean()) / (h[1].std() or 1) for h in history])
    beta = np.linalg.solve(X.T @ X + lam * np.eye(X.shape[1]), X.T @ y)
    return std(M) @ beta


def quarter_end(d: date) -> date:
    """Last calendar quarter end on or before d."""
    q = _month_end(date(d.year, (d.month - 1) // 3 * 3 + 3, 1))
    return q if q <= d else shift_quarters(q, -1)


def _month_end(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1) - timedelta(days=1)


def shift_quarters(q: date, k: int) -> date:
    m = q.year * 12 + q.month - 1 + 3 * k
    return _month_end(date(m // 12, m % 12 + 1, 1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--snapshot")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    snap = Store(a.data_dir.resolve()).get(a.snapshot)
    cur = snap.cursor()
    hpi: dict[str, dict[date, float]] = {}
    for g, pe, v in cur.execute("""SELECT geo_id, period_end, value FROM observations_by_metric WHERE metric_code = 'fhfa_hpi_at_nsa'
                                   AND geo_type = 'metro' AND geo_vintage = 'cbsa2023' AND category = 'quarterly'
                                   AND value > 0""").fetchall():
        hpi.setdefault(g, {})[pe] = v
    last_q = max(max(s) for s in hpi.values())
    origins = [date(y, 6, 30) for y in range(2015, 2027) if shift_quarters(date(y, 6, 30), HORIZON_QUARTERS) <= last_q]
    tested = ("buyer_demand", "supply_demand_imbalance", "migration_momentum", "opportunity")
    per_origin, rho = [], {k: [] for k in (*tested, "baseline_momentum", "baseline_population_growth")}
    diffs = {k: [] for k in tested}
    weighted = ("buyer_demand", "supply_demand_imbalance", "migration_momentum")
    wrho: dict[str, dict[str, list[float]]] = {n: {} for n in weighted}
    past: dict[str, list[tuple[date, tuple, np.ndarray, np.ndarray]]] = {n: [] for n in weighted}
    for o in origins:
        q0, q1 = quarter_end(o), shift_quarters(quarter_end(o), HORIZON_QUARTERS)
        outcome = {g: 100 * math.log(s[q1] / s[q0]) for g, s in hpi.items() if q0 in s and q1 in s}
        known = [q for q in sorted({q for s in hpi.values() for q in s}) if q + LAG <= o]
        mom = {}
        if known:
            k1 = known[-1]
            k0 = shift_quarters(k1, -4)
            mom = {g: math.log(s[k1] / s[k0]) for g, s in hpi.items() if k1 in s and k0 in s}
        t = ix.IndexTable(cur, "metro", o)
        row = {"origin": str(o), "outcome": f"{q0} to {q1}", "metros_with_outcome": len(outcome),
               "components_available": sorted(t.components)}
        for name, scores in [(n, {g: s["score"] for g, s in t.scores[n].items() if s["score"] is not None}) for n in tested] + \
                [("baseline_momentum", mom),
                 ("baseline_population_growth", t.components["population_growth"].values if "population_growth" in t.components else {})]:
            r, n = spearman(scores, outcome)
            row[name] = None if r is None else {"spearman": round(r, 3), "n": n, "ci95": fisher_ci(r, n)}
            if r is not None:
                rho[name].append(r)
        row["weighting"] = {}
        for name in weighted:
            comps = sorted(t.active_components(name))
            geos = sorted(g for g, sc in t.scores[name].items() if sc["score"] is not None and g in outcome
                          and all(k[0] in sc["parts"] for k in comps))
            if len(comps) < 2 or len(geos) < 30:
                continue
            M = np.array([[t.scores[name][g]["parts"][k[0]] for k in comps] for g in geos], float)
            out_rank = np.array([outcome[g] for g in geos], float)
            out_rank = np.argsort(np.argsort(out_rank)).astype(float)
            cand = {"equal": M.mean(1), "pca": pca_scores(M), **{f"only:{k[0]}": M[:, i] for i, k in enumerate(comps)}}
            hist = [(Mh, yh) for (oh, ch, Mh, yh) in past[name] if ch == tuple(comps) and shift_quarters(quarter_end(oh), HORIZON_QUARTERS) + LAG <= o]
            v = validated_scores(hist, M)
            if v is not None:
                cand["validated"] = v
            res = {}
            for k, sc in cand.items():
                r, n = spearman(dict(zip(geos, sc)), dict(zip(geos, out_rank)))
                if r is not None:
                    res[k] = round(r, 3)
                    wrho[name].setdefault(k, []).append(r)
            row["weighting"][name] = {"components": [k[0] for k in comps], "n": len(geos), "spearman": res}
            past[name].append((o, tuple(comps), M, out_rank))
        for name in tested:
            if row[name] and row["baseline_momentum"]:
                diffs[name].append(row[name]["spearman"] - row["baseline_momentum"]["spearman"])
        per_origin.append(row)
    summary = {k: mean_ci(v) for k, v in rho.items()}
    summary.update({f"{k}_minus_momentum": mean_ci(v) for k, v in diffs.items()})
    summary["weighting"] = {n: {k: mean_ci(v) for k, v in d.items()} for n, d in wrho.items()}
    out = {"snapshot_id": snap.snapshot_id, "index_version": ix.INDEX_VERSION, "geo_type": "metro",
           "horizon_quarters": HORIZON_QUARTERS, "horizon_months": 3 * HORIZON_QUARTERS,
           "outcome": "log change of FHFA all-transactions NSA index (revised history)", "flags": ["revised_vintage_values", "experimental"],
           "summary": summary, "per_origin": per_origin}
    text = json.dumps(out, indent=2, default=str)
    if a.json:
        a.json.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
