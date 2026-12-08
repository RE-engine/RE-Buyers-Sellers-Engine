"""Point-in-time county feature panel and a research backtest on it (experimental; nothing here is published as a forecast).

feature_panel.parquet: one row per county, quarter-end as-of date and feature. Each value is computed only from rows
known on the as-of date, on one of two clocks:
- strict: `available_from`, the date the held bytes were public;
- first_publication: `first_available_from` where set (a verified publication date from configs/release_calendar.yaml,
  or a documented publication lag), else `available_from`. Values can be later revisions of a first publication
  (flag revised_vintage_values on the source rows), so this clock is for research, not for exact replay.
A row with no availability date is never used. For each period the latest release known on the as-of date is used.

Families: appreciation, buyer_demand, seller_pressure, affordability, employment_migration. Every feature is a
published statistic or a ratio or change of published statistics: no estimated value stands in for a recorded sale.

panel_backtest.json: research backtest of county covered-employment growth (QCEW, year over year) two quarters after
the latest quarter known at the origin. Leakage controls: features and the persistence baseline come from the panel at
the origin date; a training case is used only if its truth was known by the test origin date; the geographic holdout
trains on other states only. Baselines: zero change, persistence, latest state mean. Scored against persistence with
a Diebold-Mariano test over origins (h = 2).

Usage: uv run python -m backend.app.forecasting.panel [--snapshot snap-...] [--clock first_publication|strict]
"""
import argparse
import json
import sys
import time
import warnings
import zlib
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np

from backend.app.forecasting.backtest import dm_test
from pipelines.build import output_dir
from pipelines.common.snapshot import current_snapshot
from pipelines.common.sql import path_literal

PANEL_VERSION = "1"
FIRST_AS_OF = date(2015, 3, 31)
CLOCKS = {"strict": "available_from", "first_publication": "coalesce(first_available_from, available_from)"}
# code: (family, kind, metric, category, product, extra). kind: level | change (percent vs the same period a year
# earlier, both as known at the as-of date) | ratio (metric / extra metric, same period; extra = (metric, scale)).
FEATURES = {
    "hpi_annual_change": ("appreciation", "level", "fhfa_hpi_county_annual_change", "", None, None),
    "purchase_originations_change": ("buyer_demand", "change", "hmda_purchase_originations", "", None, None),
    "purchase_appraisals_change": ("buyer_demand", "change", "uad_appraisal_count", "purchase", None, None),
    "homeowner_vacancy_rate": ("seller_pressure", "level", "acs_homeowner_vacancy_rate", "", "acs5", None),
    "permits_change": ("seller_pressure", "change", "bps_units_total", "", "bps_county_annual", None),
    "price_to_income": ("affordability", "level", "acs_price_to_income", "", "acs5", None),
    "loan_to_income": ("affordability", "ratio", "hmda_median_loan_amount", "", None, ("hmda_median_applicant_income", 1000.0)),
    "employment_change": ("employment_migration", "change", "qcew_employment", "quarterly", None, None),
    "population_growth": ("employment_migration", "level", "pep_population_growth_rate", "", None, None),
    "filer_net_migration_rate": ("employment_migration", "level", "irs_net_migration_rate_filer", "", None, None),
    # schema version 2 (additive families)
    "recorded_median_price_change": ("appreciation", "change", "property_median_sale_price", "", None, None),
    "recorded_sales_change": ("transaction_activity", "change", "property_recorded_sales", "", None, None),
    "mortgage_delinquency_90": ("mortgage_activity", "level", "cfpb_mortgages_90_plus_days_delinquent_pct", "", None, None),
    "gross_rent": ("rental", "level", "acs_median_gross_rent", "", "acs5", None),
    "rental_vacancy_rate": ("rental", "level", "acs_rental_vacancy_rate", "", "acs5", None),
    "rent_to_income": ("affordability", "level", "acs_median_rent_to_income", "", "acs5", None),
    "nri_risk_score": ("environmental_risk", "level", "fema_nri_risk_score", "", None, None),
}
FEATURE_SCHEMA_VERSION = "2"  # 1: v13 ten features; 2: adds the seven above, missing reasons, exports and drift
# What each feature's inputs are (configs/... evidence levels): never a recorded sale price unless transaction_records.
EVIDENCE = {"recorded_median_price_change": "transaction_records", "recorded_sales_change": "transaction_records",
            "purchase_originations_change": "loan_records", "loan_to_income": "loan_records",
            "population_growth": "modeled_estimate", "nri_risk_score": "modeled_estimate"}
