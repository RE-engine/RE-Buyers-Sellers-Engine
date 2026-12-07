"""Do economic covariates improve metro house-price forecasts over momentum? (research only; nothing is published)

Specification, fixed before the run and not tuned on any result:
- Target: FHFA all-transactions index (NSA), metros, log change 1, 2 and 3 quarters after the latest published
  quarter (the production target property_value_change_all_transactions; at most ~7 months after the data date).
- Information date D of a case = first availability of its origin quarter (period end + 63 days). A covariate value
  enters only if its own first-availability date is on or before D:
    permits    BPS monthly metro units, sum of the latest 12 months published by D (11 of 12 present, scaled; the
               2015-04 file is missing); permit_trend = log ratio to the 12 months before; permit_intensity =
               permits per 1,000 residents (PEP);
    rates      Freddie Mac PMMS 30-year rate, latest week by D, and its change over 52 weeks;
    employment QCEW quarterly covered employment, latest quarter published by D (quarter end + 170 days),
               year-over-year log change (revised values, flag revised_vintage_values);
    population PEP: the latest vintage whose files were available by D; growth and net migration rate of its
               latest year (real vintages, no revision look-ahead);
    expansion  jobs announced in the metro in the 730 days before D (all announcements, whatever their later
               status, since a later cancellation was unknown at D), per QCEW job.
- Covariate sets: A (long history: momentum + permit_trend + rates); B (A + permit_intensity + employment +
  population + expansion, from 2016).
- Models: naive (no change), drift_short, drift_long, ridge_momentum (the production ridge on momentum features),
  ridge_A / ridge_B (momentum + covariates, same ridge, lambda 10, standardized), ridge_B_geo_holdout (5 geographic
  folds: no metro is in its own training set), ensemble (mean of ridge_momentum and the covariate ridge).
  Walk-forward: a model at origin t trains only on cases whose truth was observed by t. No tuning.
- Windows by origin quarter: set A: selection < 2015, test 2015-2023, final holdout 2024+; set B: selection
  2016-2019, test 2020-2023, final holdout 2024+. Every model is scored on the same rows (all predictions present).
- Statistics per window and horizon: MAE, RMSE, MASE, directional accuracy, skill vs naive, mean cross-metro Spearman
  by origin, Diebold-Mariano (origin as the unit, overlap-corrected) of each covariate model vs ridge_momentum
  and vs naive; 80% empirical interval coverage; slices of the test window by census region and rate regime.

Limitations stated with the results: FHFA history is today's revision; QCEW values are revised; the expansion
register was compiled retrospectively (its coverage at D is not point-in-time).

Usage: uv run python scripts/forecast_research.py [--data-dir data] [--snapshot snap-...] --out docs/research/forecast-covariates.json
"""
import argparse
import bisect
import json
import math
import os
import sys
from dataclasses import fields
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.forecasting.backtest import (Cases, _ridge, baseline_forecasts, diebold_mariano, empirical_intervals,  # noqa: E402
                                              metrics, ridge_walk_forward)
from backend.app.forecasting.targets import TARGETS, quarterly_cases  # noqa: E402
from pipelines.build import output_dir  # noqa: E402
from pipelines.common.snapshot import current_snapshot  # noqa: E402
from pipelines.common.sql import path_literal  # noqa: E402

TARGET = TARGETS["property_value_change_all_transactions"]
REGISTER = ROOT / "configs" / "intelligence" / "corporate_expansion_events.json"
LEVEL, LAM = 0.8, 10.0
SETS = {
    "A": {"covariates": ["permit_trend", "rate_level", "rate_change_1y"], "from": date(2002, 1, 1),
          "windows": {"selection": (date(2002, 1, 1), date(2015, 1, 1)), "test": (date(2015, 1, 1), date(2024, 1, 1)),
                      "holdout": (date(2024, 1, 1), date(2100, 1, 1))}},
    "B": {"covariates": ["permit_trend", "rate_level", "rate_change_1y", "permit_intensity", "emp_yoy", "pop_growth",
                         "net_migration_rate", "expansion_jobs_share"], "from": date(2016, 1, 1),
          "windows": {"selection": (date(2016, 1, 1), date(2020, 1, 1)), "test": (date(2020, 1, 1), date(2024, 1, 1)),
                      "holdout": (date(2024, 1, 1), date(2100, 1, 1))}},
    # Added after the first run (post hoc, so weaker evidence): before 2022 the Census monthly county files cover
    # about 800 counties, so the permit covariates exist for about 90 metros. These sets drop permits to use every metro.
    "R": {"post_hoc": True, "covariates": ["rate_level", "rate_change_1y"], "from": date(2002, 1, 1),
          "windows": {"selection": (date(2002, 1, 1), date(2015, 1, 1)), "test": (date(2015, 1, 1), date(2024, 1, 1)),
                      "holdout": (date(2024, 1, 1), date(2100, 1, 1))}},
    "C": {"post_hoc": True, "covariates": ["rate_level", "rate_change_1y", "emp_yoy", "pop_growth", "net_migration_rate",
                                           "expansion_jobs_share"], "from": date(2016, 1, 1),
          "windows": {"selection": (date(2016, 1, 1), date(2020, 1, 1)), "test": (date(2020, 1, 1), date(2024, 1, 1)),
                      "holdout": (date(2024, 1, 1), date(2100, 1, 1))}},
}
REGIONS = {"Northeast": "CT ME MA NH RI VT NJ NY PA", "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
           "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX", "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA"}
