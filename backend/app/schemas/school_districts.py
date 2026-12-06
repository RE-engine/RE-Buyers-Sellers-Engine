"""Contracts for the school district intelligence module (docs/specs/school-district-migration.md).

Covers boundary comparability, district-to-market geographic crosswalks, NCES enrollment integration,
proposed institutional/military population flags, and statistically defensible within-market housing
differential analysis. School performance/outcome metrics remain deferred pending owner approval (D3).
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

DistrictGeoType = Literal[
    "school_district_unified",
    "school_district_elementary",
    "school_district_secondary",
]

ComparabilityStatus = Literal[
    "unchanged",
    "minor_adjustment",
    "boundary_changed",
    "split",
    "merged",
    "created",
    "retired",
]


class DistrictBoundaryRelation(BaseModel):
    geo_id: str = Field(pattern=r"^\d{7}$")
    geo_type: DistrictGeoType = "school_district_unified"
    from_vintage: str
    to_vintage: str
    status: ComparabilityStatus
    comparable: bool
    area_change_pct: float | None = None
    reason: str | None = None


class DistrictMarketLink(BaseModel):
    geo_id: str = Field(pattern=r"^\d{7}$")
    geo_type: DistrictGeoType
    district_name: str
    market_type: Literal["county", "metro"]
    market_id: str = Field(pattern=r"^\d{5}$")
    market_name: str | None = None
    overlap_land_sqmi: float = Field(ge=0)
    district_land_share: float = Field(ge=0, le=1.0001)
    market_land_share: float = Field(ge=0, le=1.0001)
    population_weight: float | None = Field(default=None, ge=0, le=1.0001)
    weight_basis: Literal["land_area", "population", "housing_units"] = "land_area"
    geo_vintage: str


class InstitutionalPopulationFlag(BaseModel):
    geo_id: str = Field(pattern=r"^\d{7}$")
    armed_forces_share_pct: float | None = None
    armed_forces_moe_pct: float | None = None
    group_quarters_share_pct: float | None = None
    group_quarters_moe_pct: float | None = None
    threshold_pct: float = 10.0
    flagged: bool = False
    reasons: list[str] = []
    policy_status: Literal["proposed_pending_owner_decision"] = "proposed_pending_owner_decision"


class DistrictEnrollmentRecord(BaseModel):
    geo_id: str = Field(pattern=r"^\d{7}$")
    school_year: str  # e.g. "2023-2024"
    fall_year: int
    total_enrollment: int | None = Field(default=None, ge=0)
    pk_5_enrollment: int | None = Field(default=None, ge=0)
    grades_6_8_enrollment: int | None = Field(default=None, ge=0)
    grades_9_12_enrollment: int | None = Field(default=None, ge=0)
    missing_reason: str | None = None
    quality_flags: list[str] = []
    source_release: str
    available_from: date | None = None
