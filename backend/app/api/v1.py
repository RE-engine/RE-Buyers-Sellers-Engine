"""Read API v1. All SQL is parameterized; identifiers are validated before use; limits are bounded."""
import csv
import io
import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, StreamingResponse

from backend.app.schemas.api import Envelope, HealthOut, Page
from backend.app.services.store import ATTRIBUTION, PRODUCT_RANK_O, Snapshot, SnapshotNotBuilt, SnapshotNotFound, Store
from pipelines.build import output_dir
from pipelines.geography.keys import DIVISION_STATES, REGION_STATES, STATE_DIVISION, STATE_REGION, WIDTHS

router = APIRouter(prefix="/api/v1")

GEO_TYPES = Literal["nation", "region", "census_division", "state", "county", "metro", "metro_division", "school_district_unified", "school_district_elementary", "school_district_secondary"]
METRIC_RE = re.compile(r"[a-z0-9_]{1,64}")
OBS_COLS = ("o.geo_type, o.geo_id, o.geo_vintage, g.name AS geo_name, o.metric_code, o.category, o.period_label, o.period_start, "
            "o.period_end, o.value, o.moe, o.unit, o.observation_type, o.missing_reason, o.quality_flags, o.source_id, "
            "o.release_id, o.product, o.published_at, o.available_from, o.first_available_from, o.availability_basis")
JOIN_NAMES = "LEFT JOIN geographies g ON g.geo_type = o.geo_type AND g.geo_id = o.geo_id AND g.geo_vintage = o.geo_vintage"
MAX_LIMIT = 1000


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        self.status, self.code, self.message, self.details = status, code, message, details


def store(request: Request) -> Store:
    return request.app.state.store


def snapshot(store: Annotated[Store, Depends(store)],
             snapshot_id: Annotated[str | None, Query(description="Snapshot to read; defaults to CURRENT", pattern=r"^snap-[0-9a-f]{16}$")] = None) -> Snapshot:
    try:
        return store.get(snapshot_id)
    except SnapshotNotFound as e:
        raise ApiError(404, "snapshot_not_found", str(e.args[0])) from e
    except SnapshotNotBuilt as e:
        raise ApiError(409, "snapshot_not_built", str(e)) from e


Snap = Annotated[Snapshot, Depends(snapshot)]
AsOf = Annotated[date | None, Query(description="Only data available on or before this date (unknown availability excluded)")]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
Offset = Annotated[int, Query(ge=0, le=10_000_000)]


def check_geo(geo_type: str, geo_id: str) -> str:
    width = WIDTHS[geo_type]
    if geo_type == "nation":
        if geo_id not in ("1", "US"):
            raise ApiError(422, "invalid_geography", "nation id must be 1")
        return "1"
    if geo_type == "region" and geo_id not in REGION_STATES:
        raise ApiError(422, "invalid_geography", "region id must be 1 (Northeast), 2 (Midwest), 3 (South) or 4 (West)")
    if geo_type == "census_division" and geo_id not in DIVISION_STATES:
        raise ApiError(422, "invalid_geography", "census division id must be 1 (New England) to 9 (Pacific)")
    if not geo_id.isdigit() or len(geo_id) != width:
        raise ApiError(422, "invalid_geography", f"{geo_type} id must be {width} digits (leading zeros required)")
    return geo_id


def rows(cur, sql: str, params: list) -> list[dict]:
    res = cur.execute(sql, params)
    cols = [d[0] for d in res.description]
    # NaN is not valid JSON and never stands in for missing here: report it as null.
    return [{k: None if isinstance(v, float) and v != v else v for k, v in zip(cols, r)} for r in res.fetchall()]


def attributions(source_ids) -> list[str]:
    return [ATTRIBUTION[s] for s in sorted(set(source_ids)) if s in ATTRIBUTION]


def as_of_clause(as_of: date | None, column: str = "o.available_from") -> tuple[str, list]:
    return (f" AND {column} IS NOT NULL AND {column} <= ?", [as_of]) if as_of else ("", [])


@router.get("/health", response_model=HealthOut, tags=["system"])
def health(store: Annotated[Store, Depends(store)]):
    """Service liveness is always reported; data_status says whether a usable snapshot is loaded."""
    now = datetime.now(UTC)
    cur = store.current()
    if cur is None:
        return HealthOut(status="ok", data_status="no_snapshot", current_snapshot=None, built=False, checked_at=now)
    try:
        snap = store.get(cur)
        snap.cursor().execute("SELECT 1 FROM observations LIMIT 1").fetchall()
        return HealthOut(status="ok", data_status="ready", current_snapshot=cur, built=True, checked_at=now, **store.snapshot_dates(cur))
    except SnapshotNotBuilt as e:
        return HealthOut(status="ok", data_status="not_built", current_snapshot=cur, built=False, detail=str(e), checked_at=now)
    except Exception as e:  # corrupt or unreadable processed data must not look healthy
        return HealthOut(status="ok", data_status="invalid", current_snapshot=cur, built=False, detail=type(e).__name__, checked_at=now)


