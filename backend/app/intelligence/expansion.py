"""Corporate expansion: status lifecycle, geography mapping, event-study harness and predictive evaluation.

The event study measures how an aggregate outcome (e.g. FHFA HPI, PEP population) moved after announcements
relative to matched geographies that had no event. It is descriptive: firms choose places for reasons that also
move housing markets, so an abnormal change is an association, never an effect estimate.
"""
import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np

from backend.app.forecasting.backtest import t_sf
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
    if new_status == "under_construction" and not data.get("construction_started_on"):
        data["construction_started_on"] = on
    elif new_status == "operational" and not data.get("operational_on"):
        data["operational_on"] = on
    elif new_status == "delayed" and not data.get("delayed_on"):
        data["delayed_on"] = on
    elif new_status == "cancelled" and not data.get("cancelled_on"):
        data["cancelled_on"] = on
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


_Q_RE = re.compile(r"^(\d{4})Q([1-4])$")
_Y_RE = re.compile(r"^(\d{4})(?:-(\d{2})-(\d{2}))?$")


# Later lifecycle stages win when two dated facts fall on the same day.
_STAGE = {"reported": 0, "corroborated": 1, "confirmed": 2, "under_construction": 3, "delayed": 4, "operational": 5,
          "withdrawn": 6, "cancelled": 7}
_MILESTONE_STATUS = (("construction_started_on", "under_construction"), ("delayed_on", "delayed"),
                     ("operational_on", "operational"), ("cancelled_on", "cancelled"))
_MILESTONES = ("construction_started_on", "opened_on", "operational_on", "delayed_on", "revised_on", "cancelled_on")


def as_of_view(ev: ExpansionEvent, as_of: date | None) -> ExpansionEvent | None:
    """The event as it could be known on `as_of`, or None if it was not yet announced.

    Status is rebuilt from dated facts only: "reported" at the announcement, then every status_history entry and
    lifecycle milestone dated on or before as_of. The register's current status counts only from its verification
    date when nothing dates it (status_history is incomplete for some events). Later milestones, history, evidence and
    realized figures are removed, and job and investment figures revised after as_of fall back to the initial
    announcement (None where the register does not record it)."""
    if as_of is None:
        return ev
    if ev.announced_on > as_of:
        return None
    facts = [(ev.announced_on, "reported")] + [(d, st) for st, d in ev.status_history]
    facts += [(getattr(ev, f), st) for f, st in _MILESTONE_STATUS if getattr(ev, f)]
    if not any(st == ev.status for _, st in facts):
        known = ev.verified_on or max((e.retrieved_on for e in ev.evidence), default=None)
        if known:
            facts.append((known, ev.status))
    past = [(d, _STAGE[st], st) for d, st in facts if d <= as_of]
    status = max(past)[2]
    upd: dict[str, Any] = {"status": status, "status_history": [(st, d) for st, d in ev.status_history if d <= as_of],
                           "evidence": [e for e in ev.evidence if e.published_on <= as_of]}
    for f in _MILESTONES:
        if getattr(ev, f) and getattr(ev, f) > as_of:
            upd[f] = None
    if not (status == "delayed" or (ev.delayed_on and ev.delayed_on <= as_of)):
        upd["delay_reason"] = None
    if ev.revised_on and ev.revised_on > as_of:
        upd.update(revision_notes=None, jobs_announced=ev.initial_jobs_announced, investment_usd=ev.initial_investment_usd)
    if ev.realized_as_of is None or ev.realized_as_of > as_of:
        upd.update(jobs_realized=None, investment_realized_usd=None, realized_as_of=None, realized_source=None)
    return ev.model_copy(update=upd)


def _period_start_date(period_label: str) -> date:
    """Convert panel period labels (e.g. '2022Q3', '2022-07-01', '2022') to period start dates."""
    m = _Q_RE.match(period_label)
    if m:
        yr, q = int(m.group(1)), int(m.group(2))
        return date(yr, (q - 1) * 3 + 1, 1)
    m = _Y_RE.match(period_label)
    if m:
        yr = int(m.group(1))
        mo = int(m.group(2) or 1)
        dy = int(m.group(3) or 1)
        return date(yr, mo, dy)
    raise ValueError(f"unsupported period_label {period_label!r}")


