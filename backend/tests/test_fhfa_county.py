"""FHFA annual county HPI: the .xlsx reader, the transform and ingest validation. Workbooks here are synthetic."""
import io
import zipfile
from datetime import date

from backend.tests.conftest import one, run_transform
from pipelines.common.manifest import SourceSpec
from pipelines.common.validation import validate_release
from pipelines.common.xlsx import rows
from pipelines.fhfa import county

HDR = county.HEADER


def workbook(sheet_rows: list[list[str | None]], updated: str = "Last updated: March 31, 2026.", hdr: list[str] = HDR) -> bytes:
    """Shared strings for text, inline numbers; None cells are omitted, as Excel does."""
    strings: list[str] = []
    cells_xml = []
    all_rows = [["HPI for Counties"], [updated], hdr] + sheet_rows
    for i, r in enumerate(all_rows, start=1):
        cells = []
        for j, v in enumerate(r):
            if v is None:
                continue
            ref = f"{chr(65 + j)}{i}"
            if v.replace(".", "", 1).replace("-", "", 1).isdigit() and j >= 3:
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                strings.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
        cells_xml.append(f'<row r="{i}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(cells_xml)}</sheetData></worksheet>')
    return buf.getvalue()


DATA = [["TX", "Travis", "48453", "1999", None, "100", "80", None],  # first year: no change, starts before 2000 base
        ["TX", "Travis", "48453", "2025", "-1.7", "300", "250", "356.32"],
        ["TX", "Loving", "48301", "2025", ".", ".", ".", "."],  # suppressed: small sample
        ["Note", None, None, None, None, None, None, None]]


def test_reader_places_cells_by_reference(tmp_path):
    p = tmp_path / "w.xlsx"
    p.write_bytes(workbook(DATA))
    got = list(rows(p))
    assert got[2] == HDR and got[3][:5] == ["TX", "Travis", "48453", "1999", None] and got[3][5] == "100"


def test_transform_values_suppression_and_stated_date(tmp_path, mk):
    m = mk("fhfa_hpi", "hpi_county_annual", workbook(DATA), {"kind": "fhfa_county_annual"}, suffix=".xlsx")
    summary = {}
    con = run_transform(tmp_path, lambda w: summary.update(county.transform([m], tmp_path, w)))
    assert summary["counties"] == 2 and summary["skipped"] == 1 and summary["updated"] == "2026-03-31"
    v, rel, avail, flags = one(con, "SELECT value, release_id, available_from, quality_flags FROM observations "
                                    "WHERE geo_id='48453' AND metric_code='fhfa_hpi_county_annual_change'")
    assert (v, rel, avail) == (-1.7, "fhfa_county_20260331", date(2026, 3, 31))
    assert "developmental_index" in flags and "available_from_source_stated" in flags
    assert one(con, "SELECT DISTINCT availability_basis FROM observations")[0] == "source_stated_date"
    assert one(con, "SELECT value FROM observations WHERE geo_id='48453' AND metric_code='fhfa_hpi_county_2000_base'")[0] == 356.32
    assert one(con, "SELECT count(*) FROM observations WHERE period_label='1999'")[0] == 0  # no change, no 2000 base
    assert {r[0] for r in con.execute("SELECT missing_reason FROM observations WHERE geo_id='48301'").fetchall()} == {"suppressed_by_source"}
    assert not con.execute("SELECT 1 FROM observations WHERE value = 0").fetchall()


def test_header_drift_or_missing_date_is_quarantined(tmp_path, mk):
    spec = SourceSpec(source_id="fhfa_hpi", release_id="hpi_county_annual", url="https://example.test/c.xlsx",
                      required_members=["xl/worksheets/sheet1.xml", "xl/sharedStrings.xml"], attributes={"kind": "fhfa_county_annual"})
    good = mk("fhfa_hpi", "hpi_county_annual", workbook(DATA), {"kind": "fhfa_county_annual"}, suffix=".xlsx", validated=False)
    assert validate_release(good, spec, tmp_path).status == "valid"
    drifted = workbook(DATA, hdr=[h.replace("Annual Change (%)", "Annual Change, %") for h in HDR])
    bad = mk("fhfa_hpi", "hpi_county_annual", drifted, {"kind": "fhfa_county_annual"}, suffix=".xlsx", validated=False)
    r = validate_release(bad, spec, tmp_path)
    assert r.status == "quarantined" and any("schema drift" in e for e in r.errors)
    undated = mk("fhfa_hpi", "hpi_county_annual", workbook(DATA, updated="Revised"), {"kind": "fhfa_county_annual"}, suffix=".xlsx",
                 validated=False)
    assert validate_release(undated, spec, tmp_path).status == "quarantined"


def test_corrupt_archive_is_quarantined_not_crashed(tmp_path, mk):
    spec = SourceSpec(source_id="fhfa_hpi", release_id="hpi_county_annual", url="https://example.test/c.xlsx",
                      required_members=["xl/worksheets/sheet1.xml"], attributes={"kind": "fhfa_county_annual"})
    raw = workbook(DATA).replace(b"Travis", b"TravisXX")  # stored member grows: offsets no longer match
    m = mk("fhfa_hpi", "hpi_county_annual", raw, {"kind": "fhfa_county_annual"}, suffix=".xlsx", validated=False)
    r = validate_release(m, spec, tmp_path)
    assert r.status == "quarantined" and any("archive" in e for e in r.errors)
