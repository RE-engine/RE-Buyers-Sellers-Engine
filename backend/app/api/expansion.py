"""Corporate expansion intelligence API (research-only; owner decisions D1-D5 open).

Owner decision D5 (0004 P1) keeps event and event-study output research-only until the owner signs off. Every route
here therefore answers 403 owner_approval_pending unless the operator sets RE_RESEARCH_PREVIEW=1 for a local review.
"""
import os
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from backend.app.api.v1 import ApiError, AsOf, Limit, Offset, Snap, attributions, store
from backend.app.intelligence.expansion import (
    advanced_event_study,
    as_of_view,
    events_to_panel_inputs,
    summarize_events,
)
from backend.app.intelligence.power import PANELS, load_panel, simulate
from backend.app.schemas.api import Envelope, Page
from backend.app.schemas.intelligence import EventStatus, EventType, ExpansionEvent
from backend.app.services.store import Store
from pipelines.intelligence.expansion import load_curated_events


def research_gate() -> None:
    if os.environ.get("RE_RESEARCH_PREVIEW") != "1":
        raise ApiError(403, "owner_approval_pending",
                       "Corporate expansion output is research-only until the owner decides D1-D5 "
                       "(docs/decisions/0004-blocked-work-proposals.md, P1). Set RE_RESEARCH_PREVIEW=1 to review it locally.")


router = APIRouter(prefix="/api/v1/intelligence/expansion", tags=["intelligence-expansion"], dependencies=[Depends(research_gate)])

RESEARCH_NOTES = [
    "Research-only module: corporate expansion event ingestion and display await owner approvals D1-D5 (docs/decisions/0004-blocked-work-proposals.md).",
    "jobs_announced and investment_usd are company- or government-announced estimates (unverified), never realized or audited figures.",
    "Event-study outputs measure descriptive associations only: firms choose growing markets, so abnormal changes are not causal effects.",
    "The event register is an unreviewed draft: many evidence links point to a publisher's news index rather than the specific release (evidence_specific=false). Each event needs analyst verification before any result is relied on (D1).",
]

PANEL_SPECS = {
    "fhfa_metro_quarterly": ("fhfa_hpi_at_nsa", "metro", "quarterly", None, 4, 4, "quarters", [0, 0.01, 0.02, 0.05]),
    "fhfa_county_annual": ("fhfa_hpi_county_2000_base", "county", "", None, 2, 2, "years", [0, 0.01, 0.02, 0.05]),
    "pep_metro_v2019": ("pep_population", "metro", "", "pep_v2019", 2, 2, "years", [0, 0.0025, 0.005, 0.01]),
    "pep_metro_v2025": ("pep_population", "metro", "", "pep_v2025", 2, 2, "years", [0, 0.0025, 0.005, 0.01]),
}


def _load_events(store_obj: Store, snapshot_id: str | None = None) -> tuple[list[ExpansionEvent], dict, str]:
    sid = snapshot_id or store_obj.current()
    mm_path: Path | None = None
    if sid:
        try:
            snap = store_obj.get(sid)
            cand = snap.path / "metro_members.parquet"
            if cand.is_file():
                mm_path = cand
        except Exception:
            pass
    events, report = load_curated_events(metro_members_parquet=mm_path)
    return events, report, sid or "curated-register"


def _event_payload(ev: ExpansionEvent, metro_titles: dict[str, str]) -> dict:
    d = ev.model_dump(mode="json")
    d["international"] = ev.international
    d["jobs_label"] = ev.jobs_label
    d["metro_title"] = metro_titles.get(ev.metro) if ev.metro else None
    d["research_only"] = True
    d["evidence_specific"] = any(_specific(e.url, e.url_granularity) for e in ev.evidence)
    d["evidence_accessible"] = any(e.accessibility_status == "accessible" for e in ev.evidence)
    return d


INDEX_PAGES = {"", "home", "index", "news", "newsroom", "press", "press-releases", "news-releases", "media", "media-centre",
               "press-room", "pressroom", "news-and-events"}


