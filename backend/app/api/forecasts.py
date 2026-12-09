"""Forecast routes. Every forecast travels with its validation status, evaluation evidence and caveats."""
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.app.api.v1 import GEO_TYPES, ApiError, AsOf, Limit, Offset, Snap, check_geo, rows
from backend.app.forecasting.backtest import STATUS_TEXT
from backend.app.forecasting.targets import ALL_TARGETS as TARGETS
from backend.app.schemas.api import Envelope, Page
from backend.app.services.store import ATTRIBUTION

router = APIRouter(prefix="/api/v1", tags=["forecasts"])

SOURCE = {"fhfa_hpi_po_sa": "fhfa_hpi", "fhfa_hpi_at_nsa": "fhfa_hpi", "pep_population": "population_estimates"}
NOTES = [
    "Forecasts are experimental statistical extrapolations, not appraisals, price guarantees or investment advice. "
    "No target has owner approval for production use (decision 0001).",
    "Values are cumulative growth from the origin level as a proportion; intervals are 80% ranges from past "
    "out-of-sample errors (empirical, or adaptive conformal where that scored better before the test window; see "
    "interval_method in the evaluations) and can miss sudden market changes.",
    "revised_vintage_values: backtests used today's revised FHFA history with first-publication timing, which flatters accuracy.",
    "A model is published only when its out-of-sample gain over the naive baseline is significant across forecast origins "
    "(one-sided Diebold-Mariano test, p < 0.05, test_dm_pvalue_vs_naive); test_* metrics cover the cases that decided the status.",
    "estimates_base_change: population cases spanning the Census estimates-base change (vintage 2020 to 2021) are scored "
    "separately (slice regime=break) and do not select models, calibrate intervals or decide the status.",
]
Target = Annotated[str | None, Query(pattern=r"^[a-z_]{1,64}$")]


def _need(snap):
    if not (snap.has("forecasts") and snap.has("forecast_evaluations")):
        run_path = snap.path / "forecast_run.json"
        if run_path.is_file() and json.loads(run_path.read_text()).get("note") in (
            "no target had data", "no target had evaluable history",
        ):
            raise ApiError(404, "no_forecasts", "The forecast run found insufficient comparable history. "
                           "Use `uv run python scripts/ingest.py --source population_estimates --source fhfa_hpi` "
                           "to add the input releases, then rebuild the snapshot and rerun forecasts.")
        raise ApiError(404, "no_forecasts", f"snapshot {snap.snapshot_id} has no forecasts; run `uv run python -m backend.app.forecasting.run`")


def _as_of_gate(snap, as_of) -> None:
    """Forecasts are fitted on the whole snapshot. For a date before the newest data they used, nothing in them was
    knowable yet, so they are withheld rather than shown as if they had been available then."""
    if not as_of:
        return
    newest = snap.cursor().execute("SELECT CAST(max(origin_date) AS DATE) FROM forecasts").fetchone()[0]
    if newest and as_of < newest:
        raise ApiError(404, "forecasts_postdate_as_of",
                       f"these forecasts use data available from {newest}; none existed on {as_of}")


def _check_target(target):
    if target is not None and target not in TARGETS:
        raise ApiError(404, "unknown_target", f"forecast target {target!r} is not defined", {"targets": sorted(TARGETS)})


def _test_join(snap) -> tuple[str, str]:
    """Join each forecast to the test-window metrics of the cases that decided its status (slice status_basis, from
    forecast version 3). Snapshots forecast with version 2 or earlier have only the slice 'all' and no test p-value;
    those before version 5 have no coverage standard error."""
    cur = snap.cursor()
    cols = {r[0] for r in cur.execute("DESCRIBE forecast_evaluations").fetchall()}
    basis = "status_basis" if cur.execute("SELECT 1 FROM forecast_evaluations WHERE slice = 'status_basis' LIMIT 1").fetchone() else "all"
    join = f"""LEFT JOIN forecast_evaluations e ON e.target = f.target AND e.horizon = f.horizon AND e.model = f.model
               AND e.split = 'test' AND e.slice = '{basis}'"""
    dm = "e.dm_pvalue_vs_naive" if "dm_pvalue_vs_naive" in cols else "CAST(NULL AS DOUBLE)"
    cse = "e.interval_coverage_se" if "interval_coverage_se" in cols else "CAST(NULL AS DOUBLE)"
    cols_sql = f"""e.n AS test_cases, e.n_origins AS test_origins, e.mae AS test_mae, e.rmse AS test_rmse, e.mase AS test_mase,
                   e.skill_vs_naive AS test_skill_vs_naive, e.interval_coverage AS test_interval_coverage,
                   {cse} AS test_interval_coverage_se,
                   {dm} AS test_dm_pvalue_vs_naive"""
    return join, cols_sql


