"""Forecast targets: how each one's point-in-time cases are built from a snapshot's observations."""
import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from backend.app.forecasting.backtest import Cases
from backend.app.forecasting.baselines import features


@dataclass(frozen=True)
class Target:
    code: str
    metric: str
    category: str
    horizons: tuple[int, ...]
    horizon_unit: str  # "quarter" | "year"
    short: int
    long: int
    season: int | None
    ridge_cols: tuple[int, ...]  # indexes into FEATURES
    first_origin: date  # earliest origin period evaluated
    test_from: date  # origins on or after this date form the out-of-sample test window
    residual_window: int | None
    flags: tuple[str, ...] = ()
    # Case flags marking a known, scheduled structural break. Such cases are still forecast and scored (reported as
    # the slice regime=break), but they neither choose the model, nor calibrate intervals, nor decide the status:
    # the published forecasts do not cross a break, so those errors describe a different situation.
    regime_flags: tuple[str, ...] = ()


# Every published forecast must end strictly less than 12 months after both its origin period and the date its
# information became available (run.py checks both). Annual population targets cannot meet that: even one year ahead
# ends 12 months after the origin period. They stay available as research only (RESEARCH_TARGETS).
MAX_MONTHS_AHEAD = 12

TARGETS = {
    # Property value: strictly below 12 months. h quarters after the latest published quarter; with the ~2-month
    # publication lag the 3-quarter target ends about 7 months after the information date.
    "property_value_change": Target("property_value_change", "fhfa_hpi_po_sa", "quarterly", (1, 2, 3), "quarter",
                                    4, 20, 4, (0, 1, 2, 3), date(2000, 1, 1), date(2015, 1, 1), 40, ("revised_vintage_values",)),
    "property_value_change_all_transactions": Target(
        "property_value_change_all_transactions", "fhfa_hpi_at_nsa", "quarterly", (1, 2, 3), "quarter",
        4, 20, 4, (0, 1, 2, 3), date(2000, 1, 1), date(2015, 1, 1), 40, ("revised_vintage_values", "not_seasonally_adjusted")),
    # National purchase-only index, monthly (FHFA publishes monthly indexes for the nation and census divisions only):
    # 1, 3, 6 and 9 months after the latest published month, i.e. at most about 7 months after the information date.
    "property_value_change_monthly": Target("property_value_change_monthly", "fhfa_hpi_po_sa", "monthly", (1, 3, 6, 9), "month",
                                            3, 12, None, (0, 1, 2), date(1993, 1, 1), date(2015, 1, 1), 120, ("revised_vintage_values",)),
}

# Research only: evaluated when requested (forecasting.run --target), never published.
RESEARCH_TARGETS = {
    # Population: vintage-aware. Origin = PEP vintage V (its own series through July 1 of V); the truth for year
    # V+h is its first published estimate, in vintage V+h. Horizons of 12 months or more from the origin period.
    "population_growth": Target("population_growth", "pep_population", "", (1, 2, 3, 4, 5), "year",
                                3, 5, None, (0, 1), date(2013, 1, 1), date(2019, 1, 1), None,
                                regime_flags=("estimates_base_change", "boundary_change")),
}
ALL_TARGETS = {**TARGETS, **RESEARCH_TARGETS}


def _qindex(d: date) -> int:
    return d.year * 4 + (d.month - 1) // 3


def _qend(i: int) -> date:
    y, q = divmod(i, 4)
    return date(y + (q == 3), (3 * q + 3) % 12 + 1, 1) - timedelta(days=1)


def _mindex(d: date) -> int:
    return d.year * 12 + d.month - 1


def _mend(i: int) -> date:
    y, m = divmod(i, 12)
    return date(y + (m == 11), (m + 1) % 12 + 1, 1) - timedelta(days=1)


def _geo(gt, gid, gv) -> str:
    return f"{gt}:{gid}:{gv}"


