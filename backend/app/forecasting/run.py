"""Evaluate forecast targets on a built snapshot and publish experimental forecasts beside its processed data.

Writes into data/processed/<snapshot>/v<T>/: forecast_backtests.parquet (every walk-forward prediction),
forecast_evaluations.parquet (metrics by window and slice), forecasts.parquet (latest-origin forecasts) and
forecast_run.json. Each file is written under a temporary name and renamed into place.

Usage: uv run python -m backend.app.forecasting.run [--snapshot snap-...] [--target CODE ...]
"""
import argparse
import json
import math
import os
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np

from backend.app.forecasting import ledger
from backend.app.forecasting.backtest import (
    ACI_GAMMAS,
    Cases,
    adaptive_intervals,
    diebold_mariano,
    empirical_intervals,
    interval_score,
    metrics,
    select_model,
    status,
    walk_forward,
)
from backend.app.forecasting.targets import (
    ALL_TARGETS,
    MAX_MONTHS_AHEAD,
    RESEARCH_TARGETS,
    TARGETS,
    Target,
    build_cases,
)
from pipelines.build import output_dir
from pipelines.common.snapshot import current_snapshot
from pipelines.common.sql import path_literal

# 2: per-horizon choice between empirical and adaptive conformal intervals.
# 3: Diebold-Mariano significance gate on skill; known structural breaks kept out of selection, calibration and status.
# 4: break-aware calibration (boundary changes), hash-verified ledger.
# 5: the selection window holds only cases whose truth period ends before the test window starts.
# 6: every published horizon under 12 months on both clocks; population moved to research targets; national monthly
#    property-value target (1, 3, 6 and 9 months).
FORECAST_VERSION = "6"
LEVEL = 0.8
ROOT = Path(__file__).resolve().parents[3]


def split_windows(c: Cases, t: Target) -> dict[str, np.ndarray]:
    """Selection and test windows. The test window holds origins on or after test_from. The selection window holds
    cases whose truth period ends before test_from, so the choice of model and interval method never sees an outcome
    from the test period. Cases with an earlier origin but a later truth are in neither window."""
    test_from = np.datetime64(t.test_from)
    return {"selection": c.target_period < test_from, "test": c.origin_period >= test_from}


def evaluate(c: Cases, t: Target) -> tuple[dict, list[dict], dict, dict]:
    preds = walk_forward(c, list(t.ridge_cols), seasonal=t.season is not None)
    brk = np.array([any(f in fl.split(";") for f in t.regime_flags) for fl in c.flags], bool) if t.regime_flags else np.zeros(len(c), bool)
    reg = ~brk  # cases that may select, calibrate and decide status
    windows = split_windows(c, t)
    methods = {"empirical": {m: empirical_intervals(c, p, LEVEL, t.residual_window, pool_ok=reg) for m, p in preds.items()}}
    for g in ACI_GAMMAS:
        methods[f"adaptive_g{g:g}"] = {m: adaptive_intervals(c, p, LEVEL, t.residual_window, gamma=g, pool_ok=reg) for m, p in preds.items()}
    # Interval method per horizon: the lowest mean interval score (width plus miss penalties) for the selected model
    # on the selection window only; ties keep the simpler empirical method. The test window stays untouched for the
    # status below.
    interval_method = {}
    intervals = {m: (np.full(len(c), np.nan), np.full(len(c), np.nan)) for m in preds}
    for h in t.horizons:
        H = c.h == h
        sel = select_model(c, preds, H & windows["selection"] & reg)
        score = {k: interval_score(c.y, *iv[sel], LEVEL, H & windows["selection"] & reg) for k, iv in methods.items()}
        score = {k: math.inf if v is None else v for k, v in score.items()}
        interval_method[h] = min(methods, key=lambda k: (score[k], k != "empirical"))
        for m in preds:
            for i in (0, 1):
                intervals[m][i][H] = methods[interval_method[h]][m][i][H]
    evals, selected, statuses = [], {}, {}
    slices = {"all": np.ones(len(c), bool)}
    slices |= {f"geo_type={g}": c.geo_type == g for g in np.unique(c.geo_type)}
    slices |= {f"stratum={s}": c.stratum == s for s in np.unique(c.stratum)}
    if brk.any():
        slices |= {"regime=regular": reg, "regime=break": brk}
    slices["status_basis"] = reg  # exactly the cases that decide the status (all cases when a target has no breaks)
    dm = {}
    for h in t.horizons:
        H = c.h == h
        selected[h] = select_model(c, preds, H & windows["selection"] & reg)
        for name, p in preds.items():
            lo, hi = intervals[name]
            for w, W in windows.items():
                for sl, S in slices.items():
                    m = metrics(c, p, preds["naive"], lo, hi, H & W & S)
                    if m.n:
                        st, pv, _ = diebold_mariano(c, p, preds["naive"], H & W & S, h) if name != "naive" else (None, None, 0)
                        evals.append({"model": name, "horizon": h, "split": w, "slice": sl, "selected": name == selected[h],
                                      "interval_method": interval_method[h],
                                      "interval_score": interval_score(c.y, lo, hi, LEVEL, H & W & S),
                                      "dm_stat_vs_naive": st, "dm_pvalue_vs_naive": pv,
                                      **{k: v for k, v in asdict(m).items() if k != "extra"}, "extra": json.dumps(m.extra)})
        rows = H & windows["test"] & np.isfinite(c.y) & reg
        test = metrics(c, preds[selected[h]], preds["naive"], *intervals[selected[h]], rows)
        dm[h] = diebold_mariano(c, preds[selected[h]], preds["naive"], rows, h)[:2] if selected[h] != "naive" else (None, None)
        statuses[h] = status(selected[h], test, LEVEL, revised="revised_vintage_values" in t.flags, dm_pvalue=dm[h][1])
    return preds, evals, intervals, {"selected": selected, "status": statuses, "interval_method": interval_method, "dm": dm,
                                     "break_cases": int(brk.sum())}


