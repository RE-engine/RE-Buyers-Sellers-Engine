"""Reproducible corporate expansion event collection, normalization, validation and deduplication pipeline.

Reads curated primary-source event records (and optional secondary feeds), normalizes organization names,
dates, currencies and FIPS/OMB 2023 geographies, validates against the ExpansionEvent contract, deduplicates
overlapping reports deterministically, and writes snapshot-compatible Parquet + JSON audit artifacts.

Usage:
  uv run python -m pipelines.intelligence.expansion [--input configs/intelligence/corporate_expansion_events.json]
"""
import argparse
import hashlib
import json
import re
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import duckdb

from backend.app.intelligence.expansion import map_geographies
from backend.app.schemas.intelligence import ExpansionEvent
from pipelines.common.sql import path_literal

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVENTS_PATH = ROOT / "configs" / "intelligence" / "corporate_expansion_events.json"
DEFAULT_METRO_MAP_PATH = ROOT / "configs" / "intelligence" / "event_county_metro_2023.json"

_CORP_SUFFIXES = re.compile(
    r"\b(inc|incorporated|corp|corporation|llc|ltd|limited|co|company|ag|gmbh|se|sa|spa|nv|bv|ab|as|plc|lp|holdings|group|america|usa|us)\b"
)
_NON_ALNUM = re.compile(r"[^a-z0-9\s]")
_STATUS_RANK = {
    "reported": 1,
    "corroborated": 2,
    "confirmed": 3,
    "under_construction": 4,
    "delayed": 4,
    "operational": 5,
    "cancelled": 6,
    "withdrawn": 6,
}
_SOURCE_RANK = {
    "regulatory_filing": 4,
    "government_release": 3,
    "company_release": 3,
    "news_report": 2,
    "other": 1,
}


def normalize_organization(name: str) -> str:
    """Canonical key for organization matching (strips punctuation and corporate suffixes)."""
    s = _NON_ALNUM.sub(" ", name.lower().replace("&", " "))
    s = _CORP_SUFFIXES.sub(" ", s)
    return " ".join(s.split())


def canonical_url(url: str) -> str:
    parts = urlsplit(str(url).strip())
    host = (parts.netloc or "").lower().removeprefix("www.")
    path = parts.path.rstrip("/") or "/"
    query = f"?{parts.query}" if parts.query else ""
    return f"{parts.scheme.lower()}://{host}{path}{query}"


def load_metro_reference(
    metro_map_path: Path = DEFAULT_METRO_MAP_PATH,
    metro_members_parquet: Path | None = None,
) -> tuple[dict[str, str | None], dict[str, set[str]], dict[str, str]]:
    """Return (county_to_metro, metro_to_counties, metro_titles) under OMB 2023."""
    county_to_metro: dict[str, str | None] = {}
    metro_titles: dict[str, str] = {}
    if metro_map_path.is_file():
        doc = json.loads(metro_map_path.read_text())
        county_to_metro.update(doc.get("county_to_metro", {}))
        metro_titles.update(doc.get("metro_titles", {}))
    if metro_members_parquet and metro_members_parquet.is_file():
        rows = duckdb.connect().execute(
            "SELECT cbsa, county, cbsa_title FROM read_parquet(?)", [str(metro_members_parquet)]
        ).fetchall()
        for cbsa, county, title in rows:
            county_to_metro[str(county).zfill(5)] = str(cbsa).zfill(5)
            if title:
                metro_titles[str(cbsa).zfill(5)] = str(title)
    metro_members: dict[str, set[str]] = defaultdict(set)
    for cty, cbsa in county_to_metro.items():
        if cbsa:
            metro_members[cbsa].add(cty)
    return county_to_metro, dict(metro_members), metro_titles


def _pad_fips(val: Any, width: int) -> str | None:
    if val is None or str(val).strip() == "":
        return None
    s = str(val).strip()
    return s.zfill(width) if s.isdigit() and len(s) <= width else s


