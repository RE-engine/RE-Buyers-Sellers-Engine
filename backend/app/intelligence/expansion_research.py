"""Corporate expansion offline research pipeline & matched-control event study (Section E).

Strictly preserves owner-approval API gates (`403 owner_approval_pending` on production `/intelligence/expansion/*`).
Supports all 10 economic event categories, article deduplication, entity normalization, multi-source corroboration,
cancellation tracking, commuting-flow spillovers, feature linkage, and matched-control event studies.
Never assumes announcements cause housing appreciation.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlparse, urlunparse

import numpy as np

from backend.app.intelligence.expansion import event_study

EXPANSION_EVENT_TYPES = (
    "hq_relocation",
    "domestic_expansion",
    "fdi_expansion",
    "manufacturing",
    "data_center",
    "research_facility",
    "job_creation",
    "layoff_closure",
    "infrastructure",
    "university_hospital",
)

LIFECYCLE_STAGES = ("announced", "permitting", "under_construction", "operational", "delayed", "cancelled")

_CORP_SUFFIX_RE = re.compile(r"\b(inc|incorporated|corp|corporation|llc|ltd|limited|co|company|plc|gmbh|sa|ag|lp)\b\.?", re.I)

_CLASSIFY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("layoff_closure", ("layoff", "closure", "shut down", "warn notice", "workforce reduction", "plant closing")),
    ("hq_relocation", ("headquarters", "hq relocation", "corporate campus")),
    ("data_center", ("data center", "hyperscale", "server farm", "ai cluster")),
    ("manufacturing", ("manufacturing", "semiconductor", "fab", "gigafactory", "battery plant", "assembly plant")),
    ("research_facility", ("r&d", "research center", "research facility", "laboratory", "biotech lab")),
    ("university_hospital", ("university", "hospital", "medical center", "teaching clinic")),
    ("infrastructure", ("airport", "transit", "rail", "bridge", "port expansion", "highway", "grid upgrade")),
    ("fdi_expansion", ("foreign direct investment", "fdi", "uk-based", "japan-based", "korea-based", "german-based")),
    ("job_creation", ("jobs", "hiring", "payroll expansion", "workforce")),
)


def normalize_company_name(name: str, aliases: dict[str, str] | None = None) -> str:
    """Resolve corporate entity suffixes and known parent/subsidiary aliases cleanly."""
    clean = re.sub(r"[^\w\s&'-]", " ", (name or "").strip())
    clean = _CORP_SUFFIX_RE.sub("", clean)
    clean = re.sub(r"\s+", " ", clean).strip().lower()
    if aliases and clean in aliases:
        return aliases[clean]
    return clean


def canonicalize_url(url: str) -> str:
    p = urlparse((url or "").strip())
    clean_query = "&".join(kv for kv in p.query.split("&") if kv and not kv.lower().startswith(("utm_", "fbclid", "gclid")))
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", clean_query, ""))


def _shingles(text: str, k: int = 3) -> set[str]:
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())
    if len(toks) < k:
        return set(toks)
    return {" ".join(toks[i : i + k]) for i in range(len(toks) - k + 1)}


def deduplicate_articles(articles: list[dict[str, Any]], similarity_threshold: float = 0.65) -> tuple[list[dict[str, Any]], int]:
    """Deduplicate authorized news/filing items by canonical URL and 3-gram Jaccard text overlap."""
    kept: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    kept_shingles: list[set[str]] = []
    dropped = 0
    for art in articles:
        url = canonicalize_url(art.get("url", ""))
        if url and url in seen_urls:
            dropped += 1
            continue
        sh = _shingles(f"{art.get('title', '')} {art.get('body', '')}")
        if sh and any((len(sh & prev) / max(1, len(sh | prev))) >= similarity_threshold for prev in kept_shingles):
            dropped += 1
            continue
        if url:
            seen_urls.add(url)
        kept_shingles.append(sh)
        kept.append({**art, "canonical_url": url, "text_hash": hashlib.sha256(art.get("body", "").encode()).hexdigest()[:16]})
    return kept, dropped


def classify_event_type(text: str, domestic_us_hq: bool = True) -> str:
    low = (text or "").lower()
    for etype, kws in _CLASSIFY_KEYWORDS:
        if any(k in low for k in kws):
            return etype
    return "domestic_expansion" if domestic_us_hq else "fdi_expansion"


def corroboration_score(sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Score evidentiary strength across regulatory filings, state incentives, and independent media."""
    tiers = {"sec_edgar": 3.0, "warn_act": 3.0, "state_incentive_filing": 2.5, "municipal_permit": 2.0, "company_press": 1.0, "trade_press": 1.0}
    distinct_publishers = {s.get("publisher", "").strip().lower() for s in sources if s.get("publisher")}
    weight = sum(tiers.get(s.get("source_kind", ""), 0.5) for s in sources)
    has_regulatory = any(s.get("source_kind") in ("sec_edgar", "warn_act", "state_incentive_filing", "municipal_permit") for s in sources)
    grade = "regulatory_corroborated" if has_regulatory and len(distinct_publishers) >= 2 else ("corroborated" if len(distinct_publishers) >= 2 else "single_source_unverified")
    return {"grade": grade, "distinct_sources": len(distinct_publishers), "evidence_weight": round(weight, 2), "has_regulatory": has_regulatory}


