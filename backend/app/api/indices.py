"""Market index routes (experimental). New, additive contract: /api/v1/indices*, documented in docs/specs/market-indices.md."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.app.analytics import indices as ix
from backend.app.api.v1 import ApiError, AsOf, Limit, Offset, Snap, attributions, check_geo
from backend.app.schemas.api import Envelope, Page

router = APIRouter(prefix="/api/v1", tags=["indices"])

IndexGeo = Literal["county", "metro"]
SMALL_POPULATION = 10_000
NOTES = [
    "Experimental and proposed (owner decision 13): equal-weighted means of percentile ranks among geographies of the "
    "same type. A score compares areas with each other at one date; it is not a forecast, a valuation or advice.",
    "Each component uses one release and period for every geography and only data available by as_of. Components without "
    "data are listed in unavailable_components and the index is computed from the rest when enough remain.",
    "sensitivity_range is the score with each component left out in turn; a wide range means the components disagree.",
    "Scores for very small areas (flag small_population, under 10,000 residents) rest on noisy rates.",
]


def _check_index(index: str) -> None:
    if index not in ix.ALL_INDICES:
        raise ApiError(404, "unknown_index", f"unknown index {index!r}", {"indices": list(ix.ALL_INDICES)})


def _definition(name: str) -> dict:
    if name == "opportunity":
        return {"index": name, "label": ix.OPPORTUNITY["label"], "question": ix.OPPORTUNITY["question"],
                "combines": [{"index": i, "direction": d} for i, d in ix.OPPORTUNITY["parts"]],
                "minimum_parts": ix.OPPORTUNITY["min_parts"]}
    spec = ix.INDICES[name]
    return {"index": name, "label": spec["label"], "question": spec["question"],
            "components": [{"component": k, "label": ix.COMPONENTS[k][0], "definition": ix.COMPONENTS[k][1], "direction": d}
                           for k, d in spec["components"]]}


def _names(cur, geo_type: str) -> dict[str, str]:
    return dict(cur.execute("SELECT geo_id, name FROM geographies WHERE geo_type = ? AND geo_vintage = ?",
                            [geo_type, ix.GEO_VINTAGE[geo_type]]).fetchall())


def _flags(t: ix.IndexTable, geo: str) -> list[str]:
    pop = t.population.get(geo)
    return ["small_population"] if pop is not None and pop < SMALL_POPULATION else []


def _components(t: ix.IndexTable, index: str) -> tuple[list[dict], dict]:
    if index == "opportunity":
        used = {k for name, _ in ix.OPPORTUNITY["parts"] for k, _ in t.active_components(name)}
        missing = {k: r for name, _ in ix.OPPORTUNITY["parts"] for k, _ in ix.INDICES[name]["components"]
                   if (r := t.unavailable.get(k))}
    else:
        used = {k for k, _ in t.active_components(index)}
        missing = {k: t.unavailable[k] for k, _ in ix.INDICES[index]["components"] if k in t.unavailable}
    return [ix.component_meta(t.components[k]) for k in sorted(used)], missing


@router.get("/indices")
def list_indices():
    """Index definitions, components and directions."""
    return {"version": ix.INDEX_VERSION, "status": "experimental",
            "data": [_definition(n) for n in ix.ALL_INDICES],
            "geo_types": list(ix.GEO_VINTAGE), "minimum_geographies_per_component": ix.MIN_GEOS,
            "minimum_component_share": ix.MIN_SHARE, "acs_products": ix.ACS_PRODUCT, "acs_max_cv_pct": ix.MAX_CV,
            "notes": NOTES}


@router.get("/indices/{index}")
def index_rankings(snap: Snap, index: str, geo_type: IndexGeo = "metro",
                   state: Annotated[str | None, Query(pattern=r"^\d{2}$", description="State FIPS (counties only)")] = None,
                   min_population: Annotated[int, Query(ge=0, le=50_000_000)] = 0,
                   order: Literal["desc", "asc"] = "desc", as_of: AsOf = None, limit: Limit = 50, offset: Offset = 0):
    """Geographies ranked on one index. Ranks are computed over every scored geography of the type; state and
    min_population only filter the rows shown."""
    _check_index(index)
    if state and geo_type != "county":
        raise ApiError(422, "invalid_filter", "state applies only to counties")
    cur = snap.cursor()
    t = ix.table(snap.snapshot_id, cur, geo_type, as_of)
    ranked = t.ranked(index)
    if not ranked:
        raise ApiError(404, "no_data", f"no {index} scores for {geo_type}" + (f" available by {as_of}" if as_of else ""),
                       {"unavailable_components": _components(t, index)[1]})
    n = len(ranked)
    rows = []
    for i, (g, s) in enumerate(ranked):
        if state and not g.startswith(state):
            continue
        if min_population and (t.population.get(g) or 0) < min_population:
            continue
        rows.append((i + 1, g, s))
    if order == "asc":
        rows.reverse()
    names = _names(cur, geo_type)
    page = [{"rank": r, "of": n, "geo_id": g, "name": names.get(g), "score": s["score"],
             "components_used": s["components_used"], "sensitivity_range": s.get("sensitivity_range"),
             "component_spread": s.get("component_spread"), "component_scores": s["parts"],
             "population": t.population.get(g), "flags": _flags(t, g)} for r, g, s in rows[offset:offset + limit]]
    comps, missing = _components(t, index)
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(t.sources()),
                    data={"index": _definition(index), "status": "experimental", "geo_type": geo_type, "state": state,
                          "scored": n, "components": comps, "unavailable_components": missing, "rows": page},
                    page=Page(limit=limit, offset=offset, total=len(rows)), notes=NOTES)


@router.get("/geographies/{geo_type}/{geo_id}/indices")
def geography_indices(snap: Snap, geo_type: IndexGeo, geo_id: str, as_of: AsOf = None):
    """Every index for one geography, with each component's published value and percentile rank."""
    geo_id = check_geo(geo_type, geo_id)
    cur = snap.cursor()
    t = ix.table(snap.snapshot_id, cur, geo_type, as_of)
    if not any(geo_id in c.values for c in t.components.values()):
        raise ApiError(404, "no_data", f"no index inputs for {geo_type} {geo_id}" + (f" available by {as_of}" if as_of else ""))
    out = []
    for name in ix.ALL_INDICES:
        s = t.scores[name].get(geo_id) or {"score": None, "missing_reason": "insufficient_components", "parts": {}}
        ranked = t.ranked(name)
        rank = next((i + 1 for i, (g, _) in enumerate(ranked) if g == geo_id), None)
        entry = {**_definition(name), "score": s["score"], "rank": rank, "of": len(ranked),
                 "missing_reason": s.get("missing_reason"), "components_used": s.get("components_used"),
                 "components_needed": s.get("components_needed"), "sensitivity_range": s.get("sensitivity_range"),
                 "component_spread": s.get("component_spread")}
        if name == "opportunity":
            entry["parts"] = [{"index": k, "direction": d, "score": t.scores[k][geo_id]["score"] if geo_id in t.scores[k] else None}
                              for k, d in ix.OPPORTUNITY["parts"]]
        else:
            entry["components"] = [
                {"component": k, "direction": d, **({"value": t.components[k].values.get(geo_id),
                                                     "percentile": s["parts"].get(k),
                                                     **ix.component_meta(t.components[k])}
                                                    if k in t.components else {"unavailable": t.unavailable.get(k)})}
                for k, d in ix.INDICES[name]["components"]]
        out.append(entry)
    names = _names(cur, geo_type)
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(t.sources()),
                    data={"geo_type": geo_type, "geo_id": geo_id, "name": names.get(geo_id), "status": "experimental",
                          "population": t.population.get(geo_id), "flags": _flags(t, geo_id), "indices": out},
                    notes=NOTES)