# Families without a usable county source, with the reason (kept in the schema so a consumer sees the gap).
UNAVAILABLE_FAMILIES = {"inventory": "Listing inventory (Realtor.com) is gated pending permitted use; no public county series."}
MISSING_REASONS = ("not_yet_published", "not_published_for_geography", "not_available_at_as_of")
BACKTEST_FEATURES = ("purchase_originations_change", "purchase_appraisals_change", "homeowner_vacancy_rate", "permits_change",
                     "price_to_income", "loan_to_income", "population_growth", "filer_net_migration_rate")  # frozen at v13
TARGET_H = 2  # quarters after the latest known quarter
TEST_FROM = date(2021, 3, 31)
GEO_FOLDS = 5
LAMBDA = 10.0
MIN_OBSERVED = 0.5


def quarter_ends(start: date, end: date) -> list[date]:
    out, y, q = [], start.year, (start.month - 1) // 3 + 1
    while True:
        d = date(y + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
        if d > end:
            return out
        if d >= start:
            out.append(d)
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)


def _known(con, metric: str, category: str, product: str | None, clock: str) -> str:
    """SQL for each (county, as-of, period): the latest release of that period known at the as-of date."""
    prod = f"AND product = '{product}'" if product else ""
    return f"""(SELECT g.as_of, o.geo_id, o.period_end, o.value, o.release_id, o.k FROM grid g JOIN
                 (SELECT geo_id, period_end, value, release_id, {CLOCKS[clock]} AS k FROM observations
                  WHERE geo_type = 'county' AND metric_code = '{metric}' AND category = '{category}' {prod}
                    AND value IS NOT NULL AND {CLOCKS[clock]} IS NOT NULL) o ON o.k <= g.as_of
               QUALIFY row_number() OVER (PARTITION BY g.as_of, o.geo_id, o.period_end ORDER BY o.k DESC, o.release_id DESC) = 1)"""


def build_panel(con, as_of: list[date], clock: str) -> None:
    con.execute("CREATE OR REPLACE TEMP TABLE grid AS SELECT unnest(?::DATE[]) AS as_of", [as_of])
    con.execute("""CREATE OR REPLACE TEMP TABLE panel (geo_id VARCHAR, as_of DATE, feature VARCHAR, family VARCHAR,
                   value DOUBLE, period_end DATE, release_id VARCHAR, known_from DATE)""")
    for code, (family, kind, metric, cat, prod, extra) in FEATURES.items():
        cur = _known(con, metric, cat, prod, clock)
        if kind == "level":
            body = f"SELECT geo_id, as_of, value, period_end, release_id, k FROM {cur} QUALIFY row_number() OVER (PARTITION BY geo_id, as_of ORDER BY period_end DESC) = 1"
        elif kind == "change":
            body = f"""WITH c AS {cur}
                       SELECT a.geo_id, a.as_of, 100 * (a.value / b.value - 1), a.period_end, a.release_id, greatest(a.k, b.k)
                       FROM c a JOIN c b ON b.geo_id = a.geo_id AND b.as_of = a.as_of AND b.period_end = a.period_end - INTERVAL 1 YEAR
                       WHERE b.value > 0 QUALIFY row_number() OVER (PARTITION BY a.geo_id, a.as_of ORDER BY a.period_end DESC) = 1"""
        else:
            den = _known(con, extra[0], cat, prod, clock)
            body = f"""SELECT a.geo_id, a.as_of, a.value / (b.value * {extra[1]}), a.period_end, a.release_id, greatest(a.k, b.k)
                       FROM {cur} a JOIN {den} b USING (geo_id, as_of, period_end) WHERE b.value > 0
                       QUALIFY row_number() OVER (PARTITION BY a.geo_id, a.as_of ORDER BY a.period_end DESC) = 1"""
        con.execute(f"""INSERT INTO panel SELECT geo_id, as_of, '{code}', '{family}', v, pe, rid, kf
                        FROM (SELECT * FROM ({body}) t(geo_id, as_of, v, pe, rid, kf))""")
    bad = con.execute("SELECT count(*) FROM panel WHERE known_from > as_of OR period_end > as_of").fetchone()[0]
    if bad:
        raise AssertionError(f"{bad} panel values known after their as-of date")


def _ridge(X, y, lam):
    """Ridge on standardized columns. The training target is winsorized at its 1st and 99th percentiles (the 2020
    employment shock would otherwise set the slopes), and standardized inputs are clipped to +-5 at prediction."""
    lo, hi = np.percentile(y, [1, 99])
    y = np.clip(y, lo, hi)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - y.mean()))
    return lambda Xn: np.clip((Xn - mu) / sd, -5, 5) @ w + y.mean()