def event_date_to_period(d: date, periods: list[str]) -> int | None:
    """Point-in-time t0 index: the first period whose start date is strictly after `d`."""
    for i, p in enumerate(periods):
        if _period_start_date(p) > d:
            return i
    return None


def events_to_panel_inputs(
    events: list[ExpansionEvent],
    periods: list[str],
    geo_type: str = "metro",
    anchor: str = "announced_on",
    scope: str = "international",
    exclude_cancelled: bool = False,
    min_gap_same_geo: int = 0,
    include_closures: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Map ExpansionEvents to panel (geo_id, t0) pairs with strict point-in-time anchoring.

    Returns (mapped, excluded). When `min_gap_same_geo > 0`, subsequent events in the same geography
    within `min_gap_same_geo` periods of an earlier retained event are flagged and excluded as overlapping.
    """
    mapped: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    seen_geo_t0: dict[str, list[int]] = {}
    ordered = sorted(events, key=lambda e: (e.announced_on, e.event_id))
    for ev in ordered:
        if not include_closures and ev.event_type == "closure":
            excluded.append({"event_id": ev.event_id, "reason": "excluded_event_type_closure"})
            continue
        if scope == "international" and not ev.international:
            excluded.append({"event_id": ev.event_id, "reason": "excluded_by_scope_domestic"})
            continue
        if exclude_cancelled and ev.status in ("cancelled", "withdrawn"):
            excluded.append({"event_id": ev.event_id, "reason": f"excluded_status_{ev.status}"})
            continue
        gid = ev.metro if geo_type == "metro" else ev.county
        if not gid:
            excluded.append({"event_id": ev.event_id, "reason": f"no_{geo_type}_linkage"})
            continue
        anchor_date = getattr(ev, anchor, None)
        if anchor_date is None:
            excluded.append({"event_id": ev.event_id, "reason": f"missing_{anchor}"})
            continue
        t0 = event_date_to_period(anchor_date, periods)
        if t0 is None:
            excluded.append({"event_id": ev.event_id, "reason": "postdates_panel"})
            continue
        if min_gap_same_geo > 0 and any(abs(t0 - prev_t) < min_gap_same_geo for prev_t in seen_geo_t0.get(gid, [])):
            excluded.append({"event_id": ev.event_id, "geo": gid, "t0": t0, "reason": "overlapping_same_geo_event"})
            continue
        seen_geo_t0.setdefault(gid, []).append(t0)
        mapped.append({
            "event_id": ev.event_id,
            "organization": ev.organization,
            "headquarters_country": ev.headquarters_country,
            "event_type": ev.event_type,
            "status": ev.status,
            "geo": gid,
            "t0": t0,
            "anchor_date": anchor_date.isoformat(),
            "period_t0": periods[t0],
        })
    return mapped, excluded


def _pre_feature_vector(y: np.ndarray, base: int, pre: int, cov: np.ndarray | None = None) -> np.ndarray:
    """Strictly pre-treatment feature vector (uses indices <= base only)."""
    steps = [y[base - m] - y[base - m - 1] for m in range(pre)]
    cum_pre = float(y[base] - y[base - pre])
    feats = steps + [cum_pre, float(y[base])]
    if cov is not None and np.isfinite(cov[base]):
        feats.append(cov[base])
    return np.asarray(feats, dtype=float)


def _calendar_hac(per_event: list[dict[str, Any]], mean_ab: float, post: int, n_clusters: int) -> tuple[float | None, float | None]:
    """Variance of the mean abnormal change allowing correlation between events whose outcome windows overlap.

    Clustering by exact event period treats events one period apart as independent although their post windows share
    post - 1 of post increments. Here Var(mean) = sum_ij w(|t_i - t_j|) e_i e_j / n^2 with Bartlett weights
    w(d) = max(0, 1 - d / post): the share of overlapping increments, which is the correlation of two overlapping sums of
    independent increments. The triangular kernel is positive definite on irregular times, so the variance is >= 0.
    Diagnostic only: inference stays with the placebo p-value; df = calendar clusters - 1 as for the cluster SE.
    """
    if n_clusters < 5 or post < 1:
        return None, None
    t = np.array([float(row["t0"]) for row in per_event])
    e = np.array([float(row["abnormal"]) for row in per_event]) - mean_ab
    w = np.clip(1.0 - np.abs(t[:, None] - t[None, :]) / post, 0.0, None)
    var = float(e @ w @ e) / len(e) ** 2
    se = math.sqrt(max(var, 0.0))
    if se <= 1e-12:
        return se, 1.0
    return se, float(2 * t_sf(abs(mean_ab / se), n_clusters - 1))


def _evaluate_predictive_usefulness(per_event: list[dict[str, Any]], post: int) -> dict[str, Any]:
    """Chronological leave-future-out test of whether historical abnormal shift improves post-period prediction.

    For each event i ordered by t0, estimate delta_hat using only earlier events j whose post-outcome
    base_j + post <= t0_i - 1 (strictly observable before t0_i). Compare MAE/RMSE against matched-control baseline.
    """
    ordered = sorted(per_event, key=lambda e: (e["t0"], e["geo"]))
    preds_base, preds_model, actuals = [], [], []
    for i, ev in enumerate(ordered):
        base_i = ev["t0"] - 1
        prior_ab = [p["abnormal"] for p in ordered[:i] if (p["t0"] - 1 + post) <= base_i]
        if len(prior_ab) < 3:
            continue
        delta_hat = float(np.mean(prior_ab))
        y_actual = ev["treated_post_change"]
        y_ctrl = ev["control_post_change"]
        preds_base.append(y_ctrl)
        preds_model.append(y_ctrl + delta_hat)
        actuals.append(y_actual)
    if len(actuals) < 5:
        return {
            "evaluated_events": len(actuals),
            "baseline_mae": None,
            "event_model_mae": None,
            "baseline_rmse": None,
            "event_model_rmse": None,
            "mae_improvement_pct": None,
            "verdict": "insufficient_temporal_folds",
        }
    a = np.asarray(actuals)
    b = np.asarray(preds_base)
    m = np.asarray(preds_model)
    b_mae = float(np.mean(np.abs(a - b)))
    m_mae = float(np.mean(np.abs(a - m)))
    b_rmse = float(np.sqrt(np.mean((a - b) ** 2)))
    m_rmse = float(np.sqrt(np.mean((a - m) ** 2)))
    imp = ((b_mae - m_mae) / b_mae * 100.0) if b_mae > 0 else 0.0
    verdict = "modest_signal_research_only" if imp > 1.0 else "no_out_of_sample_gain"
    return {
        "evaluated_events": len(actuals),
        "baseline_mae": round(b_mae, 6),
        "event_model_mae": round(m_mae, 6),
        "baseline_rmse": round(b_rmse, 6),
        "event_model_rmse": round(m_rmse, 6),
        "mae_improvement_pct": round(imp, 2),
        "verdict": verdict,
    }


def advanced_event_study(
    panel: dict[str, np.ndarray],
    events: list[dict[str, Any]] | list[tuple[str, int]],
    pre: int = 4,
    post: int = 4,
    n_controls: int = 10,
    matching: str = "multi_pre_covariate",
    covariates: dict[str, np.ndarray] | None = None,
    geo_states: dict[str, str] | None = None,
    exclude_same_state: bool = False,
    placebo_draws: int = 999,
    seed: int = 0,
    min_events: int = 20,
    contaminated_events: list[dict[str, Any]] | list[tuple[str, int]] | None = None,
) -> dict[str, Any]:
    """Extended event-study with dynamic leads/lags, pre-trend test, geographic spillover filter,
    leave-one-out sensitivity, MDE, calendar-clustered uncertainty diagnostic, and out-of-sample check.
    """
    norm_events: list[dict[str, Any]] = []
    for item in events:
        if isinstance(item, tuple):
            norm_events.append({"geo": item[0], "t0": item[1], "event_id": f"{item[0]}@{item[1]}"})
        else:
            norm_events.append(dict(item))

    treated_at: dict[str, list[int]] = {}
    for ev in norm_events:
        treated_at.setdefault(ev["geo"], []).append(ev["t0"])
    if contaminated_events:
        for item in contaminated_events:
            if isinstance(item, tuple):
                treated_at.setdefault(item[0], []).append(item[1])
            elif item.get("geo") is not None and item.get("t0") is not None:
                treated_at.setdefault(item["geo"], []).append(int(item["t0"]))

    per_event: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    placebo_pool: list[np.ndarray] = []
    placebo_pre_pool: list[np.ndarray] = []
    dynamic_ab_by_k: dict[int, list[float]] = {k: [] for k in range(-pre, post + 1)}
    dynamic_ctrl_by_k: dict[int, list[float]] = {k: [] for k in range(-pre, post + 1)}
    dynamic_trt_by_k: dict[int, list[float]] = {k: [] for k in range(-pre, post + 1)}
    contaminated_controls_filtered = 0

    for ev in norm_events:
        g, t0 = ev["geo"], ev["t0"]
        y = panel.get(g)
        base = t0 - 1
        win_idx = list(range(base - pre, base + post + 1))
        if y is None:
            excluded.append({"event_id": ev.get("event_id"), "geo": g, "t0": t0, "reason": "geo_not_in_panel"})
            continue
        if base - pre < 0 or base + post >= len(y) or not np.isfinite(y[win_idx]).all():
            excluded.append({"event_id": ev.get("event_id"), "geo": g, "t0": t0, "reason": "incomplete_window"})
            continue

        # Build strictly pre-treatment candidate pool, blocking any treated/excluded events nearby.
        g_state = geo_states.get(g) if geo_states else None
        raw_cands: list[tuple[str, np.ndarray]] = []
        for c, yc in panel.items():
            if c == g:
                continue
            if any(abs(t - t0) <= pre + post for t in treated_at.get(c, [])):
                contaminated_controls_filtered += 1
                continue
            if exclude_same_state and g_state and geo_states and geo_states.get(c) == g_state:
                continue
            if base + post < len(yc) and np.isfinite(yc[win_idx]).all():
                if matching == "multi_pre_covariate":
                    cov_c = covariates.get(c) if covariates else None
                    cov_g = covariates.get(g) if covariates else None
                    use_cov = cov_c is not None and cov_g is not None and np.isfinite(cov_c[base]) and np.isfinite(cov_g[base])
                    vec_c = _pre_feature_vector(yc, base, pre, cov_c if use_cov else None)
                else:
                    vec_c = np.array([yc[base] - yc[base - pre]], dtype=float)
                raw_cands.append((c, vec_c))

        if len(raw_cands) < n_controls:
            excluded.append({"event_id": ev.get("event_id"), "geo": g, "t0": t0, "reason": "too_few_controls"})
            continue

        if matching == "multi_pre_covariate":
            cov_g = covariates.get(g) if covariates else None
            use_cov = all(len(v) == pre + 3 for _, v in raw_cands) and cov_g is not None and np.isfinite(cov_g[base])
            mat = np.vstack([v[: pre + 2 + int(use_cov)] for _, v in raw_cands])
            vec_g = _pre_feature_vector(y, base, pre, cov_g if use_cov else None)
            sd = np.std(mat, axis=0)
            sd = np.where(sd > 1e-8, sd, 1.0)
            scored = [(float(np.linalg.norm((v - vec_g) / sd)), c) for (c, _), v in zip(raw_cands, mat)]
        else:
            tg = float(y[base] - y[base - pre])
            scored = [(abs(float(v[0]) - tg), c) for c, v in raw_cands]

        controls = [c for _, c in sorted(scored)[:n_controls]]
        trt_post = float(y[base + post] - y[base])
        cpost = np.array([panel[c][base + post] - panel[c][base] for c in controls])
        cpre = np.array([panel[c][base] - panel[c][base - pre] for c in controls])
        ab = trt_post - float(cpost.mean())
        pre_g = float(y[base] - y[base - pre]) - float(cpre.mean())

        for k in range(-pre, post + 1):
            idx_k = base + 1 + k  # k=-1 -> base, k=0 -> t0, k=post-1 -> base+post
            if idx_k > base + post:
                continue
            trt_k = float(y[idx_k] - y[base])
            ctrl_k = float(np.mean([panel[c][idx_k] - panel[c][base] for c in controls]))
            dynamic_trt_by_k[k].append(trt_k)
            dynamic_ctrl_by_k[k].append(ctrl_k)
            dynamic_ab_by_k[k].append(trt_k - ctrl_k)

        per_event.append({
            "event_id": ev.get("event_id"),
            "organization": ev.get("organization"),
            "geo": g,
            "t0": t0,
            "period_t0": ev.get("period_t0"),
            "treated_post_change": trt_post,
            "control_post_change": float(cpost.mean()),
            "abnormal": float(ab),
            "pre_gap": float(pre_g),
            "controls": controls,
        })
        placebo_pool.append(np.array([cpost[i] - np.delete(cpost, i).mean() for i in range(len(cpost))]))
        placebo_pre_pool.append(np.array([cpre[i] - np.delete(cpre, i).mean() for i in range(len(cpre))]))

    n_ev = len(per_event)
    warnings: list[str] = []
    if n_ev == 0:
        warnings.append("no events with a complete window and enough controls")
        return {
            "kind": "empirical_research_only",
            "n_events": 0,
            "matching": matching,
            "exclude_same_state": exclude_same_state,
            "pre": pre,
            "post": post,
            "mean_abnormal": None,
            "mean_abnormal_pct": None,
            "se": None,
            "ci_90": None,
            "ci_95": None,
            "p_value": None,
            "mean_pre_gap": None,
            "pre_trend_p_value": None,
            "mde_80_pct": None,
            "calendar_clustered_se": None,
            "calendar_clustered_p_value": None,
            "calendar_clusters": 0,
            "contaminated_controls_filtered": contaminated_controls_filtered,
            "leave_one_out_range": None,
            "dynamic_profile": [],
            "predictive_usefulness": _evaluate_predictive_usefulness([], post),
            "per_event": [],
            "excluded": excluded,
            "warnings": warnings + ["association only: event locations are chosen, not randomly assigned"],
        }

    abs_arr = np.array([e["abnormal"] for e in per_event])
    pre_arr = np.array([e["pre_gap"] for e in per_event])
    mean_ab = float(abs_arr.mean())
    mean_pre = float(pre_arr.mean())
    rng = np.random.default_rng(seed)
    draws = np.array([np.mean([rng.choice(p) for p in placebo_pool]) for _ in range(placebo_draws)])
    pre_draws = np.array([np.mean([rng.choice(p) for p in placebo_pre_pool]) for _ in range(placebo_draws)])
    p_val = float((1 + (np.abs(draws) >= abs(mean_ab)).sum()) / (placebo_draws + 1))
    pre_p_val = float((1 + (np.abs(pre_draws) >= abs(mean_pre)).sum()) / (placebo_draws + 1))
    se_placebo = float(draws.std(ddof=1)) if len(draws) > 1 else 0.0
    ci90 = [round(mean_ab - 1.645 * se_placebo, 6), round(mean_ab + 1.645 * se_placebo, 6)]
    ci95 = [round(mean_ab - 1.96 * se_placebo, 6), round(mean_ab + 1.96 * se_placebo, 6)]
    mde_80 = float(2.80 * se_placebo * 100.0) if se_placebo > 0 else None

    # Calendar-time cluster diagnostic (checks robustness to cross-sectional correlation across simultaneous announcements).
    by_t0: dict[int, list[float]] = {}
    for row in per_event:
        by_t0.setdefault(int(row["t0"]), []).append(float(row["abnormal"]))
    n_cal_clusters = len(by_t0)
    cal_se: float | None = None
    cal_p: float | None = None
    if n_cal_clusters >= 5:
        resid_sum = 0.0
        for vals_t in by_t0.values():
            s = sum(v - mean_ab for v in vals_t)
            resid_sum += s * s
        # Cluster-robust variance of the sample mean with small-cluster G/(G-1) correction.
        cal_var = (n_cal_clusters / (n_cal_clusters - 1)) * (resid_sum / (n_ev * n_ev))
        cal_se = float(math.sqrt(cal_var))
        if cal_se > 1e-12:
            # Student t with G - 1 degrees of freedom: with a few dozen clusters the normal reference overstates
            # significance (Cameron and Miller, 2015, section VI.D).
            cal_p = float(2 * t_sf(abs(mean_ab / cal_se), n_cal_clusters - 1))
        else:
            cal_p = 1.0

    hac_se, hac_p = _calendar_hac(per_event, mean_ab, post, n_cal_clusters)

    if n_ev > 1:
        loo_means = [float(np.delete(abs_arr, i).mean()) for i in range(n_ev)]
        loo_range = [round(min(loo_means), 6), round(max(loo_means), 6)]
    else:
        loo_range = [round(mean_ab, 6), round(mean_ab, 6)]

    dynamic_profile = []
    for k in range(-pre, post):
        vals = np.array(dynamic_ab_by_k[k])
        if not len(vals):
            continue
        m_k = float(vals.mean())
        se_k = float(vals.std(ddof=1) / np.sqrt(len(vals))) if len(vals) > 1 else 0.0
        dynamic_profile.append({
            "event_time": k,
            "treated_mean": round(float(np.mean(dynamic_trt_by_k[k])), 6),
            "control_mean": round(float(np.mean(dynamic_ctrl_by_k[k])), 6),
            "abnormal_mean": round(m_k, 6),
            "se": round(se_k, 6),
            "ci_95_low": round(m_k - 1.96 * se_k, 6),
            "ci_95_high": round(m_k + 1.96 * se_k, 6),
        })

    if n_ev < min_events:
        warnings.append(f"only {n_ev} events: underpowered, do not interpret")
    if pre_p_val < 0.05:
        warnings.append(f"pre-trend imbalance detected (p={pre_p_val:.3f}): parallel trends assumption is strained")
    if cal_p is not None and p_val < 0.10 and cal_p >= 0.10:
        warnings.append(f"calendar-clustered SE attenuates significance (cluster p={cal_p:.3f}): cross-sectional correlation across event cohorts")
    if hac_p is not None and p_val < 0.10 and hac_p >= 0.10:
        warnings.append(f"overlapping-window calendar HAC SE attenuates significance (HAC p={hac_p:.3f})")
    warnings.append("association only: event locations are chosen, not randomly assigned")
    warnings.append("research only: owner decisions D1-D5 remain open")

    return {
        "kind": "empirical_research_only",
        "n_events": n_ev,
        "matching": matching,
        "exclude_same_state": exclude_same_state,
        "pre": pre,
        "post": post,
        "mean_abnormal": round(mean_ab, 6),
        "mean_abnormal_pct": round(mean_ab * 100.0, 3),
        "se": round(se_placebo, 6),
        "ci_90": ci90,
        "ci_95": ci95,
        "p_value": round(p_val, 4),
        "calendar_clustered_se": round(cal_se, 6) if cal_se is not None else None,
        "calendar_clustered_p_value": round(cal_p, 4) if cal_p is not None else None,
        "calendar_clusters": n_cal_clusters,
        "calendar_hac_se": round(hac_se, 6) if hac_se is not None else None,
        "calendar_hac_p_value": round(hac_p, 4) if hac_p is not None else None,
        "contaminated_controls_filtered": contaminated_controls_filtered,
        "mean_pre_gap": round(mean_pre, 6),
        "pre_trend_p_value": round(pre_p_val, 4),
        "mde_80_pct": round(mde_80, 3) if mde_80 is not None else None,
        "leave_one_out_range": loo_range,
        "dynamic_profile": dynamic_profile,
        "predictive_usefulness": _evaluate_predictive_usefulness(per_event, post),
        "per_event": per_event,
        "excluded": excluded,
        "warnings": warnings,
    }


def summarize_events(events: list[ExpansionEvent]) -> dict[str, Any]:
    """Aggregate summary statistics for the corporate expansion register."""
    by_status: dict[str, int] = {}
    by_type: dict[str, int] = {}
    by_country: dict[str, int] = {}
    by_state: dict[str, int] = {}
    by_metro: dict[str, int] = {}
    lags_construction: list[int] = []
    lags_operational: list[int] = []
    jobs_sum = 0
    jobs_count = 0
    inv_sum = 0.0
    inv_count = 0
    revised_count = 0
    delayed_or_cancelled = 0
    by_verification_status: dict[str, int] = {}
    by_analyst_review: dict[str, int] = {}
    accessible_evidence_count = 0
    total_evidence_count = 0
    jobs_realized_sum = 0
    jobs_realized_count = 0
    inv_realized_sum = 0.0
    inv_realized_count = 0
    closure_count = 0

    for ev in events:
        by_status[ev.status] = by_status.get(ev.status, 0) + 1
        by_type[ev.event_type] = by_type.get(ev.event_type, 0) + 1
        by_verification_status[ev.verification_status] = by_verification_status.get(ev.verification_status, 0) + 1
        by_analyst_review[ev.analyst_review] = by_analyst_review.get(ev.analyst_review, 0) + 1
        if ev.event_type == "closure":
            closure_count += 1
        total_evidence_count += len(ev.evidence)
        accessible_evidence_count += sum(1 for item in ev.evidence if item.accessibility_status == "accessible")
        if ev.jobs_realized is not None:
            jobs_realized_sum += ev.jobs_realized
            jobs_realized_count += 1
        if ev.investment_realized_usd is not None:
            inv_realized_sum += ev.investment_realized_usd
            inv_realized_count += 1
        c = ev.headquarters_country or "UNKNOWN"
        by_country[c] = by_country.get(c, 0) + 1
        st = ev.state or (ev.county[:2] if ev.county else "UNKNOWN")
        by_state[st] = by_state.get(st, 0) + 1
        if ev.metro:
            by_metro[ev.metro] = by_metro.get(ev.metro, 0) + 1
        if ev.construction_started_on:
            lags_construction.append((ev.construction_started_on - ev.announced_on).days)
        if ev.operational_on:
            lags_operational.append((ev.operational_on - ev.announced_on).days)
        if ev.jobs_announced is not None:
            jobs_sum += ev.jobs_announced
            jobs_count += 1
        if ev.investment_usd is not None:
            inv_sum += ev.investment_usd
            inv_count += 1
        if ev.revised_on or ev.revision_notes:
            revised_count += 1
        if ev.status in ("delayed", "cancelled", "withdrawn") or ev.delayed_on:
            delayed_or_cancelled += 1

    return {
        "total_events": len(events),
        "international_events": sum(1 for e in events if e.international),
        "domestic_events": sum(1 for e in events if not e.international),
        "by_status": dict(sorted(by_status.items())),
        "by_event_type": dict(sorted(by_type.items())),
        "by_headquarters_country": dict(sorted(by_country.items(), key=lambda x: (-x[1], x[0]))),
        "by_state": dict(sorted(by_state.items(), key=lambda x: (-x[1], x[0]))),
        "unique_metros": len(by_metro),
        "unique_counties": len({e.county for e in events if e.county}),
        "revised_events": revised_count,
        "delayed_or_cancelled_history_count": delayed_or_cancelled,
        "jobs_announced_total": jobs_sum,
        "jobs_announced_reported_count": jobs_count,
        "jobs_announced_disclaimer": "company_announced_unverified",
        "jobs_realized_total": jobs_realized_sum,
        "jobs_realized_verified_count": jobs_realized_count,
        "investment_usd_total": inv_sum,
        "investment_usd_reported_count": inv_count,
        "investment_realized_usd_total": inv_realized_sum,
        "investment_realized_verified_count": inv_realized_count,
        "closure_events": closure_count,
        "by_verification_status": dict(sorted(by_verification_status.items())),
        "verification_basis": "automated source check (cited page reachable and corroborating); not analyst verification",
        "by_analyst_review": dict(sorted(by_analyst_review.items())),
        "analyst_confirmed_events": by_analyst_review.get("confirmed", 0) + by_analyst_review.get("corrected", 0),
        "accessible_evidence_count": accessible_evidence_count,
        "total_evidence_count": total_evidence_count,
        "median_days_to_construction": float(np.median(lags_construction)) if lags_construction else None,
        "median_days_to_operational": float(np.median(lags_operational)) if lags_operational else None,
        "observations_with_construction_date": len(lags_construction),
        "observations_with_operational_date": len(lags_operational),
    }
