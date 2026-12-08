"""Data freshness monitor: for each source in the current snapshot, the newest period and download, judged against
configs/freshness.yaml. New, additive route: GET /api/v1/data/freshness."""
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import APIRouter, Depends, Query

from backend.app.api.v1 import Snap, store
from backend.app.schemas.api import Envelope
from backend.app.services.store import Store

router = APIRouter(prefix="/api/v1", tags=["system"])
POLICY = Path(__file__).resolve().parents[3] / "configs" / "freshness.yaml"


def assess(policy: dict, periods: dict[str, date], retrieved: dict[str, datetime], today: date) -> list[dict]:
    out = []
    for source in sorted(set(policy) | set(periods) | set(retrieved)):
        rule = policy.get(source)
        last_period, last_retrieved = periods.get(source), retrieved.get(source)
        problems = []
        if rule is None:
            status = "no_policy"
        elif rule.get("superseded_by"):  # renamed source: its releases stay in snapshots as provenance, never judged
            status = "superseded"
        elif last_period is None and last_retrieved is None:
            status = "missing"
        else:
            if last_period is not None and rule.get("max_period_age_days") is not None \
                    and (today - last_period).days > rule["max_period_age_days"]:
                problems.append("stale_period")
            if last_retrieved is not None and (today - last_retrieved.date()).days > rule["max_retrieval_age_days"]:
                problems.append("refresh_overdue")
            status = problems[0] if problems else "fresh"
        out.append({"source_id": source, "status": status, "problems": problems, "cadence": (rule or {}).get("cadence"),
                    "latest_period_end": last_period, "period_age_days": None if last_period is None else (today - last_period).days,
                    "last_retrieved_at": last_retrieved,
                    "retrieval_age_days": None if last_retrieved is None else (today - last_retrieved.date()).days,
                    "max_period_age_days": (rule or {}).get("max_period_age_days"),
                    "max_retrieval_age_days": (rule or {}).get("max_retrieval_age_days"),
                    "superseded_by": (rule or {}).get("superseded_by"), "part_of": (rule or {}).get("part_of")})
    return out


@router.get("/data/freshness")
def freshness(st: Annotated[Store, Depends(store)], snap: Snap,
              checked_on: Annotated[date | None, Query(description="Judge freshness on this date (default today, UTC)")] = None):
    """Newest period and download per source in the snapshot, with stale or overdue flags. Sources that are
    approval-gated and not ingested show as missing."""
    policy = yaml.safe_load(POLICY.read_text())["sources"]
    today = checked_on or datetime.now(timezone.utc).date()
    periods = dict(snap.cursor().execute("SELECT source_id, max(period_end) FROM observations WHERE value IS NOT NULL GROUP BY 1").fetchall())
    retrieved: dict[str, datetime] = {}
    for m in st.releases(snap.snapshot_id):
        if m.source_id in ("geography",):
            continue
        retrieved[m.source_id] = max(retrieved.get(m.source_id, m.retrieved_at), m.retrieved_at)
    rows = assess(policy, periods, retrieved, today)
    summary = {s: sum(r["status"] == s for r in rows) for s in ("fresh", "stale_period", "refresh_overdue", "missing", "no_policy", "superseded")}
    return Envelope(snapshot_id=snap.snapshot_id, data={"checked_on": today, "summary": summary, "sources": rows},
                    notes=["Thresholds are proposed (configs/freshness.yaml). stale_period: the publisher has most likely released a "
                           "newer period; refresh_overdue: the source has not been downloaded within its interval.",
                           "missing: no data for a source with a policy, for example an approval-gated source that is not ingested.",
                           "superseded: a source id replaced by `superseded_by`; its earlier downloads stay listed as provenance.",
                           "part_of: a raw download (for example a county property adapter) whose periods are judged under that "
                           "source; only its download age is checked here."])