def normalize_record(raw: dict[str, Any], county_to_metro: dict[str, str | None]) -> dict[str, Any]:
    """Normalize raw fields (FIPS padding, ISO country upper-casing, OMB 2023 metro linkage, evidence)."""
    rec = dict(raw)
    rec["organization"] = " ".join(str(rec.get("organization", "")).split())
    if rec.get("headquarters_country"):
        rec["headquarters_country"] = str(rec["headquarters_country"]).strip().upper()
    county = _pad_fips(rec.get("county"), 5)
    state = _pad_fips(rec.get("state"), 2)
    if county and not state:
        state = county[:2]
    metro = _pad_fips(rec.get("metro"), 5)
    # Link county to OMB 2023 metro when county is known and metro was omitted.
    if county and "metro" not in raw and county in county_to_metro:
        metro = county_to_metro[county]
    rec["county"] = county
    rec["state"] = state
    rec["metro"] = metro
    if rec.get("jobs_announced") is not None:
        rec["jobs_announced"] = int(rec["jobs_announced"])
    if rec.get("investment_usd") is not None:
        rec["investment_usd"] = float(rec["investment_usd"])
    if rec.get("initial_jobs_announced") is not None:
        rec["initial_jobs_announced"] = int(rec["initial_jobs_announced"])
    if rec.get("initial_investment_usd") is not None:
        rec["initial_investment_usd"] = float(rec["initial_investment_usd"])
    return rec


def validate_records(
    records: list[dict[str, Any]],
    metro_members: dict[str, set[str]],
    county_to_metro: dict[str, str | None] | None = None,
) -> tuple[list[ExpansionEvent], list[dict[str, Any]]]:
    """Validate normalized records against ExpansionEvent contract and OMB 2023 geography rules."""
    valid: list[ExpansionEvent] = []
    quarantined: list[dict[str, Any]] = []
    known_counties = set(county_to_metro or {})
    for idx, raw in enumerate(records):
        try:
            ev = ExpansionEvent.model_validate(raw)
            # Only check county-metro membership when metro is set or county is known in metro_members.
            if ev.metro or (ev.county and any(ev.county in cs for cs in metro_members.values())):
                map_geographies(ev, metro_members)
            elif ev.county and known_counties and ev.county not in known_counties:
                # County outside sample table is allowed if county+state format is valid, but flag if metro was requested.
                pass
            valid.append(ev)
        except Exception as exc:
            quarantined.append(
                {"index": idx, "event_id": raw.get("event_id"), "organization": raw.get("organization"), "error": str(exc)}
            )
    return valid, quarantined


def _merge_pair(primary: ExpansionEvent, secondary: ExpansionEvent) -> ExpansionEvent:
    """Merge duplicate representations of the same event deterministically."""
    # Prefer higher lifecycle precedence, then primary-source evidence count.
    def score(ev: ExpansionEvent) -> tuple[int, int, int]:
        best_src = max(_SOURCE_RANK.get(e.source_type, 0) for e in ev.evidence)
        return (_STATUS_RANK.get(ev.status, 0), best_src, len(ev.evidence))

    winner, loser = (primary, secondary) if score(primary) >= score(secondary) else (secondary, primary)
    data = winner.model_dump()
    seen_urls = {canonical_url(str(e.url)): e for e in winner.evidence}
    merged_ev = list(winner.evidence)
    for e in loser.evidence:
        cu = canonical_url(str(e.url))
        if cu not in seen_urls:
            seen_urls[cu] = e
            merged_ev.append(e)
    data["evidence"] = [e.model_dump() for e in merged_ev]
    data["announced_on"] = min(winner.announced_on, loser.announced_on)
    # Preserve milestone dates from either report when missing on winner.
    for fld in ("construction_started_on", "opened_on", "operational_on", "delayed_on", "revised_on", "cancelled_on",
                "expected_start", "jobs_announced", "investment_usd", "initial_jobs_announced", "initial_investment_usd",
                "municipality", "sector", "delay_reason", "revision_notes", "project_notes"):
        if data.get(fld) is None and getattr(loser, fld) is not None:
            data[fld] = getattr(loser, fld)
    # Merge status history sorted chronologically, deduplicating consecutive identical states.
    hist = sorted({(s, d) for s, d in [*winner.status_history, *loser.status_history]}, key=lambda x: (x[1], _STATUS_RANK.get(x[0], 0)))
    data["status_history"] = hist
    return ExpansionEvent.model_validate(data)


