"""FHFA National Mortgage Database (NMDB) aggregate statistics: outstanding mortgages, mortgage performance and new
originations, from the public zipped CSVs (https://www.fhfa.gov/data/national-mortgage-database-aggregate-statistics).

Definitions are from FHFA's data dictionary and technical notes (2026Q1 edition, read 2026-12-07):
- NMDB is a 1-in-20 (5%) random sample of closed-end first-lien mortgages reported to a national credit bureau, not
  a census: totals are sample estimates (each loan stands for 20), and investor and manufactured-home loans are
  under-represented. Every row carries `nmdb_5pct_sample`.
- VALUE1 is weighted by mortgage counts and VALUE2 by loan amount. Only VALUE1 is kept (flag `loan_count_weighted`),
  so each statistic is one series.
- FHFA suppresses cells built on fewer than 3 sample loans (SUPPRESSED = 1). They are kept as nulls with
  `suppressed_by_source`, never zero.
- Average property value at origination is "purchase price or appraised value" for mortgaged homes only: never a
  sale price (flag `not_sale_price`).

Kept: the "All Mortgages" market (new originations also split home purchase / refinance, as categories) for the
nation, the four Census regions and the states (outstanding and new), plus FHFA's 100 largest metros (performance):
67 metros and 33 metropolitan divisions (2023 delineation, geo type `metro_division`; FHFA publishes the divisions
of New York, Los Angeles, Chicago, Dallas and other divided metros instead of the whole metro, and they are never
combined into a parent value here).
Census divisions (geo type `census_division`, 1 New England ... 9 Pacific) are kept with the regions.
Not kept: rural/non-rural splits (no such geography here), conforming/jumbo/government
submarkets, VALUE2, race/ethnicity and sex breakdowns of originations (fair-housing safeguard: no outputs keyed to
protected characteristics).
"""
import csv
import io
import zipfile
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance
from pipelines.fhfa.uad import _period as _quarter
from pipelines.geography.keys import STATE_FIPS

HEADER = ["SOURCE", "FREQUENCY", "GEOLEVEL", "GEOID", "GEONAME", "MARKET", "PERIOD", "YEAR", "QUARTER", "MONTH",
          "SUPPRESSED", "SERIESID", "VALUE1"]
REGIONS = {"RNE": "1", "RMW": "2", "RS": "3", "RW": "4"}
DIVISIONS = {"DNE": "1", "DMA": "2", "DENC": "3", "DWNC": "4", "DSA": "5", "DESC": "6", "DWSC": "7", "DMTN": "8", "DPAC": "9"}
SKIPPED_LEVELS = ("Rural/Non-Rural",)
ALL = "All Mortgages"
NEW_MARKETS = {ALL: "all", "All Mortgages (Home Purchase)": "purchase", "All Mortgages (Refinance)": "refinance"}