@router.get("/snapshots", tags=["provenance"])
def list_snapshots(store: Annotated[Store, Depends(store)]):
    cur = store.current()
    out = []
    for sid in store.snapshots():
        rels = store.releases(sid)
        out.append({"snapshot_id": sid, "current": sid == cur, "releases": len(rels),
                    "sources": sorted({r.source_id for r in rels}),
                    "built": (output_dir(store.data_dir, sid) / "build.json").is_file()})
    return {"data": out}


@router.get("/snapshots/{snapshot_id}/releases", tags=["provenance"])
def snapshot_detail(store: Annotated[Store, Depends(store)], snapshot_id: str,
                    source_id: Annotated[str | None, Query(pattern=r"^[a-z_]{1,40}$")] = None):
    try:
        sid = store.resolve(snapshot_id)
    except SnapshotNotFound as e:
        raise ApiError(404, "snapshot_not_found", str(e.args[0])) from e
    from pipelines.common.snapshot import available_from
    data = [{**r.model_dump(mode="json", exclude={"artifact_path"}), "available_from": available_from(r)}
            for r in store.releases(sid) if source_id is None or r.source_id == source_id]
    return {"snapshot_id": sid, "data": data, "attribution": attributions(r["source_id"] for r in data)}


@router.get("/metrics", tags=["metadata"])
def metrics(store: Annotated[Store, Depends(store)], snap: Snap):
    have = dict(snap.cursor().execute("SELECT metric_code, count(*) FROM observations GROUP BY 1").fetchall())
    out = []
    for code, d in sorted(store.metric_catalog.items()):
        out.append({"metric_code": code, "source": d.get("source"), "unit": d.get("unit"), "universe": d.get("universe"),
                    "aggregation": d.get("aggregation"), "observation_type": d.get("observation_type"),
                    "priority": d.get("priority"), "caveat": d.get("caveat"), "label": d.get("label"),
                    "name": store.display_names.get(code, code),
                    "status": d.get("status", "proposed"), "observations": have.get(code, 0),
                    "geographies": d.get("geographies"), "frequencies": d.get("frequencies"), **store.metric_evidence(code)})
    return Envelope(snapshot_id=snap.snapshot_id, data=out,
                    notes=["Definitions are from configs/metrics.yaml (status: proposed until owner approval)."])


@router.get("/geographies", tags=["geography"])
def search_geographies(snap: Snap, q: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
                       geo_type: GEO_TYPES | None = None, limit: Limit = 25, offset: Offset = 0):
    where, params = ["1=1"], []
    if q:
        where.append("(name ILIKE ? OR geo_id = ?)")
        params += [f"%{q.replace('%', '').replace('_', ' ')}%", q]
    if geo_type:
        where.append("geo_type = ?")
        params.append(geo_type)
    w = " AND ".join(where)
    cur = snap.cursor()
    total = cur.execute(f"SELECT count(*) FROM (SELECT DISTINCT geo_type, geo_id, geo_vintage FROM geographies WHERE {w})", params).fetchone()[0]
    order = "CASE geo_type WHEN 'nation' THEN 0 WHEN 'region' THEN 0.5 WHEN 'census_division' THEN 0.7 WHEN 'state' THEN 1 WHEN 'metro' THEN 2 WHEN 'metro_division' THEN 2.5 WHEN 'county' THEN 3 ELSE 4 END, geo_vintage LIKE 'unverified%', name"
    data = rows(cur, f"""SELECT geo_type, geo_id, geo_vintage, any_value(name) AS name FROM geographies WHERE {w}
                         GROUP BY 1, 2, 3 ORDER BY {order} NULLS LAST, geo_id LIMIT ? OFFSET ?""", params + [limit, offset])
    return Envelope(snapshot_id=snap.snapshot_id, data=data, page=Page(limit=limit, offset=offset, total=total))


@router.get("/geographies/{geo_type}/{geo_id}", tags=["geography"])
def geography(snap: Snap, geo_type: GEO_TYPES, geo_id: str):
    geo_id = check_geo(geo_type, geo_id)
    cur = snap.cursor()
    # Current vintage first: verified vintages before unverified ones, then newest first (cbsa2023 before cbsa2020).
    names = rows(cur, """SELECT geo_vintage, name FROM geographies WHERE geo_type = ? AND geo_id = ?
                         ORDER BY geo_vintage LIKE 'unverified%', geo_vintage DESC""", [geo_type, geo_id])
    if not names:
        raise ApiError(404, "geography_not_found", f"{geo_type} {geo_id} is not in snapshot {snap.snapshot_id}")
    out = {"geo_type": geo_type, "geo_id": geo_id, "vintages": names}
    if geo_type == "metro":
        out["members"] = rows(cur, "SELECT county, central_outlying, geo_vintage FROM metro_members WHERE cbsa = ? ORDER BY county", [geo_id])
    if geo_type == "metro_division":  # 2023 metropolitan division: its counties and the metro it divides
        out["members"] = rows(cur, """SELECT county, central_outlying, cbsa, cbsa_title, geo_vintage FROM metro_members
                                      WHERE division = ? ORDER BY county""", [geo_id])
    if geo_type == "county":
        out["metros"] = rows(cur, "SELECT cbsa, cbsa_title, geo_vintage FROM metro_members WHERE county = ?", [geo_id])
        out["series_breaks"] = rows(cur, "SELECT * FROM series_breaks WHERE geo_id = ?", [geo_id])
    out["metrics"] = rows(cur, """SELECT metric_code, product, count(*) AS observations, min(period_start) AS first_period,
                                  max(period_end) AS last_period FROM observations WHERE geo_type = ? AND geo_id = ?
                                  GROUP BY ALL ORDER BY 1, 2""", [geo_type, geo_id])
    return Envelope(snapshot_id=snap.snapshot_id, data=out)


