"""Multi-indicator screening: which areas meet stated thresholds on published values. Additive contract:
GET /api/v1/screen and GET /api/v1/screen.csv (docs/specs/screening.md).

A screen filters and sorts; it never scores, weights or recommends. Each metric uses one release and one period for
every geography (the latest available by as_of), one geography vintage, and, for ACS, one product.
"""
import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from backend.app.analytics.indices import ACS_PRODUCT, GEO_VINTAGE
from backend.app.api.v1 import (
    CV_SQL,
    ApiError,
    AsOf,
    Offset,
    Snap,
    _latest_release,
    _safe_text,
    _validate_metric,
    as_of_clause,
    attributions,
    rows,
    store,
)
from backend.app.schemas.api import Envelope, Page
from backend.app.services.store import Store

router = APIRouter(prefix="/api/v1", tags=["screening"])

ScreenGeo = Literal["state", "county", "metro"]
VINTAGE = {**GEO_VINTAGE, "state": "census"}
DEFAULT_ACS = {**ACS_PRODUCT, "state": "acs1"}
OPS = {"lt": lambda a, b: a < b, "lte": lambda a, b: a <= b, "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b}
TOKEN = r"[a-z0-9_]{1,60}(?:@[a-z_]{1,20})?"
FILTER_RE = re.compile(rf"^({TOKEN}):(lt|lte|gt|gte):(-?\d+(?:\.\d+)?(?:e-?\d+)?)$")
SORT_RE = re.compile(rf"^({TOKEN}):(asc|desc)$")
TOKEN_RE = re.compile(rf"^{TOKEN}$")
MAX_FILTERS, MAX_METRICS, MAX_SORTS, MAX_PAGE, MAX_EXPORT = 6, 8, 3, 500, 10_000
NOTES = [
    "A screen applies the stated thresholds to published values. It is not a score, a ranking of merit, a forecast or advice.",
    "Each metric uses one release and period for every geography (listed in releases), the latest available by as_of.",
    "An area without a published value for a filter metric is excluded and counted, never treated as zero.",
    "Values graded unreliable (CV over 30%) fail a filter unless reliability=include_all; thresholds near a value are "
    "within its margin of error more often than not.",
]


@dataclass(frozen=True)
class Metric:
    token: str
    metric: str
    category: str


@dataclass(frozen=True)
class Filter:
    m: Metric
    op: str
    value: float


def _grade(cv: float | None) -> str | None:
    """The API's reliability bands (v1.GRADE_SQL): CV <= 15 reliable, <= 30 use_caution, else unreliable."""
    return None if cv is None else "reliable" if cv <= 15 else "use_caution" if cv <= 30 else "unreliable"


def _metric(token: str) -> Metric:
    name, _, cat = token.partition("@")
    return Metric(token, name, cat)


def parse(filters: list[str], columns: list[str], sorts: list[str]) -> tuple[list[Filter], list[Metric], list[tuple[Metric, str]]]:
    if not filters:
        raise ApiError(422, "invalid_filter", "at least one filter is required, as metric[@category]:op:value with op lt|lte|gt|gte")
    if len(filters) > MAX_FILTERS or len(sorts) > MAX_SORTS:
        raise ApiError(422, "query_too_broad", f"at most {MAX_FILTERS} filters and {MAX_SORTS} sort keys")
    fs = []
    for f in filters:
        m = FILTER_RE.match(f)
        if not m:
            raise ApiError(422, "invalid_filter", f"{f!r}: expected metric[@category]:lt|lte|gt|gte:number")
        fs.append(Filter(_metric(m[1]), m[2], float(m[3])))
    for c in columns:
        if not TOKEN_RE.match(c):
            raise ApiError(422, "invalid_filter", f"column {c!r}: expected metric[@category]")
    metrics = list(dict.fromkeys([f.m for f in fs] + [_metric(c) for c in columns]))
    if len(metrics) > MAX_METRICS:
        raise ApiError(422, "query_too_broad", f"at most {MAX_METRICS} distinct metrics across filters and columns")
    ss = []
    for s in sorts:
        m = SORT_RE.match(s)
        if not m or _metric(m[1]) not in metrics:
            raise ApiError(422, "invalid_sort", f"{s!r}: expected metric[@category]:asc|desc naming a filter or column metric")
        ss.append((_metric(m[1]), m[2]))
    return fs, metrics, ss


def metric_values(store_obj: Store, snap, geo_type: str, m: Metric, product: str, as_of: date | None) -> tuple[dict, dict[str, dict]]:
    """One metric for every geography of a type: the release /rankings would use (latest period, availability, product
    precedence, release id), restricted to the type's vintage and, for ACS, one product. Returns (release, {geo_id: value})."""
    vintage = VINTAGE[geo_type]
    is_acs = store_obj.metric_catalog[m.metric].get("source") == "acs"
    av, av_params = as_of_clause(as_of)
    extra = av + " AND o.geo_vintage = ?" + (" AND o.product = ?" if is_acs else "")
    params = [*av_params, vintage] + ([product] if is_acs else [])
    cur = snap.cursor()
    latest = _latest_release(cur, m.metric, geo_type, m.category, extra, params)
    if latest is None:
        raise ApiError(404, "no_data", f"no {m.token} values for {geo_type} ({vintage}" + (f", {product}" if is_acs else "")
                       + (f", available by {as_of}" if as_of else "") + ")")
    release_id, period_end, prod = latest
    got = rows(cur, f"""SELECT o.geo_id, o.value, o.moe, o.period_label, o.quality_flags, o.source_id, o.unit, {CV_SQL} AS cv
                        FROM observations_by_metric o WHERE o.metric_code = ? AND o.geo_type = ? AND o.category = ? AND o.release_id = ?
                        AND o.period_end = ? AND o.value IS NOT NULL {extra}""",
               [m.metric, geo_type, m.category, release_id, period_end, *params])
    release = {"metric": m.metric, "category": m.category, "release_id": release_id, "period_end": period_end,
               "period_label": got[0]["period_label"] if got else None, "product": prod, "unit": got[0]["unit"] if got else None,
               "source_id": got[0]["source_id"] if got else None, "geographies_with_value": len(got)}
    return release, {r["geo_id"]: {"value": r["value"], "moe": r["moe"], "reliability": _grade(r["cv"]), "flags": r["quality_flags"] or []}
                     for r in got}


def run_screen(store_obj: Store, snap, geo_type: str, filters: list[str], columns: list[str], sorts: list[str],
               state: str | None, acs_product: str | None, reliability: str, as_of: date | None) -> dict[str, Any]:
    fs, metrics, ss = parse(filters, columns, sorts)
    if state and geo_type != "county":
        raise ApiError(422, "invalid_filter", "state applies only to geo_type=county")
    for m in metrics:
        _validate_metric(store_obj, m.metric, snap)
    vintage, product = VINTAGE[geo_type], acs_product or DEFAULT_ACS[geo_type]
    cur = snap.cursor()
    releases: dict[str, dict] = {}
    values: dict[str, dict[str, dict]] = {}
    for m in metrics:
        releases[m.token], by_geo = metric_values(store_obj, snap, geo_type, m, product, as_of)
        for gid, v in by_geo.items():
            values.setdefault(gid, {})[m.token] = v
    universe = rows(cur, "SELECT geo_id, any_value(name) AS name FROM geographies WHERE geo_type = ? AND geo_vintage = ?"
                    + (" AND starts_with(geo_id, ?)" if state else "") + " GROUP BY geo_id",
                    [geo_type, vintage] + ([state] if state else []))
    excluded: dict[str, int] = {}
    matched = []
    for g in universe:
        vals = values.get(g["geo_id"], {})
        reason = None
        for f in fs:
            v = vals.get(f.m.token)
            if v is None:
                reason = f"no_value:{f.m.token}"
            elif reliability == "exclude_unreliable" and v["reliability"] == "unreliable":
                reason = f"unreliable:{f.m.token}"
            elif not OPS[f.op](v["value"], f.value):
                reason = f"outside_threshold:{f.m.token}"
            if reason:
                break
        if reason:
            excluded[reason] = excluded.get(reason, 0) + 1
        else:
            matched.append({"geo_id": g["geo_id"], "name": g["name"], "values": {m.token: vals.get(m.token) for m in metrics}})
    # Stable multi-key sort: apply keys from last to first; missing values always last; geo_id breaks ties.
    matched.sort(key=lambda r: r["geo_id"])
    for m, direction in reversed(ss):
        have = [r for r in matched if r["values"][m.token] is not None]
        have.sort(key=lambda r: r["values"][m.token]["value"], reverse=direction == "desc")
        matched = have + [r for r in matched if r["values"][m.token] is None]
    return {
        "config": {"geo_type": geo_type, "geo_vintage": vintage, "state": state, "acs_product": product, "reliability": reliability,
                   "filters": [f"{f.m.token}:{f.op}:{f.value:g}" for f in fs], "columns": [m.token for m in metrics],
                   "sort": [f"{m.token}:{d}" for m, d in ss], "as_of": as_of, "snapshot_id": snap.snapshot_id},
        "releases": releases,
        "universe": len(universe),
        "matched": len(matched),
        "excluded": dict(sorted(excluded.items())),
        "rows": matched,
        "sources": sorted({r["source_id"] for r in releases.values() if r["source_id"]}),
    }


Filters = Annotated[list[str], Query(description="metric[@category]:lt|lte|gt|gte:number, 1-6 times")]
Columns = Annotated[list[str], Query(description="extra metric[@category] to show, not filtered")]
Sorts = Annotated[list[str], Query(description="metric[@category]:asc|desc, up to 3, applied in order")]
State = Annotated[str | None, Query(pattern=r"^\d{2}$", description="State FIPS (counties only)")]
Product = Annotated[Literal["acs1", "acs5"] | None, Query(description="ACS product for ACS metrics (default acs5 for counties, acs1 otherwise)")]
Reliability = Literal["exclude_unreliable", "include_all"]


@router.get("/screen")
def screen(store_obj: Annotated[Store, Depends(store)], snap: Snap, geo_type: ScreenGeo = "county", filter: Filters = [],  # noqa: B006
           column: Columns = [], sort: Sorts = [], state: State = None, acs_product: Product = None,  # noqa: B006
           reliability: Reliability = "exclude_unreliable", as_of: AsOf = None,
           limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 50, offset: Offset = 0):
    """Areas meeting every threshold, with the values, releases and exclusion counts that make the result reproducible.
    The `config` echo plus `snapshot_id` reproduces the screen exactly."""
    out = run_screen(store_obj, snap, geo_type, filter, column, sort, state, acs_product, reliability, as_of)
    total = out["matched"]
    out["rows"] = out["rows"][offset:offset + limit]
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(out.pop("sources")), data=out,
                    page=Page(limit=limit, offset=offset, total=total), notes=NOTES)


