"""Census Building Permits Survey, annual permit-office files by region (econ/bps/Place/<Region>/<rr>YYYYa.txt).

A row is a permit-issuing jurisdiction (a city, town, township or a county's unincorporated area), identified by
state + the survey's 6-digit ID. That is not a Census place: the file's FIPS place and MCD codes are kept as
relationships (permit_office -> place / county_subdivision), never as the office's identity, and no value is moved
onto a place. Units are the estimates including Census imputation for offices that did not report all months
(flag `includes_imputation`); the reported-only columns are not used. Permits are authorizations, not starts.
"""
import csv
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

HEADER2_START = ["Date", "Code", "ID", "Code", "Code", "Code", "Code"]
UNITS = {"bps_units_total": (18, 21, 24, 27), "bps_units_single_family": (18,), "bps_units_multifamily_5plus": (27,)}
MIN_COLUMNS = 41


def _lines(path: Path) -> list[list[str]]:
    with open(path, newline="", encoding="latin-1") as f:
        return list(csv.reader(f))


def _body(lines):
    return [r for r in lines[2:] if len(r) >= MIN_COLUMNS and r[0].strip().isdigit()]


def payload_errors(path: Path, year: int) -> list[str]:
    try:
        lines = _lines(path)
    except OSError as e:
        return [f"unreadable: {type(e).__name__}"]
    if len(lines) < 3 or [c.strip() for c in lines[1]][:len(HEADER2_START)] != HEADER2_START:
        return ["schema drift: second header line changed"]
    body = _body(lines)
    if not body:
        return ["no permit-office rows"]
    years = {r[0].strip() for r in body}
    return [] if years == {str(year)} else [f"survey years {sorted(years)} != {year}"]


def _int(s: str) -> int:
    s = s.strip()
    return int(s) if s else 0


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    """Emit permit-office rows into a small-area writer. Returns a summary plus `names`, `links` and `county` (each
    office's county in its latest survey year) for the store."""
    ms = sorted((m for m in manifests if m.attributes.get("kind") == "bps_place_annual"),
                key=lambda m: (int(m.attributes["year"]), m.attributes["region"]))
    summary: dict = {"years": sorted({int(m.attributes["year"]) for m in ms}), "rows": 0, "offices": set(),
                     "identical_duplicates": 0, "names": {}, "links": set(),
                     "county": {}}
    by_year: dict[int, list] = {}
    for m in ms:
        by_year.setdefault(int(m.attributes["year"]), []).append(m)
    for y, year_ms in by_year.items():
        # One release per survey year: its four regional files share one provenance (lineage lists them all).
        prov = Provenance.of(year_ms, f"bps_place_{y}a", "bps_place_annual", ["includes_imputation", "permits_not_completions"])
        seen: dict[str, dict] = {}
        for r in (r for m in year_ms for r in _body(_lines(data_dir / m.artifact_path))):
            st, office, county = r[1].strip().zfill(2), r[2].strip().zfill(6), r[3].strip().zfill(3)
            if not (st.isdigit() and office.isdigit() and county.isdigit() and len(st) == 2 and len(office) == 6):
                continue
            gid = st + office
            vals = {code: sum(_int(r[i]) for i in cols) for code, cols in UNITS.items()}
            if gid in seen:
                if seen[gid] != vals:
                    raise ValueError(f"conflicting duplicate permit office {gid} in survey year {y}")
                summary["identical_duplicates"] += 1
                continue
            seen[gid] = vals
            county_fips = st + county
            for code, v in vals.items():
                w.add(prov, geo_type="permit_office", geo_id=gid, geo_vintage="bps", metric_code=code,
                      period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y), value=float(v),
                      unit="housing_units", observation_type="observed", county_fips=county_fips)
                summary["rows"] += 1
            summary["names"][gid] = r[16].strip()
            summary["county"][gid] = county_fips  # years ascend: the latest survey year's county wins
            place, mcd = r[5].strip(), r[6].strip()
            if place.isdigit() and int(place) and int(place) < 99990:  # 99990/99999: remainder or none
                summary["links"].add((gid, "place", st + place.zfill(5), "fips_place"))
            if mcd.isdigit() and int(mcd) and int(mcd) < 99990:
                summary["links"].add((gid, "county_subdivision", county_fips + mcd.zfill(5), "fips_mcd"))
            summary["links"].add((gid, "county", county_fips, "census"))
        summary["offices"] |= set(seen)
    summary["offices"] = len(summary["offices"])
    return summary
