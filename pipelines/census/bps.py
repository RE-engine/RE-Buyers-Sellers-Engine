"""Census Building Permits Survey (BPS), annual county files (www2.census.gov/econ/bps/County/coYYYYa.txt).

Each annual file holds, per county, buildings, units and construction value authorized by building permits, by
structure type (1, 2, 3-4 and 5+ units). The first twelve value columns are estimates that include Census imputation
for permit offices that did not report every month; the last twelve ("rep") are reported only. The estimates are used
and flagged `includes_imputation`. Permits are authorizations, not starts or completions.

Metros (2023 delineation) are the sum of their member counties, only when every member appears in that year's file
(otherwise null, `incomplete_members`). Connecticut metros therefore start in 2022, when the files switch from the
legacy counties to planning regions.
"""
import csv
from datetime import date, timedelta
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance

HEADER2 = ["Date", "State", "County", "Code", "Code", "Name"] + ["Bldgs", "Units", "Value"] * 8
# metric code -> unit-count columns summed (estimates including imputation)
METRICS = {
    "bps_units_total": (7, 10, 13, 16),
    "bps_units_single_family": (7,),
    "bps_units_multifamily_5plus": (16,),
}


def _lines(path: Path) -> list[list[str]]:
    with open(path, newline="", encoding="latin-1") as f:
        return list(csv.reader(f))


def payload_errors(path: Path, year: int, month: int | None = None) -> list[str]:
    """Quarantine reasons: header changed, wrong survey period (YYYY, or YYYYMM for monthly files), or no county rows."""
    try:
        lines = _lines(path)
    except OSError as e:
        return [f"unreadable: {type(e).__name__}"]
    if len(lines) < 3 or [c.strip() for c in lines[1]][:len(HEADER2)] != HEADER2:
        return [f"schema drift: second header line is not {HEADER2}"]
    body = [r for r in lines[2:] if len(r) >= 18 and r[0].strip().isdigit()]
    if not body:
        return ["no county rows"]
    years = {r[0].strip() for r in body}
    want = f"{year}{month:02d}" if month else str(year)
    if years != {want}:
        return [f"survey years {sorted(years)} != {want}"]
    return []


def parse(path: Path, stats: dict | None = None) -> dict[str, dict[str, int]]:
    """county FIPS -> metric -> units. Some files repeat a county under an alternative name with the same figures
    (2014: Anchorage, Juneau, Sitka, Yakutat, St. Mary's); an identical repeat is dropped and counted, a repeat with
    different figures fails the build."""
    out: dict[str, dict[str, int]] = {}
    for r in _lines(path)[2:]:
        if len(r) < 18 or not r[0].strip().isdigit():
            continue
        fips = r[1].strip().zfill(2) + r[2].strip().zfill(3)
        if len(fips) != 5 or not fips.isdigit():
            continue
        vals = {code: sum(int(r[i].strip() or 0) for i in cols) for code, cols in METRICS.items()}
        if fips in out:
            if out[fips] != vals:
                raise ValueError(f"conflicting duplicate county {fips} in {path.name}")
            if stats is not None:
                stats["identical_duplicates"] = stats.get("identical_duplicates", 0) + 1
            continue
        out[fips] = vals
    return out


# Monthly county files appear about 24-27 days after the month ends (Last-Modified of co2606c-co2610c, read
# 2026-12-07; two releases took 47 and 51 days). Files re-posted later carry a late Last-Modified, so the first
# publication is then estimated at period end + 60 days (flag first_available_estimated).
MONTHLY_MAX_EVIDENCE_DAYS = 75
MONTHLY_ESTIMATED_LAG_DAYS = 60


def _first_available(m: ReleaseManifest, period_end: date) -> tuple[date, list[str]]:
    lm = m.last_modified.date() if m.last_modified else None
    if lm and period_end < lm <= period_end + timedelta(days=MONTHLY_MAX_EVIDENCE_DAYS):
        return lm, []
    return period_end + timedelta(days=MONTHLY_ESTIMATED_LAG_DAYS), ["first_available_estimated"]


def _emit(w, prov, data, metros, period, summary, first=None, flags=()):
    for fips, vals in sorted(data.items()):
        for code, v in vals.items():
            w.add(prov, geo_type="county", geo_id=fips, geo_vintage="census", metric_code=code, value=float(v),
                  unit="housing_units", observation_type="observed", first_available_from=first, flags=list(flags), **period)
    for cbsa, members in sorted(metros.items()):
        complete = members <= data.keys()
        for code in METRICS:
            w.add(prov, geo_type="metro", geo_id=cbsa, geo_vintage="cbsa2023", metric_code=code,
                  value=float(sum(data[c][code] for c in members)) if complete else None,
                  missing_reason=None if complete else "incomplete_members", unit="housing_units",
                  observation_type="derived", flags=["derived_from_member_counties", *flags], first_available_from=first, **period)
        summary["metro_rows"] += 1
        summary["metro_incomplete"] += not complete


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    """Annual files (category '') and monthly files (category 'monthly'). Monthly county values are as first
    published: the annual file, not a revised monthly file, supersedes them, so monthly rows carry no revision
    look-ahead."""
    summary = {"years": [], "months": 0, "first_month": None, "last_month": None, "counties": 0, "metro_rows": 0,
               "metro_incomplete": 0, "identical_duplicates": 0, "monthly_first_available_estimated": 0}
    counties: set[str] = set()
    for m in sorted((m for m in manifests if m.attributes.get("kind") == "bps_county_annual"), key=lambda m: int(m.attributes["year"])):
        y = int(m.attributes["year"])
        prov = Provenance.of([m], f"bps_co{y}a", "bps_county_annual", ["includes_imputation", "permits_not_completions"])
        data = parse(data_dir / m.artifact_path, summary)
        _emit(w, prov, data, metros, dict(period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y)), summary)
        counties |= set(data)
        summary["years"].append(y)
    monthly = [m for m in manifests if m.attributes.get("kind") == "bps_county_monthly"]
    for m in sorted(monthly, key=lambda m: (int(m.attributes["year"]), int(m.attributes["month"]))):
        y, mo = int(m.attributes["year"]), int(m.attributes["month"])
        start = date(y, mo, 1)
        end = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
        first, fl = _first_available(m, end)
        summary["monthly_first_available_estimated"] += bool(fl)
        prov = Provenance.of([m], f"bps_co{y % 100:02d}{mo:02d}c", "bps_county_monthly", ["permits_not_completions", "monthly_county_estimate"])
        data = parse(data_dir / m.artifact_path, summary)
        _emit(w, prov, data, metros, dict(period_start=start, period_end=end, period_label=f"{y}-{mo:02d}", category="monthly"),
              summary, first, fl)
        summary["months"] += 1
        label = f"{y}-{mo:02d}"
        summary["first_month"] = summary["first_month"] or label
        summary["last_month"] = label
    summary["counties"] = len(counties)
    return summary
