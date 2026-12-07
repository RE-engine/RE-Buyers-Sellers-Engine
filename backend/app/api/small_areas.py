"""Small-area API: micropolitan areas, county subdivisions, places, ZCTAs, USPS ZIP codes (FHFA), tracts and block
groups. Additive routes under /api/v1/small-areas; the core routes and their geography types are unchanged.

Rules carried from the data (docs/nationwide/geography.md):
- A ZCTA is the Census approximation of a ZIP code's area; `zip`/`zip3` are USPS codes used by FHFA. Never joined.
- Values are published per area and never aggregated upward: counties use their own published estimates.
- Each value keeps its geography vintage (census2010 / census2020 tracts, acs<year> places); series never splice.
- ACS small-area values carry CV grades; rankings exclude CV over 30% unless asked (quality.yaml, proposed policy)
  and always exclude top/bottom-coded medians.
"""
import csv
import io
import math
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from backend.app.api.v1 import ApiError, Limit, Offset, Snap, _safe_text, _validate_metric, attributions, rows, store
from backend.app.schemas.api import Envelope, Page
from backend.app.services.store import Snapshot, Store
from pipelines.geography.keys import WIDTHS

router = APIRouter(prefix="/api/v1/small-areas", tags=["small areas"])

SmallType = Literal["micro", "county_subdivision", "place", "zcta", "zip", "zip3", "tract", "block_group", "permit_office"]
TYPE_NOTES = {
    "micro": "Micropolitan statistical area (OMB July 2023 delineation); member counties listed. ACS 1- and 5-year.",
    "county_subdivision": "County subdivisions (towns, townships, MCDs/CCDs). Nest in counties. Meaningful local "
                          "governments in 12 states; elsewhere statistical. Boundaries as of the ACS end year.",
    "place": "Incorporated places and CDPs. Nest in a state only: a place can cross county lines.",
    "zcta": "ZIP Code Tabulation Area: a Census area built from blocks to approximate a ZIP code. Not a ZIP code; "
            "PO-box ZIPs have none. Crosses county and sometimes state lines (see overlaps). ACS 5-year only.",
    "zip": "USPS five-digit ZIP code as used by FHFA's developmental index. A delivery route, not a Census area.",
    "zip3": "USPS three-digit ZIP prefix (FHFA quarterly index); some rows substitute a metro/state index (flagged).",
    "tract": "Census tract. Nests in a county. 2010 and 2020 tracts are different areas (census2010 / census2020).",
    "block_group": "Block group. Nests in a tract. ACS 5-year only; most values have high CVs.",
    "permit_office": "Building-permit-issuing jurisdiction (Census BPS survey ID). Not a Census place: linked places, "
                     "towns and counties are listed as overlaps. Annual units authorized, including Census imputation.",
}
CENSORED = ("top_coded", "bottom_coded", "unrecognized_censoring_code")


def _source(metric: str) -> str:
    return "fhfa_hpi" if metric.startswith("fhfa") else "fhfa_uad" if metric.startswith("uad_") else \
        "building_permits" if metric.startswith("bps_") else "property_records" if metric.startswith("property_") else \
        "lehd_lodes" if metric.startswith("lodes_") else "acs"


def _require(snap: Snapshot) -> None:
    if not snap.has_small_area():
        raise ApiError(409, "small_area_not_built", "this snapshot was built without the small-area store (transform version 6+)")


def _check_id(geo_type: str, geo_id: str) -> str:
    width = WIDTHS[geo_type]
    if not geo_id.isdigit() or len(geo_id) != width:
        raise ApiError(422, "invalid_geography", f"{geo_type} id must be {width} digits (leading zeros required)")
    return geo_id


State = Annotated[str | None, Query(pattern=r"^\d{2}$", description="State FIPS (2 digits)")]
County = Annotated[str | None, Query(pattern=r"^\d{5}$", description="County FIPS (5 digits); nested types only")]
Vintage = Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")]
Release = Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{1,60}$")]


