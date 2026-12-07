"""Market segments and nearest peers (Task 10). Descriptive similarity on ACS housing features, not a rating."""
import hashlib
import json
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Query

from backend.app.analytics.segments import FEATURES, PEER_DRAWS, SEED, peer_robustness
from backend.app.api.v1 import ApiError, AsOf, Snap, attributions, check_geo, rows
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1", tags=["segments"])
SegGeo = Literal["county", "metro"]
NOTES = [
    "Segments group markets with similar ACS 5-year housing measures. They are descriptive: not a rating, a forecast or a recommendation, and a segment number carries no rank.",
    "Features exclude protected characteristics and proxies for them (no race, ethnicity, sex, familial status or disability).",
    "Geographies with any feature less reliable than CV 30% did not shape the groups; they are assigned to the nearest group and flagged.",
    "Peers are the nearest markets on the standardized features, whatever their segment.",
    "robustness: the share of 200 redraws of every market's features within their ACS margins of error in which a peer "
    "stays among the nearest; low values mean the comparison may be survey noise. Feature errors are treated as independent.",
]


def structure(sil: float) -> str:
    """Kaufman and Rousseeuw's reading of the average silhouette width."""
    return "strong" if sil > 0.70 else "reasonable" if sil > 0.50 else "weak" if sil > 0.25 else "no_substantial_structure"


STRUCTURE_TEXT = {
    "strong": "Groups are well separated.",
    "reasonable": "Groups are reasonably separated.",
    "weak": "Groups overlap: many markets sit near a boundary. Read segments as a coarse summary and use peers for comparison.",
    "no_substantial_structure": "Markets form a continuum rather than distinct groups (silhouette 0.25 or less). Segments are a coarse partition only; use peers for comparison.",
}


def _run(snap, as_of) -> dict:
    p = snap.path / "segments_run.json"
    if not p.is_file():
        raise ApiError(404, "no_segments", f"snapshot {snap.snapshot_id} has no segments; run `uv run python -m backend.app.analytics.segments`")
    run = json.loads(p.read_text())
    if not run.get("release_id"):
        raise ApiError(404, "no_segments", "The snapshot has no ACS 5-year housing data. "
                       "Load an ACS 5-year release with `uv run python scripts/ingest.py --prefix acs5_2024`, "
                       "then rebuild the snapshot and rerun segmentation.")
    if not snap.has("segments"):
        raise ApiError(404, "no_segments", f"ACS release {run['release_id']} has too few comparable markets with complete, reliable data to fit segments.")
    if as_of and not run.get("available_from"):  # an unknown date never satisfies an as-of cutoff (methodology)
        raise ApiError(404, "no_data", f"segments use ACS release {run['release_id']}, whose availability date is unknown")
    if as_of and str(as_of) < run["available_from"]:
        raise ApiError(404, "no_data", f"segments use ACS release {run['release_id']}, available from {run['available_from']}")
    return run


@router.get("/segments")
def segments(snap: Snap, geo_type: SegGeo = "county", as_of: AsOf = None):
    run = _run(snap, as_of)
    s = run["geo_types"].get(geo_type)
    if not s or "k" not in s:
        raise ApiError(404, "no_segments", f"ACS release {run['release_id']} has too few comparable markets with complete, reliable data to fit {geo_type} segments.")
    pick = next(c for c in s["candidates"] if c["k"] == s["k"])
    st = structure(pick["silhouette"])
    data = {"geo_type": geo_type, "release_id": run["release_id"], "available_from": run["available_from"], "features": run["features"],
            "k": s["k"], "stable": s["stable"], "structure": st, "structure_text": STRUCTURE_TEXT[st], "candidates": s["candidates"],
            "n_fit": s["n_fit"], "n_assigned_low_reliability": s["n_assigned_low_reliability"],
            "n_without_segment": s["n_without_segment"], "segments": s["segments"], "segments_version": run["segments_version"]}
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(["acs"]), data=data, notes=NOTES)


