"""Point-in-time features and baseline forecasts. Everything works in log levels; a forecast is the log change
from the origin level, so growth = expm1(forecast). Inputs are only the history available at the origin."""
import math

import numpy as np

# Feature columns, in this order, for every case.
FEATURES = ("g1", "g_short", "g_long", "seasonal")


def features(history: np.ndarray, h: int, short: int, long: int, season: int | None) -> dict:
    """history: log levels at consecutive periods, the last one being the origin (latest available) period."""
    d = np.diff(history)
    n = len(d)
    nan = math.nan
    return {
        "g1": d[-1] if n >= 1 else nan,
        "g_short": d[-short:].mean() if n >= short else nan,
        "g_long": d[-long:].mean() if n >= long else nan,
        # Change over the same h periods one season earlier (seasonal naive), e.g. Q2->Q4 last year.
        "seasonal": history[-1 - season + h] - history[-1 - season] if season and len(history) > season else nan,
        "vol": d[-long:].std(ddof=1) if n >= max(long, 4) else nan,
        # In-sample mean absolute h-period change: the MASE scale of a no-change forecast at this horizon.
        "mase_scale": np.abs(history[h:] - history[:-h]).mean() if len(history) > h else nan,
    }


def baseline_forecasts(X: np.ndarray, h: np.ndarray) -> dict[str, np.ndarray]:
    """Closed-form baselines from the feature matrix; NaN where a baseline lacks history (never imputed)."""
    return {
        "naive": np.zeros(len(h)),  # random walk: the level stays at its last observed value
        "drift_short": h * X[:, 1],  # recent historical growth carried forward
        "drift_long": h * X[:, 2],  # long-run historical growth carried forward
        "seasonal_naive": X[:, 3],
    }
