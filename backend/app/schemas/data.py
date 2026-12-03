"""Public contracts: missing data and synthetic status are never implicit."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.schemas.metrics import METRICS, MetricCode, Unit


class GeographyKey(BaseModel):
    id: str = Field(pattern=r"^[0-9]{5}$")
    type: Literal["county"] = "county"
    vintage: str


class Observation(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    geography: GeographyKey
    name: str
    metric_code: MetricCode
    value: float | None = Field(ge=0)
    unit: Unit
    margin_of_error: float | None = Field(default=None, ge=0)
    period_start: date
    period_end: date
    source_id: str = "census_acs5"
    release_id: str
    published_at: date | None = None
    retrieved_at: datetime
    observation_type: Literal["survey", "administrative"] = "survey"
    quality_flags: list[str]
    missing_reason: str | None = None
    synthetic: bool

    @model_validator(mode="after")
    def consistent(self):
        if self.unit != METRICS[self.metric_code].unit:
            raise ValueError("Metric and unit disagree")
        if self.period_start > self.period_end:
            raise ValueError("Period starts after its end")
        if (self.value is None) != (self.missing_reason is not None):
            raise ValueError("Missing values require a reason; present values must not have one")
        return self


class ReleaseManifest(BaseModel):
    source_id: str = "census_acs5"
    release_id: str
    source_url: str
    sha256: str
    retrieved_at: datetime
    published_at: date | None = None
    availability_status: str = "publication_date_unverified"
    schema_version: str = "acs5-county-v2"
    artifact_path: str
    terms_url: str | None = None
    parquet_sha256: str | None = None
    direction: Literal["inflow", "outflow"] | None = None
    synthetic: bool
