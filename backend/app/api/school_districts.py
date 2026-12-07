"""School district intelligence API (proposed; owner decisions D1-D3 open, outcomes deferred)."""
import bisect
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

import duckdb
import yaml
from fastapi import APIRouter, Depends, Query

from backend.app.api.v1 import (
    CV_SQL,
    GRADE_SQL,
    JOIN_NAMES,
    ApiError,
    AsOf,
    Limit,
    Offset,
    Snap,
    _latest_release,
    _release_filters,
    _source_of,
    _validate_metric,
    attributions,
    check_geo,
    rows,
    store,
)
from backend.app.intelligence.school_districts import (
    DEFAULT_INSTITUTIONAL_THRESHOLD_PCT,
    compare_enrollment_and_migration,
    district_change,
    districts_in_market,
    evaluate_institutional_flag,
    investigate_housing_premium,
)
from backend.app.schemas.api import Envelope, Page
from backend.app.schemas.school_districts import (
    DistrictBoundaryRelation,
    DistrictEnrollmentRecord,
    DistrictGeoType,
    DistrictMarketLink,
)
from backend.app.services.store import PRODUCT_PRECEDENCE, Store

router = APIRouter(prefix="/api/v1/intelligence/school-districts", tags=["intelligence-school-districts"])
ROOT = Path(__file__).resolve().parents[3]
SOURCES_CFG = ROOT / "configs" / "intelligence" / "school_district_sources.yaml"

SD_NOTES = [
    "School district intelligence outputs are aggregate research descriptors; school performance, test scores and ratings are deferred pending owner decision D3.",
    "No college admission probabilities or protected-characteristic-based housing recommendations are generated.",
    "Institutional/military district flag uses the proposed 10% threshold (docs/decisions/0004-blocked-work-proposals.md P2 D2-a), pending owner approval.",
]


def _intel_table_path(snap, name: str) -> Path | None:
    p1 = snap.path / f"{name}.parquet"
    if p1.is_file():
        return p1
    p2 = snap.path.parents[2] / "intelligence" / f"{name}.parquet"
    return p2 if p2.is_file() else None


def _load_crosswalk(snap) -> list[DistrictMarketLink]:
    p = _intel_table_path(snap, "school_district_crosswalk")
    if not p:
        return []
    recs = rows(duckdb.connect(), "SELECT * FROM read_parquet(?)", [p.as_posix()])
    return [DistrictMarketLink.model_validate(r) for r in recs]


def _load_comparability(snap) -> list[DistrictBoundaryRelation]:
    p = _intel_table_path(snap, "school_district_comparability")
    if not p:
        return []
    recs = rows(duckdb.connect(), "SELECT * FROM read_parquet(?)", [p.as_posix()])
    return [DistrictBoundaryRelation.model_validate(r) for r in recs]


def _load_enrollment(snap, geo_id: str | None = None) -> list[DistrictEnrollmentRecord]:
    p = _intel_table_path(snap, "school_district_enrollment")
    if not p:
        return []
    con = duckdb.connect()
    if geo_id:
        recs = rows(con, "SELECT * FROM read_parquet(?) WHERE geo_id = ? ORDER BY fall_year", [p.as_posix(), geo_id])
    else:
        recs = rows(con, "SELECT * FROM read_parquet(?)", [p.as_posix()])
    return [DistrictEnrollmentRecord.model_validate(r) for r in recs]


def _metro_members(snap) -> dict[str, set[str]]:
    if not snap.has("metro_members"):
        return {}
    out: dict[str, set[str]] = {}
    for cbsa, county in snap.cursor().execute("SELECT cbsa, county FROM metro_members").fetchall():
        out.setdefault(cbsa, set()).add(county)
    return out


