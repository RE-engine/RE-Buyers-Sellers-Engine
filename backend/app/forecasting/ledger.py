"""Forecast ledger: prospective (real-time) evaluation of forecasts as they were issued.

Backtests on revised history are retrospective: FHFA revises every release, and the models were chosen with today's
data. The ledger records each forecast run's published and baseline forecasts once, immutably, in
data/metadata/forecast_ledger/. Later runs score the entries whose truth has since been observed, using the current
snapshot's truth definitions (the same Cases the backtests use). The first issue of each forecast counts, so repeated
runs on later data cannot improve the record. Nothing here feeds model fitting or selection.
"""
import os
from pathlib import Path

import duckdb
import numpy as np

COLS = ("target", "geo", "origin_period", "target_period", "horizon", "model", "role", "point_log", "lower_log", "upper_log",
        "interval_level", "validation_status", "training_snapshot", "forecast_version", "issued_at")


def ledger_dir(data_dir: Path) -> Path:
    return data_dir / "metadata" / "forecast_ledger"


def write(data_dir: Path, snapshot_id: str, version: str, rows: dict[str, np.ndarray]) -> list[Path]:
    """Write this run's entries once per target; an existing file is never replaced (a rerun cannot rewrite history)."""
    d = ledger_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    written = []
    for target in sorted(set(rows["target"])):
        path = d / f"{snapshot_id}-f{version}-{target}.parquet"
        if path.exists():
            continue
        m = rows["target"] == target
        tmp = d / f".{path.name}.{os.getpid()}.tmp"
        con = duckdb.connect()
        con.register("l", {k: rows[k][m] for k in COLS})
        con.execute(f"COPY (SELECT * FROM l) TO '{tmp}' (FORMAT parquet)")
        con.close()
        os.replace(tmp, path)
        written.append(path)
    return written


def load(data_dir: Path, target: str, exclude_snapshot: str) -> list[tuple]:
    """Entries for a target issued by other snapshots; the first issue of each forecast only."""
    files = sorted(ledger_dir(data_dir).glob("*.parquet"))
    if not files:
        return []
    con = duckdb.connect()
    out = con.execute(f"""
        SELECT geo, CAST(origin_period AS DATE)::VARCHAR, horizon, role, point_log, lower_log, upper_log, issued_at
        FROM read_parquet(?, union_by_name = true)
        WHERE target = ? AND training_snapshot <> ?
        QUALIFY row_number() OVER (PARTITION BY geo, origin_period, horizon, role ORDER BY issued_at, training_snapshot) = 1""",
                      [[str(f) for f in files], target, exclude_snapshot]).fetchall()
    con.close()
    return out


def score(entries: list[tuple], truth: dict[tuple[str, str, int], float]) -> list[dict]:
    """Per horizon: matured count, interval coverage and MAE (log change) of published forecasts, and skill against the
    naive baseline issued alongside them (paired on the same geography and origin)."""
    by: dict[int, dict] = {}
    base = {(g, o, h): p for g, o, h, role, p, *_ in entries if role == "baseline"}
    for g, o, h, role, p, lo, hi, _ in entries:
        if role != "published":
            continue
        y = truth.get((g, o, int(h)))
        if y is None or not np.isfinite(y):
            continue
        b = by.setdefault(int(h), {"n": 0, "covered": 0, "with_interval": 0, "abs": [], "abs_naive": []})
        b["n"] += 1
        b["abs"].append(abs(y - p))
        if lo is not None and hi is not None and np.isfinite(lo) and np.isfinite(hi):
            b["with_interval"] += 1
            b["covered"] += int(lo <= y <= hi)
        nb = base.get((g, o, h))
        b["abs_naive"].append(abs(y - nb) if nb is not None and np.isfinite(nb) else np.nan)
    out = []
    for h, b in sorted(by.items()):
        paired = [(a, n) for a, n in zip(b["abs"], b["abs_naive"]) if np.isfinite(n)]
        mae_p = float(np.mean([a for a, _ in paired])) if paired else None
        mae_n = float(np.mean([n for _, n in paired])) if paired else None
        out.append({"horizon": h, "matured": b["n"], "mae_log": float(np.mean(b["abs"])),
                    "interval_coverage": b["covered"] / b["with_interval"] if b["with_interval"] else None,
                    "paired_with_naive": len(paired),
                    "skill_vs_naive": (1 - mae_p / mae_n) if mae_p is not None and mae_n else None})
    return out
