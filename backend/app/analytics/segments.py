"""Market segmentation (Task 10): fixed-seed k-means on standardized ACS 5-year housing features.

Descriptive grouping of similar markets, not a rating, a prediction or a recommendation. Spec: docs/specs/segmentation.md.

- One release: the latest ACS 5-year release in the snapshot, so every geography is measured over the same window.
- Features are housing-market measures only. Protected characteristics and proxies for them (race, ethnicity, sex,
  familial status such as households with children, disability, religion, national origin) are never used.
- Only geographies whose every feature is present and reliable (CV <= 30%) fit the model; the others are assigned to
  the nearest centroid and flagged. Geographies missing a feature get no segment.
- k is chosen from K_RANGE by silhouette among the k whose subsample stability (adjusted Rand index) is at least
  STABLE_ARI; if none qualifies the result is published with `stable: false`.

Usage: uv run python -m backend.app.analytics.segments [--snapshot ID] [--data-dir data]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np

from pipelines.common.sql import path_literal

SEGMENTS_VERSION = "3"  # 2: per-feature standard errors (z scale) for peer robustness; 3: fitted_medians
SEED = 20261205
K_RANGE = range(3, 9)
N_INIT = 10
BOOTSTRAPS = 20
SUBSAMPLE = 0.8
STABLE_ARI = 0.75
MAX_CV = 30.0
GEO_TYPES = ("county", "metro")
# (metric, transform). Log for skewed dollar and size measures. Price-to-income is left out: it is the difference of
# the two logged dollar features and would double-weight them.
FEATURES = (
    ("acs_median_home_value", "log"),
    ("acs_median_household_income", "log"),
    ("acs_population", "log"),
    ("acs_homeownership_rate", "identity"),
    ("acs_vacancy_rate", "identity"),
    ("acs_moved_past_year_rate", "identity"),
    ("acs_moved_from_different_state_rate", "identity"),
    ("acs_owner_cost_burden_share", "identity"),
    ("acs_renter_cost_burden_share", "identity"),
)
ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------- algorithms (pure numpy, deterministic by seed)

def _sqdist(X: np.ndarray, C: np.ndarray) -> np.ndarray:
    d = (X * X).sum(1)[:, None] + (C * C).sum(1)[None, :] - 2 * X @ C.T
    return np.maximum(d, 0)


def _kmeanspp(X: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    C = [X[rng.integers(len(X))]]
    for _ in range(1, k):
        d = _sqdist(X, np.array(C)).min(1)
        C.append(X[rng.choice(len(X), p=d / d.sum())] if d.sum() > 0 else X[rng.integers(len(X))])
    return np.array(C)


def kmeans(X: np.ndarray, k: int, seed: int, n_init: int = N_INIT, max_iter: int = 300) -> tuple[np.ndarray, np.ndarray, float]:
    """Lloyd's algorithm with k-means++ starts; the best of n_init by inertia. Returns (labels, centers, inertia)."""
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(n_init):
        C = _kmeanspp(X, k, rng)
        for _ in range(max_iter):
            d = _sqdist(X, C)
            lab = d.argmin(1)
            new = np.array([X[lab == j].mean(0) if (lab == j).any() else X[d.min(1).argmax()] for j in range(k)])
            if np.allclose(new, C):
                break
            C = new
        d = _sqdist(X, C)
        lab = d.argmin(1)
        inertia = float(d[np.arange(len(X)), lab].sum())
        if best is None or inertia < best[2] - 1e-9:
            best = (lab, C, inertia)
    return best


def silhouette(X: np.ndarray, lab: np.ndarray) -> float:
    """Mean silhouette width (Euclidean); singletons score 0 by convention."""
    ks, own = np.unique(lab, return_inverse=True)
    if len(ks) < 2:
        return float("nan")
    D = np.sqrt(_sqdist(X, X))
    O = np.zeros((len(X), len(ks)))
    O[np.arange(len(X)), own] = 1
    S, cnt = D @ O, O.sum(0)
    rows = np.arange(len(X))
    n_own = cnt[own] - 1
    a = np.where(n_own > 0, S[rows, own] / np.maximum(n_own, 1), 0)
    other = S / cnt
    other[rows, own] = np.inf
    b = other.min(1)
    s = np.where(n_own > 0, (b - a) / np.maximum(np.maximum(a, b), 1e-12), 0)
    return float(s.mean())