def deduplicate_events(
    events: list[ExpansionEvent],
    date_window_days: int = 45,
) -> tuple[list[ExpansionEvent], list[dict[str, Any]]]:
    """Deterministically deduplicate events sharing normalized organization + location + date proximity.

    Events with different `event_type` where one explicitly supersedes another or represents a distinct phase
    beyond `date_window_days` (e.g. a 2021 initial facility vs a 2024 Phase 2 expansion) are kept distinct.
    """
    ordered = sorted(events, key=lambda e: (e.announced_on, e.event_id))
    kept: list[ExpansionEvent] = []
    merges: list[dict[str, Any]] = []
    for ev in ordered:
        org_key = normalize_organization(ev.organization)
        geo_key = ev.county or ev.metro
        ev_urls = {canonical_url(str(e.url)) for e in ev.evidence}
        match_idx: int | None = None
        reason = ""
        for i, prev in enumerate(kept):
            if ev.supersedes == prev.event_id or prev.supersedes == ev.event_id:
                continue
            prev_org = normalize_organization(prev.organization)
            prev_geo = prev.county or prev.metro
            day_gap = abs((ev.announced_on - prev.announced_on).days)
            if org_key == prev_org and geo_key == prev_geo and day_gap <= date_window_days and ev.event_type == prev.event_type:
                match_idx = i
                reason = f"same_org_geo_and_date_within_{day_gap}d"
                break
            prev_urls = {canonical_url(str(e.url)) for e in prev.evidence}
            if org_key == prev_org and geo_key == prev_geo and day_gap <= date_window_days and (ev_urls & prev_urls):
                match_idx = i
                reason = "shared_evidence_url_same_org_geo"
                break
        if match_idx is None:
            kept.append(ev)
        else:
            merged = _merge_pair(kept[match_idx], ev)
            merges.append({
                "kept_event_id": merged.event_id,
                "merged_event_id": ev.event_id if merged.event_id == kept[match_idx].event_id else kept[match_idx].event_id,
                "reason": reason,
            })
            kept[match_idx] = merged
    return kept, merges


def load_curated_events(
    input_path: Path = DEFAULT_EVENTS_PATH,
    metro_map_path: Path = DEFAULT_METRO_MAP_PATH,
    metro_members_parquet: Path | None = None,
) -> tuple[list[ExpansionEvent], dict[str, Any]]:
    """Load, normalize, validate and deduplicate curated corporate expansion events."""
    t0 = time.perf_counter()
    raw_bytes = input_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc = json.loads(raw_bytes)
    raw_records = doc.get("events", doc) if isinstance(doc, dict) else doc
    county_to_metro, metro_members, metro_titles = load_metro_reference(metro_map_path, metro_members_parquet)

    t_norm = time.perf_counter()
    normalized = [normalize_record(r, county_to_metro) for r in raw_records]
    norm_s = time.perf_counter() - t_norm

    t_val = time.perf_counter()
    valid, quarantined = validate_records(normalized, metro_members, county_to_metro)
    val_s = time.perf_counter() - t_val

    t_dedup = time.perf_counter()
    deduped, merges = deduplicate_events(valid)
    dedup_s = time.perf_counter() - t_dedup

    report = {
        "input_path": str(input_path),
        "input_sha256": sha256,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "raw_count": len(raw_records),
        "valid_count": len(valid),
        "quarantined_count": len(quarantined),
        "quarantined": quarantined,
        "deduped_count": len(deduped),
        "duplicate_merges": merges,
        "international_count": sum(1 for e in deduped if e.international),
        "domestic_count": sum(1 for e in deduped if not e.international),
        "metro_linked_count": sum(1 for e in deduped if e.metro is not None),
        "non_metro_county_count": sum(1 for e in deduped if e.county is not None and e.metro is None),
        "primary_verified_count": sum(1 for e in deduped if e.verification_status == "primary_verified"),
        "secondary_verified_count": sum(1 for e in deduped if e.verification_status == "secondary_verified"),
        "partially_verified_count": sum(1 for e in deduped if e.verification_status == "partially_verified"),
        "accessible_evidence_count": sum(
            1 for e in deduped for item in e.evidence if item.accessibility_status == "accessible"
        ),
        "total_evidence_count": sum(len(e.evidence) for e in deduped),
        "closure_count": sum(1 for e in deduped if e.event_type == "closure"),
        "metro_titles": metro_titles,
        "timings_seconds": {
            "normalize": round(norm_s, 4),
            "validate": round(val_s, 4),
            "deduplicate": round(dedup_s, 4),
            "total": round(time.perf_counter() - t0, 4),
        },
    }
    return deduped, report


