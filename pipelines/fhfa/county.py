"""FHFA annual county house price indexes (all-transactions, not seasonally adjusted; developmental).

FHFA publishes these as an .xlsx workbook. Every release re-estimates history, so one release's values are kept with
`revised_each_release`. The workbook states its own update date ("Last updated: March 31, 2026"), which becomes the
availability date because the download carries no Last-Modified header. Index levels compare a county with itself
over time only; the annual change is comparable across counties.
"""
from datetime import date, datetime
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.common.xlsx import rows

HEADER = ["State", "County", "FIPS code", "Year", "Annual Change (%)", "HPI", "HPI with 1990 base", "HPI with 2000 base"]


def _scan(path: Path) -> tuple[date | None, int | None, list]:
    updated, header_at, head = None, None, []
    for i, r in enumerate(rows(path)):
        cells = [(c or "").strip() for c in r]
        if cells and cells[0].lower().startswith("last updated:"):
            try:
                updated = datetime.strptime(cells[0].split(":", 1)[1].strip().rstrip("."), "%B %d, %Y").date()
            except ValueError:
                updated = None
        if cells[:len(HEADER)] == HEADER:
            return updated, i, cells
        head.append(cells)
        if i > 30:
            break
    return updated, None, head


def payload_errors(path: Path) -> list[str]:
    """Reasons to quarantine a county workbook: unreadable, header changed, or no stated update date."""
    try:
        updated, header_at, _ = _scan(path)
    except Exception as e:  # noqa: BLE001 - any parse failure quarantines the artifact
        return [f"unreadable workbook: {type(e).__name__}"]
    errors = []
    if header_at is None:
        errors.append(f"schema drift: header {HEADER} not found")
    if updated is None:
        errors.append("no 'Last updated' date in the workbook")
    return errors


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter) -> dict:
    ms = sorted((m for m in manifests if m.attributes.get("kind") == "fhfa_county_annual"), key=lambda m: m.retrieved_at)
    if not ms:
        return {}
    m = ms[-1]
    path = data_dir / m.artifact_path
    updated, header_at, _ = _scan(path)
    if header_at is None:
        raise ValueError("FHFA county workbook header changed")
    prov = Provenance.of([m], f"fhfa_county_{updated:%Y%m%d}" if updated else "fhfa_county", "fhfa_hpi_county",
                         ["revised_each_release", "developmental_index", "not_seasonally_adjusted"])
    if prov.available_from is None and updated:
        prov.available_from = updated  # the source's own stated update date
        prov.flags.append("available_from_source_stated")
        prov.availability_basis = "source_stated_date"
    summary = {"rows": 0, "counties": set(), "missing": 0, "skipped": 0}
    for i, r in enumerate(rows(path)):
        if i <= header_at:
            continue
        r = (r + [None] * 8)[:8]
        fips, year = (r[2] or "").strip(), (r[3] or "").strip()
        if not (len(fips) == 5 and fips.isdigit() and year.isdigit()):
            summary["skipped"] += 1
            continue
        y = int(year)
        for code, raw, unit in (("fhfa_hpi_county_annual_change", r[4], "percent"), ("fhfa_hpi_county_2000_base", r[7], "index")):
            raw = (raw or "").strip()
            if raw == "" and code == "fhfa_hpi_county_2000_base":
                continue  # blank: the county index starts after 2000, so no 2000-based value exists
            if raw == "" and code == "fhfa_hpi_county_annual_change":
                continue  # first recorded year: no change
            try:
                value, reason = float(raw), None
            except ValueError:
                value, reason = None, "suppressed_by_source"  # "." = sample too small
            w.add(prov, geo_type="county", geo_id=fips, geo_vintage="census", metric_code=code, period_start=date(y, 1, 1),
                  period_end=date(y, 12, 31), period_label=str(y), value=value, unit=unit, observation_type="observed",
                  missing_reason=reason)
            summary["rows"] += 1
            summary["missing"] += reason is not None
        summary["counties"].add(fips)
    summary["counties"] = len(summary["counties"])
    summary["updated"] = str(updated)
    return summary