@router.get("/forecasts/targets")
def forecast_targets(snap: Snap, as_of: AsOf = None):
    """Each target and horizon: the published model, its status and its out-of-sample test metrics."""
    _need(snap)
    _as_of_gate(snap, as_of)
    join, cols = _test_join(snap)
    data = rows(snap.cursor(), f"""SELECT f.target, f.metric_code, f.horizon, f.horizon_unit, f.model, f.validation_status,
                                   f.evaluation_id, count(*) AS geographies, max(f.origin_period) AS origin_period,
                                   max(f.months_ahead) AS max_months_ahead, any_value(f.flags) AS flags, {cols}
                                   FROM forecasts f {join} WHERE f.role = 'published' GROUP BY ALL ORDER BY 1, 3""", [])
    for r in data:
        r["status_meaning"] = STATUS_TEXT.get(r["validation_status"])
    return Envelope(snapshot_id=snap.snapshot_id, data=data, notes=NOTES,
                    attribution=sorted({ATTRIBUTION[SOURCE[r["metric_code"]]] for r in data if r["metric_code"] in SOURCE}))


@router.get("/geographies/{geo_type}/{geo_id}/forecasts")
def geography_forecasts(snap: Snap, geo_type: GEO_TYPES, geo_id: str, target: Target = None,
                        role: Literal["published", "baseline", "all"] = "published", as_of: AsOf = None):
    _need(snap)
    _as_of_gate(snap, as_of)
    _check_target(target)
    geo_id = check_geo(geo_type, geo_id)
    where, params = "f.geo_type = ? AND f.geo_id = ?", [geo_type, geo_id]
    if target:
        where += " AND f.target = ?"
        params.append(target)
    if role != "all":
        where += " AND f.role = ?"
        params.append(role)
    join, cols = _test_join(snap)
    data = rows(snap.cursor(), f"SELECT f.*, {cols} FROM forecasts f {join} WHERE {where} ORDER BY f.target, f.horizon, f.role DESC", params)
    if not data:
        raise ApiError(404, "no_forecasts", f"no forecasts for {geo_type} {geo_id}" + (f" and target {target}" if target else ""))
    for r in data:
        r["status_meaning"] = STATUS_TEXT.get(r["validation_status"])
    return Envelope(snapshot_id=snap.snapshot_id, data=data, notes=NOTES,
                    attribution=sorted({ATTRIBUTION[SOURCE[r["metric_code"]]] for r in data if r["metric_code"] in SOURCE}))


@router.get("/forecasts/evaluations")
def forecast_evaluations(snap: Snap, target: Target = None, horizon: Annotated[int | None, Query(ge=1, le=12)] = None,
                         split: Literal["selection", "test"] | None = None, slice: Annotated[str | None, Query(max_length=60)] = None,
                         model: Annotated[str | None, Query(pattern=r"^[a-z_]{1,40}$")] = None, limit: Limit = 200, offset: Offset = 0):
    """Walk-forward metrics by model, horizon, window (selection = model choice, test = out of sample) and slice."""
    _need(snap)
    _check_target(target)
    where, params = ["1=1"], []
    for col, val in (("target", target), ("horizon", horizon), ("split", split), ("slice", slice), ("model", model)):
        if val is not None:
            where.append(f"{col} = ?")
            params.append(val)
    w = " AND ".join(where)
    cur = snap.cursor()
    total = cur.execute(f"SELECT count(*) FROM forecast_evaluations WHERE {w}", params).fetchone()[0]
    data = rows(cur, f"""SELECT * FROM forecast_evaluations WHERE {w} ORDER BY target, horizon, split, slice, model
                         LIMIT ? OFFSET ?""", params + [limit, offset])
    return Envelope(snapshot_id=snap.snapshot_id, data=data, page=Page(limit=limit, offset=offset, total=total), notes=[
        "Errors are in growth units (proportions). skill_vs_naive = 1 - MAE / naive MAE on the same cases.",
        "MASE divides by the in-sample mean absolute h-period change; mase_undefined gives the reason when it cannot be computed.",
        "ridge_geo_holdout is evaluated only: it predicts each geography with a model that never saw it.",
    ])


@router.get("/forecasts/prospective")
def forecast_prospective(snap: Snap):
    """Real-time record: forecasts as first issued by earlier snapshots, scored against truth observed since."""
    from backend.app.forecasting.ledger import summary
    _need(snap)
    run = json.loads((snap.path / "forecast_run.json").read_text())
    targets = run.get("prospective", {})
    pending_snapshot = snap.snapshot_id if not any(targets.values()) else None
    data = {"targets": targets, **summary(snap.path.parents[2], pending_snapshot=pending_snapshot)}
    return Envelope(snapshot_id=snap.snapshot_id, data=data, notes=[
        "Each forecast counts once, as first issued, and is scored only after its truth is observed; nothing here was used to fit or choose models.",
        "Forecasts remain pending until their outcomes are published. Property-value horizons span one to three quarters, and population horizons span one to five years.",
        "Ledger files are checked against the sha256 recorded when each was written; a changed or unindexed file is reported in integrity_problems and not scored."])
