"""Contracts for the corporate expansion intelligence module (docs/specs/international-corporate-expansion.md).

Events describe organizations and places, never individuals. Every numeric jobs/investment figure reflects
company- or government-announced estimates (unverified unless independently audited) and stays labeled research-only
until owner decisions D1-D5 are approved.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

EventType = Literal["new_facility", "expansion", "headquarters_relocation", "regional_office", "acquisition", "closure"]
EventStatus = Literal[
    "reported",
    "corroborated",
    "confirmed",
    "under_construction",
    "delayed",
    "operational",
    "cancelled",
    "withdrawn",
]

# Allowed status changes. Terminal states have no exits; a correction is a new event that supersedes the old one.
TRANSITIONS: dict[str, set[str]] = {
    "reported": {"corroborated", "confirmed", "delayed", "cancelled", "withdrawn"},
    "corroborated": {"confirmed", "delayed", "cancelled", "withdrawn"},
    "confirmed": {"under_construction", "operational", "delayed", "cancelled"},
    "under_construction": {"operational", "delayed", "cancelled"},
    "delayed": {"confirmed", "under_construction", "operational", "cancelled", "withdrawn"},
    "operational": set(),
    "cancelled": set(),
    "withdrawn": set(),
}


class EventEvidence(BaseModel):
    source_type: Literal["regulatory_filing", "government_release", "company_release", "news_report", "other"]
    url: HttpUrl
    published_on: date
    retrieved_on: date
    publisher_name: str | None = Field(default=None, max_length=160)
    url_granularity: Literal["primary_article", "official_project_page", "news_index", "unknown"] = "unknown"
    accessibility_status: Literal[
        "accessible", "bot_blocked_or_403", "paywall_or_auth", "not_found", "timeout_or_error", "unchecked"
    ] = "unchecked"
    http_status: int | None = Field(default=None, ge=100, le=599)
    verified_on: date | None = None


class ExpansionEvent(BaseModel):
    event_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,63}$")
    organization: str = Field(min_length=2, max_length=200)
    headquarters_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")  # ISO 3166-1 alpha-2
    event_type: EventType
    sector: str | None = Field(default=None, max_length=80)
    announced_on: date
    date_precision: Literal["day", "month"] = "day"
    expected_start: date | None = None
    construction_started_on: date | None = None
    opened_on: date | None = None
    operational_on: date | None = None
    delayed_on: date | None = None
    revised_on: date | None = None
    cancelled_on: date | None = None
    delay_reason: str | None = Field(default=None, max_length=240)
    revision_notes: str | None = Field(default=None, max_length=320)
    jobs_announced: int | None = Field(default=None, ge=0)
    investment_usd: float | None = Field(default=None, ge=0)
    initial_jobs_announced: int | None = Field(default=None, ge=0)
    initial_investment_usd: float | None = Field(default=None, ge=0)
    state: str | None = Field(default=None, pattern=r"^\d{2}$")
    county: str | None = Field(default=None, pattern=r"^\d{5}$")
    metro: str | None = Field(default=None, pattern=r"^\d{5}$")
    municipality: str | None = Field(default=None, max_length=120)
    status: EventStatus = "reported"
    status_history: list[tuple[EventStatus, date]] = []
    verification_status: Literal["primary_verified", "secondary_verified", "partially_verified", "unverified"] = "unverified"
    verified_on: date | None = None
    # verification_status grades the cited sources as checked by an automated/agent pass (page reachable, text
    # corroborates the announcement). Only an independent analyst review moves analyst_review off "pending"; the D5
    # threshold (40 verified events) counts analyst-confirmed events only.
    analyst_review: Literal["pending", "confirmed", "corrected", "rejected"] = "pending"
    analyst_reviewed_on: date | None = None
    analyst_reviewer: str | None = Field(default=None, max_length=80)
    jobs_realized: int | None = Field(default=None, ge=0)
    investment_realized_usd: int | None = Field(default=None, ge=0)
    realized_as_of: date | None = None
    realized_source: str | None = Field(default=None, max_length=200)
    evidence: list[EventEvidence] = Field(min_length=1)
    supersedes: str | None = None
    project_notes: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def _check(self):
        if not (self.county or self.metro):
            raise ValueError("an event needs a county or metro location")
        if self.state and self.county and not self.county.startswith(self.state):
            raise ValueError(f"county {self.county} does not match state {self.state}")
        if self.expected_start and self.expected_start < self.announced_on:
            raise ValueError("expected_start precedes the announcement")
        for label, dt in (
            ("construction_started_on", self.construction_started_on),
            ("opened_on", self.opened_on),
            ("operational_on", self.operational_on),
            ("delayed_on", self.delayed_on),
            ("revised_on", self.revised_on),
            ("cancelled_on", self.cancelled_on),
        ):
            if dt and dt < self.announced_on:
                raise ValueError(f"{label} precedes the announcement")
        if self.construction_started_on and self.opened_on and self.opened_on < self.construction_started_on:
            raise ValueError("opened_on precedes construction_started_on")
        if self.construction_started_on and self.operational_on and self.operational_on < self.construction_started_on:
            raise ValueError("operational_on precedes construction_started_on")
        if self.status == "corroborated" and len({e.url.host for e in self.evidence}) < 2:
            raise ValueError("corroborated requires evidence from at least two independent hosts")
        if self.status in ("confirmed", "under_construction", "operational") and not any(
                e.source_type in ("regulatory_filing", "government_release", "company_release") for e in self.evidence):
            raise ValueError(f"{self.status} requires a primary source (filing, government or company release)")
        return self

    @property
    def international(self) -> bool:
        return self.headquarters_country is not None and self.headquarters_country != "US"

    @property
    def jobs_label(self) -> str:
        return "company_announced_unverified"