@router.get("/types")
def types(snap: Snap):
    """Each small-area type: what it is, how it nests, vintages and counts held, and metrics available."""
    _require(snap)
    cur = snap.cursor()
    geos = {(t, v): n for t, v, n in cur.execute("SELECT geo_type, geo_vintage, count(*) FROM small_area_geographies GROUP BY 1, 2").fetchall()}
    metrics = {}
    q = ("""SELECT geo_type, metric_code, sum(observations), sum(observations_with_value) FROM coverage_registry
            WHERE list_contains(?, geo_type) GROUP BY 1, 2 ORDER BY 1, 2""" if snap.has("coverage_registry") else
         """SELECT geo_type, metric_code, count(*), count(value) FROM small_area_observations
            WHERE list_contains(?, geo_type) GROUP BY 1, 2 ORDER BY 1, 2""")
    for t, m, n, nv in cur.execute(q, [list(TYPE_NOTES)]).fetchall():
        metrics.setdefault(t, []).append({"metric_code": m, "observations": n, "with_value": nv})
    data = [{"geo_type": t, "description": TYPE_NOTES[t],
             "vintages": [{"geo_vintage": v, "geographies": n} for (tt, v), n in sorted(geos.items()) if tt == t],
             "metrics": metrics.get(t, [])} for t in TYPE_NOTES]
    return Envelope(snapshot_id=snap.snapshot_id, data=data,
                    notes=["Small-area values are never summed or averaged into larger areas; use the core routes for counties and up."])


@router.get("/geographies")
def search(snap: Snap, geo_type: SmallType, q: Annotated[str | None, Query(min_length=2, max_length=80)] = None,
           state: State = None, county: County = None, vintage: Vintage = None, limit: Limit = 25, offset: Offset = 0):
    """Bounded search by name or GEOID prefix within one type, optionally inside a state or county."""
    _require(snap)
    where, params = ["geo_type = ?"], [geo_type]
    if q:
        if q.isdigit():
            where.append("geo_id LIKE ?")
            params.append(q + "%")
        else:
            where.append("name ILIKE ?")
            params.append(f"%{q.replace('%', '').replace('_', ' ')}%")
    if state:
        where.append("(state_fips = ? OR (geo_type IN ('zcta', 'zip') AND geo_id IN (SELECT from_id FROM small_area_relationships WHERE to_id LIKE ?)))")
        params += [state, state + "%"]
    if county:
        if geo_type not in ("tract", "block_group", "county_subdivision", "zcta", "permit_office"):
            raise ApiError(422, "not_nested", f"{geo_type} does not nest in counties")
        if geo_type == "zcta":
            where.append("geo_id IN (SELECT from_id FROM small_area_relationships WHERE from_type = 'zcta' AND to_id = ?)")
        else:
            where.append("county_fips = ?")
        params.append(county)
    if vintage:
        where.append("geo_vintage = ?")
        params.append(vintage)
    w = " AND ".join(where)
    cur = snap.cursor()
    total = cur.execute(f"SELECT count(*) FROM small_area_geographies WHERE {w}", params).fetchone()[0]
    data = rows(cur, f"""SELECT geo_type, geo_id, geo_vintage, name, state_fips, county_fips, tract, aland_sqmi, lat, lon
                         FROM small_area_geographies WHERE {w} ORDER BY geo_id, geo_vintage DESC LIMIT ? OFFSET ?""",
                params + [limit, offset])
    notes = ["county filter on ZCTAs uses the 2020 ZCTA-county relationship file: a ZCTA overlapping the county is listed even if most of it lies outside"] if county and geo_type == "zcta" else []
    return Envelope(snapshot_id=snap.snapshot_id, data=data, page=Page(limit=limit, offset=offset, total=total), notes=notes)


