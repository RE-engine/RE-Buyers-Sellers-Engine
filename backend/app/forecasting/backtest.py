"""Walk-forward (expanding origin) evaluation, a pooled ridge model, empirical intervals and error metrics.

Leakage rules, enforced here rather than by callers:
- A case is (geography, origin t, horizon h). Its truth becomes observable at truth_t = t + h, in the target's
  period units. At origin t, a model may train on and calibrate with only cases whose truth_t <= t.
- Feature standardization is fitted on those training rows only.
- Pooling across geographies uses only those past truths, so no other geography's contemporaneous outcome is
  seen. A geography-held-out ridge variant (folds by stable hash) measures reliance on a geography's own past.
"""
import hashlib
import math
from dataclasses import dataclass, field

import numpy as np

from backend.app.forecasting.baselines import baseline_forecasts


@dataclass
class Cases:
    geo: np.ndarray  # "type:id:vintage"
    geo_type: np.ndarray
    stratum: np.ndarray  # calibration group for intervals
    origin_t: np.ndarray  # integer period index of the latest observed period at the origin
    h: np.ndarray
    y: np.ndarray  # realized log change; NaN while the truth is unobserved
    level0: np.ndarray
    X: np.ndarray  # FEATURES
    scale: np.ndarray  # interval scale (1 or volatility * sqrt(h))
    mase_scale: np.ndarray
    origin_period: np.ndarray  # datetime64[D]
    target_period: np.ndarray
    origin_date: np.ndarray  # first date the origin information was available
    flags: np.ndarray  # ";"-joined case flags

    @property
    def truth_t(self) -> np.ndarray:
        return self.origin_t + self.h

    def __len__(self) -> int:
        return len(self.h)

    @classmethod
    def from_rows(cls, rows: list[dict]) -> "Cases":
        from backend.app.forecasting.baselines import FEATURES
        col = lambda k, dt=None: np.array([r[k] for r in rows], dtype=dt)  # noqa: E731
        X = np.array([[r[f] for f in FEATURES] for r in rows], dtype=float).reshape(len(rows), len(FEATURES))
        return cls(geo=col("geo", object), geo_type=col("geo_type", object), stratum=col("stratum", object),
                   origin_t=col("origin_t", np.int64), h=col("h", np.int64), y=col("y", float), level0=col("level0", float),
                   X=X, scale=col("scale", float), mase_scale=col("mase_scale", float),
                   origin_period=col("origin_period", "datetime64[D]"), target_period=col("target_period", "datetime64[D]"),
                   origin_date=col("origin_date", "datetime64[D]"), flags=col("flags", object))


def _ridge(X: np.ndarray, y: np.ndarray, lam: float):
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    y0 = y.mean()
    beta = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - y0))  # intercept unpenalized
    return lambda Xn: y0 + ((Xn - mu) / sd) @ beta


def geo_fold(geo: np.ndarray, k: int) -> np.ndarray:
    return np.array([int(hashlib.sha1(g.encode()).hexdigest()[:8], 16) % k for g in geo])


def ridge_walk_forward(c: Cases, cols: list[int], lam: float = 10.0, min_train: int = 200, folds: int | None = None) -> np.ndarray:
    pred = np.full(len(c), np.nan)
    if not cols:
        return pred
    X = c.X[:, cols]
    ok = np.isfinite(X).all(1)
    labeled = ok & np.isfinite(c.y)
    fold = geo_fold(c.geo, folds) if folds else None
    truth_t = c.truth_t
    for h in np.unique(c.h):
        H = c.h == h
        for t in np.unique(c.origin_t[H]):
            test = H & ok & (c.origin_t == t)
            train = H & labeled & (truth_t <= t)
            if not test.any():
                continue
            for k in range(folds or 1):
                tr, te = (train, test) if fold is None else (train & (fold != k), test & (fold == k))
                if tr.sum() >= min_train and te.any():
                    pred[te] = _ridge(X[tr], c.y[tr], lam)(X[te])
    return pred


def walk_forward(c: Cases, ridge_cols: list[int], seasonal: bool) -> dict[str, np.ndarray]:
    preds = baseline_forecasts(c.X, c.h)
    if not seasonal:
        preds.pop("seasonal_naive")
    preds["ridge"] = ridge_walk_forward(c, ridge_cols)
    preds["ridge_geo_holdout"] = ridge_walk_forward(c, ridge_cols, folds=5)
    return preds


