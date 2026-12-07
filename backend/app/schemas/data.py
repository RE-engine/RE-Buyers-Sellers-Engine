"""Shared data contracts (plan: Proposed file structure and shared contracts)."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


GeographyType = Literal[
    "nation", "region", "census_division", "state", "county", "metro", "metro_division", "tract", "place", "zcta", "block_group",
    "school_district_unified", "school_district_elementary", "school_district_secondary",
]


class GeographyKey(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str  # string GEOID; leading zeros are significant
    type: GeographyType
    vintage: str


class ReleaseManifest(BaseModel):
    model_config = ConfigDict(frozen=True)
    source_id: str
    release_id: str
    source_url: str
    sha256: str
    retrieved_at: datetime
    published_at: date | None = None  # None = publication time unknown; never satisfies an as-of cutoff
    availability_status: Literal["available", "unavailable", "unknown"]
    schema_version: str
    artifact_path: str  # relative to the data root
    terms_url: str | None = None
    bytes: int
    last_modified: datetime | None = None  # server Last-Modified of the retrieved bytes
    publication_evidence: str | None = None  # URL or citation supporting published_at
    attributes: dict[str, str | int | bool | None] = {}  # catalog metadata the transforms rely on


class Observation(BaseModel):
    geography: GeographyKey
    metric_code: str
    period_start: date
    period_end: date
    value: float | None  # None is missing, never zero; see missing_reason
    unit: str
    margin_of_error: float | None = None
    source_id: str
    release_id: str
    published_at: date | None = None
    retrieved_at: datetime
    observation_type: Literal["observed", "survey", "derived", "forecast", "unavailable"]
    quality_flags: list[str] = []
    missing_reason: str | None = None


class QueryContext(BaseModel):
    snapshot_id: str
    available_as_of: date | None = None
