"""Point-in-time county feature panel (research): GET /api/v1/features/panel and /features/backtest.

Built by `uv run python -m backend.app.forecasting.panel` beside the snapshot's processed data. Values are published
statistics, or ratios and changes of them, as known on each quarter-end as-of date; never estimated sale prices."""
import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.v1 import ApiError, Snap, rows
from backend.app.forecasting.panel import FEATURES
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1/features", tags=["forecasts"])
NOTES = [
    "Research features, not forecasts or scores. Each value uses only releases known on as_of under the panel's clock "
    "(strict: date of the held file; first_publication: verified first-publication date where known, else strict).",
    "first_publication values can be later revisions of what was first published (source flag revised_vintage_values).",
    "families: appreciation, buyer_demand, seller_pressure, affordability, employment_migration, transaction_activity, "
    "mortgage_activity, rental, environmental_risk (GET /features/schema); missing[] gives a reason for each absent feature.",
]


def _need(snap):
    if not snap.has("feature_panel"):
        raise ApiError(404, "no_feature_panel", f"snapshot {snap.snapshot_id} has no feature panel; run `uv run python -m backend.app.forecasting.panel`")


@router.get("/panel")
def panel(snap: Snap, geo_id: Annotated[str, Query(pattern=r"^[0-9]{5}$")],
          as_of: date | None = None, feature: Annotated[str | None, Query(pattern=r"^[a-z_]{1,64}$")] = None):
    """One county's features at the latest panel date on or before as_of (default: the latest)."""
    _need(snap)
    if feature and feature not in FEATURES:
        raise ApiError(422, "unknown_feature", f"feature must be one of {sorted(FEATURES)}")
    cur = snap.cursor()
    d = cur.execute("SELECT max(as_of) FROM feature_panel WHERE geo_id = ? AND (? IS NULL OR as_of <= ?)",
                    [geo_id, as_of, as_of]).fetchone()[0]
    if d is None:
        raise ApiError(404, "no_panel_values", "no feature values for this county on or before as_of")
    data = rows(cur, """SELECT feature, family, value, period_end, release_id, known_from, clock FROM feature_panel
                        WHERE geo_id = ? AND as_of = ? AND (? IS NULL OR feature = ?) ORDER BY family, feature""",
                [geo_id, d, feature, feature])
    have = {r["feature"] for r in data}
    published = {f for f, in cur.execute("SELECT DISTINCT feature FROM feature_panel WHERE as_of = ?", [d]).fetchall()}
    ever = {f for f, in cur.execute("SELECT DISTINCT feature FROM feature_panel WHERE geo_id = ?", [geo_id]).fetchall()}
    missing = [{"feature": f, "family": FEATURES[f][0],
                "reason": "not_yet_published" if f not in published else "not_published_for_geography" if f not in ever
                else "not_available_at_as_of"}
               for f in FEATURES if f not in have and (feature is None or f == feature)]
    return Envelope(snapshot_id=snap.snapshot_id, data={"geo_id": geo_id, "as_of": d, "features": data, "missing": missing},
                    notes=NOTES)


@router.get("/schema")
def schema(snap: Snap):
    """Versioned feature schema: family, inputs (lineage), unit, evidence level, missing-reason codes, unavailable families."""
    _need(snap)
    path = snap.path / "feature_schema.json"
    if not path.is_file():
        raise ApiError(404, "no_feature_schema", "the panel was built before feature schema version 2")
    return Envelope(snapshot_id=snap.snapshot_id, data=json.loads(path.read_text()), notes=NOTES)


@router.get("/backtest")
def backtest(snap: Snap):
    """Research backtest on the panel: county employment growth two quarters ahead, temporal and geographic holdouts."""
    _need(snap)
    path = snap.path / "panel_backtest.json"
    if not path.is_file():
        raise ApiError(404, "no_panel_backtest", "the panel was built without its backtest summary")
    return Envelope(snapshot_id=snap.snapshot_id, data=json.loads(path.read_text()), notes=NOTES + [
        "Scored against persistence (latest known year-over-year growth) with a Diebold-Mariano test over origins; "
        "a model is useful only where dm_p < 0.05. Nothing from this backtest is published as a forecast."])