def _specific(url: str, url_granularity: str | None = None) -> bool:
    """True when an evidence URL resolves to a direct release or official project page rather than a news index."""
    if url_granularity in ("primary_article", "official_project_page"):
        return True
    if url_granularity == "news_index":
        return False
    import re
    from urllib.parse import urlsplit
    u = urlsplit(str(url))
    path = u.path.strip("/")
    stem = re.sub(r"\.(html?|aspx?|php|pdf)$", "", path.rsplit("/", 1)[-1])
    if stem in INDEX_PAGES or not path:
        return bool(re.search(r"(^|&)(id|p|article|prid|aid)=\w+", u.query, re.I))
    return bool(
        re.search(r"\d{3,}", path)
        or re.search(r"[0-9a-f]{8,}", path, re.I)
        or path.lower().endswith(".pdf")
        or stem.count("-") >= 1
        or re.search(r"(^|&)(id|p|article|prid|aid)=\w+", u.query, re.I)
        or ("/" in path and stem not in INDEX_PAGES)
    )


def _filter_events(
    events: list[ExpansionEvent],
    international_only: bool,
    status: EventStatus | None,
    event_type: EventType | None,
    country: str | None,
    state: str | None,
    county: str | None,
    metro: str | None,
    q: str | None,
    as_of: date | None,
) -> list[ExpansionEvent]:
    out = []
    q_low = q.strip().lower() if q else None
    for ev in events:
        ev = as_of_view(ev, as_of)  # status, milestones, figures and evidence as known on as_of
        if ev is None:
            continue
        if international_only and not ev.international:
            continue
        if status and ev.status != status:
            continue
        if event_type and ev.event_type != event_type:
            continue
        if country and ev.headquarters_country != country:
            continue
        if state and ev.state != state:
            continue
        if county and ev.county != county:
            continue
        if metro and ev.metro != metro:
            continue
        if q_low and q_low not in ev.organization.lower() and q_low not in (ev.municipality or "").lower() and q_low not in (ev.sector or "").lower():
            continue
        out.append(ev)
    return out