def _institutional_inputs_by_geo(snap, geo_type: str, state: str | None = None, as_of: date | None = None,
                                 product: str = "acs5", geo_id: str | None = None) -> dict[str, dict[str, tuple[float | None, float | None]]]:
    """Fetch any available armed forces / group quarters / population metrics per district from observations.
    One ACS product only (the one the caller shows), so a district's flag never mixes 1- and 5-year estimates.
    With as_of, only releases available by then count (strict `available_from`; unknown dates never qualify)."""
    metrics = ("acs_armed_forces_share", "acs_group_quarters_share", "acs_armed_forces_16p", "acs_pop_16p", "acs_group_quarters_pop", "acs_population")
    extra = (" AND starts_with(geo_id, ?)" if state else "") + (" AND available_from IS NOT NULL AND available_from <= ?" if as_of else "") \
        + (" AND geo_id = ?" if geo_id else "")
    params: list[Any] = [geo_type, product, *metrics] + ([state] if state else []) + ([as_of] if as_of else []) + ([geo_id] if geo_id else [])
    # One district: the geography-sorted table prunes to its row groups. Many: the metric-sorted copy does.
    q = f"""SELECT geo_id, metric_code, value, moe FROM {'observations' if geo_id else 'observations_by_metric'}
            WHERE geo_type = ? AND product = ? AND category = '' AND metric_code IN ({', '.join('?' * len(metrics))}) {extra}
            QUALIFY row_number() OVER (PARTITION BY geo_id, metric_code
                                       ORDER BY period_end DESC, available_from DESC NULLS LAST, release_id DESC) = 1"""
    out: dict[str, dict[str, tuple[float | None, float | None]]] = {}
    for gid, mc, val, moe in snap.cursor().execute(q, params).fetchall():
        out.setdefault(gid, {})[mc] = (val, moe)
    return out


def _flag_for_geo(gid: str, inputs: dict[str, tuple[float | None, float | None]], threshold_pct: float = DEFAULT_INSTITUTIONAL_THRESHOLD_PCT) -> dict[str, Any]:
    # Support either pre-derived shares or component counts.
    if "acs_armed_forces_share" in inputs or "acs_group_quarters_share" in inputs:
        af_s, af_m = inputs.get("acs_armed_forces_share", (None, None))
        gq_s, gq_m = inputs.get("acs_group_quarters_share", (None, None))
        reasons = []
        if af_s is not None and af_s >= threshold_pct:
            reasons.append(f"armed_forces_share_{af_s:.1f}pct_gte_{threshold_pct:g}pct")
        if gq_s is not None and gq_s >= threshold_pct:
            reasons.append(f"group_quarters_share_{gq_s:.1f}pct_gte_{threshold_pct:g}pct")
        return {
            "geo_id": gid,
            "armed_forces_share_pct": round(af_s, 2) if af_s is not None else None,
            "armed_forces_moe_pct": round(af_m, 3) if af_m is not None else None,
            "group_quarters_share_pct": round(gq_s, 2) if gq_s is not None else None,
            "group_quarters_moe_pct": round(gq_m, 3) if gq_m is not None else None,
            "threshold_pct": threshold_pct,
            "flagged": bool(reasons),
            "reasons": reasons,
            "policy_status": "proposed_pending_owner_decision",
        }
    af, af_m = inputs.get("acs_armed_forces_16p", (None, None))
    p16, p16_m = inputs.get("acs_pop_16p", (None, None))
    gq, gq_m = inputs.get("acs_group_quarters_pop", (None, None))
    tot, tot_m = inputs.get("acs_population", (None, None))
    out = evaluate_institutional_flag(gid, af, p16, gq, tot, af_m, p16_m, gq_m, tot_m, threshold_pct).model_dump()
    if out["armed_forces_share_pct"] is None and out["group_quarters_share_pct"] is None:
        # Neither share is computable (B26001 is not ingested until D2 is decided): unknown, never "not flagged".
        out["flagged"], out["reasons"] = None, ["inputs_unavailable"]
    out["policy_status"] = "proposed_pending_owner_decision"
    return out


