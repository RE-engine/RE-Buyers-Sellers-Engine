"""Metric-aware geographic aggregation and gated crosswalks.

`sum` metrics may be built from complete disjoint members of the same release and compatible boundaries.
Rates are recomputed from aggregated numerators and denominators by the caller. Medians and other
non-additive statistics (`none`, `recompute` without records) are never combined from member values.
"""
from dataclasses import dataclass, field

from backend.app.analytics import stats


@dataclass
class Aggregate:
    value: float | None
    moe: float | None = None
    missing_reason: str | None = None
    flags: list[str] = field(default_factory=list)
    members_used: int = 0


def aggregate_members(
    aggregation: str,
    values: dict[str, tuple[float | None, float | None]],
    required: set[str],
) -> Aggregate:
    """Aggregate member (value, moe) pairs. `required` is the full member list of the target geography."""
    if aggregation not in ("sum",):
        return Aggregate(None, missing_reason="unaggregatable")
    if not required:
        return Aggregate(None, missing_reason="not_applicable")
    missing = [g for g in required if g not in values or values[g][0] is None]
    if missing:
        return Aggregate(None, missing_reason="incomplete_members", flags=[f"missing_members:{len(missing)}"])
    vals = [values[g] for g in sorted(required)]
    moe = stats.moe_sum([m for _, m in vals])
    flags = ["derived_from_members"] + (["moe_approximate"] if moe is not None else ["moe_unavailable"])
    return Aggregate(sum(v for v, _ in vals), moe, None, flags, len(vals))


class CrosswalkNotApproved(PermissionError):
    pass


def apply_crosswalk(
    aggregation: str,
    values: dict[str, float | None],
    weights: dict[tuple[str, str], float],
    approved: bool,
) -> dict[str, Aggregate]:
    """Re-express additive values on new geographies: value_to = sum(weight[from, to] * value_from).

    Crosswalks change what a series measures, so they run only when explicitly approved (decision 0001 §10).
    Each source geography's weights must sum to 1 so totals are preserved; a target is null if any source is.
    """
    if not approved:
        raise CrosswalkNotApproved("crosswalk requires an approved metric-specific decision")
    if aggregation != "sum":
        raise ValueError("only additive (sum) metrics can be crosswalked")
    totals: dict[str, float] = {}
    for (src, _), w in weights.items():
        if w < 0:
            raise ValueError("negative crosswalk weight")
        totals[src] = totals.get(src, 0.0) + w
    bad = [s for s, t in totals.items() if abs(t - 1.0) > 1e-9]
    if bad:
        raise ValueError(f"weights do not sum to 1 for {bad}")
    out: dict[str, Aggregate] = {}
    for (src, dst), w in sorted(weights.items()):
        agg = out.setdefault(dst, Aggregate(0.0, flags=["crosswalked"]))
        v = values.get(src)
        if v is None or agg.value is None:
            out[dst] = Aggregate(None, missing_reason="incomplete_members", flags=["crosswalked"])
            continue
        agg.value += w * v
        agg.members_used += 1
    return out