@router.get("/near")
def near(snap: Snap, geo_type: SmallType, lat: Annotated[float, Query(ge=-90, le=90)], lon: Annotated[float, Query(ge=-180, le=180)],
         radius_miles: Annotated[float, Query(gt=0, le=50)] = 5, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """Areas whose Gazetteer internal point lies within the radius, nearest first. The internal point is inside the
    area but is not its centroid, and an area can extend beyond the radius."""
    _require(snap)
    dlat = radius_miles / 69.0
    dlon = radius_miles / max(69.0 * math.cos(math.radians(lat)), 1e-6)
    data = rows(snap.cursor(), """
        SELECT * FROM (
          SELECT geo_type, geo_id, geo_vintage, name, state_fips, county_fips, aland_sqmi, lat, lon,
                 3958.8 * 2 * asin(sqrt(pow(sin(radians(lat - ?) / 2), 2) + cos(radians(?)) * cos(radians(lat)) * pow(sin(radians(lon - ?) / 2), 2))) AS miles
          FROM small_area_geographies
          WHERE geo_type = ? AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?)
        WHERE miles <= ? ORDER BY miles LIMIT ?""",
        [lat, lat, lon, geo_type, lat - dlat, lat + dlat, lon - dlon, lon + dlon, radius_miles, limit])
    return Envelope(snapshot_id=snap.snapshot_id, data=data,
                    notes=["Distances are to Census Gazetteer internal points (great-circle miles)."])


@router.get("/{geo_type}/{geo_id}")
def detail(snap: Snap, geo_type: SmallType, geo_id: str, vintage: Vintage = None):
    """One area: names by vintage, parents, land area, overlaps (ZCTA-county, 2020-2010 tract) and the latest value of
    each metric with its CV grade and flags."""
    _require(snap)
    geo_id = _check_id(geo_type, geo_id)
    cur = snap.cursor()
    vp = ([vintage] if vintage else [])
    names = rows(cur, f"""SELECT geo_vintage, name, state_fips, county_fips, tract, aland_sqmi, awater_sqmi, lat, lon, gazetteer
                          FROM small_area_geographies WHERE geo_type = ? AND geo_id = ? {'AND geo_vintage = ?' if vintage else ''}
                          ORDER BY geo_vintage DESC""", [geo_type, geo_id] + vp)
    if not names:
        raise ApiError(404, "geography_not_found", f"{geo_type} {geo_id} is not in snapshot {snap.snapshot_id}")
    out: dict = {"geo_type": geo_type, "geo_id": geo_id, "description": TYPE_NOTES[geo_type], "vintages": names}
    out["overlaps"] = rows(cur, """SELECT to_type, to_id, to_vintage, aland_part_sqm, share_of_from_land, share_of_to_land
                                   FROM small_area_relationships WHERE from_type = ? AND from_id = ? ORDER BY share_of_from_land DESC NULLS LAST""",
                           [geo_type, geo_id])
    out["overlapped_by"] = rows(cur, """SELECT from_type, from_id, from_vintage, share_of_from_land, share_of_to_land
                                        FROM small_area_relationships WHERE to_type = ? AND to_id = ? ORDER BY share_of_to_land DESC NULLS LAST""",
                                [geo_type, geo_id])
    if geo_type == "micro":
        out["members"] = rows(cur, "SELECT child_id AS county, role, geo_vintage FROM small_area_members WHERE parent_type = 'micro' AND parent_id = ?", [geo_id])
    out["latest"] = rows(cur, f"""
        SELECT o.metric_code, o.category, o.geo_vintage, o.period_label, o.period_end, o.value, o.moe, o.unit, o.observation_type,
               o.missing_reason, o.quality_flags, o.release_id, r.product, r.available_from
        FROM small_area_observations o JOIN small_area_releases r USING (release_id)
        WHERE o.geo_type = ? AND o.geo_id = ? {'AND o.geo_vintage = ?' if vintage else ''}
        QUALIFY row_number() OVER (PARTITION BY o.metric_code, o.category, o.geo_vintage
                                   ORDER BY o.period_end DESC, CASE r.product WHEN 'acs5' THEN 0 ELSE 1 END, o.release_id DESC) = 1
        ORDER BY o.metric_code, o.category""", [geo_type, geo_id] + vp)
    return Envelope(snapshot_id=snap.snapshot_id, data=out,
                    attribution=attributions({"acs", "geography"} | ({"fhfa_hpi"} if any(r["metric_code"].startswith("fhfa") for r in out["latest"]) else set())))


@router.get("/{geo_type}/{geo_id}/series")
def series(store_: Annotated[Store, Depends(store)], snap: Snap, geo_type: SmallType, geo_id: str, metric: str,
           category: Annotated[str | None, Query(max_length=200)] = None, limit: Limit = 200, offset: Offset = 0):
    """Every observation of one metric for one area, oldest first, with release provenance."""
    _require(snap)
    geo_id = _check_id(geo_type, geo_id)
    _validate_metric(store_, metric, snap)
    where, params = "o.geo_type = ? AND o.geo_id = ? AND o.metric_code = ?", [geo_type, geo_id, metric]
    if category is not None:
        where += " AND o.category = ?"
        params.append(category)
    cur = snap.cursor()
    total = cur.execute(f"SELECT count(*) FROM small_area_observations o WHERE {where}", params).fetchone()[0]
    data = rows(cur, f"""SELECT o.*, r.product, r.published_at, r.available_from, r.availability_basis, r.lineage
                         FROM small_area_observations o JOIN small_area_releases r USING (release_id)
                         WHERE {where} ORDER BY o.geo_vintage, o.category, o.period_end, o.release_id LIMIT ? OFFSET ?""",
                params + [limit, offset])
    return Envelope(snapshot_id=snap.snapshot_id, data=data, page=Page(limit=limit, offset=offset, total=total),
                    attribution=attributions([_source(metric)]))


def _cross_section(geo_type: str, metric: str, state: str | None, county: str | None, release: str | None,
                   vintage: str | None, period: str | None = None) -> tuple[str, list]:
    """One release and one period, never a mix: the latest period with a value unless release/period are given."""
    where, params = ["o.geo_type = ?", "o.metric_code = ?", "o.category = ''"], [geo_type, metric]
    for col, v in (("o.state_fips", state), ("o.county_fips", county), ("o.geo_vintage", vintage)):
        if v:
            where.append(f"{col} = ?")
            params.append(v)
    pick = ["x.geo_type = ?", "x.metric_code = ?", "x.category = ''", "x.value IS NOT NULL"]
    pp: list = [geo_type, metric]
    # The release is picked within the requested state/county: sources with releases per jurisdiction (property
    # records) otherwise pick another state's release and return nothing.
    for col, v in (("x.release_id", release), ("x.period_label", period), ("x.geo_vintage", vintage),
                   ("x.state_fips", state), ("x.county_fips", county)):
        if v:
            pick.append(f"{col} = ?")
            pp.append(v)
    sub = f"FROM small_area_observations x WHERE {' AND '.join(pick)} ORDER BY x.period_end DESC, x.release_id DESC LIMIT 1"
    where.append(f"o.release_id = (SELECT x.release_id {sub}) AND o.period_end = (SELECT x.period_end {sub})")
    return " AND ".join(where), params + pp + pp


@router.get("/rankings")
def rankings(store_: Annotated[Store, Depends(store)], snap: Snap, geo_type: SmallType, metric: str, state: State = None,
             county: County = None, release_id: Release = None, vintage: Vintage = None,
             period: Annotated[str | None, Query(pattern=r"^[0-9Q-]{4,9}$")] = None, include_unreliable: bool = False,
             order: Literal["desc", "asc"] = "desc", limit: Limit = 50, offset: Offset = 0):
    """Areas of one type ranked by one metric within one release. Unreliable values (CV > 30%) are left out unless
    include_unreliable=true; top/bottom-coded medians are always left out (their true value is unknown). Nationwide
    rankings of tracts and block groups are allowed but bounded by limit; descriptive only, not a recommendation."""
    _require(snap)
    _validate_metric(store_, metric, snap)
    if county and geo_type not in ("tract", "block_group", "county_subdivision", "permit_office"):
        raise ApiError(422, "not_nested", f"{geo_type} does not nest in counties")
    where, params = _cross_section(geo_type, metric, state, county, release_id, vintage, period)
    cur = snap.cursor()
    base = f"""SELECT o.geo_id, o.geo_vintage, o.value, o.moe, o.unit, o.quality_flags, o.release_id, o.period_label,
                      list_contains(o.quality_flags, 'cv:unreliable') AS unreliable,
                      list_has_any(o.quality_flags, {list(CENSORED)}) AS censored
               FROM small_area_observations o WHERE {where} AND o.value IS NOT NULL"""
    counts = cur.execute(f"SELECT count(*), count(*) FILTER (WHERE unreliable), count(*) FILTER (WHERE censored) FROM ({base})", params).fetchone()
    keep = "NOT censored" + ("" if include_unreliable else " AND NOT unreliable")
    data = rows(cur, f"""SELECT b.*, g.name, g.state_fips, g.county_fips,
                         rank() OVER (ORDER BY b.value {order.upper()}) AS rank
                         FROM ({base}) b LEFT JOIN small_area_geographies g
                           ON g.geo_type = ? AND g.geo_id = b.geo_id AND g.geo_vintage = b.geo_vintage
                         WHERE {keep} ORDER BY rank, b.geo_id LIMIT ? OFFSET ?""", params + [geo_type, limit, offset])
    ranked = counts[0] - counts[2] - (0 if include_unreliable else counts[1])
    return Envelope(snapshot_id=snap.snapshot_id, page=Page(limit=limit, offset=offset, total=max(ranked, 0)),
                    data={"geo_type": geo_type, "metric": metric, "with_value": counts[0], "excluded_unreliable": 0 if include_unreliable else counts[1],
                          "excluded_censored": counts[2], "rows": data},
                    attribution=attributions([_source(metric)]),
                    notes=["Descriptive ranking of published estimates; differences between neighbouring ranks are often within the margin of error."])


@router.get("/export.csv", response_class=StreamingResponse)
def export(store_: Annotated[Store, Depends(store)], snap: Snap, geo_type: SmallType, metric: str, state: State = None,
           county: County = None, release_id: Release = None, vintage: Vintage = None,
           period: Annotated[str | None, Query(pattern=r"^[0-9Q-]{4,9}$")] = None,
           limit: Annotated[int, Query(ge=1, le=100_000)] = 50_000):
    """Research export of one metric for one type (latest release unless release_id), with MOE, flags and lineage.
    Bounded to 100,000 rows; nationwide block-group exports must be split by state."""
    _require(snap)
    _validate_metric(store_, metric, snap)
    if geo_type == "block_group" and not (state or county):
        raise ApiError(422, "query_too_broad", "block-group exports need a state or county filter")
    where, params = _cross_section(geo_type, metric, state, county, release_id, vintage, period)
    cur = snap.cursor()
    res = cur.execute(f"""SELECT o.geo_type, o.geo_id, o.geo_vintage, g.name, o.metric_code, o.category, o.period_label, o.value, o.moe,
                                 o.unit, o.observation_type, o.missing_reason, array_to_string(o.quality_flags, ';') AS quality_flags,
                                 o.release_id, r.product, r.published_at, r.available_from, r.lineage
                          FROM small_area_observations o JOIN small_area_releases r USING (release_id)
                          LEFT JOIN small_area_geographies g ON g.geo_type = o.geo_type AND g.geo_id = o.geo_id AND g.geo_vintage = o.geo_vintage
                          WHERE {where} ORDER BY o.geo_id, o.category LIMIT ?""", params + [limit])
    cols = [d[0] for d in res.description]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in res.fetchall():
        w.writerow([_safe_text(v) if isinstance(v, str) else ("" if v is None else v) for v in r])
    buf.write("# " + " ".join(attributions([_source(metric)])) + "\n")
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{geo_type}_{metric}.csv"'})