@router.get("/status")
def school_district_status(store_obj: Annotated[Store, Depends(store)], snapshot_id: Annotated[str | None, Query(pattern=r"^snap-[0-9a-f]{16}$")] = None):
    """Source provenance, coverage, ingested auxiliary tables, and open owner decisions (D1-D3)."""
    cfg = yaml.safe_load(SOURCES_CFG.read_text()) if SOURCES_CFG.is_file() else {}
    sid = snapshot_id or store_obj.current()
    coverage = {}
    aux = {"crosswalk": False, "comparability": False, "enrollment": False}
    if sid:
        try:
            snap = store_obj.get(sid)
            cur = snap.cursor()
            for gt in ("school_district_unified", "school_district_elementary", "school_district_secondary"):
                coverage[gt] = cur.execute("SELECT count(DISTINCT geo_id) FROM geographies WHERE geo_type = ?", [gt]).fetchone()[0]
            aux = {
                "crosswalk": _intel_table_path(snap, "school_district_crosswalk") is not None,
                "comparability": _intel_table_path(snap, "school_district_comparability") is not None,
                "enrollment": _intel_table_path(snap, "school_district_enrollment") is not None,
            }
        except Exception:
            pass
    return Envelope(
        snapshot_id=sid or "no-snapshot",
        data={
            "status": "proposed_descriptive_only",
            "school_performance_deferred": True,
            "attendance_zones_blocked": True,
            "attendance_zone_gap": {
                "blocked_item": "B3",
                "sabs_status": "discontinued_experimental",
                "sabs_available_school_years": ["2013-2014", "2015-2016"],
                "synthetic_boundaries_prohibited": True,
            },
            "sources_config_status": cfg.get("status", "proposed_pending_owner_approval"),
            "sources": cfg.get("sources", {}),
            "snapshot_district_counts": coverage,
            "ingested_auxiliary_tables": aux,
            "owner_decisions_pending": {
                "D1": "Approve NCES CCD membership and Census EDGE/SDRP school district relationship files",
                "D2": "Institutional/military population flag (10% threshold proposed) vs ranking exclusion",
                "D3": "Confirm school performance and outcome data remain out of scope (steering risk)",
            },
        },
        notes=SD_NOTES,
    )


@router.get("/in-market")
def in_market(
    snap: Snap,
    geo_type: Literal["county", "metro"],
    geo_id: str,
    vintage: str | None = None,
):
    """List school districts overlapping a county or OMB 2023 metro with land/population overlap shares."""
    geo_id = check_geo(geo_type, geo_id)
    links = _load_crosswalk(snap)
    if not links:
        raise ApiError(404, "no_school_crosswalk", "No district-to-market crosswalk in this snapshot: the NCES EDGE relationship "
                                                     "files await owner decision P2 D1 (configs/catalog.yaml school_districts).")
    comp = _load_comparability(snap)
    unstable = {c.geo_id: c for c in comp if not c.comparable}
    inst_inputs: dict[str, dict[str, tuple[float | None, float | None]]] = {}
    for gt in ("school_district_unified", "school_district_elementary", "school_district_secondary"):
        inst_inputs.update(_institutional_inputs_by_geo(snap, gt))
    items = districts_in_market(geo_type, geo_id, vintage, links, _metro_members(snap))
    for item in items:
        gid = item["geo_id"]
        item["institutional_flag"] = _flag_for_geo(gid, inst_inputs.get(gid, {}))
        rel = unstable.get(gid)
        item["boundary_comparable"] = rel is None
        item["boundary_status"] = rel.status if rel else ("verified_comparable" if comp else "unverified")
    return Envelope(
        snapshot_id=snap.snapshot_id,
        attribution=attributions(["acs", "geography"]),
        data={"market_type": geo_type, "market_id": geo_id, "vintage": vintage, "districts": items},
        notes=SD_NOTES,
    )


def _rerank(rows_: list[dict[str, Any]], order: str) -> None:
    """Competition rank in the requested order and percent rank by value (as SQL rank() and percent_rank())."""
    vals = sorted(r["value"] for r in rows_)
    n = len(vals)
    for r in rows_:
        below = bisect.bisect_left(vals, r["value"])
        above = n - bisect.bisect_right(vals, r["value"])
        r["rank"] = 1 + (above if order == "desc" else below)
        r["percentile"] = round(100 * below / (n - 1), 1) if n > 1 else 0.0