@router.get("/events")
def list_events(
    store_obj: Annotated[Store, Depends(store)],
    snapshot_id: Annotated[str | None, Query(pattern=r"^snap-[0-9a-f]{16}$")] = None,
    international_only: bool = True,
    status: EventStatus | None = None,
    event_type: EventType | None = None,
    country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    state: Annotated[str | None, Query(pattern=r"^\d{2}$")] = None,
    county: Annotated[str | None, Query(pattern=r"^\d{5}$")] = None,
    metro: Annotated[str | None, Query(pattern=r"^\d{5}$")] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
    as_of: AsOf = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """List normalized, validated and deduplicated corporate expansion events."""
    events, report, sid = _load_events(store_obj, snapshot_id)
    filtered = _filter_events(events, international_only, status, event_type, country, state, county, metro, q, as_of)
    filtered.sort(key=lambda e: (e.announced_on, e.event_id), reverse=True)
    metro_titles = report.get("metro_titles", {})
    page_rows = [_event_payload(ev, metro_titles) for ev in filtered[offset : offset + limit]]
    return Envelope(
        snapshot_id=sid,
        available_as_of=as_of,
        data={"research_only": True, "events": page_rows, "pipeline": {k: report[k] for k in ("raw_count", "valid_count", "quarantined_count", "deduped_count")}},
        page=Page(limit=limit, offset=offset, total=len(filtered)),
        notes=RESEARCH_NOTES,
    )


@router.get("/events/{event_id}")
def get_event(
    store_obj: Annotated[Store, Depends(store)],
    event_id: str,
    snapshot_id: Annotated[str | None, Query(pattern=r"^snap-[0-9a-f]{16}$")] = None,
    as_of: AsOf = None,
):
    """Single event with full milestone timeline, revisions and primary-source attribution (as known on as_of)."""
    events, report, sid = _load_events(store_obj, snapshot_id)
    ev = next((as_of_view(e, as_of) for e in events if e.event_id == event_id), None)
    if ev is None:
        raise ApiError(404, "event_not_found", f"expansion event {event_id!r} not found")
    return Envelope(
        snapshot_id=sid,
        available_as_of=as_of,
        data=_event_payload(ev, report.get("metro_titles", {})),
        notes=RESEARCH_NOTES,
    )


@router.get("/summary")
def summary(
    store_obj: Annotated[Store, Depends(store)],
    snapshot_id: Annotated[str | None, Query(pattern=r"^snap-[0-9a-f]{16}$")] = None,
    international_only: bool = False,
    as_of: AsOf = None,
):
    """Aggregate summary, lifecycle timing lags, pipeline validation diagnostics and owner gates."""
    events, report, sid = _load_events(store_obj, snapshot_id)
    subset = _filter_events(events, international_only, None, None, None, None, None, None, None, as_of)
    return Envelope(
        snapshot_id=sid,
        available_as_of=as_of,
        data={
            "research_only": True,
            "scope": "international" if international_only else "all",
            "summary": summarize_events(subset),
            "evidence_specific_events": sum(any(_specific(e.url, e.url_granularity) for e in ev.evidence) for ev in subset),
            "evidence_accessible_events": sum(
                any(e.accessibility_status == "accessible" for e in ev.evidence) for ev in subset
            ),
            "events_in_scope": len(subset),
            "pipeline_report": report,
            "owner_decisions_pending": {
                "D1": "Event source approval (curated register proposed)",
                "D2": "EDGAR User-Agent contact header (not used here)",
                "D3": "International-only vs domestic scope",
                "D4": "Display of unverified announced jobs and investment",
                "D5": "UI exposure (research-only until 40+ events and owner sign-off)",
            },
        },
        notes=RESEARCH_NOTES,
    )


def _geo_states_from_snap(snap, geo_type: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if geo_type == "county":
        for (gid,) in snap.cursor().execute("SELECT DISTINCT geo_id FROM geographies WHERE geo_type = 'county'").fetchall():
            out[gid] = gid[:2]
    elif geo_type == "metro" and snap.has("metro_members"):
        for cbsa, county in snap.cursor().execute("SELECT cbsa, county FROM metro_members WHERE central_outlying = 'Central'").fetchall():
            out.setdefault(cbsa, county[:2])
    return out


@router.get("/event-study")
def run_event_study(
    snap: Snap,
    store_obj: Annotated[Store, Depends(store)],
    panel_name: Literal["fhfa_metro_quarterly", "fhfa_county_annual", "pep_metro_v2019", "pep_metro_v2025"] = "fhfa_metro_quarterly",
    scope: Literal["international", "all"] = "international",
    anchor: Literal["announced_on", "operational_on", "construction_started_on"] = "announced_on",
    exclude_cancelled: bool = True,
    matching: Literal["pre_trend", "multi_pre_covariate"] = "multi_pre_covariate",
    exclude_same_state: bool = False,
    pre: Annotated[int | None, Query(ge=1, le=12)] = None,
    post: Annotated[int | None, Query(ge=1, le=12)] = None,
    n_controls: Annotated[int, Query(ge=2, le=30)] = 10,
    as_of: AsOf = None,
):
    """Run descriptive event-study over the snapshot's real outcome panels (association only; research-only)."""
    obs_path = snap.path / "observations.parquet"
    if not obs_path.is_file():
        raise ApiError(404, "no_observations", f"snapshot {snap.snapshot_id} has no observations.parquet")
    metric, geo_type, cat, rel_id, def_pre, def_post, unit, _ = PANEL_SPECS[panel_name]
    use_pre = pre or def_pre
    use_post = post or def_post
    since = "2000Q1" if cat == "quarterly" else None
    # Point in time: with as_of, outcomes are limited to values available by then, as well as the events.
    panel, periods = load_panel(obs_path, metric, geo_type, cat, rel_id, since=since, available_by=as_of)
    if not panel:
        raise ApiError(404, "no_panel_data", f"no {metric} observations for {geo_type} in snapshot {snap.snapshot_id}"
                       + (f" from a release available by {as_of}" if as_of else ""))

    events, _, _ = _load_events(store_obj, snap.snapshot_id)
    if as_of:
        # Status (for exclude_cancelled) and anchor dates as known on as_of: a later cancellation or a later
        # operational date is not used, and an anchor after as_of is missing.
        events = [v for e in events if (v := as_of_view(e, as_of)) is not None]
    mapped, map_excluded = events_to_panel_inputs(
        events, periods, geo_type=geo_type, anchor=anchor, scope=scope, exclude_cancelled=exclude_cancelled,
        min_gap_same_geo=use_pre + use_post,
    )
    # Include all non-study events (domestic, cancelled, overlapping, closures) in contamination control blocking.
    all_contamination, _ = events_to_panel_inputs(
        events, periods, geo_type=geo_type, anchor=anchor, scope="all", exclude_cancelled=False,
        min_gap_same_geo=0, include_closures=True,
    )
    geo_states = _geo_states_from_snap(snap, geo_type) if exclude_same_state else None
    study = advanced_event_study(
        panel,
        mapped,
        pre=use_pre,
        post=use_post,
        n_controls=n_controls,
        matching=matching,
        geo_states=geo_states,
        exclude_same_state=exclude_same_state,
        seed=20261205,
        contaminated_events=all_contamination,
    )
    study["excluded"] = map_excluded + study["excluded"]
    study["geo_not_in_panel_count"] = sum(1 for item in study["excluded"] if item.get("reason") == "geo_not_in_panel")
    study["panel_name"] = panel_name
    study["metric_code"] = metric
    study["geo_type"] = geo_type
    study["period_unit"] = unit
    study["panel_periods"] = [periods[0], periods[-1]] if periods else []
    study["panel_geographies"] = len(panel)
    study["scope"] = scope
    study["anchor"] = anchor
    study["exclude_cancelled"] = exclude_cancelled

    # Sensitivity check: include cancelled/withdrawn as intent-to-treat comparison when exclude_cancelled=True.
    if exclude_cancelled:
        mapped_all, _ = events_to_panel_inputs(
            events, periods, geo_type=geo_type, anchor=anchor, scope=scope, exclude_cancelled=False,
            min_gap_same_geo=use_pre + use_post,
        )
        itt = advanced_event_study(panel, mapped_all, pre=use_pre, post=use_post, n_controls=n_controls,
                                   matching=matching, geo_states=geo_states, exclude_same_state=exclude_same_state,
                                   placebo_draws=199, seed=20261205, contaminated_events=all_contamination)
        study["sensitivity_including_cancelled"] = {
            "n_events": itt["n_events"],
            "mean_abnormal_pct": itt["mean_abnormal_pct"],
            "p_value": itt["p_value"],
        }

    src = "fhfa_hpi" if metric.startswith("fhfa") else "population_estimates"
    return Envelope(
        snapshot_id=snap.snapshot_id,
        available_as_of=as_of,
        attribution=attributions([src]),
        data=study,
        notes=RESEARCH_NOTES,
    )


@router.get("/power")
def power_simulation(
    snap: Snap,
    panel_name: Literal["fhfa_metro_quarterly", "pep_metro_v2019"] = "fhfa_metro_quarterly",
    trials: Annotated[int, Query(ge=10, le=100)] = 30,
):
    """Run bounded power simulation on synthetic effects (simulation only, never empirical evidence)."""
    obs_path = snap.path / "observations.parquet"
    metric, geo_type, cat, rel_id, pre, post, unit, effects = PANELS[panel_name]
    panel, periods = load_panel(obs_path, metric, geo_type, cat, rel_id, since="2000Q1" if cat == "quarterly" else None)
    if not panel:
        raise ApiError(404, "no_panel_data", f"no {metric} observations for {geo_type} in snapshot {snap.snapshot_id}")
    grid = [10, 20, 40]
    rows = []
    for n in grid:
        try:
            rows.extend(simulate(panel, n, effects, pre, post, trials=trials, placebo_draws=99, seed=20261205))
        except ValueError:
            break
    return Envelope(
        snapshot_id=snap.snapshot_id,
        data={
            "kind": "simulation_synthetic_effects_only",
            "panel_name": panel_name,
            "metric_code": metric,
            "geographies": len(panel),
            "periods": [periods[0], periods[-1]] if periods else [],
            "pre": pre,
            "post": post,
            "unit": unit,
            "trials": trials,
            "results": rows,
        },
        notes=[
            "SIMULATION ONLY: random metros receive synthetic level shifts; none of this is empirical evidence about real companies or markets.",
        ],
    )