@router.get("/geographies/{geo_type}/{geo_id}/profile", tags=["profiles"])
def profile(snap: Snap, geo_type: GEO_TYPES, geo_id: str, as_of: AsOf = None,
            product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None):
    """Latest available value of every metric, per product (ACS 1-year and 5-year are never mixed)."""
    geo_id = check_geo(geo_type, geo_id)
    extra, params = as_of_clause(as_of)
    if product:
        extra += " AND o.product = ?"
        params.append(product)
    cur = snap.cursor()
    data = rows(cur, f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES}
                         WHERE o.geo_type = ? AND o.geo_id = ? {extra}
                         QUALIFY row_number() OVER (PARTITION BY o.metric_code, o.category, o.product
                                 ORDER BY o.period_end DESC, o.available_from DESC NULLS LAST, {PRODUCT_RANK_O}, o.release_id DESC) = 1
                         ORDER BY o.metric_code, o.product, o.category""", [geo_type, geo_id] + params)
    if not data:
        raise ApiError(404, "no_data", f"no observations for {geo_type} {geo_id}" + (f" available by {as_of}" if as_of else ""))
    groups: dict[str, list] = {}
    for r in data:
        groups.setdefault(r["source_id"], []).append(r)
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(groups), data=groups,
                    notes=["Values are latest per metric and product; null values carry missing_reason and are never zero.",
                           "Survey estimates carry 90% margins of error; derived metrics flag approximated MOEs."])


def _observation_query(geo_type, geo_id, metric, product, release_id, period_from, period_to, as_of, category):
    where, params = ["1=1"], []
    for col, val in (("o.geo_type", geo_type), ("o.geo_id", geo_id), ("o.metric_code", metric), ("o.product", product),
                     ("o.release_id", release_id), ("o.category", category)):
        if val is not None:
            where.append(f"{col} = ?")
            params.append(val)
    if period_from:
        where.append("o.period_end >= ?")
        params.append(period_from)
    if period_to:
        where.append("o.period_end <= ?")
        params.append(period_to)
    extra, p2 = as_of_clause(as_of)
    return " AND ".join(where) + extra, params + p2


def _validate_metric(store: Store, metric: str | None, snap: Snapshot):
    if metric is None:
        return
    if not METRIC_RE.fullmatch(metric):
        raise ApiError(422, "invalid_metric", "metric codes are lower-case letters, digits and underscores")
    # Only catalogued metrics are served: a code without a definition has no status gate, unit or caveat to show.
    if metric not in store.metric_catalog:
        raise ApiError(404, "unknown_metric", f"metric {metric!r} is not defined", {"see": "/api/v1/metrics"})
    d = store.metric_catalog[metric]
    if d.get("status") == "blocked_pending_owner_decision":
        raise ApiError(422, "metric_blocked", f"{metric} is blocked pending an owner decision", {"reason": d.get("reason")})


@router.get("/observations", tags=["observations"])
def observations(store: Annotated[Store, Depends(store)], snap: Snap, geo_type: GEO_TYPES | None = None,
                 geo_id: Annotated[str | None, Query(pattern=r"^\d{1,12}$")] = None, metric: str | None = None,
                 product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
                 release_id: Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{1,60}$")] = None,
                 category: Annotated[str | None, Query(max_length=200)] = None,
                 period_from: date | None = None, period_to: date | None = None, as_of: AsOf = None,
                 limit: Limit = 100, offset: Offset = 0):
    if geo_id is not None:
        if geo_type is None:
            raise ApiError(422, "invalid_geography", "geo_id requires geo_type")
        geo_id = check_geo(geo_type, geo_id)
    if metric is None and geo_id is None:
        raise ApiError(422, "query_too_broad", "filter by metric or by geography")
    if period_from and period_to and period_from > period_to:
        raise ApiError(422, "invalid_period", "period_from is after period_to")
    _validate_metric(store, metric, snap)
    w, params = _observation_query(geo_type, geo_id, metric, product, release_id, period_from, period_to, as_of, category)
    cur = snap.cursor()
    src = "observations" if geo_id is not None else "observations_by_metric"  # same rows; the order suits the filter
    total = cur.execute(f"SELECT count(*) FROM {src} o WHERE {w}", params).fetchone()[0]
    data = rows(cur, f"""SELECT {OBS_COLS} FROM {src} o {JOIN_NAMES} WHERE {w}
                         ORDER BY o.geo_type, o.geo_id, o.metric_code, o.category, o.period_end, o.release_id LIMIT ? OFFSET ?""",
                params + [limit, offset])
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, data=data,
                    attribution=attributions(r["source_id"] for r in data), page=Page(limit=limit, offset=offset, total=total))


def _parse_geo_list(geos: list[str]) -> list[tuple[str, str]]:
    out = []
    for g in geos:
        if ":" not in g:
            raise ApiError(422, "invalid_geography", f"use type:id, got {g!r}")
        t, i = g.split(":", 1)
        if t not in WIDTHS or t in ("tract", "place", "zcta", "block_group"):
            raise ApiError(422, "invalid_geography", f"unsupported geography type {t!r}")
        out.append((t, check_geo(t, i)))
    if not 2 <= len(out) <= 5 or len(set(out)) != len(out):
        raise ApiError(422, "invalid_comparison", "compare 2 to 5 distinct geographies")
    return out


@router.get("/compare", tags=["profiles"])
def compare(store: Annotated[Store, Depends(store)], snap: Snap, geo: Annotated[list[str], Query(description="type:id, 2-5 times")],
            metric: str, product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
            category: Annotated[str, Query(max_length=200)] = "", as_of: AsOf = None):
    """Compare geographies on one metric using the latest period shared within a single release and product."""
    geos = _parse_geo_list(geo)
    _validate_metric(store, metric, snap)
    extra, params = as_of_clause(as_of)
    if product:
        extra += " AND o.product = ?"
        params.append(product)
    cur = snap.cursor()
    cond = " OR ".join("(o.geo_type = ? AND o.geo_id = ?)" for _ in geos)
    gparams = [x for g in geos for x in g]
    cands = rows(cur, f"""SELECT o.release_id, o.product, o.period_start, o.period_end, count(DISTINCT (o.geo_type, o.geo_id)) AS n
                          FROM observations o WHERE o.metric_code = ? AND o.category = ? AND ({cond}) {extra}
                          GROUP BY 1, 2, 3, 4 HAVING n = ?
                          ORDER BY period_end DESC, max(o.available_from) DESC NULLS LAST, {PRODUCT_RANK_O}, release_id DESC, period_start DESC
                          LIMIT 1""",
                 [metric, category] + gparams + params + [len(geos)])
    if not cands:
        raise ApiError(404, "no_common_release",
                       "no single release and period cover every requested geography for this metric",
                       {"hint": "try product=acs5 for small geographies or fewer geographies"})
    best = cands[0]
    data = rows(cur, f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES}
                         WHERE o.metric_code = ? AND o.category = ? AND o.release_id = ? AND o.product = ?
                           AND o.period_start = ? AND o.period_end = ? AND ({cond}) {extra}
                         QUALIFY row_number() OVER (PARTITION BY o.geo_type, o.geo_id
                             ORDER BY o.available_from DESC NULLS LAST, o.geo_vintage DESC) = 1
                         ORDER BY o.geo_type, o.geo_id""",
                [metric, category, best["release_id"], best["product"], best["period_start"], best["period_end"]] + gparams + params)
    from backend.app.analytics.stats import significant_difference
    members = _metro_members(cur, {g for t, g in geos if t == "metro"}, {g for t, g in geos if t == "metro_division"})
    pairs = []
    for i, a in enumerate(data):
        for b in data[i + 1:]:
            ov = overlap((a["geo_type"], a["geo_id"]), (b["geo_type"], b["geo_id"]), members)
            pairs.append({"a": f"{a['geo_type']}:{a['geo_id']}", "b": f"{b['geo_type']}:{b['geo_id']}",
                          "difference": None if a["value"] is None or b["value"] is None else a["value"] - b["value"],
                          "overlap": ov,
                          "significant_90": significant_difference(a["value"], b["value"], a["moe"], b["moe"]) if ov is False else None})
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(r["source_id"] for r in data),
                    data={"release_id": best["release_id"], "product": best["product"], "values": data, "differences": pairs},
                    notes=["significant_90 requires margins of error and confirmed disjoint areas. It is null when the areas overlap or their overlap is unknown.",
                           "overlap is null when the available boundary or membership data cannot determine whether the two areas intersect."])