@router.get("/rankings")
def district_rankings(
    store_obj: Annotated[Store, Depends(store)],
    snap: Snap,
    metric: str = "acs_moved_from_different_state_rate",
    geo_type: DistrictGeoType = "school_district_unified",
    state: Annotated[str | None, Query(pattern=r"^\d{2}$")] = None,
    product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
    order: Literal["desc", "asc"] = "desc",
    include_unreliable: bool = False,
    exclude_institutional: bool = False,
    threshold_pct: Annotated[float, Query(ge=1.0, le=50.0)] = DEFAULT_INSTITUTIONAL_THRESHOLD_PCT,
    as_of: AsOf = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """School district rankings with CV > 30% handling AND proposed institutional/military population flag."""
    _validate_metric(store_obj, metric, snap)
    extra, params = _release_filters(as_of, product, state)
    cur = snap.cursor()
    latest = _latest_release(cur, metric, geo_type, "", extra, params)
    if latest is None:
        raise ApiError(404, "no_data", f"no {metric} values for {geo_type}" + (f" in state {state}" if state else ""))
    release_id, period_end, _ = latest
    base = f"""SELECT o.geo_id, o.geo_vintage, g.name, o.period_label, o.value, o.moe, o.unit, o.quality_flags, {CV_SQL} AS cv
               FROM observations o {JOIN_NAMES} WHERE o.metric_code = ? AND o.geo_type = ? AND o.category = '' AND o.release_id = ?
               AND o.period_end = ? AND o.value IS NOT NULL {extra}"""
    graded = f"SELECT *, {GRADE_SQL} AS reliability FROM ({base})"
    keep = "" if include_unreliable else "WHERE reliability IS DISTINCT FROM 'unreliable'"
    p = [metric, geo_type, release_id, period_end] + params
    all_rows = rows(cur, f"""SELECT *, rank() OVER (ORDER BY value {order.upper()}) AS rank,
                             round(100 * percent_rank() OVER (ORDER BY value), 1) AS percentile FROM ({graded}) {keep}
                             ORDER BY rank, geo_id""", p)
    inst_inputs = _institutional_inputs_by_geo(snap, geo_type, state, as_of, latest[2] if latest[2] in PRODUCT_PRECEDENCE else "acs5")
    out_rows = []
    flagged_count = 0
    for r in all_rows:
        flag = _flag_for_geo(r["geo_id"], inst_inputs.get(r["geo_id"], {}), threshold_pct)
        r["institutional_flag"] = flag
        if flag["flagged"]:
            flagged_count += 1
            if exclude_institutional:
                continue
        out_rows.append(r)
    if exclude_institutional and len(out_rows) < len(all_rows):
        _rerank(out_rows, order)  # ranks and percentiles describe the districts that remain

    page_rows = out_rows[offset : offset + limit]
    return Envelope(
        snapshot_id=snap.snapshot_id,
        available_as_of=as_of,
        attribution=attributions(_source_of(cur, release_id)),
        data={
            "metric": metric,
            "geo_type": geo_type,
            "state": state,
            "release_id": release_id,
            "period_end": period_end,
            "threshold_pct": threshold_pct,
            "exclude_institutional": exclude_institutional,
            "flagged_institutional_count": flagged_count,
            "rows": page_rows,
        },
        page=Page(limit=limit, offset=offset, total=len(out_rows)),
        notes=SD_NOTES,
    )


@router.get("/{geo_type}/{geo_id}/detail")
def district_detail(
    store_obj: Annotated[Store, Depends(store)],
    snap: Snap,
    geo_type: DistrictGeoType,
    geo_id: str,
    from_vintage: str | None = None,
    to_vintage: str | None = None,
    change_metric: str = "acs_moved_past_year_rate",
    product: Literal["acs5", "acs1"] = "acs5",
    as_of: AsOf = None,
):
    """Full school district intelligence view: institutional flags, boundary comparability, enrollment vs migration.

    One ACS product at a time (5-year by default: every district has it), limited to releases available by as_of."""
    geo_id = check_geo(geo_type, geo_id)
    _validate_metric(store_obj, change_metric, snap)
    if store_obj.metric_catalog[change_metric].get("source") != "acs":
        raise ApiError(422, "invalid_change_metric", f"change_metric must be an ACS metric; {change_metric!r} is not")
    cur = snap.cursor()
    extra, params = _release_filters(as_of, product, None)
    obs = rows(cur, f"""SELECT o.geo_id, o.geo_vintage, o.metric_code, o.product, o.period_label, o.period_end, o.value, o.moe, o.unit,
                               o.quality_flags FROM observations o WHERE o.geo_type = ? AND o.geo_id = ? AND o.category = '' {extra}
                        ORDER BY o.metric_code, o.period_end DESC""", [geo_type, geo_id, *params])
    if not obs:
        if as_of:
            raise ApiError(404, "no_data", f"no {product} observations for {geo_type} {geo_id} available by {as_of}")
        raise ApiError(404, "geography_not_found", f"{geo_type} {geo_id} not in snapshot {snap.snapshot_id}")

    name_row = cur.execute("SELECT name FROM geographies WHERE geo_type = ? AND geo_id = ? ORDER BY geo_vintage DESC LIMIT 1", [geo_type, geo_id]).fetchone()
    inst_inputs = _institutional_inputs_by_geo(snap, geo_type, as_of=as_of, product=product, geo_id=geo_id)
    inst_flag = _flag_for_geo(geo_id, inst_inputs.get(geo_id, {}))

    comp = [c for c in _load_comparability(snap) if c.geo_id == geo_id]
    cross_vintage_change = None
    if from_vintage and to_vintage:
        res = district_change(obs, geo_id, change_metric, from_vintage, to_vintage, comp, product=product)
        cross_vintage_change = res.__dict__

    enrollment = _load_enrollment(snap, geo_id)
    acs_latest: dict[str, dict[str, Any]] = {}
    for o in obs:
        if o["metric_code"] in (
            "acs_moved_past_year_rate", "acs_moved_from_different_state_rate",
            "acs_moved_from_abroad_rate", "acs_households_with_children_share",
            "acs_median_home_value", "acs_median_household_income",
        ) and o["metric_code"] not in acs_latest:
            acs_latest[o["metric_code"]] = o
    enr_cmp = compare_enrollment_and_migration(enrollment, acs_latest, comp)

    return Envelope(
        snapshot_id=snap.snapshot_id,
        available_as_of=as_of,
        attribution=attributions(["acs"]),
        data={
            "geo_type": geo_type,
            "geo_id": geo_id,
            "name": name_row[0] if name_row else None,
            "institutional_flag": inst_flag,
            "boundary_comparability": [c.model_dump() for c in comp],
            "cross_vintage_change": cross_vintage_change,
            "enrollment_vs_migration": enr_cmp,
            "school_performance_deferred": True,
        },
        notes=SD_NOTES,
    )


@router.get("/premium-analysis")
def housing_premium_analysis_disabled():
    """Disabled: the school district spec (docs/specs/school-district-migration.md) excludes estimating school "premiums" on
    home prices because of fair-housing steering risk. The analysis code is kept for an explicit owner and legal decision."""
    raise ApiError(403, "out_of_approved_scope",
                   "School district home-value differential analysis is outside the approved scope (fair-housing steering "
                   "risk; docs/specs/school-district-migration.md). It needs an explicit owner and legal decision.")


def housing_premium_analysis(
    snap: Snap,
    market_type: Literal["county", "metro", "state"] = "metro",
    market_id: str | None = None,
    geo_type: DistrictGeoType | None = None,
    include_institutional: bool = False,
    min_districts_per_market: Annotated[int, Query(ge=2, le=20)] = 3,
):
    """Within-market school district housing value differential investigation (descriptive only; outcomes deferred)."""
    if market_id and market_type in ("county", "metro"):
        market_id = check_geo(market_type, market_id)
    elif market_id and market_type == "state":
        market_id = check_geo("state", market_id)

    links = _load_crosswalk(snap)
    dist_to_market: dict[str, str] = {}
    if links and market_type in ("county", "metro"):
        # Assign each district to its primary overlapping county/metro (largest land share).
        best: dict[str, tuple[float, str]] = {}
        for x in links:
            if x.market_type == market_type:
                prev = best.get(x.geo_id)
                if prev is None or x.district_land_share > prev[0]:
                    best[x.geo_id] = (x.district_land_share, x.market_id)
        dist_to_market = {gid: mkt for gid, (_, mkt) in best.items()}

    needed = (
        "acs_median_home_value",
        "acs_median_household_income",
        "acs_homeownership_rate",
        "acs_vacancy_rate",
        "acs_households_with_children_share",
    )
    gt_filter = "AND o.geo_type = ?" if geo_type else "AND starts_with(o.geo_type, 'school_district_')"
    params: list[Any] = list(needed) + ([geo_type] if geo_type else [])
    obs_rows = rows(snap.cursor(), f"""
        SELECT o.geo_type, o.geo_id, g.name AS district_name, o.metric_code, o.value, o.moe, o.quality_flags
        FROM observations o {JOIN_NAMES}
        WHERE o.metric_code IN ({', '.join('?' * len(needed))}) AND o.category = '' AND o.product = 'acs5' {gt_filter}
        QUALIFY row_number() OVER (PARTITION BY o.geo_type, o.geo_id, o.metric_code ORDER BY o.period_end DESC, o.release_id DESC) = 1
    """, params)

    by_geo: dict[str, dict[str, Any]] = {}
    for r in obs_rows:
        gid = r["geo_id"]
        d = by_geo.setdefault(gid, {"geo_id": gid, "geo_type": r["geo_type"], "district_name": r["district_name"]})
        mc = r["metric_code"]
        flags = r["quality_flags"] or []
        if mc == "acs_median_home_value":
            d["median_home_value"] = r["value"]
            d["median_home_value_moe"] = r["moe"]
            d["home_value_censored"] = any(f in flags for f in ("top_coded", "bottom_coded", "unrecognized_censoring_code"))
        elif mc == "acs_median_household_income":
            d["median_household_income"] = r["value"]
            d["income_censored"] = any(f in flags for f in ("top_coded", "bottom_coded"))
        elif mc == "acs_homeownership_rate":
            d["homeownership_rate"] = r["value"]
        elif mc == "acs_vacancy_rate":
            d["vacancy_rate"] = r["value"]
        elif mc == "acs_households_with_children_share":
            d["households_with_children_share"] = r["value"]

    comp = _load_comparability(snap)
    unstable_ids = {c.geo_id for c in comp if not c.comparable}
    inst_inputs = _institutional_inputs_by_geo(snap, geo_type or "school_district_unified")

    prepared: list[dict[str, Any]] = []
    for gid, d in by_geo.items():
        if market_type == "state":
            mkt = gid[:2]
        else:
            mkt = dist_to_market.get(gid)
            if mkt is None:
                continue
        if market_id and mkt != market_id:
            continue
        d["market_id"] = mkt
        d["boundary_unstable"] = gid in unstable_ids
        d["institutional_flagged"] = _flag_for_geo(gid, inst_inputs.get(gid, {}))["flagged"]
        prepared.append(d)

    result = investigate_housing_premium(
        prepared,
        market_col="market_id",
        include_institutional=include_institutional,
        min_districts_per_market=min_districts_per_market,
    )
    result["market_grouping_basis"] = market_type if (links or market_type == "state") else "missing_crosswalk"
    return Envelope(
        snapshot_id=snap.snapshot_id,
        attribution=attributions(["acs"]),
        data=result,
        notes=SD_NOTES,
    )