# kind -> (frequency, {SERIESID: (metric, unit, scale, markets kept, extra flags)})
_ALL_NEW = tuple(NEW_MARKETS)
SERIES = {
    "nmdb_outstanding": ("quarter", {
        "TOT_LOANS": ("nmdb_outstanding_mortgages", "thousand", 1.0, (ALL,), ["sample_estimate"]),
        "TOT_UPB": ("nmdb_outstanding_balance", "billion USD", 1.0, (ALL,), ["sample_estimate"]),
        "AVE_PAYMENT": ("nmdb_avg_mortgage_payment", "USD", 1.0, (ALL,), []),
        "AVE_MTMLTV": ("nmdb_avg_mark_to_market_ltv", "percent", 1.0, (ALL,), []),
        "PCT_MTMLTV_LE60": ("nmdb_share_ltv_60_or_less", "percent", 1.0, (ALL,), []),
        "PCT_MTMLTV_GT100": ("nmdb_share_ltv_over_100", "percent", 1.0, (ALL,), []),
        "AVE_INTRATE": ("nmdb_avg_outstanding_rate", "percent", 1.0, (ALL,), []),
        "PCT_INTRATE_LT_3": ("nmdb_share_rate_below_3", "percent", 1.0, (ALL,), []),
        "PCT_INTRATE_3_4": ("nmdb_share_rate_3_to_4", "percent", 1.0, (ALL,), []),
        "PCT_INTRATE_4_5": ("nmdb_share_rate_4_to_5", "percent", 1.0, (ALL,), []),
        "PCT_INTRATE_5_6": ("nmdb_share_rate_5_to_6", "percent", 1.0, (ALL,), []),
        "PCT_INTRATE_GE_6": ("nmdb_share_rate_6_plus", "percent", 1.0, (ALL,), []),
        "AVE_VANTAGESCR": ("nmdb_avg_credit_score", "score", 1.0, (ALL,), []),
        "AVE_AGE_LOAN": ("nmdb_avg_loan_age", "months", 1.0, (ALL,), []),
        "PCT_GOVERNMENT": ("nmdb_share_government_loans", "percent", 1.0, (ALL,), []),
    }),
    "nmdb_performance": ("quarter", {
        "P3089DL": ("nmdb_share_30_89_days_past_due", "percent", 1.0, (ALL,), []),
        "P90DL": ("nmdb_share_90_plus_days_past_due", "percent", 1.0, (ALL,), []),
        "PFORECL": ("nmdb_share_foreclosure_bankruptcy", "percent", 1.0, (ALL,), []),
        "PFORB": ("nmdb_share_forbearance", "percent", 1.0, (ALL,), []),
    }),
    "nmdb_new": ("year", {
        "TOT_ORIG": ("nmdb_originations", "thousand", 1.0, _ALL_NEW, ["sample_estimate"]),
        "TOT_LOANAMT": ("nmdb_origination_volume", "million USD", 1.0, _ALL_NEW, ["sample_estimate"]),
        "AVE_LOANAMT": ("nmdb_avg_origination_amount", "USD", 1000.0, _ALL_NEW, []),
        "AVE_PROPVAL": ("nmdb_avg_origination_property_value", "USD", 1000.0, _ALL_NEW, ["not_sale_price"]),
        "AVE_LTV": ("nmdb_avg_origination_ltv", "percent", 1.0, _ALL_NEW, []),
        "AVE_DTI": ("nmdb_avg_origination_dti", "percent", 1.0, _ALL_NEW, []),
        "AVE_VANTAGESCR": ("nmdb_avg_origination_credit_score", "score", 1.0, _ALL_NEW, []),
        "AVE_INTRATE": ("nmdb_avg_origination_rate", "percent", 1.0, _ALL_NEW, []),
        "AVE_PAYMENT": ("nmdb_avg_origination_payment", "USD", 1.0, _ALL_NEW, []),
        "AVE_AGE_BORROWER": ("nmdb_avg_borrower_age", "years", 1.0, _ALL_NEW, []),
        "PCT_FTHB": ("nmdb_first_time_buyer_share", "percent", 1.0, ("All Mortgages (Home Purchase)",), []),
        "PCT_REFI": ("nmdb_refinance_share", "percent", 1.0, (ALL,), []),
    }),
}
BASE_FLAGS = ["nmdb_5pct_sample", "loan_count_weighted"]
LEVELS = {"nmdb_outstanding": {"National", "Census Region", "State"},
          "nmdb_performance": {"National", "Census Region", "State", "Metro"},
          "nmdb_new": {"National", "Census Region", "State"}}


def _rows(path: Path):
    with zipfile.ZipFile(path) as z:
        member = next(i for i in z.infolist() if i.filename.endswith(".csv"))
        with z.open(member) as raw:
            yield from csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""))


def payload_errors(path: Path, kind: str) -> list[str]:
    """Header, every configured series and every kept geography level present (one streaming pass)."""
    try:
        it = _rows(path)
        header = next(it, [])
        if header[:len(HEADER)] != HEADER:
            return [f"schema drift: header {header[:len(HEADER)]}"]
        seen, levels = set(), set()
        for r in it:
            if len(r) >= len(HEADER):
                seen.add(r[11])
                levels.add(r[2])
        missing = sorted(set(SERIES[kind][1]) - seen)
        if missing:
            return [f"schema drift: series {missing} not found"]
        if LEVELS[kind] - levels:
            return [f"schema drift: geography levels {sorted(LEVELS[kind] - levels)} not found"]
    except (zipfile.BadZipFile, OSError, EOFError, StopIteration, KeyError) as e:  # quarantine, never crash
        return [f"unreadable archive: {type(e).__name__}"]
    return []


