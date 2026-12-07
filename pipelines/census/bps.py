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
from datetime import date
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


def payload_errors(path: Path, year: int) -> list[str]:
    """Quarantine reasons: header changed, wrong survey year, or no county rows."""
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
    if years != {str(year)}:
        return [f"survey years {sorted(years)} != {year}"]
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


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    ms = [m for m in manifests if m.attributes.get("kind") == "bps_county_annual"]
    summary = {"years": [], "counties": 0, "metro_rows": 0, "metro_incomplete": 0, "identical_duplicates": 0}
    counties: set[str] = set()
    for m in sorted(ms, key=lambda m: int(m.attributes["year"])):
        y = int(m.attributes["year"])
        prov = Provenance.of([m], f"bps_co{y}a", "bps_county_annual", ["includes_imputation", "permits_not_completions"])
        data = parse(data_dir / m.artifact_path, summary)
        period = dict(period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y))
        for fips, vals in sorted(data.items()):
            for code, v in vals.items():
                w.add(prov, geo_type="county", geo_id=fips, geo_vintage="census", metric_code=code, value=float(v),
                      unit="housing_units", observation_type="observed", **period)
        counties |= set(data)
        for cbsa, members in sorted(metros.items()):
            complete = members <= data.keys()
            for code in METRICS:
                w.add(prov, geo_type="metro", geo_id=cbsa, geo_vintage="cbsa2023", metric_code=code,
                      value=float(sum(data[c][code] for c in members)) if complete else None,
                      missing_reason=None if complete else "incomplete_members", unit="housing_units",
                      observation_type="derived", flags=["derived_from_member_counties"], **period)
            summary["metro_rows"] += 1
            summary["metro_incomplete"] += not complete
        summary["years"].append(y)
    summary["counties"] = len(counties)
    return summary