def quarterly_cases(con, t: Target) -> Cases:
    """One revised series per geography; truths come from the same series (revision look-ahead flagged). Quarterly or
    monthly, by the target's horizon unit."""
    index, end_of = (_mindex, _mend) if t.horizon_unit == "month" else (_qindex, _qend)
    rows = con.execute("""SELECT geo_type, geo_id, geo_vintage, period_end, value, first_available_from, observation_type FROM observations
                          WHERE metric_code = ? AND category = ? AND value > 0 ORDER BY 1, 2, 3, 4""", [t.metric, t.category]).fetchall()
    series: dict[tuple, list] = {}
    derived: set[tuple] = set()  # metros FHFA publishes only as divisions (pipelines/fhfa/divisions.py)
    for gt, gid, gv, pe, v, fa, ot in rows:
        series.setdefault((gt, gid, gv), []).append((index(pe), v, fa))
        if ot == "derived":
            derived.add((gt, gid, gv))
    out = []
    for (gt, gid, gv), pts in series.items():
        flags = ";".join([*t.flags, *(["derived_from_metropolitan_divisions"] if (gt, gid, gv) in derived else [])])
        idx = np.array([p[0] for p in pts])
        ll = np.log(np.array([p[1] for p in pts], dtype=float))
        start = 0
        # Gaps split the series; no feature or truth spans a missing quarter.
        for end in [*np.nonzero(np.diff(idx) != 1)[0] + 1, len(idx)]:
            run_i, run_ll, run_fa = idx[start:end], ll[start:end], [p[2] for p in pts[start:end]]
            for j in range(t.long, len(run_i)):
                if end_of(run_i[j]) < t.first_origin:
                    continue
                for h in t.horizons:
                    f = features(run_ll[: j + 1], h, t.short, t.long, t.season)
                    out.append({
                        "geo": _geo(gt, gid, gv), "geo_type": gt, "stratum": "metro" if gt == "metro" else "state_nation",
                        "origin_t": int(run_i[j]), "h": h, "y": run_ll[j + h] - run_ll[j] if j + h < len(run_i) else math.nan,
                        "level0": math.exp(run_ll[j]), **f, "scale": max(f["vol"], 1e-3) * math.sqrt(h),
                        "origin_period": end_of(run_i[j]), "target_period": end_of(run_i[j] + h),
                        "origin_date": run_fa[j],
                        "flags": flags,
                    })
            start = end
    return Cases.from_rows(out)


def _size(v: float) -> str:
    return "small" if v < 50_000 else "mid" if v < 500_000 else "large"


def population_cases(con, t: Target) -> Cases:
    rows = con.execute("""SELECT geo_type, geo_id, geo_vintage, release_id, year(period_end), value, available_from FROM observations
                          WHERE metric_code = ? AND value > 0 AND release_id LIKE 'pep_v%'""", [t.metric]).fetchall()
    # County boundary changes that kept the code (Census change list): the first PEP vintage on the new boundary.
    has_breaks = con.execute("SELECT count(*) FROM duckdb_views() WHERE view_name = 'series_breaks'").fetchone()[0] or \
        con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = 'series_breaks'").fetchone()[0]
    moved = dict(con.execute("""SELECT geo_id, min(CAST(substr(before, 6) AS INTEGER)) FROM series_breaks
                                WHERE event = 'boundary_changed' AND before LIKE 'pep_v%' GROUP BY 1""").fetchall()) if has_breaks else {}
    vint: dict[tuple, dict[int, dict[int, float]]] = {}
    avail: dict[int, date | None] = {}
    for gt, gid, gv, rel, yr, v, af in rows:
        V = int(rel[5:])
        vint.setdefault((gt, gid, gv), {}).setdefault(V, {})[yr] = v
        avail[V] = af
    out = []
    for (gt, gid, gv), by_v in vint.items():
        for V, ser in sorted(by_v.items()):
            if V < t.first_origin.year or V not in ser:
                continue
            years = [V]
            while years[0] - 1 in ser:
                years.insert(0, years[0] - 1)
            ll = np.log(np.array([ser[y] for y in years], dtype=float))
            for h in t.horizons:
                truth = by_v.get(V + h, {}).get(V + h)
                f = features(ll, h, t.short, t.long, t.season)
                flags = list(t.flags)
                if V <= 2020 and V + h >= 2021:
                    flags.append("estimates_base_change")  # 2010-based origin (through vintage 2020), 2020-based truth
                if gt == "county" and V < moved.get(gid, 0) <= V + h:
                    flags.append("boundary_change")  # origin on the old boundary, truth on the new one
                if V <= 2015:
                    flags.append("availability_reposted")  # vintage files re-posted in 2016
                out.append({
                    "geo": _geo(gt, gid, gv), "geo_type": gt, "stratum": _size(ser[V]), "origin_t": V, "h": h,
                    "y": math.log(truth) - ll[-1] if truth else math.nan, "level0": ser[V], **f, "scale": 1.0,
                    "origin_period": date(V, 7, 1), "target_period": date(V + h, 7, 1),
                    "origin_date": avail.get(V), "flags": ";".join(flags),
                })
    return Cases.from_rows(out)


def build_cases(con, t: Target) -> Cases:
    return population_cases(con, t) if t.horizon_unit == "year" else quarterly_cases(con, t)
