"""Realtor.com Economic Research monthly inventory (county and metro core metrics, full history).

Sources: https://www.realtor.com/research/data/ (files on econdata.s3-us-west-2.amazonaws.com). The publisher asks
users to "attribute to Realtor.com Economic Research" when using the data; it publishes no explicit license for
redistribution or commercial use. The catalog entry is therefore approval-gated (`approved: false`) until the owner
confirms the terms (owner decision 18); nothing is fetched until then.

These are listing-based measures (active, new and pending listings, days on market, price reductions), the only
direct buyer-seller market data in the engine. Each release re-states history, so rows are flagged
`revised_each_release`; `quality_flag = 1` in the source marks months the publisher considers affected by data
changes and becomes the flag `source_quality_flag`. Metro codes are taken as published (the publisher's current CBSA
delineation, treated as cbsa2023 only where the code exists in that delineation).
"""
import csv
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance

# metric code -> (source column, unit)
METRICS = {
    "rdc_active_listing_count": ("active_listing_count", "listings"),
    "rdc_new_listing_count": ("new_listing_count", "listings"),
    "rdc_pending_listing_count": ("pending_listing_count", "listings"),
    "rdc_median_days_on_market": ("median_days_on_market", "days"),
    "rdc_price_reduced_share": ("price_reduced_share", "share"),
    "rdc_median_listing_price": ("median_listing_price", "usd_nominal"),
    "rdc_pending_ratio": ("pending_ratio", "ratio"),
}
GEO = {"rdc_county": ("county", "county_fips", "census"), "rdc_metro": ("metro", "cbsa_code", "cbsa2023")}


def _rows(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def payload_errors(path: Path, kind: str) -> list[str]:
    try:
        it = _rows(path)
        first = next(it, None)
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        return [f"unreadable: {type(e).__name__}"]
    need = {"month_date_yyyymm", GEO[kind][1], "quality_flag"} | {c for c, _ in METRICS.values()}
    if first is None or not need <= set(first):
        return [f"schema drift: missing {sorted(need - set(first or {}))}"]
    return []


def _month(s: str) -> tuple[date, date] | None:
    s = s.strip()
    if len(s) != 6 or not s.isdigit():
        return None
    y, mo = int(s[:4]), int(s[4:])
    if not 1 <= mo <= 12:
        return None
    end = date(y + (mo == 12), mo % 12 + 1, 1)
    return date(y, mo, 1), date.fromordinal(end.toordinal() - 1)


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metro_codes: set[str]) -> dict:
    summary = {}
    for kind, (gt, col, vintage) in GEO.items():
        ms = sorted((m for m in manifests if m.attributes.get("kind") == kind), key=lambda m: m.retrieved_at)
        if not ms:
            continue
        m = ms[-1]
        prov = Provenance.of([m], f"{kind}_{m.sha256[:12]}", f"{kind}_monthly", ["revised_each_release", "listing_based"])
        s = {"rows": 0, "skipped_rows": 0, "geos": set(), "last_month": None}
        seen = set()
        for r in _rows(data_dir / m.artifact_path):
            per = _month(r["month_date_yyyymm"])
            gid = r[col].strip()
            gid = gid.zfill(5) if gid.isdigit() else gid
            if per is None or len(gid) != 5 or not gid.isdigit() or (gt == "metro" and gid not in metro_codes):
                s["skipped_rows"] += 1
                continue
            if (gid, per[0]) in seen:
                raise ValueError(f"duplicate {kind} row {gid} {per[0]}")
            seen.add((gid, per[0]))
            flags = ["source_quality_flag"] if r.get("quality_flag", "").strip() in ("1", "1.0") else []
            for code, (src, unit) in METRICS.items():
                raw = (r.get(src) or "").strip()
                try:
                    value = float(raw) if raw else None
                except ValueError:
                    value = None
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=vintage, metric_code=code, period_start=per[0],
                      period_end=per[1], period_label=f"{per[0]:%Y-%m}", value=value, unit=unit,
                      observation_type="observed", flags=flags,
                      missing_reason=None if value is not None else "not_published")
                s["rows"] += 1
            s["geos"].add(gid)
            s["last_month"] = max(s["last_month"] or per[0], per[0])
        s["geos"] = len(s["geos"])
        s["last_month"] = str(s["last_month"])
        summary[gt] = s
    return summary