def backtest(con, clock: str) -> dict:
    """Cases: (county, origin as-of). x = panel features at the origin; y = QCEW year-over-year growth of the quarter
    TARGET_H after the latest quarter known at the origin, with the date that truth became known."""
    # hpi_annual_change has one release only (no history to learn from); employment_change enters as persistence.
    feats = list(BACKTEST_FEATURES)  # frozen at schema version 1: new features do not change this research result
    con.execute(f"""CREATE OR REPLACE TEMP TABLE wide AS SELECT geo_id, as_of,
                     {', '.join(f"max(value) FILTER (WHERE feature = '{f}') AS {f}" for f in feats)}
                     FROM panel GROUP BY ALL""")
    rows = con.execute(f"""
        WITH e AS (SELECT * FROM panel WHERE feature = 'employment_change'),
             t AS (SELECT geo_id, period_end, value, k FROM ({_known(con, 'qcew_employment', 'quarterly', None, clock)})
                   QUALIFY row_number() OVER (PARTITION BY geo_id, period_end ORDER BY as_of DESC) = 1)
        SELECT e.geo_id, e.as_of, e.value AS persist, 100 * (a.value / b.value - 1) AS y, greatest(a.k, b.k) AS truth_known,
               {', '.join(f"w.{f}" for f in feats)}
        FROM e JOIN wide w USING (geo_id, as_of)
               JOIN t a ON a.geo_id = e.geo_id AND a.period_end = last_day(e.period_end + INTERVAL ({3 * TARGET_H}) MONTH)
               JOIN t b ON b.geo_id = e.geo_id AND b.period_end = last_day(e.period_end + INTERVAL ({3 * TARGET_H - 12}) MONTH)
        WHERE b.value > 0 ORDER BY e.as_of, e.geo_id""").fetchall()
    if not rows:
        return {"cases": 0}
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
    preds = {k: np.full(len(y), np.nan) for k in ("zero", "persistence", "state_mean", "ridge", "ridge_geo_holdout")}
    test_origins = sorted({o for o in origin.tolist() if o >= TEST_FROM})
    for o in test_origins:
        te = origin == np.datetime64(o)
        tr = known <= np.datetime64(o)  # truth known by the test origin: no look-ahead in training
        preds["zero"][te] = 0.0
        preds["persistence"][te] = persist[te]
        for s in np.unique(state[te]):
            m = te & (state == s)
            preds["state_mean"][m] = persist[m].mean()
        if tr.sum() < 500:
            continue
        with warnings.catch_warnings():  # a feature not yet published at this origin has no median
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(X[tr], axis=0)
        med = np.where(np.isfinite(med), med, 0.0)

        # A feature enters only if observed for at least half of the training cases: one published only near the
        # origin would be fitted on imputed values and then applied to observed ones.
        use = np.isfinite(X[tr]).mean(axis=0) >= MIN_OBSERVED

        def design(idx, use=use, med=med):
            Xi = X[idx][:, use]
            return np.column_stack([persist[idx], np.where(np.isfinite(Xi), Xi, med[use]), ~np.isfinite(Xi)])
        preds["ridge"][te] = _ridge(design(tr), y[tr], LAMBDA)(design(te))
        for f in range(GEO_FOLDS):
            trf, tef = tr & (fold != f), te & (fold == f)
            if tef.any() and trf.sum() >= 500:
                preds["ridge_geo_holdout"][tef] = _ridge(design(trf), y[trf], LAMBDA)(design(tef))
    test = np.isin(origin, np.array(test_origins, dtype="datetime64[D]"))
    out = {"cases": int(test.sum()), "counties": int(len(np.unique(geo[test]))), "origins": len(test_origins),
           "test_from": TEST_FROM.isoformat(), "horizon_quarters": TARGET_H, "features": ["employment_change (persistence)", *feats],
           "models": {}, "notes": [
               "Design changed once after the first test-window result (panel version 1): features observed in under half "
               "of the training cases are dropped, the training target is winsorized at 1%/99% and standardized inputs "
               "are clipped to +-5. Before the change the ridge scored worse than persistence (MAE 4.99 vs 3.47). The "
               "test window has therefore been seen; confirm on origins after this run before relying on the gain.",
               "Truths are today's revised QCEW values; features use first-publication timing (clock), so accuracy is "
               "flattered by revisions (revised_vintage_values)."]}
    base = np.abs(preds["persistence"] - y)
    for k, p in preds.items():
        m = test & np.isfinite(p)
        err = p[m] - y[m]
        d = base[m] - np.abs(err)
        dm, pv, n = dm_test(origin[m].astype("int64"), d, TARGET_H)
        out["models"][k] = {"cases": int(m.sum()), "mae": round(float(np.abs(err).mean()), 3) if m.any() else None,
                            "rmse": round(float(np.sqrt((err ** 2).mean())), 3) if m.any() else None,
                            "mae_skill_vs_persistence": round(float(1 - np.abs(err).mean() / base[m].mean()), 4) if m.any() else None,
                            "dm_stat": None if dm is None else round(dm, 3), "dm_p": None if pv is None else round(pv, 4), "dm_origins": n}
    return out