def _geo(level: str, gid: str, metros: set[str], divisions: set[str]) -> tuple[str, str] | None:
    if level == "National":
        return ("nation", "1") if gid == "USA" else None
    if level == "Census Region":
        return ("region", REGIONS[gid]) if gid in REGIONS else None
    if level == "Census Division":
        return ("census_division", DIVISIONS[gid]) if gid in DIVISIONS else None
    if level == "State":
        return ("state", STATE_FIPS[gid]) if gid in STATE_FIPS and gid != "PR" else None
    if level == "Metro":
        return ("metro", gid) if gid in metros else ("metro_division", gid) if gid in divisions else None
    return None


def transform(manifests: list[ReleaseManifest], data_dir: Path, w, metros, divisions=()) -> dict:
    """Write the kept NMDB statistics; the newest manifest of each file kind wins (files are revised in place)."""
    latest: dict[str, ReleaseManifest] = {}
    for m in manifests:
        k = m.attributes.get("kind")
        if m.source_id == "fhfa_nmdb" and k in SERIES and (k not in latest or m.retrieved_at > latest[k].retrieved_at):
            latest[k] = m
    metro_ids, division_ids = set(metros), set(divisions)
    summary: dict[str, dict] = {}
    for kind, m in sorted(latest.items()):
        freq, series = SERIES[kind]
        prov = Provenance.of([m], f"{kind}_{m.sha256[:12]}", kind, list(BASE_FLAGS))
        s = summary[kind] = {"rows": 0, "suppressed": 0, "skipped_levels": 0, "metro_division_rows": 0,
                             "unmatched_geographies": set(), "metrics": set()}
        it = _rows(data_dir / m.artifact_path)
        next(it)
        for r in it:
            if len(r) < len(HEADER):
                continue
            level, gid, name, market, year, quarter, supp, sid, v1 = r[2], r[3], r[4], r[5], r[7], r[8], r[10], r[11], r[12]
            spec = series.get(sid)
            if spec is None or market not in spec[3]:
                continue
            if level in SKIPPED_LEVELS:
                s["skipped_levels"] += 1
                continue
            geo = _geo(level, gid, metro_ids, division_ids)
            if geo is None:
                s["unmatched_geographies"].add(f"{level}:{gid} {name}")
                continue
            s["metro_division_rows"] += geo[0] == "metro_division"
            if not year.isdigit() or (freq == "quarter" and quarter not in ("1", "2", "3", "4")):
                s["unmatched_geographies"].add(f"period:{year}Q{quarter}")
                continue
            metric, unit, scale, _, flags = spec
            value, reason = None, None
            if supp.strip() == "1":
                reason = "suppressed_by_source"
                s["suppressed"] += 1
            elif v1.strip() == "":
                reason = "not_published"
            else:
                try:
                    value = round(float(v1) * scale, 6)
                except ValueError:
                    reason = "schema_drift"
            y = int(year)
            start, end, label = _quarter(y, int(quarter)) if freq == "quarter" else (date(y, 1, 1), date(y, 12, 31), str(y))
            gt, g = geo
            w.add(prov, geo_type=gt, geo_id=g, geo_vintage="cbsa2023" if gt.startswith("metro") else "census", metric_code=metric,
                  category="" if kind != "nmdb_new" else NEW_MARKETS[market], period_start=start, period_end=end,
                  period_label=label, value=value, unit=unit, observation_type="observed", flags=flags,
                  missing_reason=reason)
            s["rows"] += 1
            s["metrics"].add(metric)
        s["unmatched_geographies"] = sorted(s["unmatched_geographies"])
        s["metrics"] = len(s["metrics"])
    return summary
