"""API response contracts (/api/v1). Every metric value travels with snapshot, provenance and quality fields."""
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel):
    limit: int
    offset: int
    total: int


class ObservationOut(BaseModel):
    geo_type: str
    geo_id: str
    geo_vintage: str
    geo_name: str | None = None
    metric_code: str
    category: str
    period_label: str
    period_start: date
    period_end: date
    value: float | None
    moe: float | None
    unit: str
    observation_type: str
    missing_reason: str | None
    quality_flags: list[str]
    source_id: str
    release_id: str
    product: str
    published_at: date | None
    available_from: date | None
    first_available_from: date | None
    availability_basis: str | None = None  # see pipelines/common/observations.py BASIS_ORDER


class Envelope(BaseModel):
    snapshot_id: str
    available_as_of: date | None = None
    # Filled on as_of requests only: releases held in the snapshot that no as-of view can include, because their
    # availability date is unknown (for example FHFA and HMDA files served without a publication or Last-Modified date).
    excluded_undated_releases: list[dict] | None = None
    attribution: list[str] = []
    data: Any
    page: Page | None = None
    notes: list[str] = []


class HealthOut(BaseModel):
    status: str
    data_status: str
    current_snapshot: str | None
    built: bool
    detail: str | None = None
    checked_at: datetime
    snapshot_built_at: datetime | None = None
    latest_release_available: date | None = None
    latest_retrieved_at: datetime | None = None
    releases: int | None = None
