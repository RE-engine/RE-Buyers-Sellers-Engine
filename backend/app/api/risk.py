"""Descriptive price-risk history for one area. Additive route: GET /api/v1/geographies/{geo_type}/{geo_id}/risk."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.app.analytics import risk
from backend.app.api.v1 import ApiError, AsOf, Snap, as_of_clause, attributions, check_geo
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1", tags=["profiles"])
NOTES = [
    "History, not a forecast: no probability of a decline is estimated.",
    "FHFA revises its whole history each release, so this is today's revision of past quarters (flag revised_each_release).",
    "Index values cover conforming-loan repeat sales (purchase-only) or all transactions; not every home or price tier.",
    "shock_context compares a decline you state with every market's worst observed decline in the same index and release.",
]


def _latest_release(cur, metric, geo_type, geo_id, extra, params):
    return cur.execute(f"""SELECT o.release_id FROM observations o WHERE o.geo_type = ? AND o.geo_id = ? AND o.metric_code = ?
                           AND o.category = 'quarterly' AND o.value IS NOT NULL {extra}
                           ORDER BY o.available_from DESC NULLS LAST, o.period_end DESC, o.release_id DESC LIMIT 1""",
                       [geo_type, geo_id, metric, *params]).fetchone()


@router.get("/geographies/{geo_type}/{geo_id}/risk")
def price_risk(snap: Snap, geo_type: Literal["nation", "state", "county", "metro"], geo_id: str, as_of: AsOf = None,
               shock_pct: Annotated[list[float], Query(description="Declines to place in context, e.g. -10; up to 5")] = [-10.0, -20.0]):  # noqa: B006
    """Deepest decline, recovery time, four-quarter volatility and the current distance from the high, from the FHFA index
    (purchase-only where published, else all-transactions), with stated declines set against every market's history."""
    geo_id = check_geo(geo_type, geo_id)
    if len(shock_pct) > 5 or any(not -90 <= s < 0 for s in shock_pct):
        raise ApiError(422, "invalid_request", "give up to 5 shock_pct values, each a decline from -90 to just below 0")
    cur = snap.cursor()
    extra, params = as_of_clause(as_of)
    for metric in risk.METRICS:
        rel = _latest_release(cur, metric, geo_type, geo_id, extra, params)
        if rel is None:
            continue
        got = cur.execute(f"""SELECT o.geo_id, o.period_label, o.value FROM observations_by_metric o WHERE o.metric_code = ? AND o.geo_type = ?
                              AND o.category = 'quarterly' AND o.release_id = ? AND o.value > 0 {extra} ORDER BY o.geo_id, o.period_end""",
                          [metric, geo_type, rel[0], *params]).fetchall()
        series: dict[str, tuple[list, list]] = {}
        for gid, label, v in got:
            s = series.setdefault(gid, ([], []))
            s[0].append(label)
            s[1].append(v)
        if geo_id not in series or len(series[geo_id][1]) < 8:
            continue
        peers = [risk.drawdown(p, v)["max_drawdown_pct"] for g, (p, v) in series.items() if len(v) >= 8]
        return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(["fhfa_hpi"]),
                        data={"geo_type": geo_type, "geo_id": geo_id, "metric_code": metric, "release_id": rel[0],
                              "history": risk.drawdown(*series[geo_id]), "shock_context": risk.shock_context(sorted(shock_pct), peers),
                              "flags": ["revised_each_release"]},
                        notes=NOTES)
    raise ApiError(404, "no_data", f"no FHFA quarterly index of at least 8 quarters for {geo_type} {geo_id}"
                   + (f" available by {as_of} (the FHFA master file has no availability date)" if as_of else ""))
