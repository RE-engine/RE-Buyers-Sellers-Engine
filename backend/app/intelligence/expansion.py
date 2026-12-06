"""International corporate expansion: status lifecycle, geography mapping and an event-study harness.

The event study measures how an aggregate outcome (e.g. FHFA HPI, PEP population) moved after announcements
relative to matched geographies that had no event. It is descriptive: firms choose places for reasons that also
move housing markets, so an abnormal change is an association, never an effect estimate.
"""
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from backend.app.schemas.intelligence import TRANSITIONS, ExpansionEvent


class TransitionError(ValueError):
    pass


def transition(event: ExpansionEvent, new_status: str, on: date) -> ExpansionEvent:
    if new_status not in TRANSITIONS[event.status]:
        raise TransitionError(f"{event.event_id}: {event.status} -> {new_status} is not allowed")
    last = event.status_history[-1][1] if event.status_history else event.announced_on
    if on < last:
        raise TransitionError(f"{event.event_id}: status date {on} precedes {last}")
    data = event.model_dump()
    data["status_history"] = [*event.status_history, (new_status, on)]
    data["status"] = new_status
    return ExpansionEvent.model_validate(data)  # re-validates evidence rules for the new status


def map_geographies(event: ExpansionEvent, metro_members: dict[str, set[str]]) -> list[tuple[str, str, str]]:
    """Geography keys (type, id, vintage) an event belongs to. Counties map to their 2023 metro, if any."""
    keys = []
    if event.county:
        keys.append(("county", event.county, "census"))
        metros = [m for m, counties in metro_members.items() if event.county in counties]
        if event.metro and event.metro not in metros:
            raise ValueError(f"{event.event_id}: county {event.county} is not in metro {event.metro}")
        keys += [("metro", m, "cbsa2023") for m in metros]
    elif event.metro:
        if event.metro not in metro_members:
            raise ValueError(f"{event.event_id}: unknown metro {event.metro}")
        keys.append(("metro", event.metro, "cbsa2023"))
    return keys


@dataclass
class EventStudyResult:
    n_events: int
    mean_abnormal: float | None  # mean (treated post change - matched control post change), log points
    p_value: float | None  # two-sided randomization p-value from placebo events drawn among controls
    mean_pre_gap: float | None  # treated minus control pre-period change (matching diagnostic; should be near 0)
    per_event: list[dict] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def event_study(panel: dict[str, np.ndarray], events: list[tuple[str, int]], pre: int, post: int,
                n_controls: int = 10, placebo_draws: int = 999, seed: int = 0, min_events: int = 20) -> EventStudyResult:
    """panel: geography -> log outcome by period index (NaN = missing). events: (geography, t0) with t0 the first
    period after the announcement became public. Controls are geographies without any event within the window,
    matched on pre-period change only, so post-period outcomes never influence who is a control."""
    treated_at: dict[str, list[int]] = {}
    for g, t0 in events:
        treated_at.setdefault(g, []).append(t0)
    res = EventStudyResult(0, None, None, None)
    abnormal, pre_gap, rng = [], [], np.random.default_rng(seed)
    placebo_pool: list[np.ndarray] = []
    for g, t0 in events:
        y = panel.get(g)
        base = t0 - 1
        if y is None or base - pre < 0 or base + post >= len(y) or not np.isfinite(y[[base - pre, base, base + post]]).all():
            res.excluded.append({"geo": g, "t0": t0, "reason": "incomplete_window"})
            continue
        cands = []
        for c, yc in panel.items():
            if c == g or any(abs(t - t0) <= pre + post for t in treated_at.get(c, [])):
                continue
            if base + post < len(yc) and np.isfinite(yc[[base - pre, base, base + post]]).all():
                cands.append((abs((yc[base] - yc[base - pre]) - (y[base] - y[base - pre])), c))
        if len(cands) < n_controls:
            res.excluded.append({"geo": g, "t0": t0, "reason": "too_few_controls"})
            continue
        controls = [c for _, c in sorted(cands)[:n_controls]]
        cpost = np.array([panel[c][base + post] - panel[c][base] for c in controls])
        cpre = np.array([panel[c][base] - panel[c][base - pre] for c in controls])
        ab = (y[base + post] - y[base]) - cpost.mean()
        abnormal.append(ab)
        pre_gap.append((y[base] - y[base - pre]) - cpre.mean())
        res.per_event.append({"geo": g, "t0": t0, "abnormal": float(ab), "controls": controls})
        # Placebo: each control treated as if it had the event, against the remaining controls.
        placebo_pool.append(np.array([cpost[i] - np.delete(cpost, i).mean() for i in range(len(cpost))]))
    res.n_events = len(abnormal)
    if not abnormal:
        res.warnings.append("no events with a complete window and enough controls")
        return res
    res.mean_abnormal = float(np.mean(abnormal))
    res.mean_pre_gap = float(np.mean(pre_gap))
    draws = np.array([np.mean([rng.choice(p) for p in placebo_pool]) for _ in range(placebo_draws)])
    res.p_value = float((1 + (np.abs(draws) >= abs(res.mean_abnormal)).sum()) / (placebo_draws + 1))
    if res.n_events < min_events:
        res.warnings.append(f"only {res.n_events} events: underpowered, do not interpret")
    res.warnings.append("association only: event locations are chosen, not randomly assigned")
    return res