def davies_bouldin(X: np.ndarray, lab: np.ndarray, C: np.ndarray) -> float:
    ks = np.unique(lab)
    S = np.array([np.sqrt(((X[lab == j] - C[j]) ** 2).sum(1)).mean() for j in ks])
    M = np.sqrt(_sqdist(C[ks], C[ks]))
    with np.errstate(divide="ignore", invalid="ignore"):
        R = (S[:, None] + S[None, :]) / M
    np.fill_diagonal(R, -np.inf)
    return float(R.max(1).mean())


def adjusted_rand(a: np.ndarray, b: np.ndarray) -> float:
    _, ai = np.unique(a, return_inverse=True)
    _, bi = np.unique(b, return_inverse=True)
    M = np.zeros((ai.max() + 1, bi.max() + 1))
    np.add.at(M, (ai, bi), 1)
    comb = lambda x: x * (x - 1) / 2  # noqa: E731
    sij, sa, sb, n = comb(M).sum(), comb(M.sum(1)).sum(), comb(M.sum(0)).sum(), comb(len(a))
    expected = sa * sb / n if n else 0
    top = (sa + sb) / 2 - expected
    return float((sij - expected) / top) if top else 1.0


def stability(X: np.ndarray, k: int, full: np.ndarray, seed: int, bootstraps: int = BOOTSTRAPS) -> list[float]:
    """ARI between the full fit and fits on random 80% subsamples, compared on the subsampled rows."""
    rng = np.random.default_rng(seed + 7919 * k)
    out = []
    for b in range(bootstraps):
        idx = rng.choice(len(X), int(SUBSAMPLE * len(X)), replace=False)
        lab, _, _ = kmeans(X[idx], k, seed + b + 1, n_init=4)
        out.append(adjusted_rand(full[idx], lab))
    return out