def empirical_intervals(c: Cases, pred: np.ndarray, level: float = 0.8, window: int | None = None,
                        min_n: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """Interval at origin t from quantiles of scaled residuals whose truth was observable by t (same h, stratum)."""
    lo, hi = np.full(len(c), np.nan), np.full(len(c), np.nan)
    z = (c.y - pred) / c.scale
    have = np.isfinite(z)
    truth_t = c.truth_t
    q = [(1 - level) / 2, 1 - (1 - level) / 2]
    for h in np.unique(c.h):
        for s in np.unique(c.stratum[c.h == h]):
            G = (c.h == h) & (c.stratum == s)
            for t in np.unique(c.origin_t[G]):
                pool = G & have & (truth_t <= t)
                if window:
                    pool &= truth_t > t - window
                rows = G & (c.origin_t == t) & np.isfinite(pred) & np.isfinite(c.scale)
                if pool.sum() < min_n or not rows.any():
                    continue
                ql, qh = np.quantile(z[pool], q)
                lo[rows] = pred[rows] + ql * c.scale[rows]
                hi[rows] = pred[rows] + qh * c.scale[rows]
    return lo, hi


ACI_GAMMA = 0.25
ACI_GAMMAS = (0.05, 0.25)  # candidates fixed in advance; chosen on the selection window, never on the test window
ACI_ALPHA_BOUNDS = (0.01, 0.5)


def adaptive_intervals(c: Cases, pred: np.ndarray, level: float = 0.8, window: int | None = None, min_n: int = 50,
                       gamma: float = ACI_GAMMA) -> tuple[np.ndarray, np.ndarray]:
    """Adaptive conformal intervals (Gibbs and Candes, 2021) on the same residual pools as empirical_intervals.

    At origin t the miscoverage level is alpha_t = alpha + gamma * sum(alpha - miss_s) over earlier origins s whose
    truth was observable by t, where miss_s is the share of origin s outside its own interval. Residuals at one origin
    share common shocks (a recession year moves every county), so a pooled quantile alone under-covers after a regime
    change; the update widens or narrows later intervals by what earlier ones actually achieved. No unobserved truth
    is used: miss_s enters only once every truth of origin s is observable.
    """
    lo, hi = np.full(len(c), np.nan), np.full(len(c), np.nan)
    z = (c.y - pred) / c.scale
    have = np.isfinite(z)
    truth_t = c.truth_t  # computed property: read once
    alpha0 = 1 - level
    for h in np.unique(c.h):
        for s in np.unique(c.stratum[c.h == h]):
            G = (c.h == h) & (c.stratum == s)
            miss: dict[int, float] = {}
            seen_by: dict[int, int] = {}  # origin -> period when all its truths are observable
            for t in np.unique(c.origin_t[G]):
                at = G & (c.origin_t == t)
                seen_by[int(t)] = int(truth_t[at].max())
                pool = G & have & (truth_t <= t)
                if window:
                    pool &= truth_t > t - window
                rows = at & np.isfinite(pred) & np.isfinite(c.scale)
                if pool.sum() < min_n or not rows.any():
                    continue
                past = [m for o, m in miss.items() if seen_by[o] <= t]
                alpha = float(np.clip(alpha0 + gamma * sum(alpha0 - m for m in past), *ACI_ALPHA_BOUNDS))
                ql, qh = np.quantile(z[pool], [alpha / 2, 1 - alpha / 2])
                lo[rows] = pred[rows] + ql * c.scale[rows]
                hi[rows] = pred[rows] + qh * c.scale[rows]
                judged = rows & have
                if judged.any():  # read only at a later origin, once these truths are observable
                    miss[int(t)] = float(((c.y[judged] < lo[judged]) | (c.y[judged] > hi[judged])).mean())
    return lo, hi


def interval_score(y: np.ndarray, lo: np.ndarray, hi: np.ndarray, level: float, mask: np.ndarray) -> float | None:
    """Mean Winkler interval score (Gneiting and Raftery, 2007) in log units: width plus 2/alpha times each miss.

    A proper scoring rule for central intervals, so it rewards narrow intervals only when they still cover."""
    m = mask & np.isfinite(y) & np.isfinite(lo) & np.isfinite(hi)
    if not m.any():
        return None
    a = 1 - level
    yy, l, u = y[m], lo[m], hi[m]
    return float(np.mean((u - l) + 2 / a * np.clip(l - yy, 0, None) + 2 / a * np.clip(yy - u, 0, None)))


@dataclass
class Metrics:
    n: int
    n_origins: int
    mae: float | None = None
    rmse: float | None = None
    mase: float | None = None
    mase_undefined: str | None = None
    wape: float | None = None
    wape_undefined: str | None = None
    directional_accuracy: float | None = None
    skill_vs_naive: float | None = None
    interval_n: int = 0
    interval_coverage: float | None = None
    interval_width: float | None = None
    extra: dict = field(default_factory=dict)


def _f(x) -> float | None:
    return None if x is None or not math.isfinite(x) else float(x)


def metrics(c: Cases, pred: np.ndarray, naive: np.ndarray, lo: np.ndarray, hi: np.ndarray, rows: np.ndarray) -> Metrics:
    """Errors in growth units (proportions). rows selects the evaluation slice; only scored rows count."""
    r = rows & np.isfinite(pred) & np.isfinite(c.y)
    n = int(r.sum())
    if n == 0:
        return Metrics(n=0, n_origins=0)
    y, p = c.y[r], pred[r]
    err = np.expm1(p) - np.expm1(y)
    m = Metrics(n=n, n_origins=len(np.unique(c.origin_t[r])), mae=_f(np.abs(err).mean()), rmse=_f(np.sqrt((err ** 2).mean())))
    s = c.mase_scale[r]
    valid = np.isfinite(s) & (s > 0)
    if valid.any():
        m.mase = _f((np.abs(p - y)[valid] / s[valid]).mean())
        if not valid.all():
            m.extra["mase_rows_excluded_zero_or_missing_scale"] = int((~valid).sum())
    else:
        m.mase_undefined = "zero_or_missing_scale"
    actual = c.level0[r] * np.exp(y)
    denom = np.abs(actual).sum()
    if denom > 0:
        m.wape = _f(np.abs(c.level0[r] * np.exp(p) - actual).sum() / denom)
    else:
        m.wape_undefined = "zero_denominator"
    moved = (y != 0) & (p != 0)
    if moved.any():
        m.directional_accuracy = _f((np.sign(p[moved]) == np.sign(y[moved])).mean())
    nv = naive[r]
    base = np.abs(np.expm1(nv) - np.expm1(y)).mean()
    m.skill_vs_naive = _f(1 - m.mae / base) if base > 0 else None
    li, hi_ = lo[r], hi[r]
    has = np.isfinite(li) & np.isfinite(hi_)
    m.interval_n = int(has.sum())
    if has.any():
        m.interval_coverage = _f(((y[has] >= li[has]) & (y[has] <= hi_[has])).mean())
        m.interval_width = _f((np.expm1(hi_[has]) - np.expm1(li[has])).mean())
    return m


CANDIDATES = ("naive", "drift_short", "drift_long", "seasonal_naive", "ridge")  # in order of simplicity


def select_model(c: Cases, preds: dict[str, np.ndarray], rows: np.ndarray, min_share: float = 0.8, margin: float = 0.01) -> str:
    """Pick on the selection window only. Eligible models score >= min_share of naive's rows; all eligible models are
    compared on their common rows; a more complex model must beat the simpler incumbent's skill by margin."""
    base = rows & np.isfinite(c.y)
    eligible = [m for m in CANDIDATES if m in preds and (base & np.isfinite(preds[m])).sum() >= min_share * base.sum() > 0]
    if not eligible:
        return "naive"
    common = base & np.logical_and.reduce([np.isfinite(preds[m]) for m in eligible])
    best, best_skill = "naive", 0.0
    for name in eligible[1:] if eligible[0] == "naive" else eligible:
        m = metrics(c, preds[name], preds["naive"], preds[name], preds[name], common)
        if m.skill_vs_naive is not None and m.skill_vs_naive > best_skill + (margin if best != "naive" else 0):
            best, best_skill = name, m.skill_vs_naive
    return best


STATUS_TEXT = {
    "insufficient_history": "No out-of-sample test cases exist for this horizon.",
    "insufficient_test_origins": "Fewer than three out-of-sample forecast origins; the evidence is too thin to judge.",
    "baseline_only": "No model beat the naive (no-change) baseline out of sample; the published forecast is that baseline.",
    "poor_calibration": "Point forecasts beat the naive baseline out of sample, but interval coverage missed the nominal level by more than 10 points: treat the intervals as unreliable.",
    "passes_backtest_pending_approval": "Beat the naive baseline out of sample on point-in-time vintages with intervals near nominal coverage. Experimental until an owner approves the target.",
    "passes_retrospective_backtest_pending_approval": "Beat the naive baseline out of sample with intervals near nominal coverage, but on revised (final-vintage) history, so real-time accuracy may be lower. Experimental until an owner approves the target.",
}


def status(selected: str, test: Metrics, level: float, tolerance: float = 0.1, min_origins: int = 3, revised: bool = False) -> str:
    """Status labels never claim production validity: owner approval is required (decision 0001)."""
    if test.n == 0:
        return "insufficient_history"
    if test.n_origins < min_origins:
        return "insufficient_test_origins"
    if selected == "naive" or test.skill_vs_naive is None or test.skill_vs_naive <= 0:
        return "baseline_only"
    if test.interval_coverage is None or abs(test.interval_coverage - level) > tolerance:
        return "poor_calibration"
    return "passes_retrospective_backtest_pending_approval" if revised else "passes_backtest_pending_approval"