def schema(con) -> dict:
    """Versioned feature schema with lineage: source metric(s), unit, evidence level and aggregation boundary."""
    cols = {c for c, in con.execute("SELECT column_name FROM (DESCRIBE observations)").fetchall()}
    units = dict(con.execute("SELECT metric_code, any_value(unit) FROM observations WHERE geo_type = 'county' GROUP BY 1").fetchall()) \
        if "unit" in cols else {}
    feats = {}
    for code, (family, kind, metric, cat, prod, extra) in FEATURES.items():
        feats[code] = {"family": family, "kind": kind, "inputs": [metric] + ([extra[0]] if extra else []), "category": cat,
                       "product": prod, "unit": "percent_change" if kind == "change" else ("ratio" if kind == "ratio" else units.get(metric)),
                       "evidence_level": EVIDENCE.get(code, "published_aggregate"), "geo_type": "county",
                       "temporal_alignment": "quarter-end as-of date; latest period known on it"}
    return {"schema_version": FEATURE_SCHEMA_VERSION, "features": feats, "unavailable_families": UNAVAILABLE_FAMILIES,
            "missing_reasons": {"not_yet_published": "no county has a value known on this as-of date",
                                "not_published_for_geography": "the source never published a value for this county",
                                "not_available_at_as_of": "published for this county, but no value (or no prior year) known on this as-of date"}}