@router.get("/geographies/{geo_type}/{geo_id}/segment")
def geography_segment(snap: Snap, geo_type: SegGeo, geo_id: str, as_of: AsOf = None,
                      peers: Annotated[int, Query(ge=1, le=50)] = 10, same_state: bool = False):
    run = _run(snap, as_of)
    geo_id = check_geo(geo_type, geo_id)
    cur = snap.cursor()
    zc = [f"z_{f}" for f, _ in FEATURES]
    me = rows(cur, f"SELECT s.*, g.name FROM segments s LEFT JOIN geographies g USING (geo_type, geo_id, geo_vintage) "
                   f"WHERE s.geo_type = ? AND s.geo_id = ?", [geo_type, geo_id])
    if not me:
        raise ApiError(404, "no_segment", f"{geo_type} {geo_id} has no segment: a feature is missing in {run['release_id']}")
    m = me[0]
    dist = " + ".join(f"power(s.{c} - ?, 2)" for c in zc)
    state = " AND substr(s.geo_id, 1, 2) = ?" if same_state and geo_type == "county" else ""
    params = [m[c] for c in zc] + [geo_type, geo_id] + ([geo_id[:2]] if state else []) + [peers]
    near = rows(cur, f"""SELECT s.geo_id, s.geo_vintage, g.name, s.segment, s.fitted, sqrt({dist}) AS distance
                         FROM segments s LEFT JOIN geographies g USING (geo_type, geo_id, geo_vintage)
                         WHERE s.geo_type = ? AND s.geo_id <> ?{state} ORDER BY distance, s.geo_id LIMIT ?""", params)
    seg = next(x for x in run["geo_types"][geo_type]["segments"] if x["segment"] == m["segment"])
    rob = _robustness(cur, run, geo_type, geo_id, state and geo_id[:2], near)
    data = {"geo_type": geo_type, "geo_id": geo_id, "name": m["name"], "release_id": m["release_id"], "segment": m["segment"],
            "fitted": m["fitted"], "distance": m["distance"], "margin": m["margin"],
            "profile": {f: m[f"z_{f}"] for f, _ in FEATURES}, "segment_summary": seg, "peers": near, "peer_robustness": rob}
    notes = NOTES + ([] if m["fitted"] else ["This market has a feature less reliable than CV 30%; it was assigned to the nearest group, not used to form it."])
    return Envelope(snapshot_id=snap.snapshot_id, available_as_of=as_of, attribution=attributions(["acs"]), data=data, notes=notes)


def _robustness(cur, run: dict, geo_type: str, geo_id: str, state: str | None, near: list[dict]) -> dict | None:
    """Fill peers[i]["robustness"] in place; None for segment runs made before standard errors were stored (version 1)."""
    cols = {r[0] for r in cur.execute("DESCRIBE segments").fetchall()}
    if not near or f"se_{FEATURES[0][0]}" not in cols:
        for p in near:
            p["robustness"] = None
        return None
    zc = ", ".join(f"z_{f}" for f, _ in FEATURES)
    sc = ", ".join(f"se_{f}" for f, _ in FEATURES)
    where, params = "geo_type = ?", [geo_type]
    if state:
        where += " AND (substr(geo_id, 1, 2) = ? OR geo_id = ?)"
        params += [state, geo_id]
    pool = cur.execute(f"SELECT geo_id, {zc}, {sc} FROM segments WHERE {where} ORDER BY geo_id", params).fetchall()
    ids = [r[0] for r in pool]
    k = len(FEATURES)
    arr = np.array([r[1:] for r in pool], dtype=float)
    Z, SEz = arr[:, :k], arr[:, k:]
    st = run["geo_types"][geo_type]["standardization"]
    mu, sd = np.array(st["mean"]), np.array(st["sd"])
    clip = ((np.array(st["winsor"][0]) - mu) / sd, (np.array(st["winsor"][1]) - mu) / sd)
    pos = {g: i for i, g in enumerate(ids)}
    seed = SEED ^ int(hashlib.sha256(f"{geo_type}:{geo_id}".encode()).hexdigest()[:8], 16)  # reproducible per market
    share = peer_robustness(pos[geo_id], Z, SEz, [pos[p["geo_id"]] for p in near], clip, seed=seed)
    for p, v in zip(near, share):
        p["robustness"] = round(float(v), 3)
    return {"draws": PEER_DRAWS, "mean": round(float(share.mean()), 3), "pool": len(ids),
            "method": "independent normal redraws within ACS margins of error, nearest set recomputed each time"}
