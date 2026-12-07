"""Parcels and recorded transactions (additive): aggregates only.

GET /api/v1/parcels/status        sources, terms as read, cleaning counts and coverage by county
GET /api/v1/transactions/summary  recorded-sale statistics for one state, county or tract, by year
GET /api/v1/parcels/search, GET /api/v1/transactions
                                  403 records_not_served: record-level rows stay local (serve_records: false in
                                  configs/property_sources.yaml) so the engine keeps its aggregate research scope.

Sale prices are actual recorded prices after cleaning (pipelines/property/build.py); assessed values are separate
metrics and never fill a sale price. Coverage is the approved jurisdictions only: DC, Florida, Maryland, New Jersey
and New York City. Not MLS data.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.app.api.v1 import ApiError, Snap, attributions, rows
from backend.app.schemas.api import Envelope
from pipelines.geography.keys import WIDTHS
from pipelines.property import adapters

router = APIRouter(prefix="/api/v1", tags=["property"])
NOTES = [
    "Actual recorded sale prices from approved open-data jurisdictions (DC, Florida, Maryland, New Jersey, New York City); not MLS data.",
    "Cleaning: duplicates, undated, missing, nominal (< $1,000), non-market (DC qualified flag, Florida DOR qualification code) and multi-parcel sales are excluded and counted.",
    "Maryland and New Jersey rolls keep each parcel's last sale only (flag last_sale_per_parcel); Florida's Sale Data File holds the roll year's sales (flag roll_year_sales_file): both publish the latest complete year only.",
    "Medians, percentiles and price per square foot are null below 30 qualifying sales (below_display_threshold).",
    "Assessed values are not sale prices and never substitute for them.",
]


def _require(snap) -> None:
    if not snap.has("property_releases"):
        raise ApiError(409, "property_not_built", "this snapshot was built without property records (transform version 9+)")


def _sources() -> tuple[list[dict], list[dict]]:
    approved, gated = [], []
    for sid, e in adapters.config().items():
        if e.get("approved") is True:
            approved.append({"source_id": sid, **{k: e.get(k) for k in (
                "kind", "jurisdiction", "category", "terms_url", "terms_quote", "terms_note", "attribution", "open_issue",
                "decision", "serve_records")}})
        else:
            gated.append({"source_id": sid, "kind": e.get("kind"), "category": e.get("category"), "decision": e.get("decision")})
    return approved, gated


@router.get("/parcels/status")
def status(snap: Snap):
    """Which jurisdictions are integrated, under what terms, how many records were read and kept, and where."""
    _require(snap)
    approved, gated = _sources()
    cur = snap.cursor()
    counties = rows(cur, """
        WITH s AS (SELECT county_fips, count(*) AS sales_read, count(*) FILTER (WHERE status = 'usable') AS sales_usable,
                          count(*) FILTER (WHERE status = 'usable' AND residential) AS residential_sales_usable,
                          min(sale_date) FILTER (WHERE status = 'usable') AS first_sale, max(sale_date) FILTER (WHERE status = 'usable') AS last_sale,
                          any_value(history) AS history
                   FROM property_sales GROUP BY 1),
             p AS (SELECT county_fips, count(*) AS parcels, count(*) FILTER (WHERE residential) AS residential_parcels
                   FROM property_parcels GROUP BY 1)
        SELECT county_fips, g.name, coalesce(s.sales_read, 0) AS sales_read, coalesce(s.sales_usable, 0) AS sales_usable,
               coalesce(s.residential_sales_usable, 0) AS residential_sales_usable, s.first_sale, s.last_sale, s.history,
               coalesce(p.parcels, 0) AS parcels, coalesce(p.residential_parcels, 0) AS residential_parcels
        FROM s FULL JOIN p USING (county_fips)
        LEFT JOIN geographies g ON g.geo_type = 'county' AND g.geo_id = county_fips
        ORDER BY county_fips""", [])
    exclusions = rows(cur, "SELECT grp AS jurisdiction_group, status, count(*) AS sales FROM property_sales GROUP BY 1, 2 ORDER BY 1, 2", [])
    releases = rows(cur, "SELECT * FROM property_releases ORDER BY 1", [])
    summary = (snap.build.get("transforms") or {}).get("property") or {}
    return Envelope(snapshot_id=snap.snapshot_id, attribution=attributions(["property_records"]), data={
        "records_served": False, "sources": approved, "gated_sources": gated,
        "jurisdictions": summary.get("jurisdictions"), "status_counts": exclusions, "counties": counties,
        "releases": releases}, notes=NOTES)


@router.get("/transactions/summary")
def summary(snap: Snap, geo_type: Literal["state", "county", "tract"], geo_id: Annotated[str, Query(pattern=r"^\d{2,11}$")],
            residential_only: bool = True):
    """Recorded-sale statistics by year for one area: counts, price distribution, price per sq ft, turnover, and the
    parcel roll. Values are the build's published metrics (null below the sample threshold, with the reason)."""
    _require(snap)
    if len(geo_id) != WIDTHS[geo_type]:
        raise ApiError(422, "invalid_geography", f"{geo_type} id must be {WIDTHS[geo_type]} digits (leading zeros required)")
    cur = snap.cursor()
    table = "small_area_observations" if geo_type == "tract" else "observations"
    if geo_type == "tract" and not snap.has_small_area():
        raise ApiError(409, "small_area_not_built", "this snapshot has no small-area store")
    metrics = rows(cur, f"""
        SELECT metric_code, period_start, period_end, period_label, value, unit, quality_flags, missing_reason, geo_vintage
        FROM {table} WHERE geo_type = ? AND geo_id = ? AND metric_code LIKE 'property\\_%' ESCAPE '\\'
        ORDER BY metric_code, period_start""", [geo_type, geo_id])
    if not metrics:
        raise ApiError(404, "no_property_data", f"no recorded-sale statistics for {geo_type} {geo_id}: outside the approved "
                                                "jurisdictions (DC, Maryland, New Jersey, New York City) or no qualifying sales")
    col = {"state": "left(county_fips, 2)", "county": "county_fips", "tract": "tract"}[geo_type]
    res = " AND residential" if residential_only else ""
    counts = rows(cur, f"""SELECT year(sale_date) AS year, status, count(*) AS sales FROM property_sales
                           WHERE {col} = ?{res} AND sale_date IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2""", [geo_id])
    series: dict[str, list] = {}
    for m in metrics:
        series.setdefault(m.pop("metric_code"), []).append(m)
    return Envelope(snapshot_id=snap.snapshot_id, attribution=attributions(["property_records"]), data={
        "geo_type": geo_type, "geo_id": geo_id, "metrics": series, "status_counts_by_year": counts,
        "residential_only_counts": residential_only}, notes=NOTES)


def _not_served(kind: str):
    raise ApiError(403, "records_not_served",
                   f"record-level {kind} are not served: approved sources are held for aggregate statistics only "
                   "(serve_records: false, configs/property_sources.yaml). Use /api/v1/transactions/summary or /api/v1/parcels/status.")


@router.get("/parcels/search")
def parcels_search():
    """Not served (403 records_not_served): record-level parcels stay local."""
    _not_served("parcels")


@router.get("/transactions")
def transactions():
    """Not served (403 records_not_served): record-level transactions stay local."""
    _not_served("transactions")
