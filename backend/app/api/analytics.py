"""Statistical analytics over one cross-section of geographies. Additive contract: /api/v1/analytics/*
(docs/specs/analytics.md). Values come from the same single-release resolution as /screen and /rankings."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from backend.app.analytics import distributions as dist
from backend.app.api.screening import (
    DEFAULT_ACS,
    TOKEN_RE,
    Product,
    Reliability,
    ScreenGeo,
    State,
    _metric,
    metric_values,
)
from backend.app.api.v1 import ApiError, AsOf, Snap, _validate_metric, attributions, rows, store
from backend.app.schemas.api import Envelope
from backend.app.services.store import Store

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

Token = Annotated[str, Query(max_length=82, description="metric[@category]")]
NOTES = [
    "Descriptive statistics of area-level published values at one release; not a forecast or a valuation.",
    f"Statistics are withheld below {dist.MIN_N} geographies.",
    "Unreliable values (CV over 30%) are left out unless reliability=include_all; the count left out is reported.",
    "Top- and bottom-coded medians (for example '$3,500+') are cap codes, not values: they are always left out and counted.",
]
CENSORED_FLAGS = ("top_coded", "bottom_coded", "unrecognized_censoring_code")
ASSOCIATION_NOTES = [
    "Association between area-level values only: it does not show cause, and it does not describe households (ecological data).",
    "Screening many pairs will turn up some strong-looking correlations by chance; treat one found that way as a hypothesis.",
]


def _load(store_obj: Store, snap, geo_type: str, token: str, state: str | None, acs_product: str | None, reliability: str,
          as_of: date | None) -> tuple[dict, dict[str, float], int, int]:
    if not TOKEN_RE.match(token):
        raise ApiError(422, "invalid_metric", f"{token!r}: expected metric[@category]")
    if state and geo_type != "county":
        raise ApiError(422, "invalid_filter", "state applies only to geo_type=county")
    m = _metric(token)
    _validate_metric(store_obj, m.metric, snap)
    release, by_geo = metric_values(store_obj, snap, geo_type, m, acs_product or DEFAULT_ACS[geo_type], as_of)
    if state:
        by_geo = {g: v for g, v in by_geo.items() if g.startswith(state)}
    censored = {g for g, v in by_geo.items() if any(f in v["flags"] for f in CENSORED_FLAGS)}
    by_geo = {g: v for g, v in by_geo.items() if g not in censored}
    unreliable = sum(1 for v in by_geo.values() if v["reliability"] == "unreliable")
    if reliability == "exclude_unreliable":
        by_geo = {g: v for g, v in by_geo.items() if v["reliability"] != "unreliable"}
    return release, {g: v["value"] for g, v in by_geo.items()}, unreliable if reliability == "exclude_unreliable" else 0, len(censored)


def _names(snap, geo_type: str, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    got = rows(snap.cursor(), f"SELECT geo_id, any_value(name) AS name FROM geographies WHERE geo_type = ? AND geo_id IN ({', '.join('?' * len(ids))}) GROUP BY 1",
               [geo_type, *ids])
    return {r["geo_id"]: r["name"] for r in got}


@router.get("/distribution")
def distribution(store_obj: Annotated[Store, Depends(store)], snap: Snap, metric: Token, geo_type: ScreenGeo = "county", state: State = None,
                 acs_product: Product = None, reliability: Reliability = "exclude_unreliable", as_of: AsOf = None,
                 bins: Annotated[int, Query(ge=5, le=50)] = 20, outliers: Annotated[int, Query(ge=0, le=100)] = 20):
    """Percentiles, histogram, spread and robust outliers (modified z-score over 3.5) of one metric across geographies."""
    release, vals, left_out, capped = _load(store_obj, snap, geo_type, metric, state, acs_product, reliability, as_of)
    ids = sorted(vals)
    data = {"metric": metric, "geo_type": geo_type, "state": state, "release": release, "excluded_unreliable": left_out,
            "excluded_censored": capped, "n": len(ids), "minimum_n": dist.MIN_N}
    if len(ids) < dist.MIN_N:
        data |= {"statistics": None, "outliers": [], "withheld": f"fewer than {dist.MIN_N} geographies"}
    else:
        x = [vals[g] for g in ids]
        z = dist.robust_z(x)
        flagged = sorted(((g, v, zz) for g, v, zz in zip(ids, x, z) if zz is not None and abs(zz) > dist.OUTLIER_Z),
                         key=lambda t: -abs(t[2]))
        names = _names(snap, geo_type, [g for g, _, _ in flagged[:outliers]])
        data |= {"statistics": dist.describe(x, bins), "outliers_total": len(flagged), "outlier_rule": f"|modified z| > {dist.OUTLIER_Z}",
                 "outliers": [{"geo_id": g, "name": names.get(g), "value": v, "modified_z": round(zz, 2)} for g, v, zz in flagged[:outliers]]}
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions([release["source_id"]]), data=data,
                    notes=NOTES + ["An outlier is unusual, not wrong; check its flags and margin of error before reading into it."])


@router.get("/relationship")
def relationship(store_obj: Annotated[Store, Depends(store)], snap: Snap, x: Token, y: Token, geo_type: ScreenGeo = "county",
                 state: State = None, acs_product: Product = None, reliability: Reliability = "exclude_unreliable", as_of: AsOf = None,
                 points: bool = True):
    """Pearson (95% interval) and Spearman association of two metrics across the geographies that have both, with the scatter."""
    if x == y:
        raise ApiError(422, "invalid_filter", "x and y must differ")
    rx, vx, lx, cx = _load(store_obj, snap, geo_type, x, state, acs_product, reliability, as_of)
    ry, vy, ly, cy = _load(store_obj, snap, geo_type, y, state, acs_product, reliability, as_of)
    ids = sorted(set(vx) & set(vy))
    data = {"x": x, "y": y, "geo_type": geo_type, "state": state, "releases": {"x": rx, "y": ry},
            "excluded_unreliable": {"x": lx, "y": ly}, "excluded_censored": {"x": cx, "y": cy}, "n": len(ids), "minimum_n": dist.MIN_N}
    if len(ids) < dist.MIN_N:
        data |= {"association": None, "points": [], "withheld": f"fewer than {dist.MIN_N} geographies with both values"}
    else:
        data["association"] = dist.association([vx[g] for g in ids], [vy[g] for g in ids])
        names = _names(snap, geo_type, ids) if points else {}
        data["points"] = [{"geo_id": g, "name": names.get(g), "x": vx[g], "y": vy[g]} for g in ids] if points else []
    if rx["period_end"] != ry["period_end"]:
        data["period_mismatch"] = f"x is for {rx['period_label']}, y for {ry['period_label']}"
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(sorted({rx["source_id"], ry["source_id"]})),
                    data=data, notes=NOTES + ASSOCIATION_NOTES)
