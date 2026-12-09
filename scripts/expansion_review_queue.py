"""Build the analyst verification queue for the corporate expansion register (deterministic, offline).

    uv run python -m scripts.expansion_review_queue

Reads configs/intelligence/corporate_expansion_events.json and the automated source check in
docs/research/expansion-verification.json, and writes docs/research/expansion-review-queue.csv: one row per event with
what the automated pass found, what an analyst must confirm, and blank analyst columns. Events the event study can use
(international, county and metro known, day or month precision) come first. Nothing here marks an event verified: the
analyst fills analyst_review (confirmed, corrected or rejected) and the register is updated from the reviewed file.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "configs" / "intelligence" / "corporate_expansion_events.json"
CHECK = ROOT / "docs" / "research" / "expansion-verification.json"
OUT = ROOT / "docs" / "research" / "expansion-review-queue.csv"

COLUMNS = ["priority", "event_id", "organization", "headquarters_country", "event_type", "announced_on", "date_precision",
           "state", "county", "metro", "jobs_announced", "investment_usd", "lifecycle_status", "source_check_tier",
           "automated_classification", "sources", "sources_reachable", "sources_corroborating", "primary_url",
           "checks_required", "analyst_review", "corrected_fields", "analyst_reviewer", "analyst_reviewed_on", "analyst_notes"]


def _checks(e: dict, chk: dict | None) -> list[str]:
    out = ["company identity and headquarters country", "announcement date against the earliest public release",
           "county and metro of the site"]
    if e.get("jobs_announced") is not None:
        out.append("announced jobs figure (company-announced)")
    if e.get("investment_usd") is not None:
        out.append("announced investment amount")
    if e.get("status") not in ("announced", "reported"):
        out.append(f"lifecycle status '{e.get('status')}' and its dates")
    if chk is None:
        out.append("no automated check on record")
    else:
        if chk.get("classification") != "confirmed_announcement":
            out.append(f"automated check: {chk.get('classification')}")
        if chk.get("unchecked_sources"):
            out.append(f"{chk['unchecked_sources']} source(s) could not be fetched")
    if e.get("date_precision") not in ("day", "month"):
        out.append("date precision too coarse for the event study")
    return out


def build() -> list[dict]:
    events = json.loads(REGISTER.read_text())["events"]
    checks = {r["event_id"]: r for r in json.loads(CHECK.read_text())["results"]} if CHECK.is_file() else {}
    rows = []
    for e in events:
        chk = checks.get(e["event_id"])
        srcs = chk["sources"] if chk else []
        usable = (e.get("headquarters_country") not in (None, "", "US", "USA", "United States") and e.get("county")
                  and e.get("metro") and e.get("date_precision") in ("day", "month"))
        primary = next((s["url"] for s in e["evidence"] if s.get("url_granularity") == "primary_article"), e["evidence"][0]["url"])
        rows.append({
            "priority": 1 if usable else 2, "event_id": e["event_id"], "organization": e["organization"],
            "headquarters_country": e.get("headquarters_country"), "event_type": e.get("event_type"),
            "announced_on": e.get("announced_on"), "date_precision": e.get("date_precision"), "state": e.get("state"),
            "county": e.get("county"), "metro": e.get("metro"), "jobs_announced": e.get("jobs_announced"),
            "investment_usd": e.get("investment_usd"), "lifecycle_status": e.get("status"),
            "source_check_tier": e.get("verification_status"),
            "automated_classification": chk.get("classification") if chk else "not_checked",
            "sources": len(e["evidence"]), "sources_reachable": sum(s.get("outcome") == "ok" for s in srcs),
            "sources_corroborating": sum(bool(s.get("corroborates")) for s in srcs), "primary_url": primary,
            "checks_required": "; ".join(_checks(e, chk)), "analyst_review": e.get("analyst_review", "pending"),
            "corrected_fields": "", "analyst_reviewer": e.get("analyst_reviewer") or "",
            "analyst_reviewed_on": e.get("analyst_reviewed_on") or "", "analyst_notes": "",
        })
    rows.sort(key=lambda r: (r["priority"], r["announced_on"] or "", r["event_id"]))
    return rows


def main() -> int:
    rows = build()
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:  # neutralize spreadsheet formulas in free text
            w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else ("" if v is None else v))
                        for k, v in r.items()})
    p1 = sum(r["priority"] == 1 for r in rows)
    print(json.dumps({"events": len(rows), "priority_1_event_study_eligible": p1, "analyst_pending":
                      sum(r["analyst_review"] == "pending" for r in rows), "out": str(OUT.relative_to(ROOT))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
