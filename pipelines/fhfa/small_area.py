"""FHFA developmental house price indexes below the county: five-digit ZIP (annual), three-digit ZIP (quarterly) and
census tract (annual). All are all-transactions, not seasonally adjusted, re-estimated each release.

These are repeat-sales indexes of conforming-loan properties, never prices: an index level compares an area with
itself over time, and only the annual change compares areas. FHFA ZIP files use USPS ZIP codes (geo types `zip`,
`zip3`), which are delivery routes, not the Census ZCTAs of the ACS. The three-digit ZIP file substitutes the metro or
state non-metro index where the ZIP sample is thin; those rows keep the value but carry `substituted_area_index`.

Tract vintage: the tract file's IDs were matched on 2026-12-07 against the ACS tract lists: 63,917 of 63,930 are 2020
tracts and 12 exist only in the 2010 list, so values are keyed to census2020 (docs/nationwide/geography.md).
"""
import calendar
import csv
from datetime import date, datetime
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance
from pipelines.common.xlsx import rows

ZIP5_HEADER = ["Five-Digit ZIP Code", "Year", "Annual Change (%)", "HPI", "HPI with 1990 base", "HPI with 2000 base"]
ZIP3_HEADER = ["Three-Digit ZIP Code", "Year", "Quarter", "Index (NSA)", "Index Type"]
TRACT_HEADER = ["tract", "state_abbr", "year", "annual_change", "hpi", "hpi1990", "hpi2000"]
NATIVE_ZIP3 = "Native 3-Digit ZIP index"
BASE_FLAGS = ["revised_each_release", "developmental_index", "not_seasonally_adjusted", "all_transactions_index",
              "index_not_price"]


def _stated_update(path: Path) -> date | None:
    for i, r in enumerate(rows(path)):
        cell = (r[0] or "").strip() if r else ""
        if cell.lower().startswith("last updated:"):
            try:
                return datetime.strptime(cell.split(":", 1)[1].strip().rstrip("."), "%B %d, %Y").date()
            except ValueError:
                return None
        if i > 30:
            return None
    return None


def _provenance(m: ReleaseManifest, product: str, updated: date | None) -> Provenance:
    prov = Provenance.of([m], f"{m.release_id}_{updated:%Y%m%d}" if updated else m.release_id, product, list(BASE_FLAGS))
    if prov.available_from is None and updated:
        prov.available_from = updated  # the workbook's own stated update date (as for the county workbook)
        prov.flags.append("available_from_source_stated")
        prov.availability_basis = "source_stated_date"
    return prov


def _num(raw) -> tuple[float | None, str | None]:
    s = (raw or "").strip()
    try:
        return float(s), None
    except ValueError:
        return None, "suppressed_by_source"  # "." = sample too small


def _annual(w, prov, geo_type: str, geo_id: str, vintage: str, prefix: str, year: int, change, index, base2000) -> int:
    n = 0
    for code, raw, unit in ((f"{prefix}_annual_change", change, "percent"), (f"{prefix}_index", index, "index"),
                            (f"{prefix}_2000_base", base2000, "index")):
        if (raw or "").strip() == "":
            continue  # blank: first recorded year (no change) or no 2000 value (index starts later)
        value, reason = _num(raw)
        flags = ["base_first_recorded_year"] if code.endswith("_index") else []
        w.add(prov, geo_type=geo_type, geo_id=geo_id, geo_vintage=vintage, metric_code=code,
              period_start=date(year, 1, 1), period_end=date(year, 12, 31), period_label=str(year), value=value,
              unit=unit, observation_type="observed", missing_reason=reason, flags=flags)
        n += 1
    return n