def _metro_members(cur, cbsas: set[str], divisions: set[str] = frozenset()) -> dict[str, set[str]]:
    """Known member counties of metros and metropolitan divisions. An absent code leaves membership unknown."""
    out: dict[str, set[str]] = {}
    for col, ids in (("cbsa", cbsas), ("division", divisions)):
        if not ids:
            continue
        try:
            got = cur.execute(f"SELECT {col}, county FROM metro_members WHERE {col} IN ({', '.join('?' * len(ids))})", sorted(ids)).fetchall()
        except duckdb.Error:  # a snapshot without the delineation table (or without divisions): nesting unknown
            continue
        for cb, co in got:
            out.setdefault(cb, set()).add(co)
    return out


MEMBERED = ("metro", "metro_division")  # county-built areas: nesting is read from their member counties


def overlap(a: tuple[str, str], b: tuple[str, str], members: dict[str, set[str] | None]) -> bool | None:
    """Whether two geographies share area: True (nested or intersecting), False (disjoint), None (unknown)."""
    if a[0] == b[0]:
        return False  # one geography type and vintage tiles without overlap (ids are distinct)
    if "nation" in (a[0], b[0]):
        return True
    if a[0] in MEMBERED and b[0] in MEMBERED:  # a metro and a metropolitan division: shared counties
        ma, mb = members.get(a[1]), members.get(b[1])
        return None if ma is None or mb is None else bool(ma & mb)
    if {a[0], b[0]} == {"region", "census_division"}:  # divisions nest in regions
        (_, r), (_, d) = (a, b) if a[0] == "region" else (b, a)
        return STATE_REGION[DIVISION_STATES[d][0]] == r
    for big, of_state in (("region", STATE_REGION), ("census_division", STATE_DIVISION)):
        if big in (a[0], b[0]):
            (_, r), (t, g) = (a, b) if a[0] == big else (b, a)
            if t in MEMBERED:
                m = members.get(g)
                return None if m is None else any(of_state.get(c[:2]) == r for c in m)
            return of_state.get(g[:2]) == r  # states, counties and school districts start with the state FIPS
    order = {"state": 0, "metro": 1, "metro_division": 1, "county": 2}
    (t1, g1), (t2, g2) = sorted((a, b), key=lambda x: order.get(x[0], 3))
    if t1 == "state":
        if t2 in MEMBERED:
            m = members.get(g2)
            return None if m is None else any(c[:2] == g1 for c in m)
        return g2[:2] == g1  # counties and school districts carry their state's FIPS prefix
    if t1 in MEMBERED and t2 == "county":
        m = members.get(g1)
        return None if m is None else g2 in m
    if t1 in (*MEMBERED, "county") and t2.startswith("school_district"):
        return None if g1[:2] == g2[:2] or t1 in MEMBERED else False
    return None


