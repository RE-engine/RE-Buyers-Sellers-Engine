"""Descriptive statistics over cross-sections of geographies: distributions, robust outliers and pairwise association.

Pure functions on plain lists, so they are testable against hand-computed values. They describe; they do not
predict, and an association between area-level values says nothing about households or causes (ecological data).
"""
import math

import numpy as np

MIN_N = 30  # below this, distribution shapes and correlations are too unstable to report
PERCENTILES = (1, 5, 10, 25, 50, 75, 90, 95, 99)
OUTLIER_Z = 3.5  # Iglewicz and Hoaglin's cut-off for the modified z-score


def describe(values: list[float], bins: int = 20) -> dict:
    x = np.asarray(values, dtype=float)
    q = np.percentile(x, PERCENTILES)
    counts, edges = np.histogram(x, bins=bins)
    return {
        "n": int(x.size), "mean": float(x.mean()), "sd": float(x.std(ddof=1)) if x.size > 1 else None,
        "min": float(x.min()), "max": float(x.max()),
        "percentiles": {f"p{p}": float(v) for p, v in zip(PERCENTILES, q)},
        "iqr": float(q[PERCENTILES.index(75)] - q[PERCENTILES.index(25)]),
        "skewness": _skew(x),
        "histogram": [{"from": float(edges[i]), "to": float(edges[i + 1]), "count": int(c)} for i, c in enumerate(counts)],
    }


def _skew(x: np.ndarray) -> float | None:
    if x.size < 3 or x.std() == 0:
        return None
    n, m, s = x.size, x.mean(), x.std(ddof=0)
    g1 = float(((x - m) ** 3).mean() / s ** 3)
    return g1 * math.sqrt(n * (n - 1)) / (n - 2)  # adjusted Fisher-Pearson coefficient


def robust_z(values: list[float]) -> list[float | None]:
    """Modified z-scores, 0.6745 (x - median) / MAD. None for every value when the MAD is zero (no spread to scale by)."""
    x = np.asarray(values, dtype=float)
    med = np.median(x)
    mad = np.median(np.abs(x - med))
    if mad == 0:
        return [None] * x.size
    return [float(v) for v in 0.6745 * (x - med) / mad]


def rankdata(x: np.ndarray) -> np.ndarray:
    """Average ranks (1-based), ties sharing the mean of their positions."""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(x.size, dtype=float)
    xs = x[order]
    i = 0
    while i < x.size:
        j = i
        while j + 1 < x.size and xs[j + 1] == xs[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def association(xs: list[float], ys: list[float]) -> dict:
    """Pearson r with a 95% Fisher-z interval, and Spearman rho (Pearson on average ranks)."""
    x, y = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    n = x.size
    if n < 4 or x.std() == 0 or y.std() == 0:
        return {"n": int(n), "pearson_r": None, "pearson_ci95": None, "spearman_rho": None}
    r = float(np.corrcoef(x, y)[0, 1])
    rho = float(np.corrcoef(rankdata(x), rankdata(y))[0, 1])
    z, se = math.atanh(max(min(r, 0.999999), -0.999999)), 1 / math.sqrt(n - 3)
    return {"n": int(n), "pearson_r": r, "pearson_ci95": [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)], "spearman_rho": rho,
            "r_squared": r * r}
