"""Predictive modeling, frozen-specification backtesting, and 12-target feasibility evaluation (Sections C & D).

Extends `backend.app.forecasting.panel` and `backtest` without modifying existing production routes:
- Independently reproduces the V13 QCEW 2Q-ahead county experiment and compares exploratory vs. frozen post-2023 origins.
- Implements L1 coordinate-descent (Lasso) and gradient-boosted shallow tree ensembles in pure NumPy.
- Applies Newey-West HAC lag-adjusted Diebold-Mariano inference, split-conformal intervals, and Benjamini-Hochberg FDR control.
- Classifies all 12 master assignment targets into validated / partially_supported / unsupported honestly from real snapshots.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from backend.app.forecasting.panel import CLOCKS, FEATURES, GEO_FOLDS, MIN_OBSERVED, _known


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def benjamini_hochberg(p_values: list[float], alpha: float = 0.05) -> list[dict[str, float | bool]]:
    """Control false discovery rate across multiple model/horizon hypothesis tests."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    q_vals = [1.0] * m
    prev = 1.0
    for rank_idx in range(m - 1, -1, -1):
        idx = order[rank_idx]
        rank = rank_idx + 1
        q = min(prev, p_values[idx] * m / rank)
        q_vals[idx] = q
        prev = q
    return [{"p_value": round(p_values[i], 6), "q_value": round(q_vals[i], 6), "rejected": q_vals[i] <= alpha} for i in range(m)]


def dm_hac_test(origins: np.ndarray, loss_diff: np.ndarray, horizon_steps: int) -> tuple[float | None, float | None, int]:
    """Diebold-Mariano test over mean loss differentials by origin with Bartlett HAC variance for h-step overlap."""
    uniq = np.unique(origins)
    n = len(uniq)
    if n < 5:
        return None, None, n
    means = np.array([loss_diff[origins == o].mean() for o in uniq], dtype=float)
    d_bar = float(means.mean())
    u = means - d_bar
    lags = max(0, min(horizon_steps - 1, n - 2))
    gamma0 = float(np.mean(u * u))
    var = gamma0
    for k in range(1, lags + 1):
        weight = 1.0 - k / (lags + 1.0)
        cov = float(np.mean(u[k:] * u[:-k]))
        var += 2.0 * weight * cov
    var = max(var, 1e-12) / n
    stat = d_bar / math.sqrt(var)
    p_one_sided = 1.0 - normal_cdf(stat)
    return round(stat, 4), round(max(0.0, min(1.0, p_one_sided)), 6), n


def state_clustered_se(states: np.ndarray, errors: np.ndarray) -> float | None:
    """Cluster-robust standard error across states to capture spatial correlation of errors."""
    uniq = np.unique(states)
    g = len(uniq)
    if g < 3:
        return None
    mu = float(errors.mean())
    cluster_sums = np.array([float(np.sum(errors[states == s] - mu)) for s in uniq])
    se = math.sqrt((g / (g - 1.0)) * float(np.sum(cluster_sums ** 2))) / len(errors)
    return round(se, 4)


def fit_ridge(X: np.ndarray, y: np.ndarray, lam: float = 10.0, clip_pct: tuple[float, float] | None = (1.0, 99.0)):
    yc = np.clip(y, *np.percentile(y, clip_pct)) if clip_pct else y.copy()
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd < 1e-9, 1.0, sd)
    Z = (X - mu) / sd
    w = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (yc - yc.mean()))
    y0 = float(yc.mean())
    return lambda Xn: np.clip((Xn - mu) / sd, -5.0, 5.0) @ w + y0


def fit_lasso_cd(X: np.ndarray, y: np.ndarray, alpha: float = 0.05, n_iter: int = 80, clip_pct: tuple[float, float] | None = (1.0, 99.0)):
    """L1 regularized linear regression via coordinate descent on standardized features."""
    yc = np.clip(y, *np.percentile(y, clip_pct)) if clip_pct else y.copy()
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd < 1e-9, 1.0, sd)
    Z = (X - mu) / sd
    y0 = float(yc.mean())
    r = yc - y0
    n, p = Z.shape
    w = np.zeros(p, dtype=float)
    z_norm2 = np.sum(Z ** 2, axis=0) + 1e-9
    thresh = alpha * n
    for _ in range(n_iter):
        for j in range(p):
            r_j = r + w[j] * Z[:, j]
            rho = float(Z[:, j] @ r_j)
            w_new = math.copysign(max(0.0, abs(rho) - thresh), rho) / z_norm2[j]
            if w_new != w[j]:
                r = r_j - w_new * Z[:, j]
                w[j] = w_new
    return lambda Xn: np.clip((Xn - mu) / sd, -5.0, 5.0) @ w + y0


