"""Descriptive price-risk history from FHFA house price indexes (docs/specs/risk.md).

What happened, not what will: the deepest peak-to-trough decline, how long recovery took, the spread of four-quarter
changes, and where a user-stated decline sits among every market's worst observed decline. No probability of a fall
is estimated. FHFA revises its whole history each release, so these are today's revision of the past.
"""
import numpy as np

METRICS = ("fhfa_hpi_po_sa", "fhfa_hpi_at_nsa")
MIN_MARKETS = 10


def drawdown(periods: list, values: list[float]) -> dict:
    """Largest peak-to-trough fall in an index series, with dates, recovery and the current distance from the high."""
    v = np.asarray(values, dtype=float)
    dd = v / np.maximum.accumulate(v) - 1
    t = int(dd.argmin())
    p = int(v[:t + 1].argmax())
    rec = next((i for i in range(t + 1, v.size) if v[i] >= v[p]), None)
    four = v[4:] / v[:-4] - 1 if v.size > 4 else np.array([])
    return {
        "max_drawdown_pct": round(100 * float(dd[t]), 2),
        "peak_period": periods[p], "trough_period": periods[t], "decline_quarters": t - p,
        "recovered_period": periods[rec] if rec is not None else None,
        "recovery_quarters": (rec - t) if rec is not None else None,
        "current_from_high_pct": round(100 * float(dd[-1]), 2),
        "four_quarter_change_sd_pct": round(100 * float(four.std(ddof=1)), 2) if four.size > 1 else None,
        "worst_four_quarter_change_pct": round(100 * float(four.min()), 2) if four.size else None,
        "first_period": periods[0], "last_period": periods[-1], "quarters": int(v.size),
    }


def shock_context(shocks_pct: list[float], peer_max_drawdowns_pct: list[float]) -> list[dict]:
    """For each stated decline, the share of markets whose worst observed decline was at least that deep."""
    peers = np.asarray(peer_max_drawdowns_pct, dtype=float)
    enough = peers.size >= MIN_MARKETS
    return [{"shock_pct": s, "markets_with_a_decline_this_deep_pct": round(100 * float((peers <= s).mean()), 1) if enough else None,
             "markets": int(peers.size), **({} if enough else {"withheld": f"fewer than {MIN_MARKETS} markets to compare with"})}
            for s in shocks_pct]