def _header_index(path: Path, header: list[str]) -> int | None:
    for i, r in enumerate(rows(path)):
        if [(c or "").strip() for c in r][:len(header)] == header:
            return i
        if i > 30:
            return None
    return None


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    """Emit into a small-area writer. Only the latest retrieval of each file is used (history is restated)."""
    latest: dict[str, ReleaseManifest] = {}
    for m in manifests:
        k = m.attributes.get("kind")
        if k in ("fhfa_zip5_annual", "fhfa_zip3_quarterly", "fhfa_tract_annual"):
            if k not in latest or m.retrieved_at > latest[k].retrieved_at:
                latest[k] = m
    summary: dict[str, dict] = {}
    if m := latest.get("fhfa_zip5_annual"):
        path = data_dir / m.artifact_path
        hdr = _header_index(path, ZIP5_HEADER)
        if hdr is None:
            raise ValueError("FHFA ZIP5 workbook header changed")
        updated = _stated_update(path)
        prov = _provenance(m, "fhfa_hpi_zip5", updated)
        s = summary["zip5"] = {"rows": 0, "areas": set(), "skipped": 0, "updated": str(updated)}
        for i, r in enumerate(rows(path)):
            if i <= hdr:
                continue
            r = (r + [None] * 6)[:6]
            z, y = (r[0] or "").strip(), (r[1] or "").strip()
            if not (len(z) == 5 and z.isdigit() and y.isdigit()):
                s["skipped"] += 1
                continue
            s["rows"] += _annual(w, prov, "zip", z, "usps_zip", "fhfa_hpi_zip5", int(y), r[2], r[3], r[5])
            s["areas"].add(z)
    if m := latest.get("fhfa_zip3_quarterly"):
        path = data_dir / m.artifact_path
        hdr = _header_index(path, ZIP3_HEADER)
        if hdr is None:
            raise ValueError("FHFA ZIP3 workbook header changed")
        prov = _provenance(m, "fhfa_hpi_zip3", None)
        s = summary["zip3"] = {"rows": 0, "areas": set(), "substituted": 0, "skipped": 0}
        for i, r in enumerate(rows(path)):
            if i <= hdr:
                continue
            r = (r + [None] * 5)[:5]
            z, y, q = (r[0] or "").strip(), (r[1] or "").strip(), (r[2] or "").strip()
            if not (z.isdigit() and len(z) <= 3 and y.isdigit() and q in ("1", "2", "3", "4")):
                s["skipped"] += 1
                continue
            z = z.zfill(3)
            y, q = int(y), int(q)
            value, reason = _num(r[3])
            kind = (r[4] or "").strip()
            flags = [] if kind == NATIVE_ZIP3 else ["substituted_area_index"]
            s["substituted"] += bool(flags)
            end_month = 3 * q
            w.add(prov, geo_type="zip3", geo_id=z, geo_vintage="usps_zip3", metric_code="fhfa_hpi_zip3_index",
                  period_start=date(y, end_month - 2, 1),
                  period_end=date(y, end_month, calendar.monthrange(y, end_month)[1]),
                  period_label=f"{y}Q{q}", value=value, unit="index", observation_type="observed",
                  missing_reason=reason, flags=flags + ["base_first_recorded_quarter"])
            s["rows"] += 1
            s["areas"].add(z)
    if m := latest.get("fhfa_tract_annual"):
        path = data_dir / m.artifact_path
        prov = _provenance(m, "fhfa_hpi_tract", None)
        s = summary["tract"] = {"rows": 0, "areas": set(), "skipped": 0}
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            if [c.strip() for c in next(reader)] != TRACT_HEADER:
                raise ValueError("FHFA tract file header changed")
            for r in reader:
                if len(r) != len(TRACT_HEADER):
                    s["skipped"] += 1
                    continue
                t, y = r[0].strip(), r[2].strip()
                if not (len(t) == 11 and t.isdigit() and y.isdigit()):
                    s["skipped"] += 1
                    continue
                s["rows"] += _annual(w, prov, "tract", t, "census2020", "fhfa_hpi_tract", int(y), r[3], r[4], r[6])
                s["areas"].add(t)
    for v in summary.values():
        v["areas"] = len(v["areas"])
    return summary