STATE_REGION = {s: r for r, ss in REGIONS.items() for s in ss.split()}


def subset(c: Cases, m: np.ndarray) -> Cases:
    return Cases(**{f.name: getattr(c, f.name)[m] for f in fields(c)})


def _mi(d: date) -> int:
    return d.year * 12 + d.month - 1


class Covariates:
    """Point-in-time covariate lookups. Every value carries the date it became available; lookups take D."""

    def __init__(self, con):
        q = lambda sql, *a: con.execute(sql, list(a)).fetchall()  # noqa: E731
        pm = q("""SELECT period_end, first_available_from, value FROM observations WHERE metric_code = 'pmms_30yr_fixed_rate'
                  AND geo_type = 'nation' AND value IS NOT NULL ORDER BY first_available_from""")
        self.rate_fa = [r[1] for r in pm]
        self.rate = [(r[0], r[2]) for r in pm]
        self._rates: dict[date, tuple[float, float]] = {}
        self.permits: dict[str, dict[int, tuple[float, date]]] = {}
        for g, pe, fa, v in q("""SELECT geo_id, period_end, first_available_from, value FROM observations WHERE metric_code = 'bps_units_total'
                                 AND category = 'monthly' AND geo_type = 'metro' AND value IS NOT NULL"""):
            self.permits.setdefault(g, {})[_mi(pe)] = (v, fa)
        self.emp: dict[str, dict[int, tuple[float, date]]] = {}
        for g, pe, fa, v in q("""SELECT geo_id, period_end, first_available_from, value FROM observations WHERE metric_code = 'qcew_employment'
                                 AND category = 'quarterly' AND geo_type = 'metro' AND value > 0"""):
            self.emp.setdefault(g, {})[pe.year * 4 + (pe.month - 1) // 3] = (v, fa)
        self.pep: dict[str, dict[int, dict]] = {}
        self.pep_avail: dict[int, date] = {}
        for g, m, rel, yr, v, af in q("""SELECT geo_id, metric_code, release_id, year(period_end), value, available_from FROM observations
                                         WHERE metric_code IN ('pep_population', 'pep_net_migration') AND geo_type = 'metro'
                                         AND release_id LIKE 'pep_v%' AND value IS NOT NULL"""):
            V = int(rel[5:])
            self.pep.setdefault(g, {}).setdefault(V, {})[(m, yr)] = v
            self.pep_avail[V] = min(af, self.pep_avail.get(V, af))
        # (metro, announced, jobs at announcement, revised on, revised jobs): a revision counts only from its date.
        self.events = [(e["metro"], date.fromisoformat(e["announced_on"]), e.get("initial_jobs_announced") or e.get("jobs_announced"),
                        date.fromisoformat(e["revised_on"]) if e.get("revised_on") else None, e.get("jobs_announced"))
                       for e in json.loads(REGISTER.read_text())["events"]
                       if e.get("metro") and (e.get("initial_jobs_announced") or e.get("jobs_announced"))]

    def rates(self, D: date) -> tuple[float, float]:
        if D not in self._rates:
            self._rates[D] = self._rates_at(D)
        return self._rates[D]

    def _rates_at(self, D: date) -> tuple[float, float]:
        i = bisect.bisect_right(self.rate_fa, D)
        if i == 0:
            return math.nan, math.nan
        known = sorted(self.rate[:i])
        week, level = known[-1]
        j = bisect.bisect_right([w for w, _ in known], week - timedelta(days=364)) - 1
        return level, (level - known[j][1]) if j >= 0 and (week - known[j][0]).days <= 371 else math.nan

    def _sum12(self, s: dict, last: int, D: date) -> float:
        vals = [s[m][0] for m in range(last - 11, last + 1) if m in s and s[m][1] <= D]
        return sum(vals) * 12 / len(vals) if len(vals) >= 11 else math.nan

    def permit_12m(self, g: str, D: date) -> tuple[float, float]:
        s = self.permits.get(g, {})
        known = [m for m, (_, fa) in s.items() if fa <= D]
        if not known:
            return math.nan, math.nan
        last = max(known)
        return self._sum12(s, last, D), self._sum12(s, last - 12, D)

    def emp_yoy(self, g: str, D: date) -> tuple[float, float]:
        s = self.emp.get(g, {})
        known = [k for k, (_, fa) in s.items() if fa <= D]
        if not known:
            return math.nan, math.nan
        k = max(known)
        level = s[k][0]
        return (math.log(level / s[k - 4][0]) if k - 4 in s else math.nan), level

    def pep_at(self, g: str, D: date) -> tuple[float, float, float]:
        vs = [V for V, af in self.pep_avail.items() if af <= D and V in self.pep.get(g, {})]
        if not vs:
            return math.nan, math.nan, math.nan
        V = max(vs)
        d = self.pep[g][V]
        p1, p0, mig = d.get(("pep_population", V)), d.get(("pep_population", V - 1)), d.get(("pep_net_migration", V))
        if not (p1 and p0):
            return math.nan, math.nan, p1 or math.nan
        return math.log(p1 / p0), (mig / p0 if mig is not None else math.nan), p1

    def expansion_jobs(self, g: str, D: date) -> float:
        return float(sum((rj if r and r <= D and rj is not None else j) for m, a, j, r, rj in self.events
                         if m == g and D - timedelta(days=730) < a <= D))

    def row(self, g: str, D: date) -> dict:
        lvl, chg = self.rates(D)
        p12, p12_prev = self.permit_12m(g, D)
        yoy, emp_level = self.emp_yoy(g, D)
        pg, nm, pop = self.pep_at(g, D)
        jobs = self.expansion_jobs(g, D)
        return {"permit_trend": math.log((p12 + 1) / (p12_prev + 1)) if math.isfinite(p12) and math.isfinite(p12_prev) else math.nan,
                "rate_level": lvl, "rate_change_1y": chg,
                "permit_intensity": 1000 * p12 / pop if math.isfinite(p12) and math.isfinite(pop) else math.nan,
                "emp_yoy": yoy, "pop_growth": pg, "net_migration_rate": nm,
                "expansion_jobs_share": jobs / emp_level if math.isfinite(emp_level) else math.nan}


def spearman_by_origin(c: Cases, pred: np.ndarray, rows: np.ndarray) -> float | None:
    out = []
    for t in np.unique(c.origin_t[rows]):
        r = rows & (c.origin_t == t)
        if r.sum() < 30 or np.ptp(pred[r]) == 0:
            continue
        a, b = np.argsort(np.argsort(pred[r])), np.argsort(np.argsort(c.y[r]))
        out.append(float(np.corrcoef(a, b)[0, 1]))
    return round(float(np.mean(out)), 3) if out else None


def coefficients(c: Cases, cols: list[int], names: list[str], rows: np.ndarray, h: int) -> dict:
    r = rows & (c.h == h) & np.isfinite(c.X[:, cols]).all(1) & np.isfinite(c.y)
    X = c.X[r][:, cols]
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    beta = np.linalg.solve(Z.T @ Z + LAM * np.eye(len(cols)), Z.T @ (c.y[r] - c.y[r].mean()))
    return {n: round(float(b), 5) for n, b in zip(names, beta)}  # log change per standard deviation of the input


def _m(m) -> dict:
    keys = ("n", "n_origins", "mae", "rmse", "mase", "directional_accuracy", "skill_vs_naive", "interval_coverage", "interval_width")
    return {k: (round(getattr(m, k), 5) if isinstance(getattr(m, k), float) else getattr(m, k)) for k in keys}


def _dm(c, a, b, rows, h) -> dict:
    stat, p, n = diebold_mariano(c, a, b, rows, h)
    return {"stat": None if stat is None else round(stat, 3), "p_value": None if p is None else round(p, 5), "origins": n}


def study(c: Cases, cov: dict[str, np.ndarray], name: str, spec: dict, region: np.ndarray) -> dict:
    keep = c.origin_period >= np.datetime64(spec["from"])
    c, region = subset(c, keep), region[keep]
    covs = {k: v[keep] for k, v in cov.items()}
    names = spec["covariates"]
    base_cols = list(TARGET.ridge_cols)
    X = np.hstack([c.X, np.column_stack([covs[k] for k in names])])
    c = Cases(**{**{f.name: getattr(c, f.name) for f in fields(c)}, "X": X})
    cov_cols = base_cols + list(range(c.X.shape[1] - len(names), c.X.shape[1]))
    preds = baseline_forecasts(c.X, c.h)
    preds.pop("seasonal_naive")
    preds["ridge_momentum"] = ridge_walk_forward(c, base_cols, LAM)
    preds[f"ridge_{name}"] = ridge_walk_forward(c, cov_cols, LAM)
    preds[f"ridge_{name}_geo_holdout"] = ridge_walk_forward(c, cov_cols, LAM, folds=5)
    preds["ensemble"] = (preds["ridge_momentum"] + preds[f"ridge_{name}"]) / 2
    common = np.isfinite(c.y) & np.all([np.isfinite(p) for p in preds.values()], axis=0)
    intervals = {k: empirical_intervals(c, p, LEVEL, TARGET.residual_window) for k, p in preds.items()}
    rate_chg = covs["rate_change_1y"]
    regime = np.where(rate_chg > 0.5, "rates_rising", np.where(rate_chg < -0.5, "rates_falling", "rates_stable"))
    out = {"post_hoc": spec.get("post_hoc", False), "covariates": names, "cases": int(len(c)), "scored_common_rows": int(common.sum()),
           "covariate_coverage": {k: round(float(np.isfinite(covs[k]).mean()), 3) for k in names}, "windows": {}}
    for wname, (a, b) in spec["windows"].items():
        W = common & (c.origin_period >= np.datetime64(a)) & (c.origin_period < np.datetime64(b))
        res = {}
        for h in TARGET.horizons:
            R = W & (c.h == h)
            if not R.any():
                continue
            hr = {"models": {k: {**_m(metrics(c, p, preds["naive"], *intervals[k], R)), "spearman_by_origin": spearman_by_origin(c, p, R)}
                             for k, p in preds.items()},
                  "dm_vs_ridge_momentum": {k: _dm(c, preds[k], preds["ridge_momentum"], R, h)
                                           for k in (f"ridge_{name}", f"ridge_{name}_geo_holdout", "ensemble")},
                  "dm_vs_naive": {k: _dm(c, preds[k], preds["naive"], R, h) for k in ("ridge_momentum", f"ridge_{name}", "ensemble")}}
            if wname == "test":
                hr["slices"] = {}
                for sname, lab in (("region", region), ("rate_regime", regime)):
                    for v in sorted(set(lab[R])):
                        S = R & (lab == v)
                        mm = metrics(c, preds["ridge_momentum"], preds["naive"], *intervals["ridge_momentum"], S)
                        mc = metrics(c, preds[f"ridge_{name}"], preds["naive"], *intervals[f"ridge_{name}"], S)
                        hr["slices"][f"{sname}={v}"] = {"n": mc.n, "origins": mc.n_origins, "mae_ridge_momentum": round(mm.mae, 5),
                                                        f"mae_ridge_{name}": round(mc.mae, 5),
                                                        "covariate_gain_pct": round(100 * (1 - mc.mae / mm.mae), 2) if mm.mae else None}
            res[str(h)] = hr
        out["windows"][wname] = {"origins_from": str(a), "origins_before": str(b), "horizons": res}
    pre = c.origin_period < np.datetime64(spec["windows"]["holdout"][0])
    out["standardized_coefficients_pre_holdout"] = {str(h): coefficients(c, cov_cols, ["g1", "g_short", "g_long", "seasonal", *names], pre, h)
                                                    for h in TARGET.horizons}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--snapshot")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    data_dir = a.data_dir.resolve()
    sid = a.snapshot or current_snapshot(data_dir)
    out = output_dir(data_dir, sid)
    con = duckdb.connect(config={"memory_limit": "2GB"})
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet({path_literal(out / 'observations.parquet')})")
    c = quarterly_cases(con, TARGET)
    c = subset(c, c.geo_type == "metro")
    names = dict(con.execute(f"SELECT geo_id, name FROM read_parquet({path_literal(out / 'geographies.parquet')}) "
                             "WHERE geo_type = 'metro'").fetchall()) if (out / "geographies.parquet").is_file() else {}
    gid = np.array([g.split(":")[1] for g in c.geo], object)
    region = np.array([STATE_REGION.get((names.get(g, "").rsplit(", ", 1) + [""])[1][:2], "unknown") for g in gid], object)
    cv = Covariates(con)
    cache = {}
    rows = []
    for g, D in zip(gid, c.origin_date):
        k = (g, D)
        if k not in cache:
            cache[k] = cv.row(g, D.astype(object))
        rows.append(cache[k])
    cov = {k: np.array([r[k] for r in rows], float) for k in rows[0]}
    report = {"snapshot_id": sid, "target": TARGET.code, "metric": TARGET.metric, "horizon_unit": "quarter", "interval_level": LEVEL,
              "ridge_lambda": LAM, "metros": int(len(set(gid))), "region_unknown_cases": int((region == "unknown").sum()),
              "flags": ["research_only", "revised_vintage_values", "expansion_register_retrospective", "not_published"],
              "sets": {n: study(c, cov, n, spec, region) for n, spec in SETS.items()}}
    a.out.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({n: {w: {h: {k: v["models"][k]["mae"] for k in v["models"]} for h, v in s["windows"][w]["horizons"].items()}
                          for w in s["windows"]} for n, s in report["sets"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