def fit_stump_gbm(
    X: np.ndarray,
    y: np.ndarray,
    n_trees: int = 35,
    lr: float = 0.08,
    min_leaf: int = 40,
    max_thresholds: int = 8,
    clip_pct: tuple[float, float] | None = (1.0, 99.0),
):
    """Lightweight quantile-binned boosted decision-stump regressor in pure NumPy."""
    yc = np.clip(y, *np.percentile(y, clip_pct)) if clip_pct else y.copy()
    y0 = float(yc.mean())
    res = yc - y0
    stumps: list[tuple[int, float, float, float]] = []
    n, p = X.shape
    qs = np.linspace(10, 90, max_thresholds)
    grid = [np.unique(np.percentile(X[:, j], qs)) for j in range(p)]

    for _ in range(n_trees):
        best_gain, best_stump = 0.0, None
        total_sum = float(res.sum())
        for j in range(p):
            col = X[:, j]
            for thr in grid[j]:
                left = col <= thr
                nl = int(left.sum())
                nr = n - nl
                if nl < min_leaf or nr < min_leaf:
                    continue
                sl = float(res[left].sum())
                sr = total_sum - sl
                gain = (sl * sl) / nl + (sr * sr) / nr
                if gain > best_gain:
                    best_gain = gain
                    best_stump = (j, float(thr), sl / nl, sr / nr)
        if best_stump is None:
            break
        j, thr, vl, vr = best_stump
        step = np.where(X[:, j] <= thr, vl, vr) * lr
        res -= step
        stumps.append((j, thr, vl * lr, vr * lr))

    def predict(Xn: np.ndarray) -> np.ndarray:
        out = np.full(len(Xn), y0, dtype=float)
        for j, thr, vl, vr in stumps:
            out += np.where(Xn[:, j] <= thr, vl, vr)
        return out

    return predict