@dataclass(frozen=True)
class ExtractedEventRecord:
    event_id: str
    company_canonical: str
    event_type: str
    county_fips: str
    metro_cbsa: str | None
    announced_on: date
    expected_operational_on: date | None
    status: str
    announced_jobs: int | None
    investment_usd: float | None
    corroboration: str
    realization_discount: float  # 0.0 if cancelled, higher as lifecycle matures
    warnings: list[str] = field(default_factory=list)


def extract_structured_event(raw: dict[str, Any], county_to_metro: dict[str, str], aliases: dict[str, str] | None = None) -> ExtractedEventRecord:
    text = f"{raw.get('title', '')} {raw.get('summary', '')}"
    etype = raw.get("event_type") if raw.get("event_type") in EXPANSION_EVENT_TYPES else classify_event_type(text, raw.get("domestic_us_hq", True))
    status = raw.get("status", "announced")
    if status not in LIFECYCLE_STAGES:
        raise ValueError(f"Unknown expansion status {status!r}")
    discount = {"announced": 0.45, "permitting": 0.65, "under_construction": 0.85, "operational": 1.0, "delayed": 0.35, "cancelled": 0.0}[status]
    corr = corroboration_score(raw.get("sources") or [])
    county = str(raw["county_fips"]).zfill(5)
    warnings = []
    if corr["grade"] == "single_source_unverified":
        warnings.append("uncorroborated_announced_figures")
    if raw.get("announced_jobs") is not None and status in ("announced", "delayed"):
        warnings.append("announced_jobs_not_realized_headcount")
    return ExtractedEventRecord(
        event_id=str(raw["event_id"]),
        company_canonical=normalize_company_name(raw.get("company", ""), aliases),
        event_type=etype,
        county_fips=county,
        metro_cbsa=county_to_metro.get(county),
        announced_on=date.fromisoformat(str(raw["announced_on"])[:10]),
        expected_operational_on=date.fromisoformat(str(raw["expected_operational_on"])[:10]) if raw.get("expected_operational_on") else None,
        status=status,
        announced_jobs=raw.get("announced_jobs"),
        investment_usd=raw.get("investment_usd"),
        corroboration=corr["grade"],
        realization_discount=discount,
        warnings=warnings,
    )


def estimate_commuting_spillovers(
    events: list[ExtractedEventRecord],
    commuting_weights: dict[str, dict[str, float]],
    county_employment: dict[str, float],
) -> dict[str, dict[str, float]]:
    """Distribute effective (discount-weighted) employment shock across focal and LODES commuting counties."""
    shock: dict[str, dict[str, float]] = {}
    for ev in events:
        if not ev.announced_jobs or ev.realization_discount <= 0:
            continue
        sign = -1.0 if ev.event_type == "layoff_closure" else 1.0
        eff_jobs = sign * ev.announced_jobs * ev.realization_discount
        neighbors = commuting_weights.get(ev.county_fips) or {ev.county_fips: 1.0}
        total_w = sum(neighbors.values()) or 1.0
        for dest, w in neighbors.items():
            allocated = eff_jobs * (w / total_w)
            emp = county_employment.get(dest)
            pct = (100.0 * allocated / emp) if emp and emp > 0 else 0.0
            slot = shock.setdefault(dest, {"effective_jobs": 0.0, "employment_share_pct": 0.0, "events": 0.0})
            slot["effective_jobs"] = round(slot["effective_jobs"] + allocated, 2)
            slot["employment_share_pct"] = round(slot["employment_share_pct"] + pct, 4)
            slot["events"] += 1
    return shock


def multi_outcome_event_study(
    outcomes_panels: dict[str, dict[str, np.ndarray]],
    events: list[tuple[str, int]],
    pre: int = 4,
    post: int = 8,
    min_events: int = 10,
) -> dict[str, Any]:
    """Run matched-control event study across HPI, rents, employment, migration, construction, and sales."""
    results = {}
    for outcome_name, panel in outcomes_panels.items():
        res = event_study(panel, events, pre=pre, post=post, n_controls=10, placebo_draws=199, min_events=min_events)
        results[outcome_name] = {
            "n_events": res.n_events,
            "mean_abnormal_log_change": res.mean_abnormal,
            "randomization_p_value": res.p_value,
            "mean_pre_trend_gap": res.mean_pre_gap,
            "warnings": res.warnings,
            "causal_claim": False,
        }
    return {"outcomes": results, "note": "Descriptive matched association only; announcements never imply causal housing appreciation."}
