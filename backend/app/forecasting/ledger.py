"""Forecast ledger: prospective (real-time) evaluation of forecasts as they were issued.

Backtests on revised history are retrospective: FHFA revises every release, and the models were chosen with today's
data. The ledger records each forecast run's published and baseline forecasts once, immutably, in
data/metadata/forecast_ledger/. Later runs score the entries whose truth has since been observed, using the current
snapshot's truth definitions (the same Cases the backtests use). The first issue of each forecast counts, so repeated
runs on later data cannot improve the record. Nothing here feeds model fitting or selection.

Integrity: `index.jsonl` beside the files records each file's sha256 and row count when it is written (append only).
A file whose bytes no longer match, or that the index does not know, is left out of scoring and reported. Files
written before the index existed are adopted with their hash at the first run that sees them (trust on first use,
marked "adopted").
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np

from pipelines.common.sql import path_literal

COLS = ("target", "geo", "origin_period", "target_period", "horizon", "model", "role", "point_log", "lower_log", "upper_log",
        "interval_level", "validation_status", "training_snapshot", "forecast_version", "issued_at")


def ledger_dir(data_dir: Path) -> Path:
    return data_dir / "metadata" / "forecast_ledger"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _index(d: Path) -> dict[str, dict]:
    p = d / "index.jsonl"
    if not p.is_file():
        return {}
    out = {}
    for line in p.read_text().splitlines():
        if line.strip():
            e = json.loads(line)
            out.setdefault(e["file"], e)  # the first record of a file is authoritative
    return out


def _append_index(d: Path, entry: dict) -> None:
    with open(d / "index.jsonl", "a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def verify(data_dir: Path, adopt: bool = True) -> tuple[list[Path], list[dict]]:
    """-> (files safe to score, problems). With adopt, unindexed files are recorded once, as found."""
    d = ledger_dir(data_dir)
    files = sorted(d.glob("*.parquet")) if d.is_dir() else []
    idx = _index(d) if files else {}
    ok, problems = [], []
    for f in files:
        sha = _sha(f)
        e = idx.get(f.name)
        if e is None:
            if not adopt:
                problems.append({"file": f.name, "problem": "not_indexed"})
                continue
            _append_index(d, {"file": f.name, "sha256": sha, "recorded_at": datetime.now(timezone.utc).isoformat(), "adopted": True})
        elif e["sha256"] != sha:
            problems.append({"file": f.name, "problem": "hash_mismatch"})
            continue
        ok.append(f)
    for name in sorted(set(idx) - {f.name for f in files}):
        problems.append({"file": name, "problem": "missing"})
    return ok, problems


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
        con.execute(f"COPY (SELECT * FROM l) TO {path_literal(tmp)} (FORMAT parquet)")
        con.close()
        os.replace(tmp, path)
        _append_index(d, {"file": path.name, "sha256": _sha(path), "rows": int(m.sum()),
                          "recorded_at": datetime.now(timezone.utc).isoformat()})
        written.append(path)
    return written


def load(data_dir: Path, target: str, exclude_snapshot: str, files: list[Path] | None = None) -> list[tuple]:
    """Entries for a target issued by other snapshots; the first issue of each forecast only. `files` defaults to the
    files that pass `verify`."""
    files = verify(data_dir)[0] if files is None else files
    if not files:
        return []
    con = duckdb.connect()
    out = con.execute(f"""
        SELECT geo, CAST(origin_period AS DATE)::VARCHAR, horizon, role, point_log, lower_log, upper_log, issued_at,
               CAST(target_period AS DATE)::VARCHAR, CAST(origin_period AS DATE)
        FROM read_parquet(?, union_by_name = true)
        WHERE target = ? AND training_snapshot <> ?
        QUALIFY row_number() OVER (PARTITION BY geo, origin_period, horizon, role ORDER BY issued_at, training_snapshot) = 1""",
                      [[str(f) for f in files], target, exclude_snapshot]).fetchall()
    con.close()
    return out


def score(entries: list[tuple], truth: dict[tuple[str, str, int], float]) -> list[dict]:
    """Per horizon: matured count, interval coverage and MAE (log change) of published forecasts, skill against the
    naive baseline issued alongside them (paired on the same geography and origin), a Diebold-Mariano test once three
    origins have matured, and what is still pending (count and earliest target period)."""
    from backend.app.forecasting.backtest import dm_test
    by: dict[int, dict] = {}
    base = {(g, o, h): p for g, o, h, role, p, *_ in entries if role == "baseline"}
    for g, o, h, role, p, lo, hi, _, tp, od in entries:
        if role != "published":
            continue
        b = by.setdefault(int(h), {"n": 0, "covered": 0, "with_interval": 0, "abs": [], "abs_naive": [], "origin": [],
                                   "pending": 0, "next": None})
        y = truth.get((g, o, int(h)))
        if y is None or not np.isfinite(y):
            b["pending"] += 1
            b["next"] = tp if b["next"] is None or tp < b["next"] else b["next"]
            continue
        b["n"] += 1
        b["origin"].append(np.datetime64(od, "D"))
        b["abs"].append(abs(y - p))
        if lo is not None and hi is not None and np.isfinite(lo) and np.isfinite(hi):
            b["with_interval"] += 1
            b["covered"] += int(lo <= y <= hi)
        nb = base.get((g, o, h))
        b["abs_naive"].append(abs(y - nb) if nb is not None and np.isfinite(nb) else np.nan)
    out = []
    for h, b in sorted(by.items()):
        keep = [i for i, n in enumerate(b["abs_naive"]) if np.isfinite(n)]
        mae_p = float(np.mean([b["abs"][i] for i in keep])) if keep else None
        mae_n = float(np.mean([b["abs_naive"][i] for i in keep])) if keep else None
        dm_stat, dm_p, n_orig = dm_test(np.array([b["origin"][i] for i in keep], "datetime64[D]"),
                                        np.array([b["abs_naive"][i] - b["abs"][i] for i in keep]), h) if keep else (None, None, 0)
        out.append({"horizon": h, "matured": b["n"], "mae_log": float(np.mean(b["abs"])) if b["abs"] else None,
                    "interval_coverage": b["covered"] / b["with_interval"] if b["with_interval"] else None,
                    "paired_with_naive": len(keep), "matured_origins": n_orig,
                    "skill_vs_naive": (1 - mae_p / mae_n) if mae_p is not None and mae_n else None,
                    "dm_stat_vs_naive": dm_stat, "dm_pvalue_vs_naive": dm_p,
                    "pending": b["pending"], "next_target_period": b["next"]})
    return out


def summary(data_dir: Path, *, pending_snapshot: str | None = None) -> dict:
    """Ledger-wide facts, with optional pending counts for the first forecast issuance."""
    ok, problems = verify(data_dir, adopt=False)
    first = None
    pending: dict[str, list[dict]] = {}
    if ok:
        con = duckdb.connect()
        paths = [str(f) for f in ok]
        first = con.execute("SELECT training_snapshot, min(issued_at) FROM read_parquet(?, union_by_name = true) "
                            "GROUP BY 1 ORDER BY 2, 1 LIMIT 1", [paths]).fetchone()
        if pending_snapshot is not None and first and first[0] == pending_snapshot:
            for target, horizon, count, next_period in con.execute("""
                SELECT target, horizon, count(*), min(target_period) FROM (
                    SELECT target, horizon, CAST(target_period AS DATE)::VARCHAR AS target_period
                    FROM read_parquet(?, union_by_name = true)
                    WHERE training_snapshot = ? AND role = 'published'
                    QUALIFY row_number() OVER (PARTITION BY target, geo, origin_period, horizon ORDER BY issued_at) = 1
                ) GROUP BY target, horizon ORDER BY target, horizon
                """, [paths, pending_snapshot]).fetchall():
                pending.setdefault(target, []).append({"horizon": horizon, "pending": count, "next_target_period": next_period,
                                                     "matured": 0, "matured_origins": 0, "mae_log": None, "interval_coverage": None,
                                                     "paired_with_naive": 0, "skill_vs_naive": None,
                                                     "dm_stat_vs_naive": None, "dm_pvalue_vs_naive": None})
        con.close()
    return {"ledger_files": len(ok), "first_snapshot": first[0] if first else None, "first_issued_at": first[1] if first else None,
            "integrity_problems": problems} | ({"targets": pending} if pending else {})
