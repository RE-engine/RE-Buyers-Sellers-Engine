"""Contracts for the international corporate expansion module (docs/specs/international-corporate-expansion.md).

Events describe organizations and places, never individuals. No event source is approved yet, so nothing in the
product ingests or serves events; these contracts and the analysis harness are tested with synthetic fixtures only.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

EventType = Literal["new_facility", "expansion", "headquarters_relocation", "regional_office", "acquisition", "closure"]
EventStatus = Literal["reported", "corroborated", "confirmed", "operational", "cancelled", "withdrawn"]

# Allowed status changes. Terminal states have no exits; a correction is a new event that supersedes the old one.
TRANSITIONS: dict[str, set[str]] = {
    "reported": {"corroborated", "confirmed", "cancelled", "withdrawn"},
    "corroborated": {"confirmed", "cancelled", "withdrawn"},
    "confirmed": {"operational", "cancelled"},
    "operational": set(),
    "cancelled": set(),
    "withdrawn": set(),
}


class EventEvidence(BaseModel):
    source_type: Literal["regulatory_filing", "government_release", "company_release", "news_report", "other"]
    url: HttpUrl
    published_on: date
    retrieved_on: date


class ExpansionEvent(BaseModel):
    event_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,63}$")
    organization: str = Field(min_length=2, max_length=200)
    headquarters_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")  # ISO 3166-1 alpha-2
    event_type: EventType
    announced_on: date
    expected_start: date | None = None
    jobs_announced: int | None = Field(default=None, ge=0)
    investment_usd: float | None = Field(default=None, ge=0)
    county: str | None = Field(default=None, pattern=r"^\d{5}$")
    metro: str | None = Field(default=None, pattern=r"^\d{5}$")
    status: EventStatus = "reported"
    status_history: list[tuple[EventStatus, date]] = []
    evidence: list[EventEvidence] = Field(min_length=1)
    supersedes: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if not (self.county or self.metro):
            raise ValueError("an event needs a county or metro location")
        if self.expected_start and self.expected_start < self.announced_on:
            raise ValueError("expected_start precedes the announcement")
        if self.status == "corroborated" and len({e.url.host for e in self.evidence}) < 2:
            raise ValueError("corroborated requires evidence from at least two independent hosts")
        if self.status in ("confirmed", "operational") and not any(
                e.source_type in ("regulatory_filing", "government_release", "company_release") for e in self.evidence):
            raise ValueError(f"{self.status} requires a primary source (filing, government or company release)")
        return self

    @property
    def international(self) -> bool:
        return self.headquarters_country is not None and self.headquarters_country != "US"