def export(con, out: Path, clock: str) -> dict:
    """feature_training.parquet (every as-of date) and feature_inference.parquet (the latest): one row per county and
    as-of date, a column per feature and a `<feature>__missing` reason column. Validated before it is renamed into place."""
    cols = []
    for f in FEATURES:
        cols.append(f"max(value) FILTER (WHERE feature = '{f}') AS {f}")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE ex AS
        WITH g AS (SELECT DISTINCT geo_id FROM panel), d AS (SELECT DISTINCT as_of FROM grid),
             v AS (SELECT geo_id, as_of, {', '.join(cols)} FROM panel GROUP BY ALL),
             pub AS (SELECT feature, as_of FROM panel GROUP BY ALL), ever AS (SELECT DISTINCT feature, geo_id FROM panel)
        SELECT g.geo_id, d.as_of, {', '.join(f"v.{f}" for f in FEATURES)},
               {', '.join(f"""CASE WHEN v.{f} IS NOT NULL THEN NULL
                     WHEN NOT EXISTS (SELECT 1 FROM pub WHERE pub.feature = '{f}' AND pub.as_of = d.as_of) THEN 'not_yet_published'
                     WHEN NOT EXISTS (SELECT 1 FROM ever WHERE ever.feature = '{f}' AND ever.geo_id = g.geo_id) THEN 'not_published_for_geography'
                     ELSE 'not_available_at_as_of' END AS {f}__missing""" for f in FEATURES)}
        FROM g CROSS JOIN d LEFT JOIN v ON v.geo_id = g.geo_id AND v.as_of = d.as_of""")
    validate(con, "ex")
    latest = con.execute("SELECT max(as_of) FROM ex").fetchone()[0]
    for name, where in (("feature_training", ""), ("feature_inference", f"WHERE as_of = DATE '{latest}'")):
        tmp = out / f"{name}.parquet.tmp"
        con.execute(f"""COPY (SELECT *, '{FEATURE_SCHEMA_VERSION}' AS schema_version, '{clock}' AS clock FROM ex {where}
                        ORDER BY geo_id, as_of) TO {path_literal(tmp)} (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(out / f"{name}.parquet")
    return {"rows": con.execute("SELECT count(*) FROM ex").fetchone()[0], "inference_as_of": str(latest)}


def validate(con, table: str) -> None:
    """Model-input checks: every feature column present, each value finite or null, exactly one of value and reason,
    reasons from MISSING_REASONS, one row per county and as-of date."""
    names = {r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()}
    missing = [c for f in FEATURES for c in (f, f"{f}__missing") if c not in names]
    if missing:
        raise AssertionError(f"export lacks columns {missing}")
    for f in FEATURES:
        bad = con.execute(f"""SELECT count(*) FROM {table} WHERE ({f} IS NULL) = ({f}__missing IS NULL)
                              OR ({f} IS NOT NULL AND NOT isfinite({f})) OR ({f}__missing IS NOT NULL AND {f}__missing NOT IN {MISSING_REASONS})""").fetchone()[0]
        if bad:
            raise AssertionError(f"{f}: {bad} rows fail the value/reason checks")
    dup = con.execute(f"SELECT count(*) - count(DISTINCT (geo_id, as_of)) FROM {table}").fetchone()[0]
    if dup:
        raise AssertionError(f"{dup} repeated county and as-of rows")


def drift(con, bins: int = 10, threshold: float = 0.25) -> dict:
    """Population stability index of each feature's county distribution: latest as-of date against four quarters
    earlier (decile bins of the reference). PSI over `threshold` is reported as drift; nothing is dropped."""
    out = {}
    latest = con.execute("SELECT max(as_of) FROM panel").fetchone()[0]
    ref_date = con.execute("SELECT max(as_of) FROM panel WHERE as_of <= ? - INTERVAL 1 YEAR", [latest]).fetchone()[0]
    for f in FEATURES:
        cur = np.array([r[0] for r in con.execute("SELECT value FROM panel WHERE feature = ? AND as_of = ?", [f, latest]).fetchall()], float)
        ref = np.array([r[0] for r in con.execute("SELECT value FROM panel WHERE feature = ? AND as_of = ?", [f, ref_date]).fetchall()], float)
        if len(cur) < 100 or len(ref) < 100:
            out[f] = {"psi": None, "reason": "fewer than 100 counties at one of the two dates"}
            continue
        edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
        pc = np.bincount(np.searchsorted(edges, cur), minlength=len(edges) + 1) / len(cur)
        pr = np.bincount(np.searchsorted(edges, ref), minlength=len(edges) + 1) / len(ref)
        pc, pr = np.clip(pc, 1e-4, None), np.clip(pr, 1e-4, None)
        psi = float(((pc - pr) * np.log(pc / pr)).sum())
        out[f] = {"psi": round(psi, 4), "drift": psi > threshold, "reference_as_of": str(ref_date), "as_of": str(latest)}
    return out


def run(snapshot_id: str, data_dir: Path, clock: str = "first_publication") -> dict:
    out = output_dir(data_dir, snapshot_id)
    if not (out / "build.json").is_file():
        raise FileNotFoundError(f"snapshot {snapshot_id} is not built")
    con = duckdb.connect(config={"memory_limit": "2GB"})
    con.execute(f"CREATE VIEW observations AS SELECT * FROM read_parquet({path_literal(out / 'observations.parquet')})")
    t0 = time.perf_counter()
    end = con.execute(f"SELECT max({CLOCKS[clock]}) FROM observations").fetchone()[0]
    # Quarter-ends for training, plus the snapshot's latest availability date for inference (the data as of now).
    build_panel(con, sorted(set(quarter_ends(FIRST_AS_OF, end)) | {end}), clock)
    tmp = out / "feature_panel.parquet.tmp"
    con.execute(f"COPY (SELECT *, '{clock}' AS clock FROM panel ORDER BY geo_id, as_of, feature) TO {path_literal(tmp)} (FORMAT parquet, COMPRESSION zstd)")
    tmp.rename(out / "feature_panel.parquet")
    summary = {"panel_version": PANEL_VERSION, "snapshot_id": snapshot_id, "clock": clock,
               "rows": con.execute("SELECT count(*) FROM panel").fetchone()[0],
               "coverage": {f: {"counties": c, "first_as_of": str(a)} for f, c, a in con.execute(
                   "SELECT feature, count(DISTINCT geo_id), min(as_of) FROM panel GROUP BY 1 ORDER BY 1").fetchall()},
               "schema_version": FEATURE_SCHEMA_VERSION, "export": export(con, out, clock), "drift": drift(con),
               "backtest": backtest(con, clock), "seconds": round(time.perf_counter() - t0, 1)}
    (out / "feature_schema.json").write_text(json.dumps(schema(con), indent=1))
    (out / "panel_backtest.json").write_text(json.dumps(summary, indent=1))
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--snapshot")
    ap.add_argument("--clock", choices=sorted(CLOCKS), default="first_publication")
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    a = ap.parse_args()
    print(json.dumps(run(a.snapshot or current_snapshot(a.data_dir), a.data_dir, a.clock), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