@router.get("/geographies/{geo_type}/{geo_id}/migration", tags=["profiles"])
def migration(snap: Snap, geo_type: GEO_TYPES, geo_id: str, as_of: AsOf = None):
    """IRS filer migration, PEP migration components and ACS mobility as separate, labeled universes."""
    geo_id = check_geo(geo_type, geo_id)
    extra, params = as_of_clause(as_of)
    cur = snap.cursor()
    irs = rows(cur, f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES} WHERE o.geo_type = ? AND o.geo_id = ?
                        AND o.source_id = 'irs_soi_migration' {extra} ORDER BY o.metric_code, o.period_end""", [geo_type, geo_id] + params)
    pep = rows(cur, f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES} WHERE o.geo_type = ? AND o.geo_id = ?
                        AND o.source_id = 'population_estimates' AND o.metric_code IN
                        ('pep_international_migration', 'pep_domestic_migration', 'pep_net_migration') {extra}
                        QUALIFY row_number() OVER (PARTITION BY o.metric_code, o.period_end ORDER BY o.available_from DESC NULLS LAST, o.release_id DESC) = 1
                        ORDER BY o.metric_code, o.period_end""", [geo_type, geo_id] + params)
    acs = rows(cur, f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES} WHERE o.geo_type = ? AND o.geo_id = ?
                        AND o.metric_code IN ('acs_moved_past_year_rate', 'acs_moved_from_different_state_rate', 'acs_moved_from_abroad_rate')
                        {extra} ORDER BY o.metric_code, o.product, o.period_end""", [geo_type, geo_id] + params)
    if not (irs or pep or acs):
        raise ApiError(404, "no_data", f"no migration data for {geo_type} {geo_id}")
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(["irs_soi_migration", "population_estimates", "acs"]),
                    data={"irs_filer_migration": irs, "pep_components_latest_vintage": pep, "acs_mobility": acs},
                    notes=["IRS counts individuals on matched tax returns (filer universe); PEP counts residents; ACS measures movers one year earlier. Do not mix or sum them.",
                           "Metro IRS gross domestic flows are null because intra-metro moves cannot be separated; metro net is exact."])


@router.get("/coverage", tags=["metadata"])
def coverage(store: Annotated[Store, Depends(store)], snap: Snap, metric: str,
             geo_type: GEO_TYPES = "county", release_id: Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{1,60}$")] = None):
    """Eligible (geographies known in the snapshot), available (non-null) and missing counts by reason."""
    _validate_metric(store, metric, snap)
    cur = snap.cursor()
    extra, params = ("AND release_id = ?", [release_id]) if release_id else ("", [])
    data = rows(cur, f"""SELECT release_id, product, count(DISTINCT geo_id) AS geographies,
                         count(DISTINCT geo_id) FILTER (WHERE value IS NOT NULL) AS available,
                         count(*) FILTER (WHERE value IS NULL) AS null_values,
                         list(DISTINCT missing_reason) FILTER (WHERE missing_reason IS NOT NULL) AS missing_reasons
                         FROM observations_by_metric WHERE metric_code = ? AND geo_type = ? {extra} GROUP BY 1, 2 ORDER BY 1""",
                [metric, geo_type] + params)
    eligible = cur.execute("SELECT count(DISTINCT geo_id) FROM geographies WHERE geo_type = ?", [geo_type]).fetchone()[0]
    return Envelope(snapshot_id=snap.snapshot_id, data={"metric": metric, "geo_type": geo_type, "known_geographies": eligible, "releases": data},
                    notes=["Geographies absent from a release (e.g. ACS 1-year below 65,000 population) are not published, not zero."])


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe_text(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s.startswith(FORMULA_START) else s


def _observation_csv(data: list[dict], snapshot_id: str, name: str, *, comparison: bool = False,
                     as_of: date | None = None) -> StreamingResponse:
    numeric = {"value", "moe"}
    cols = ["geo_type", "geo_id", "geo_name", "geo_vintage", "metric_code", "category", "period_label", "period_start", "period_end",
            "value", "moe", "unit", "observation_type", "missing_reason", "quality_flags", "source_id", "release_id", "product",
            "published_at", "available_from", "first_available_from", "availability_basis"]
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(cols + ["snapshot_id", "attribution"] + (["available_as_of"] if comparison else []))
    for row in data:
        r = {**row, "quality_flags": ";".join(row["quality_flags"] or [])}
        wr.writerow([r[c] if c in numeric else _safe_text(r[c]) for c in cols]
                    + [snapshot_id, _safe_text(ATTRIBUTION.get(r["source_id"], ""))] + ([as_of] if comparison else []))
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/compare/export.csv", tags=["profiles"], response_class=StreamingResponse)
def export_comparison(store: Annotated[Store, Depends(store)], snap: Snap,
                      geo: Annotated[list[str], Query(description="type:id, 2-5 times")], metric: str,
                      product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
                      category: Annotated[str, Query(max_length=200)] = "", as_of: AsOf = None):
    """Export the values from the same common release used by the market comparison."""
    result = compare(store, snap, geo, metric, product, category, as_of)
    return _observation_csv(result.data["values"], result.snapshot_id, f"comparison_{result.snapshot_id}.csv",
                            comparison=True, as_of=result.available_as_of)


@router.get("/export.csv", tags=["observations"], response_class=StreamingResponse)
def export_csv(store: Annotated[Store, Depends(store)], snap: Snap, geo_type: GEO_TYPES | None = None,
               geo_id: Annotated[str | None, Query(pattern=r"^\d{1,12}$")] = None, metric: str | None = None,
               product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
               period_from: date | None = None, period_to: date | None = None, as_of: AsOf = None,
               limit: Annotated[int, Query(ge=1, le=100_000)] = 10_000):
    """Provenance-bearing CSV. Text cells that could run as spreadsheet formulas are prefixed with an apostrophe."""
    if geo_id is not None:
        if geo_type is None:
            raise ApiError(422, "invalid_geography", "geo_id requires geo_type")
        geo_id = check_geo(geo_type, geo_id)
    if metric is None and geo_id is None:
        raise ApiError(422, "query_too_broad", "filter by metric or by geography")
    _validate_metric(store, metric, snap)
    w, params = _observation_query(geo_type, geo_id, metric, product, None, period_from, period_to, as_of, None)
    data = rows(snap.cursor(), f"""SELECT {OBS_COLS} FROM observations o {JOIN_NAMES} WHERE {w}
                                    ORDER BY o.geo_type, o.geo_id, o.metric_code, o.category, o.period_end LIMIT ?""", params + [limit])
    return _observation_csv(data, snap.snapshot_id, f"export_{snap.snapshot_id}.csv")


@router.get("/boundaries/{geo_type}", tags=["geography"])
def boundaries(snap: Snap, geo_type: Literal["state", "county", "metro"]):
    f = snap.path / "boundaries" / f"{geo_type}.geojson"
    if not f.is_file():
        raise ApiError(404, "no_boundaries", f"no {geo_type} boundaries in snapshot {snap.snapshot_id}")
    return FileResponse(f, media_type="application/geo+json")


@router.get("/geographies/{geo_type}/{geo_id}/signals", tags=["profiles"])
def signals(snap: Snap, geo_type: GEO_TYPES, geo_id: str, as_of: AsOf = None):
    """Descriptive change and peer-rank signals. Not a score, a prediction or a causal finding."""
    from backend.app.analytics.signals import market_signals
    geo_id = check_geo(geo_type, geo_id)
    data = market_signals(snap.cursor(), geo_type, geo_id, as_of)
    if not any(data.values()):
        raise ApiError(404, "no_data", f"no signal inputs for {geo_type} {geo_id}" + (f" available by {as_of}" if as_of else ""))
    for k in ("trends", "acs_changes"):  # NaN never reaches JSON
        for s in data[k]:
            for side in ("latest", "previous"):
                if s.get(side) and isinstance(s[side].get("value"), float) and s[side]["value"] != s[side]["value"]:
                    s[side]["value"] = None
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of,
                    attribution=attributions(["acs", "population_estimates", "irs_soi_migration", "fhfa_hpi", "hmda"]), data=data,
                    notes=["Signals describe measured change and rank among peers of the same geography type; they do not rate a market or imply cause.",
                           "significant_90 uses the Census test on published or approximated margins of error; null means it cannot be tested.",
                           "A percentile ranks the value among peers (100 = highest); a high rank is not inherently good or bad.",
                           "Dollar changes are nominal; flags show approximations, prototype releases and revisions."])


STATE_SCOPED = ("county", "school_district_unified", "school_district_elementary", "school_district_secondary")
CV_SQL = "CASE WHEN o.moe IS NULL OR o.value = 0 THEN NULL ELSE o.moe / 1.645 / abs(o.value) * 100 END"
GRADE_SQL = "CASE WHEN cv IS NULL THEN NULL WHEN cv <= 15 THEN 'reliable' WHEN cv <= 30 THEN 'use_caution' ELSE 'unreliable' END"


def _release_filters(as_of, product, state) -> tuple[str, list]:
    extra, params = as_of_clause(as_of)
    if product:
        extra += " AND o.product = ?"
        params.append(product)
    if state:
        extra += " AND starts_with(o.geo_id, ?)"
        params.append(state)
    return extra, params


def _latest_release(cur, metric, geo_type, category, extra, params, release_id=None):
    """One release and one period: a multi-year release (PEP vintage) is used at its latest period. Precedence is a
    total order: latest period, then latest availability, then product precedence (store.PRODUCT_PRECEDENCE: acs5
    before acs1), then release_id. ACS 1- and 5-year releases share a period end but not a release date (September and
    December), so without `product` the latest available one is used, at its own coverage; the UI always passes
    `product`. On equal dates the 5-year estimate wins."""
    pick = " AND o.release_id = ?" if release_id else ""
    return cur.execute(f"""SELECT o.release_id, o.period_end, o.product FROM observations_by_metric o WHERE o.metric_code = ? AND o.geo_type = ?
                           AND o.category = ? AND o.value IS NOT NULL {extra}{pick} ORDER BY o.period_end DESC,
                           o.available_from DESC NULLS LAST, {PRODUCT_RANK_O}, o.release_id DESC LIMIT 1""",
                       [metric, geo_type, category] + params + ([release_id] if release_id else [])).fetchone()


def _source_of(cur, release_id) -> list[str]:
    src = cur.execute("SELECT DISTINCT source_id FROM observations WHERE release_id = ? LIMIT 1", [release_id]).fetchone()
    return [src[0]] if src else []


@router.get("/rankings", tags=["profiles"])
def rankings(store: Annotated[Store, Depends(store)], snap: Snap, metric: str, geo_type: GEO_TYPES = "county",
             state: Annotated[str | None, Query(pattern=r"^\d{2}$", description="State FIPS; county and school district types")] = None,
             product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
             release_id: Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{1,60}$")] = None,
             category: Annotated[str, Query(max_length=200)] = "", order: Literal["desc", "asc"] = "desc",
             include_unreliable: bool = False, as_of: AsOf = None, limit: Limit = 50, offset: Offset = 0):
    """Rank geographies of one type on one metric within a single release. ACS values with CV > 30% are excluded
    unless include_unreliable=true (quality.yaml, proposed policy)."""
    _validate_metric(store, metric, snap)
    if state and geo_type not in STATE_SCOPED:
        raise ApiError(422, "invalid_filter", f"state applies only to {', '.join(STATE_SCOPED)}")
    extra, params = _release_filters(as_of, product, state)
    cur = snap.cursor()
    latest = _latest_release(cur, metric, geo_type, category, extra, params, release_id)
    if latest is None:
        raise ApiError(404, "no_data", f"no {metric} values for {geo_type}" + (f" in state {state}" if state else ""))
    release_id, period_end, _ = latest
    base = f"""SELECT o.geo_id, o.geo_vintage, g.name, o.period_label, o.value, o.moe, o.unit, o.quality_flags, {CV_SQL} AS cv
               FROM observations_by_metric o {JOIN_NAMES} WHERE o.metric_code = ? AND o.geo_type = ? AND o.category = ? AND o.release_id = ?
               AND o.period_end = ? AND o.value IS NOT NULL {extra}"""
    graded = f"SELECT *, {GRADE_SQL} AS reliability FROM ({base})"
    keep = "" if include_unreliable else "WHERE reliability IS DISTINCT FROM 'unreliable'"
    p = [metric, geo_type, category, release_id, period_end] + params
    counts = cur.execute(f"SELECT count(*), count(*) FILTER (WHERE reliability = 'unreliable') FROM ({graded})", p).fetchone()
    data = rows(cur, f"""SELECT *, rank() OVER (ORDER BY value {order.upper()}) AS rank,
                         round(100 * percent_rank() OVER (ORDER BY value), 1) AS percentile FROM ({graded}) {keep}
                         ORDER BY rank, geo_id LIMIT ? OFFSET ?""", p + [limit, offset])
    ranked = counts[0] - (0 if include_unreliable else counts[1])
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(_source_of(cur, release_id)),
                    data={"metric": metric, "geo_type": geo_type, "state": state, "release_id": release_id, "period_end": period_end,
                          "excluded_unreliable": 0 if include_unreliable else counts[1], "rows": data},
                    page=Page(limit=limit, offset=offset, total=ranked),
                    notes=["One release only; geographies without a published value are absent, not zero.",
                           "Ranks among overlapping MOEs are not statistically distinguishable; use /compare for tests.",
                           "School district values are ACS estimates for the district's residents, not school enrollment or performance."])


@router.get("/map/{geo_type}", tags=["geography"])
def map_values(store: Annotated[Store, Depends(store)], snap: Snap, geo_type: Literal["state", "county", "metro"], metric: str,
               product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None,
               release_id: Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{1,60}$")] = None,
               category: Annotated[str, Query(max_length=200)] = "", as_of: AsOf = None):
    """Every value of one metric for one geography type from a single release and period, for a choropleth.
    Published nulls keep their missing_reason; geographies outside the release are absent (render as unavailable)."""
    _validate_metric(store, metric, snap)
    extra, params = _release_filters(as_of, product, None)
    cur = snap.cursor()
    latest = _latest_release(cur, metric, geo_type, category, extra, params, release_id)
    if latest is None:
        raise ApiError(404, "no_data", f"no {metric} values for {geo_type}")
    release_id, period_end, prod = latest
    data = rows(cur, f"""SELECT geo_id, geo_vintage, period_label, value, moe, unit, missing_reason, cv, {GRADE_SQL} AS reliability
                         FROM (SELECT o.*, {CV_SQL} AS cv FROM observations_by_metric o WHERE o.metric_code = ? AND o.geo_type = ?
                               AND o.category = ? AND o.release_id = ? AND o.period_end = ? {extra}) ORDER BY geo_id""",
                [metric, geo_type, category, release_id, period_end] + params)
    vals = sorted(r["value"] for r in data if r["value"] is not None)
    # Quintile breaks over published values; equal values share a class.
    breaks = [vals[min(len(vals) - 1, int(len(vals) * q / 5))] for q in range(1, 5)] if len(vals) >= 5 else []
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(_source_of(cur, release_id)),
                    data={"metric": metric, "geo_type": geo_type, "release_id": release_id, "product": prod, "period_end": period_end,
                          "period_label": data[0]["period_label"] if data else None, "unit": data[0]["unit"] if data else None,
                          "breaks": breaks, "published": len(vals), "null_values": len(data) - len(vals), "values": data},
                    notes=["One release and period. Classes are quintiles of published values.",
                           "Geographies absent from the release are unavailable, not zero; nulls carry missing_reason."])


@router.get("/geographies/{geo_type}/{geo_id}/series", tags=["profiles"])
def series(store: Annotated[Store, Depends(store)], snap: Snap, geo_type: GEO_TYPES, geo_id: str, metric: str,
           category: Annotated[str, Query(max_length=200)] = "",
           product: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,20}$")] = None, as_of: AsOf = None,
           period_from: Annotated[date | None, Query(description="Only periods ending on or after this date")] = None):
    """Time series of one metric, split into segments that are safe to draw as one line.

    A segment has one product and one geography vintage. Single-period releases (ACS, IRS, HMDA) are chained by period.
    For multi-period releases (PEP vintages, FHFA revisions) only the latest release is used, never a splice of vintages."""
    geo_id = check_geo(geo_type, geo_id)
    _validate_metric(store, metric, snap)
    extra, params = _release_filters(as_of, product, None)
    cur = snap.cursor()
    # period_from filters after the window count, so a multi-period release is still recognised as one (no splicing).
    obs = rows(cur, f"""SELECT * FROM (SELECT o.product, o.geo_vintage, o.release_id, o.period_label, o.period_start, o.period_end, o.value, o.moe, o.unit,
                        o.observation_type, o.missing_reason, o.quality_flags, o.source_id, o.available_from,
                        count(*) OVER (PARTITION BY o.release_id, o.product) AS periods_in_release
                        FROM observations o WHERE o.geo_type = ? AND o.geo_id = ? AND o.metric_code = ? AND o.category = ? {extra})
                        WHERE ?::DATE IS NULL OR period_end >= ?::DATE
                        ORDER BY product, period_end, available_from DESC NULLS LAST, release_id DESC""",
               [geo_type, geo_id, metric, category] + params + [period_from, period_from])
    if not obs:
        raise ApiError(404, "no_data", f"no {metric} observations for {geo_type} {geo_id}")
    segments: dict[tuple, dict] = {}
    for prod in dict.fromkeys(r["product"] for r in obs):
        pr = [r for r in obs if r["product"] == prod]
        multi = any(r["periods_in_release"] > 1 for r in pr)
        if multi:  # latest release only; ordering puts the latest-available release first within each period
            latest = max(pr, key=lambda r: (r["available_from"] is not None, r["available_from"] or date.min, r["release_id"]))["release_id"]
            pr = [r for r in pr if r["release_id"] == latest]
        seen = set()
        for r in pr:
            if (r["geo_vintage"], r["period_end"]) in seen:
                continue
            seen.add((r["geo_vintage"], r["period_end"]))
            seg = segments.setdefault((prod, r["geo_vintage"]), {
                "product": prod, "geo_vintage": r["geo_vintage"], "unit": r["unit"],
                "rule": "latest_release_only" if multi else "one_release_per_period", "points": []})
            seg["points"].append({k: r[k] for k in ("period_label", "period_start", "period_end", "value", "moe", "missing_reason",
                                                     "quality_flags", "release_id", "available_from", "observation_type")})
    out = sorted(segments.values(), key=lambda s: (s["product"], s["points"][-1]["period_end"]))
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions({r["source_id"] for r in obs}),
                    data={"metric": metric, "geo_type": geo_type, "geo_id": geo_id, "category": category, "segments": out},
                    notes=["Each segment is one product and one geography vintage; do not join segments into one line.",
                           "Multi-period releases (PEP vintages, FHFA) use the latest release only; earlier vintages are not spliced.",
                           "Overlapping ACS 5-year windows share sample years; compare non-overlapping windows only."])