def _write(con, rel: str, cols: dict, path: Path) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    con.register(rel, cols)
    con.execute(f"COPY (SELECT * FROM {rel}) TO {path_literal(tmp)} (FORMAT parquet, COMPRESSION zstd)")
    con.unregister(rel)
    os.replace(tmp, path)


def _dt(a: np.ndarray) -> np.ndarray:
    return a.astype("datetime64[us]")


def run(snapshot_id: str, data_dir: Path, targets: list[str] | None = None) -> dict:
    out = output_dir(data_dir, snapshot_id)
    if not (out / "build.json").is_file():
        raise FileNotFoundError(f"snapshot {snapshot_id} is not built")
    con = duckdb.connect(config={"memory_limit": "1GB"})
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet({path_literal(out / 'observations.parquet')})")
    if (out / "series_breaks.parquet").is_file():
        con.execute(f"CREATE VIEW series_breaks AS SELECT * FROM read_parquet({path_literal(out / 'series_breaks.parquet')})")
    codes = targets or list(TARGETS)
    research_only = all(code in RESEARCH_TARGETS for code in codes)
    if not research_only and any(code in RESEARCH_TARGETS for code in codes):
        raise ValueError("research targets run on their own: they publish nothing and write separate files")
    # Research runs never replace the published files: their backtests and evaluations go to research_* files.
    pre = "research_" if research_only else ""
    backtests, evals, forecasts, summary, prospective = [], [], [], {}, {}
    ledger_ok, ledger_problems = ledger.verify(data_dir)  # once per run: unchanged files only are scored
    for code in codes:
        t = ALL_TARGETS[code]
        research = code in RESEARCH_TARGETS
        t0 = time.perf_counter()
        c = build_cases(con, t)
        if not len(c):
            summary[code] = {"cases": 0, "status": "no_data"}
            continue
        preds, ev, intervals, choice = evaluate(c, t)
        truth = {(c.geo[i], str(c.origin_period[i])[:10], int(c.h[i])): float(c.y[i]) for i in np.flatnonzero(np.isfinite(c.y))}
        if not research:
            prospective[code] = ledger.score(ledger.load(data_dir, code, snapshot_id, ledger_ok), truth)
        eval_id = f"{code}@{snapshot_id}/f{FORECAST_VERSION}"
        for e in ev:
            evals.append({"evaluation_id": eval_id, "target": code, "metric_code": t.metric, "nominal_level": LEVEL, **e})
        for name, p in preds.items():
            lo, hi = intervals[name]
            keep = np.isfinite(p)
            backtests.append({"evaluation_id": np.full(keep.sum(), eval_id, object), "target": np.full(keep.sum(), code, object),
                              "model": np.full(keep.sum(), name, object), "geo": c.geo[keep], "origin_period": _dt(c.origin_period[keep]),
                              "target_period": _dt(c.target_period[keep]), "horizon": c.h[keep], "pred_log": p[keep],
                              "lower_log": lo[keep], "upper_log": hi[keep], "actual_log": c.y[keep], "level0": c.level0[keep]})
        latest = c.origin_t == c.origin_t.max()  # geographies whose data stopped earlier get no forecast
        for h in ([] if research else t.horizons):
            st = choice["status"][h]
            model = "naive" if st in ("baseline_only", "skill_not_significant", "insufficient_history", "insufficient_test_origins") \
                else choice["selected"][h]
            for role, name in [("published", model)] + ([("baseline", "naive")] if model != "naive" else []):
                r = latest & (c.h == h) & np.isfinite(preds[name])
                lo, hi = intervals[name]
                n = int(r.sum())
                gt, gid, gv = (np.array([g.split(":")[i] for g in c.geo[r]], object) for i in range(3))
                forecasts.append({
                    "target": np.full(n, code, object), "metric_code": np.full(n, t.metric, object), "geo_type": gt, "geo_id": gid,
                    "geo_vintage": gv, "origin_period": _dt(c.origin_period[r]), "origin_date": _dt(c.origin_date[r]),
                    "target_period": _dt(c.target_period[r]), "horizon": c.h[r], "horizon_unit": np.full(n, t.horizon_unit, object),
                    "months_ahead": ((c.target_period[r] - c.origin_date[r]).astype(float) / 30.4375).round(1),
                    "model": np.full(n, name, object), "role": np.full(n, role, object),
                    "point": np.expm1(preds[name][r]), "lower": np.expm1(lo[r]), "upper": np.expm1(hi[r]),
                    "interval_level": np.full(n, LEVEL), "unit": np.full(n, "proportion", object), "origin_level": c.level0[r],
                    "point_level": c.level0[r] * np.exp(preds[name][r]), "lower_level": c.level0[r] * np.exp(lo[r]),
                    "upper_level": c.level0[r] * np.exp(hi[r]), "validation_status": np.full(n, st, object),
                    "evaluation_id": np.full(n, eval_id, object), "training_snapshot": np.full(n, snapshot_id, object),
                    "flags": c.flags[r], "forecast_version": np.full(n, FORECAST_VERSION, object),
                })
        for f in forecasts:  # every published forecast: strictly under 12 months from the period and from the data date
            if f["target"].size and f["target"][0] == code:
                span = (f["target_period"] - f["origin_period"]).astype("timedelta64[D]").astype(float) / 30.4375
                assert (f["months_ahead"] < MAX_MONTHS_AHEAD).all() and (span < MAX_MONTHS_AHEAD - 0.5).all(), \
                    f"{code}: published horizons must stay below {MAX_MONTHS_AHEAD} months"
        summary[code] = {"cases": len(c), "labeled": int(np.isfinite(c.y).sum()), "seconds": round(time.perf_counter() - t0, 1),
                         "selected": {str(k): v for k, v in choice["selected"].items()},
                         "status": {str(k): v for k, v in choice["status"].items()},
                         "interval_method": {str(k): v for k, v in choice["interval_method"].items()},
                         "dm_vs_naive": {str(k): {"stat": v[0], "p_value": v[1]} for k, v in choice["dm"].items()},
                         "break_cases": choice["break_cases"]}

    def cat(parts):
        return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]} if parts else {}

    if not evals:  # a partial ingest can have origins without any observed outcomes to evaluate
        report = {"snapshot_id": snapshot_id, "forecast_version": FORECAST_VERSION, "interval_level": LEVEL,
                  "built_at": datetime.now(UTC).isoformat(), "targets": summary, "note": "no target had evaluable history"}
        tmp = out / f".{pre}forecast_run.json.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(report, indent=2))
        os.replace(tmp, out / f"{pre}forecast_run.json")
        con.close()
        return report
    _write(con, "bt", cat(backtests), out / f"{pre}forecast_backtests.parquet")
    built_at = datetime.now(UTC).isoformat()
    fc = cat(forecasts)
    if not research_only:
        _write(con, "fc", fc, out / "forecasts.parquet")
        ledger.write(data_dir, snapshot_id, FORECAST_VERSION, {
        "target": fc["target"], "geo": np.array([f"{a}:{b}:{v}" for a, b, v in zip(fc["geo_type"], fc["geo_id"], fc["geo_vintage"])], object),
        "origin_period": fc["origin_period"], "target_period": fc["target_period"], "horizon": fc["horizon"], "model": fc["model"],
        "role": fc["role"], "point_log": np.log1p(fc["point"]), "lower_log": np.log1p(fc["lower"]), "upper_log": np.log1p(fc["upper"]),
        "interval_level": fc["interval_level"], "validation_status": fc["validation_status"],
        "training_snapshot": fc["training_snapshot"], "forecast_version": fc["forecast_version"],
        "issued_at": np.full(len(fc["target"]), built_at, object)})
    ev_cols = {}
    for k in evals[0]:
        vals = [e[k] for e in evals]
        if any(isinstance(v, float) for v in vals):
            ev_cols[k] = np.array([np.nan if v is None else v for v in vals], dtype=float)
        else:
            ev_cols[k] = np.array(vals, dtype=object if any(isinstance(v, str) for v in vals) else None)
    _write(con, "ev", ev_cols, out / f"{pre}forecast_evaluations.parquet")
    report = {"snapshot_id": snapshot_id, "forecast_version": FORECAST_VERSION, "interval_level": LEVEL,
              "built_at": built_at, "targets": summary, "prospective": prospective, "ledger_integrity_problems": ledger_problems}
    tmp = out / f".{pre}forecast_run.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(report, indent=2))
    os.replace(tmp, out / f"{pre}forecast_run.json")
    con.close()
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--target", action="append", choices=sorted(ALL_TARGETS),
                    help="default: every published target; research targets (population_growth) only when named")
    a = ap.parse_args()
    data = a.data_dir.resolve()
    snap = a.snapshot or current_snapshot(data)
    if not snap:
        print("no current snapshot", file=sys.stderr)
        return 2
    print(json.dumps(run(snap, data, a.target), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
