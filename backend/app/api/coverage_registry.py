"""Nationwide coverage registry (additive): GET /api/v1/coverage/registry and /api/v1/coverage/sources.

The registry is measured at build time (pipelines/coverage.py); the source register (configs/source_registry.yaml)
says what each source is, how it may be used and what blocks it. Four things are kept apart on purpose:
geographic support (a type the engine can key), data availability (areas with a value), statistical reliability
(CV grades) and usability (category, credentials, terms). No series is reported as complete unless its latest
release has a value for every area in its universe.
"""
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import APIRouter, Query

from backend.app.api.v1 import ApiError, Snap, rows
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1/coverage", tags=["metadata"])
REGISTER = Path(__file__).resolve().parents[3] / "configs" / "source_registry.yaml"
Code = Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,64}$")]


def _sources() -> dict:
    return yaml.safe_load(REGISTER.read_text())["sources"]


@router.get("/sources")
def sources(category: Annotated[str | None, Query(pattern=r"^[A-E]$")] = None, status: Code = None):
    """Every source considered, with category A-E, status, credentials and terms as read (to_verify where not read)."""
    out = [{"source_id": k, **v} for k, v in _sources().items()
           if (category is None or str(v.get("category", "")).startswith(category)) and (status is None or v.get("status") == status)]
    return {"data": out, "notes": ["Category A-E: A no credentials, B free credential, C authorization, D commercial licence, E unsuitable.",
                                   "Public availability is not commercial authorization."]}


@router.get("/registry")
def registry(snap: Snap, source: Code = None, metric: Code = None, geo_type: Code = None, product: Code = None):
    """Measured coverage per source, metric, geography type and vintage, with the source's usage terms."""
    if not snap.has("coverage_registry"):
        raise ApiError(409, "registry_not_built", "this snapshot was built before the coverage registry (transform version 6+)")
    where, params = ["1=1"], []
    for col, v in (("source_id", source), ("metric_code", metric), ("geo_type", geo_type), ("product", product)):
        if v:
            where.append(f"{col} = ?")
            params.append(v)
    data = rows(snap.cursor(), f"SELECT * FROM coverage_registry WHERE {' AND '.join(where)} ORDER BY source_id, metric_code, geo_type, geo_vintage, product", params)
    reg = _sources()
    for r in data:
        s = reg.get(r["source_id"], {})
        r["complete"] = bool(r["universe"]) and r["latest_with_value"] == r["universe"]
        r["usage"] = {k: s.get(k) for k in ("category", "credentials", "commercial_use", "redistribution", "status")}
    return Envelope(snapshot_id=snap.snapshot_id, data=data, notes=[
        "universe = areas of the type and vintage in the build's geography lists; coverage_share = latest_with_value / universe.",
        "latest_unreliable counts latest values with CV over 30%; availability is not reliability.",
        "states_50_dc counts the 50 states and DC with at least one value; Puerto Rico is reported separately."])
