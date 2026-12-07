"""Data quality monitor: one line per series (latest release of a metric for a geography type, category and product)
with its states, plus restricted sources and metrics. New, additive route: GET /api/v1/data/quality.

States: unavailable (no value at all), undated (no availability date: excluded from every as-of view), unreliable
(many values with CV over 30%), incomplete (many published nulls), stale (its source is past its freshness policy).
A series with none of them is ok. Thresholds: configs/quality.yaml `monitoring` (proposed)."""
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

import yaml
from fastapi import APIRouter, Depends, Query

from backend.app.api.freshness import POLICY, assess
from backend.app.api.v1 import Snap, rows, store
from backend.app.schemas.api import Envelope
from backend.app.services.store import Store

router = APIRouter(prefix="/api/v1", tags=["system"])
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
STATES = ("unavailable", "undated", "unreliable", "incomplete", "stale")
# Null by the engine's own rule, not a data fault: e.g. IRS gross flows cannot be summed to metros (intra-metro moves).
BY_DESIGN = {"unaggregatable", "not_applicable"}

SERIES_SQL = """
WITH r0 AS (SELECT metric_code, geo_type, category, product, release_id, period_end, max(available_from) AS av
            FROM observations_by_metric WHERE category IN ('', 'monthly', 'quarterly') GROUP BY 1, 2, 3, 4, 5, 6),
rel AS (SELECT * FROM r0 QUALIFY row_number() OVER (PARTITION BY metric_code, geo_type, category, product
                                                    ORDER BY period_end DESC, av DESC NULLS LAST, release_id DESC) = 1)
SELECT o.metric_code, o.geo_type, o.category, o.product, o.release_id, any_value(o.source_id) AS source_id,
       any_value(o.period_label) AS period_label, max(o.period_end) AS period_end, count(*) AS published_rows,
       count(o.value) AS with_value, count(*) FILTER (WHERE list_has_any(o.quality_flags, ['cv:reliable', 'cv:use_caution', 'cv:unreliable'])) AS graded,
       count(*) FILTER (WHERE list_contains(o.quality_flags, 'cv:unreliable')) AS unreliable,
       count(*) FILTER (WHERE list_contains(o.quality_flags, 'cv:use_caution')) AS use_caution,
       histogram(o.missing_reason) AS missing_by_reason, any_value(o.availability_basis) AS availability_basis,
       max(o.available_from) AS available_from
FROM rel JOIN observations_by_metric o USING (metric_code, geo_type, category, product, release_id, period_end)
GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4"""


def classify(s: dict, limits: dict, stale_sources: set[str]) -> list[str]:
    states = []
    if s["with_value"] == 0:
        states.append("unavailable")
    if s["available_from"] is None:
        states.append("undated")
    if s["graded"] and s["unreliable"] / s["graded"] > limits["unreliable_share"]:
        states.append("unreliable")
    if s["published_rows"] and (s["published_rows"] - s["with_value"]) / s["published_rows"] > limits["published_null_share"]:
        states.append("incomplete")
    if s["source_id"] in stale_sources:
        states.append("stale")
    return states


@router.get("/data/quality")
def quality(st: Annotated[Store, Depends(store)], snap: Snap, geo_type: Annotated[str | None, Query(pattern=r"^[a-z_]{2,40}$")] = None,
            source: Annotated[str | None, Query(pattern=r"^[a-z_]{2,40}$")] = None,
            state: Literal["ok", "unavailable", "undated", "unreliable", "incomplete", "stale"] | None = None,
            checked_on: Annotated[date | None, Query(description="Judge staleness on this date (default today, UTC)")] = None):
    """Per-series quality states for the snapshot's latest releases, and the sources and metrics held back by approval gates."""
    limits = yaml.safe_load((CONFIGS / "quality.yaml").read_text())["monitoring"]
    today = checked_on or datetime.now(timezone.utc).date()
    cur = snap.cursor()
    periods = dict(cur.execute("SELECT source_id, max(period_end) FROM observations WHERE value IS NOT NULL GROUP BY 1").fetchall())
    retrieved: dict[str, datetime] = {}
    for m in st.releases(snap.snapshot_id):
        if m.source_id != "geography":
            retrieved[m.source_id] = max(retrieved.get(m.source_id, m.retrieved_at), m.retrieved_at)
    fresh = assess(yaml.safe_load(POLICY.read_text())["sources"], periods, retrieved, today)
    stale = {r["source_id"] for r in fresh if r["status"] in ("stale_period", "refresh_overdue")}
    series = rows(cur, SERIES_SQL, [])
    for s in series:
        s["states"] = classify(s, limits, stale) or ["ok"]
        s["missing_by_reason"] = s["missing_by_reason"] or {}
        s["unreliable_share"] = round(s["unreliable"] / s["graded"], 3) if s["graded"] else None
        s["by_design"] = bool(s["missing_by_reason"]) and s["with_value"] == 0 and set(s["missing_by_reason"]) <= BY_DESIGN
    summary = {k: sum(k in s["states"] for s in series) for k in ("ok", *STATES)}
    shown = [s for s in series if (geo_type is None or s["geo_type"] == geo_type) and (source is None or s["source_id"] == source)
             and (state is None or state in s["states"])]
    catalog = yaml.safe_load((CONFIGS / "catalog.yaml").read_text())
    restricted_sources = [{"source_id": k, "decision": v.get("decision"), "terms_url": v.get("terms_url")}
                          for k, v in catalog.items() if isinstance(v, dict) and v.get("approved") is False]
    restricted_metrics = [{"metric_code": k, "reason": v.get("reason")} for k, v in st.metric_catalog.items()
                          if v.get("status") == "blocked_pending_owner_decision"]
    return Envelope(snapshot_id=snap.snapshot_id, data={
        "checked_on": today, "thresholds": limits, "summary": summary, "series_total": len(series),
        "series": shown, "sources": fresh, "undated_releases": snap.undated_releases(),
        "restricted": {"sources": restricted_sources, "metrics": restricted_metrics}},
        notes=["A series is the latest release of one metric for one geography type, category and product.",
               "States: unavailable (no values), undated (excluded from as-of views), unreliable (over the threshold share of "
               "values with CV above 30%), incomplete (over the threshold share of published rows null), stale (source past "
               "its freshness policy). Thresholds are proposed (configs/quality.yaml).",
               "Restricted sources are not fetched until the owner approves their terms; they hold no data here."])