def export_events_parquet(events: list[ExpansionEvent], out_dir: Path, report: dict[str, Any]) -> Path:
    """Write validated, deduplicated events to Parquet + pipeline report JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = out_dir / "expansion_events.parquet"
    rows = []
    for ev in events:
        rows.append((
            ev.event_id,
            ev.organization,
            ev.headquarters_country,
            ev.international,
            ev.event_type,
            ev.sector,
            ev.announced_on,
            ev.date_precision,
            ev.expected_start,
            ev.construction_started_on,
            ev.opened_on,
            ev.operational_on,
            ev.delayed_on,
            ev.revised_on,
            ev.cancelled_on,
            ev.delay_reason,
            ev.revision_notes,
            ev.jobs_announced,
            ev.investment_usd,
            ev.initial_jobs_announced,
            ev.initial_investment_usd,
            ev.state,
            ev.county,
            ev.metro,
            ev.municipality,
            ev.status,
            ev.verification_status,
            ev.verified_on,
            ev.jobs_realized,
            ev.investment_realized_usd,
            ev.realized_as_of,
            ev.realized_source,
            json.dumps([(s, d.isoformat()) for s, d in ev.status_history]),
            json.dumps([e.model_dump(mode="json") for e in ev.evidence]),
            ev.supersedes,
            ev.project_notes,
        ))
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE expansion_events (
            event_id VARCHAR, organization VARCHAR, headquarters_country VARCHAR, international BOOLEAN,
            event_type VARCHAR, sector VARCHAR, announced_on DATE, date_precision VARCHAR,
            expected_start DATE, construction_started_on DATE, opened_on DATE, operational_on DATE,
            delayed_on DATE, revised_on DATE, cancelled_on DATE, delay_reason VARCHAR, revision_notes VARCHAR,
            jobs_announced BIGINT, investment_usd DOUBLE, initial_jobs_announced BIGINT, initial_investment_usd DOUBLE,
            state VARCHAR, county VARCHAR, metro VARCHAR, municipality VARCHAR, status VARCHAR,
            verification_status VARCHAR, verified_on DATE,
            jobs_realized BIGINT, investment_realized_usd DOUBLE, realized_as_of DATE, realized_source VARCHAR,
            status_history_json VARCHAR, evidence_json VARCHAR, supersedes VARCHAR, project_notes VARCHAR
        )
    """)
    if rows:
        con.executemany("INSERT INTO expansion_events VALUES (" + ",".join(["?"] * 36) + ")", rows)
    con.execute(f"COPY expansion_events TO {path_literal(parquet_path)} (FORMAT parquet, COMPRESSION zstd)")
    con.close()
    (out_dir / "expansion_pipeline_report.json").write_text(json.dumps(report, indent=2, default=str))
    return parquet_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run corporate expansion event normalization, validation and deduplication.")
    ap.add_argument("--input", type=Path, default=DEFAULT_EVENTS_PATH)
    ap.add_argument("--metro-map", type=Path, default=DEFAULT_METRO_MAP_PATH)
    ap.add_argument("--metro-members", type=Path, default=None, help="Optional snapshot metro_members.parquet")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data" / "intelligence")
    args = ap.parse_args(argv)
    events, report = load_curated_events(args.input, args.metro_map, args.metro_members)
    parquet_path = export_events_parquet(events, args.out_dir, report)
    report["output_parquet"] = str(parquet_path)
    print(json.dumps(report, indent=2, default=str))
    return 0 if report["quarantined_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