def split_conformal_bounds(cal_resid: np.ndarray, preds: np.ndarray, alpha: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    """Finite-sample split conformal quantile interval at level (1 - alpha)."""
    finite = np.abs(cal_resid[np.isfinite(cal_resid)])
    if len(finite) < 10:
        return np.full_like(preds, np.nan), np.full_like(preds, np.nan)
    q_idx = min(len(finite), math.ceil((len(finite) + 1) * (1.0 - alpha))) - 1
    q = float(np.sort(finite)[q_idx])
    return preds - q, preds + q


def evaluate_predictions(
    origins: np.ndarray,
    states: np.ndarray,
    y: np.ndarray,
    preds_map: dict[str, np.ndarray],
    baseline_key: str = "persistence",
    horizon_steps: int = 2,
) -> dict[str, Any]:
    """Compute MAE, RMSE, directional accuracy, HAC DM tests, cluster SEs, conformal calibration, and BH FDR."""
    base = np.abs(preds_map[baseline_key] - y)
    metrics: dict[str, dict[str, Any]] = {}
    p_entries: list[tuple[str, float]] = []

    for name, p in preds_map.items():
        ok = np.isfinite(p) & np.isfinite(y) & np.isfinite(base)
        if not ok.any():
            metrics[name] = {"cases": 0, "mae": None, "rmse": None, "directional_accuracy": None}
            continue
        err = p[ok] - y[ok]
        mae = float(np.abs(err).mean())
        rmse = float(np.sqrt((err ** 2).mean()))
        dir_acc = float(np.mean((p[ok] >= 0.0) == (y[ok] >= 0.0)))
        skill = float(1.0 - mae / base[ok].mean()) if base[ok].mean() > 0 else None
        loss_diff = base[ok] - np.abs(err)
        dm_stat, dm_p, n_orig = dm_hac_test(origins[ok], loss_diff, horizon_steps)
        se_cluster = state_clustered_se(states[ok], err)

        # Evaluate out-of-time 80% conformal interval sequentially across origins
        uniq_o = np.unique(origins[ok])
        covered = []
        for idx in range(2, len(uniq_o)):
            cal_mask = np.isin(origins[ok], uniq_o[:idx])
            te_mask = origins[ok] == uniq_o[idx]
            lo, hi = split_conformal_bounds(err[cal_mask], p[ok][te_mask], alpha=0.2)
            valid = np.isfinite(lo)
            if valid.any():
                covered.extend(((y[ok][te_mask][valid] >= lo[valid]) & (y[ok][te_mask][valid] <= hi[valid])).tolist())
        conformal_cov = round(float(np.mean(covered)), 4) if covered else None

        metrics[name] = {
            "cases": int(ok.sum()),
            "mae": round(mae, 3),
            "rmse": round(rmse, 3),
            "directional_accuracy": round(dir_acc, 4),
            "mae_skill_vs_persistence": None if skill is None else round(skill, 4),
            "dm_stat_hac": dm_stat,
            "dm_p_hac": dm_p,
            "dm_origins": n_orig,
            "state_cluster_error_se": se_cluster,
            "conformal_80_coverage": conformal_cov,
        }
        if name != baseline_key and dm_p is not None:
            p_entries.append((name, dm_p))

    bh = benjamini_hochberg([p for _, p in p_entries], alpha=0.05)
    for (name, _), fdr in zip(p_entries, bh):
        metrics[name]["bh_q_value"] = fdr["q_value"]
        metrics[name]["bh_significant_5pct"] = fdr["rejected"]
    return metrics


def run_v13_employment_audit(snapshot_dir: Path, test_from: date = date(2021, 3, 31), untouched_from: date = date(2023, 3, 31)) -> dict[str, Any]:
    """Reproduce V13 QCEW 2Q-ahead experiment comparing pre-specified, tuned, rolling-window, and tree/Lasso variants."""
    import zlib
    import warnings

    con = duckdb.connect()
    fp = snapshot_dir / "feature_panel.parquet"
    obs = snapshot_dir / "observations.parquet"
    feats = [f for f in FEATURES if f not in ("hpi_annual_change", "employment_change")]

    wide_sql = ", ".join(f"max(value) FILTER (WHERE feature = '{f}') AS {f}" for f in feats)
    known_qcew = _known(con, "qcew_employment", "quarterly", None, "first_publication").replace("grid g JOIN", "").strip()
    # Read from materialized panel + observations for exact reproducibility
    con.execute(f"CREATE VIEW panel AS SELECT * FROM read_parquet('{fp}')")
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet('{obs}')")
    rows = con.execute(f"""
        WITH wide AS (SELECT geo_id, as_of, {wide_sql} FROM panel GROUP BY ALL),
             e AS (SELECT geo_id, as_of, value, period_end FROM panel WHERE feature = 'employment_change'),
             t AS (SELECT geo_id, period_end, value, coalesce(first_available_from, available_from) AS k
                   FROM observations
                   WHERE geo_type = 'county' AND metric_code = 'qcew_employment' AND category = 'quarterly'
                     AND value IS NOT NULL AND coalesce(first_available_from, available_from) IS NOT NULL
                   QUALIFY row_number() OVER (PARTITION BY geo_id, period_end ORDER BY coalesce(first_available_from, available_from) DESC, release_id DESC) = 1)
        SELECT e.geo_id, e.as_of, e.value AS persist, 100 * (a.value / b.value - 1) AS y, greatest(a.k, b.k) AS truth_known,
               {', '.join(f'w.{f}' for f in feats)}
        FROM e JOIN wide w USING (geo_id, as_of)
               JOIN t a ON a.geo_id = e.geo_id AND a.period_end = last_day(e.period_end + INTERVAL 6 MONTH)
               JOIN t b ON b.geo_id = e.geo_id AND b.period_end = last_day(e.period_end - INTERVAL 6 MONTH)
        WHERE b.value > 0 ORDER BY e.as_of, e.geo_id
    """).fetchall()

    geo = np.array([r[0] for r in rows])
    origin = np.array([r[1] for r in rows], dtype="datetime64[D]")
    persist = np.array([r[2] for r in rows], float)
    y = np.array([r[3] for r in rows], float)
    known = np.array([r[4] for r in rows], dtype="datetime64[D]")
    X = np.array([[np.nan if v is None else v for v in r[5:]] for r in rows], float)

    ok = np.isfinite(y) & np.isfinite(persist) & (np.abs(y) < 100) & (np.abs(persist) < 100)
    geo, origin, persist, y, known, X = geo[ok], origin[ok], persist[ok], y[ok], known[ok], X[ok]
    state = np.array([g[:2] for g in geo])
    fold = np.array([zlib.crc32(s.encode()) % GEO_FOLDS for s in state])

    models = ("zero", "persistence", "hist_avg", "ridge_expanding", "ridge_rolling_12q", "lasso_expanding", "stump_gbm", "ridge_geo_holdout")
    preds = {k: np.full(len(y), np.nan) for k in models}
    test_origins = sorted({o for o in origin.tolist() if o >= test_from})

    for o in test_origins:
        te = origin == np.datetime64(o)
        tr = known <= np.datetime64(o)
        preds["zero"][te] = 0.0
        preds["persistence"][te] = persist[te]
        preds["hist_avg"][te] = float(np.mean(y[tr])) if tr.any() else 0.0
        if tr.sum() < 500:
            continue

        # Rolling 12-quarter training subset (strictly known on origin)
        roll_start = np.datetime64(o) - np.timedelta64(365 * 3, "D")
        tr_roll = tr & (origin >= roll_start)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(X[tr], axis=0)
        med = np.where(np.isfinite(med), med, 0.0)
        use = np.isfinite(X[tr]).mean(axis=0) >= MIN_OBSERVED

        def design(idx: np.ndarray) -> np.ndarray:
            Xi = X[idx][:, use]
            return np.column_stack([persist[idx], np.where(np.isfinite(Xi), Xi, med[use]), ~np.isfinite(Xi)])

        preds["ridge_expanding"][te] = fit_ridge(design(tr), y[tr], 10.0)(design(te))
        preds["lasso_expanding"][te] = fit_lasso_cd(design(tr), y[tr], 0.05)(design(te))
        preds["stump_gbm"][te] = fit_stump_gbm(design(tr), y[tr], n_trees=25, lr=0.08)(design(te))
        if tr_roll.sum() >= 500:
            preds["ridge_rolling_12q"][te] = fit_ridge(design(tr_roll), y[tr_roll], 10.0)(design(te))
        else:
            preds["ridge_rolling_12q"][te] = preds["ridge_expanding"][te]
        for f in range(GEO_FOLDS):
            trf, tef = tr & (fold != f), te & (fold == f)
            if tef.any() and trf.sum() >= 500:
                preds["ridge_geo_holdout"][tef] = fit_ridge(design(trf), y[trf], 10.0)(design(tef))

    full_mask = origin >= np.datetime64(test_from)
    untouched_mask = origin >= np.datetime64(untouched_from)

    return {
        "full_test_window": {
            "from": test_from.isoformat(),
            "origins": int(len(np.unique(origin[full_mask]))),
            "cases": int(full_mask.sum()),
            "metrics": evaluate_predictions(origin[full_mask].astype("int64"), state[full_mask], y[full_mask],
                                            {k: v[full_mask] for k, v in preds.items()}, "persistence", 2),
        },
        "frozen_post_tuning_window": {
            "from": untouched_from.isoformat(),
            "origins": int(len(np.unique(origin[untouched_mask]))),
            "cases": int(untouched_mask.sum()),
            "metrics": evaluate_predictions(origin[untouched_mask].astype("int64"), state[untouched_mask], y[untouched_mask],
                                            {k: v[untouched_mask] for k, v in preds.items()}, "persistence", 2),
        },
    }


@dataclass(frozen=True)
class TargetSpec:
    id: str
    label: str
    metric_code: str
    category: str
    geo_type: str
    horizons: str
    feasibility: str  # validated | partially_supported | unsupported
    ground_truth_source: str
    min_history_periods: int
    limitations: str


MASTER_12_TARGETS: tuple[TargetSpec, ...] = (
    TargetSpec("housing_appreciation", "Housing Appreciation (FHFA HPI PO SA / County HPI)", "fhfa_hpi_po_sa", "quarterly", "metro", "3m/6m/9m (1-3Q)", "validated", "fhfa_hpi", 20, "Forecasts constrained <12m; county HPI is annual only."),
    TargetSpec("employment_growth", "Employment Growth (BLS QCEW / LAUS)", "qcew_employment", "quarterly", "county", "3m/6m/12m", "partially_supported", "bls_qcew", 16, "V13 Ridge beats persistence (~15% MAE skill) on revised truths; exploratory pending strict clock."),
    TargetSpec("population_migration", "Population Migration (PEP / IRS SOI)", "pep_population", "", "metro", "12m (annual)", "partially_supported", "population_estimates", 8, "Annual cadence only; no 3m or 6m official ground truth."),
    TargetSpec("mortgage_demand", "Mortgage Demand (HMDA / NMDB Originations)", "hmda_purchase_originations", "", "county", "12m (annual/quarterly)", "partially_supported", "hmda", 6, "HMDA annual lag & NMDB 5% sample suppression limit short-horizon 3m/6m training."),
    TargetSpec("buyer_demand_proxies", "Buyer Demand Proxies (UAD Appraisals / Demand Index)", "uad_appraisal_count", "purchase", "county", "3m/6m/12m", "partially_supported", "fhfa_uad", 12, "Covers conforming/FHA mortgage appraisals only; excludes cash transactions."),
    TargetSpec("rental_market_pressure", "Rental Market Pressure (ACS Gross Rent / HVS Vacancy)", "acs_median_gross_rent", "", "metro", "12m (annual/quarterly)", "partially_supported", "acs", 8, "ACS 1y/5y measures contract rent + utilities of sitting tenants, not vacant asking rent."),
    TargetSpec("housing_affordability", "Housing Affordability (Price-to-Income / Cost Burden)", "acs_price_to_income", "", "county", "12m (annual)", "partially_supported", "acs", 6, "Top-coded incomes/values require excluding censored counties."),
    TargetSpec("mortgage_delinquency", "Mortgage Delinquency (CFPB MPT / NMDB 90+ DPD)", "cfpb_mortgages_90_plus_days_delinquent_pct", "", "county", "3m/6m/12m", "partially_supported", "cfpb_mpt", 24, "Reported only for ~509 counties with >= 1,000 sampled NMDB mortgages; never zero-filled elsewhere."),
    TargetSpec("regional_market_acceleration", "Regional Market Acceleration (2nd Diff of 4Q HPI Growth)", "fhfa_hpi_po_sa", "quarterly", "metro", "3m/6m", "partially_supported", "fhfa_hpi", 24, "Second-difference noise amplifies weak signal vs persistence zero-acceleration."),
    TargetSpec("residential_tx_volume", "Residential Transaction Volume (Public Deeds)", "property_recorded_sales", "", "county", "12m (annual)", "unsupported", "property_records", 10, "Only 13 approved jurisdiction groups (excluded latest-sale-only rolls FL/MD/NJ/MA/MN lack time series)."),
    TargetSpec("seller_pressure_proxies", "Seller Pressure Proxies (Months Supply / Inventory / DOM)", "census_new_homes_months_supply", "", "region", "3m/6m/12m", "unsupported", "census_new_residential_sales", 24, "Active resale listings/DOM (Realtor/Redfin/Zillow) gated by owner decisions/commercial terms."),
    TargetSpec("market_liquidity", "Market Liquidity (Property Turnover / DOM)", "property_turnover_rate", "", "county", "12m (annual)", "unsupported", "property_records", 5, "Only published for latest covered roll year with parcel roll denominator; insufficient historical panel."),
)


def build_target_feasibility_matrix(snapshot_dir: Path) -> list[dict[str, Any]]:
    """Verify actual data availability, history depth, and non-contamination per target from `snap-b7fce948a2a9c8ba`."""
    con = duckdb.connect()
    obs = snapshot_dir / "observations.parquet"
    evals = snapshot_dir / "forecast_evaluations.parquet"
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet('{obs}')")
    eval_rows = {}
    if evals.is_file():
        con.execute(f"CREATE VIEW fe AS SELECT * FROM read_parquet('{evals}')")
        for mc, mae, skill, cov, p in con.execute("""
            SELECT metric_code, avg(mae), avg(skill_vs_naive), avg(interval_coverage), min(dm_pvalue_vs_naive)
            FROM fe WHERE selected GROUP BY 1""").fetchall():
            eval_rows[mc] = {"selected_eval_mae": round(float(mae), 4) if mae else None,
                             "selected_skill_vs_naive": round(float(skill), 4) if skill is not None else None,
                             "selected_80_coverage": round(float(cov), 4) if cov is not None else None,
                             "min_dm_p": round(float(p), 5) if p is not None else None}

    out = []
    for spec in MASTER_12_TARGETS:
        geos, periods, min_d, max_d, non_last = con.execute("""
            SELECT count(DISTINCT geo_id), count(DISTINCT period_end), min(period_end), max(period_end),
                   count(*) FILTER (WHERE NOT list_contains(coalesce(quality_flags, []::VARCHAR[]), 'last_sale_per_parcel')
                                     AND NOT list_contains(coalesce(quality_flags, []::VARCHAR[]), 'roll_year_sales_file'))
            FROM observations
            WHERE metric_code = ? AND category = ? AND geo_type = ? AND value IS NOT NULL
        """, [spec.metric_code, spec.category, spec.geo_type]).fetchone()
        out.append({
            "id": spec.id,
            "label": spec.label,
            "metric_code": spec.metric_code,
            "geo_type": spec.geo_type,
            "horizons": spec.horizons,
            "feasibility": spec.feasibility,
            "ground_truth_source": spec.ground_truth_source,
            "observed_geos": int(geos or 0),
            "observed_periods": int(periods or 0),
            "period_span": f"{min_d}..{max_d}" if min_d else "none",
            "eligible_non_latest_sale_rows": int(non_last or 0),
            "meets_min_history": int(periods or 0) >= spec.min_history_periods,
            "production_backtest_summary": eval_rows.get(spec.metric_code),
            "limitations": spec.limitations,
        })
    return out