@router.get("/screen.csv", response_class=StreamingResponse)
def screen_csv(store_obj: Annotated[Store, Depends(store)], snap: Snap, geo_type: ScreenGeo = "county", filter: Filters = [],  # noqa: B006
               column: Columns = [], sort: Sorts = [], state: State = None, acs_product: Product = None,  # noqa: B006
               reliability: Reliability = "exclude_unreliable", as_of: AsOf = None):
    """The whole screen (up to 10,000 rows) as CSV, one value/MOE/reliability/release column group per metric. Text cells
    that could run as spreadsheet formulas are prefixed with an apostrophe."""
    out = run_screen(store_obj, snap, geo_type, filter, column, sort, state, acs_product, reliability, as_of)
    if out["matched"] > MAX_EXPORT:
        raise ApiError(422, "query_too_broad", f"{out['matched']} rows match; narrow the screen to at most {MAX_EXPORT}")
    tokens = out["config"]["columns"]
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["geo_type", "geo_id", "name"] + [f"{t}_{k}" for t in tokens for k in ("value", "moe", "reliability", "release_id", "period")]
                + ["snapshot_id", "as_of", "screen"])
    cfg = _safe_text(" ".join(out["config"]["filters"]) + (f" sort={','.join(out['config']['sort'])}" if out["config"]["sort"] else ""))
    for r in out["rows"]:
        cells = []
        for t in tokens:
            v, rel = r["values"][t], out["releases"][t]
            cells += ["" if v is None else v["value"], "" if v is None or v["moe"] is None else v["moe"],
                      _safe_text(None if v is None else v["reliability"]), _safe_text(rel["release_id"]), _safe_text(rel["period_label"])]
        wr.writerow([geo_type, _safe_text(r["geo_id"]), _safe_text(r["name"])] + cells + [snap.snapshot_id, as_of or "", cfg])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="screen_{snap.snapshot_id}.csv"'})