def standardize(V: np.ndarray, fit: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Winsorize at the fit set's 1st/99th percentiles, then z-score with the fit set's mean and SD."""
    lo, hi = np.percentile(V[fit], 1, axis=0), np.percentile(V[fit], 99, axis=0)
    W = np.clip(V, lo, hi)
    mu, sd = W[fit].mean(0), W[fit].std(0)
    sd[sd == 0] = 1
    return (W - mu) / sd, mu, sd, np.vstack([lo, hi])


def choose_k(Z: np.ndarray, seed: int = SEED, k_range=K_RANGE) -> tuple[int, list[dict], dict]:
    cands, fits = [], {}
    for k in k_range:
        lab, C, inertia = kmeans(Z, k, seed)
        aris = stability(Z, k, lab, seed)
        cands.append({"k": k, "inertia": inertia, "silhouette": silhouette(Z, lab), "davies_bouldin": davies_bouldin(Z, lab, C),
                      "stability_mean_ari": float(np.mean(aris)), "stability_p10_ari": float(np.percentile(aris, 10))})
        fits[k] = (lab, C)
    stable = [c for c in cands if c["stability_mean_ari"] >= STABLE_ARI]
    pick = max(stable, key=lambda c: (c["silhouette"], -c["k"])) if stable else max(cands, key=lambda c: (c["stability_mean_ari"], -c["k"]))
    return pick["k"], cands, fits


# ---------------------------------------------------------------- snapshot step

def _latest_acs5(con) -> tuple[str, str] | None:
    r = con.execute("""SELECT release_id, min(available_from) FROM observations
                       WHERE product = 'acs5' AND release_id NOT LIKE '%..%' AND metric_code = ?
                       GROUP BY 1 ORDER BY max(period_end) DESC, 1 DESC LIMIT 1""", [FEATURES[0][0]]).fetchone()
    return (r[0], r[1]) if r else None


def _matrix(con, geo_type: str, release_id: str):
    codes = [f for f, _ in FEATURES]
    rows = con.execute(f"""
        SELECT geo_id, geo_vintage, metric_code, value,
               CASE WHEN moe IS NULL THEN 0 WHEN value = 0 THEN NULL ELSE moe / 1.645 / abs(value) * 100 END AS cv,
               coalesce(moe, 0) / 1.645 AS se
        FROM observations
        WHERE release_id = ? AND geo_type = ? AND category = '' AND metric_code IN ({','.join('?' * len(codes))})""",
                       [release_id, geo_type, *codes]).fetchall()
    keys = sorted({(r[0], r[1]) for r in rows})
    pos = {k: i for i, k in enumerate(keys)}
    V = np.full((len(keys), len(codes)), np.nan)
    CV = np.full((len(keys), len(codes)), np.nan)
    SE = np.full((len(keys), len(codes)), np.nan)
    col = {c: j for j, c in enumerate(codes)}
    for gid, gv, code, val, cv, se in rows:
        i, j = pos[(gid, gv)], col[code]
        V[i, j] = np.nan if val is None else val
        CV[i, j] = np.nan if cv is None else cv  # NaN CV (zero estimate with a margin) counts as unreliable
        SE[i, j] = se  # 0 where the estimate has no published margin (controlled totals)
    return keys, V, CV, SE


def _describe(zc: np.ndarray) -> str:
    """Neutral text from the centroid's standardized profile: up to three features at least 0.5 SD from the mean."""
    words = {"acs_median_home_value": "home values", "acs_median_household_income": "household incomes",
             "acs_population": "population", "acs_homeownership_rate": "homeownership", "acs_vacancy_rate": "vacancy",
             "acs_moved_past_year_rate": "recent moves", "acs_moved_from_different_state_rate": "moves from other states",
             "acs_owner_cost_burden_share": "owner cost burden", "acs_renter_cost_burden_share": "renter cost burden"}
    order = np.argsort(-np.abs(zc))
    parts = [f"{'higher' if zc[j] > 0 else 'lower'} {words[FEATURES[j][0]]}" for j in order[:3] if abs(zc[j]) >= 0.5]
    return ("; ".join(parts) or "close to the average on every feature").capitalize()


def segment_type(con, geo_type: str, release_id: str, seed: int = SEED, k_range=K_RANGE) -> tuple[dict, dict] | None:
    keys, V, CV, SE = _matrix(con, geo_type, release_id)
    if not keys:
        return None
    X = V.copy()
    for j, (_, tr) in enumerate(FEATURES):
        if tr == "log":
            X[:, j] = np.log(np.where(X[:, j] > 0, X[:, j], np.nan))
    complete = np.isfinite(X).all(1)
    fit = complete & (np.nan_to_num(CV, nan=np.inf) <= MAX_CV).all(1)
    if fit.sum() < 10 * max(k_range):
        return None
    Z, mu, sd, clip = standardize(np.where(np.isfinite(X), X, 0), fit)
    # Sampling error on the z scale: SE / value for logged features (delta method), SE for the others, over the SD.
    SEt = SE.copy()
    for j, (_, tr) in enumerate(FEATURES):
        if tr == "log":
            SEt[:, j] = SE[:, j] / np.where(V[:, j] > 0, V[:, j], np.nan)
    SEz = SEt / sd
    k, cands, fits = choose_k(Z[fit], seed, k_range)
    _, C = fits[k]
    # Stable naming: segments numbered by centroid home value, lowest first.
    order = np.argsort(C[:, 0])
    C = C[order]
    d = np.sqrt(_sqdist(Z, C))
    lab = d.argmin(1)
    srt = np.sort(d, 1)
    segs = []
    for s in range(k):
        m = complete & (lab == s)
        segs.append({"segment": s + 1, "members": int(m.sum()), "fitted_members": int((m & fit).sum()),
                     "description": _describe(C[s]),
                     "centroid_z": {f: round(float(C[s, j]), 3) for j, (f, _) in enumerate(FEATURES)},
                     "medians": {f: float(np.median(V[m, j])) for j, (f, _) in enumerate(FEATURES)} if m.any() else {},
                     # Over the members the centroids were fitted on (no feature with CV > 30%), as the centroids are.
                     "fitted_medians": {f: float(np.median(V[m & fit, j])) for j, (f, _) in enumerate(FEATURES)}
                     if (m & fit).any() else {}})
    rows = {"geo_type": [], "geo_id": [], "geo_vintage": [], "segment": [], "fitted": [], "distance": [], "margin": []}
    zcols = {f"z_{f}": [] for f, _ in FEATURES} | {f"se_{f}": [] for f, _ in FEATURES}
    for i, (gid, gv) in enumerate(keys):
        if not complete[i]:
            continue
        rows["geo_type"].append(geo_type)
        rows["geo_id"].append(gid)
        rows["geo_vintage"].append(gv)
        rows["segment"].append(int(lab[i]) + 1)
        rows["fitted"].append(bool(fit[i]))
        rows["distance"].append(float(srt[i, 0]))
        rows["margin"].append(float(srt[i, 1] - srt[i, 0]))
        for j, (f, _) in enumerate(FEATURES):
            zcols[f"z_{f}"].append(float(Z[i, j]))
            zcols[f"se_{f}"].append(float(SEz[i, j]))
    pick = next(c for c in cands if c["k"] == k)
    summary = {"k": k, "stable": pick["stability_mean_ari"] >= STABLE_ARI, "candidates": cands,
               "n_fit": int(fit.sum()), "n_assigned_low_reliability": int((complete & ~fit).sum()),
               "n_without_segment": int((~complete).sum()), "segments": segs,
               "standardization": {"mean": mu.tolist(), "sd": sd.tolist(), "winsor": clip.tolist()}}
    return summary, {**rows, **zcols}


PEER_DRAWS = 200


def peer_robustness(target: int, Z: np.ndarray, SEz: np.ndarray, peers: list[int], clip: tuple[np.ndarray, np.ndarray] | None,
                    draws: int = PEER_DRAWS, seed: int = SEED) -> np.ndarray:
    """Share of redraws in which each of `peers` stays among the len(peers) nearest markets to `target`.

    Each redraw perturbs every market's features (target included) by independent normal sampling error with the
    published ACS standard error, re-applies the winsorization bounds, and recomputes the nearest set. Errors across
    features of one market are treated as independent (ACS publishes no covariances), so this is an approximation.
    A share near 1 means the comparison is not an artifact of survey noise; near the base rate, it is.
    """
    rng = np.random.default_rng(seed)
    k, n = len(peers), len(Z)
    others = np.arange(n) != target
    hits = np.zeros(k)
    S = np.nan_to_num(SEz, nan=0.0)
    for _ in range(draws):
        D = Z + S * rng.standard_normal(Z.shape)
        if clip is not None:
            D = np.clip(D, clip[0], clip[1])
        d = ((D - D[target]) ** 2).sum(1)
        d[~others] = np.inf
        top = np.argpartition(d, k - 1)[:k] if k < n - 1 else np.flatnonzero(others)
        hits += np.isin(peers, top)
    return hits / draws


def run(snapshot_id: str, data_dir: Path) -> dict:
    from pipelines.build import output_dir
    out = output_dir(data_dir, snapshot_id)
    if not (out / "build.json").is_file():
        raise FileNotFoundError(f"snapshot {snapshot_id} is not built")
    t0 = time.perf_counter()
    con = duckdb.connect(config={"memory_limit": "1GB"})
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet({path_literal(out / 'observations.parquet')})")
    rel = _latest_acs5(con)
    report = {"snapshot_id": snapshot_id, "segments_version": SEGMENTS_VERSION, "seed": SEED,
              "built_at": datetime.now(timezone.utc).isoformat(), "features": [f for f, _ in FEATURES],
              "release_id": rel[0] if rel else None, "available_from": str(rel[1]) if rel and rel[1] else None, "geo_types": {}}
    parts = []
    for gt in GEO_TYPES if rel else ():
        res = segment_type(con, gt, rel[0])
        if res is None:
            report["geo_types"][gt] = {"status": "insufficient_data"}
            continue
        summary, cols = res
        report["geo_types"][gt] = summary
        parts.append(cols)
    if parts:
        cols = {k: np.concatenate([np.asarray(p[k]) for p in parts]) for k in parts[0]}
        cols["release_id"] = np.full(len(cols["geo_id"]), rel[0], object)
        tmp = out / f".segments.parquet.{os.getpid()}.tmp"
        con.register("seg", {k: (v.astype(object) if v.dtype.kind in "OU" else v) for k, v in cols.items()})
        con.execute(f"COPY (SELECT * FROM seg) TO {path_literal(tmp)} (FORMAT parquet)")
        os.replace(tmp, out / "segments.parquet")
    report["seconds"] = round(time.perf_counter() - t0, 1)
    tmp = out / f".segments_run.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(report, indent=2))
    os.replace(tmp, out / "segments_run.json")
    con.close()
    return report


def main() -> int:
    from pipelines.common.snapshot import current_snapshot
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    a = ap.parse_args()
    data = a.data_dir.resolve()
    snap = a.snapshot or current_snapshot(data)
    if not snap:
        print("no current snapshot", file=sys.stderr)
        return 2
    r = run(snap, data)
    print(json.dumps({k: v for k, v in r.items() if k != "geo_types"} | {
        "geo_types": {g: {k: v for k, v in s.items() if k in ("k", "stable", "n_fit", "n_assigned_low_reliability", "n_without_segment", "status")}
                      for g, s in r["geo_types"].items()}}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
