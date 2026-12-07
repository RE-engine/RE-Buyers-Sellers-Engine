"""Census BPS, BLS QCEW, Freddie Mac PMMS and the approval-gated Realtor.com inventory: parsers, transforms,
validation and catalog gating. All payloads here are synthetic, in the publishers' layouts."""
import io
import zipfile
from datetime import date, datetime, timezone

import pytest
import yaml

from backend.tests.conftest import one, run_transform
from pipelines.bls import qcew
from pipelines.census import bps
from pipelines.common import catalog
from pipelines.common.manifest import SourceSpec
from pipelines.common.validation import validate_release
from pipelines.freddie import pmms
from pipelines.realtor import inventory

# ---------- Census Building Permits Survey ----------
BPS_H1 = "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,, 5+units rep"
BPS_H2 = "Date,State,County,Code,Code,Name," + ",".join(["Bldgs,Units,Value"] * 8)


def bps_file(rows: list[str], year: int = 2024) -> str:
    return "\r\n".join([BPS_H1, BPS_H2, " "] + [r.replace("{y}", str(year)) for r in rows]) + "\r\n"


ROW_A = "{y},48,453,3,7,Travis County                 ,100,100,1,2,4,1,0,0,0,10,200,5," + ",".join(["0"] * 12)
ROW_B = "{y},48,491,3,7,Williamson County             ,50,50,1,0,0,0,1,3,1,0,0,0," + ",".join(["0"] * 12)
METROS = {"12420": {"48453", "48491"}, "99999": {"48453", "01001"}}


def test_bps_values_metro_sums_and_incomplete_members(tmp_path, mk):
    m = mk("building_permits", "co2024a", bps_file([ROW_A, ROW_B]), {"kind": "bps_county_annual", "year": 2024}, suffix=".txt")
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(bps.transform([m], tmp_path, w, METROS)))
    assert one(con, "SELECT value FROM observations WHERE geo_id='48453' AND metric_code='bps_units_total'")[0] == 304
    assert one(con, "SELECT value FROM observations WHERE geo_id='48453' AND metric_code='bps_units_multifamily_5plus'")[0] == 200
    v, otype, flags = one(con, "SELECT value, observation_type, quality_flags FROM observations WHERE geo_id='12420' AND metric_code='bps_units_total'")
    assert (v, otype) == (304 + 53, "derived") and "derived_from_member_counties" in flags and "includes_imputation" in flags
    v, reason = one(con, "SELECT value, missing_reason FROM observations WHERE geo_id='99999' AND metric_code='bps_units_total'")
    assert v is None and reason == "incomplete_members"
    assert s["metro_incomplete"] == 1 and s["counties"] == 2


def test_bps_identical_duplicate_dropped_conflicting_duplicate_fails(tmp_path, mk):
    renamed = ROW_A.replace("Travis County                 ", "Travis Co.")
    m = mk("building_permits", "co2014a", bps_file([ROW_A, renamed], 2014), {"kind": "bps_county_annual", "year": 2014}, suffix=".txt")
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(bps.transform([m], tmp_path, w, {})))
    assert s["identical_duplicates"] == 1
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='bps_units_total'")[0] == 1
    conflicting = ROW_A.replace(",100,100,", ",101,101,")
    m2 = mk("building_permits", "co2015a", bps_file([ROW_A, conflicting], 2015), {"kind": "bps_county_annual", "year": 2015}, suffix=".txt")
    with pytest.raises(ValueError, match="conflicting duplicate"):
        run_transform(tmp_path, lambda w: bps.transform([m2], tmp_path, w, {}))


def test_bps_header_drift_and_wrong_year_quarantined(tmp_path, mk):
    spec = SourceSpec(source_id="building_permits", release_id="co2024a", url="https://example.test/co2024a.txt",
                      required_columns=["Survey", "FIPS", "County", "1-unit", "5+ units"], attributes={"kind": "bps_county_annual", "year": 2024})
    good = mk("building_permits", "co2024a", bps_file([ROW_A]), suffix=".txt", validated=False)
    assert validate_release(good, spec, tmp_path).status == "valid"
    wrong_year = mk("building_permits", "co2024a", bps_file([ROW_A], 2023), suffix=".txt", validated=False)
    r = validate_release(wrong_year, spec, tmp_path)
    assert r.status == "quarantined" and "survey years" in r.errors[0]
    drift = mk("building_permits", "co2024a", bps_file([ROW_A]).replace("Bldgs,Units,Value", "Buildings,Units,Value", 1), suffix=".txt", validated=False)
    assert validate_release(drift, spec, tmp_path).status == "quarantined"


def test_bps_monthly_category_flags_and_first_available(tmp_path, mk):
    def month(m_, lm):
        return mk("building_permits", f"co24{m_:02d}c", bps_file([ROW_A], 2024).replace("2024,", f"2024{m_:02d},"),
                  {"kind": "bps_county_monthly", "year": 2024, "month": m_}, suffix=".txt", last_modified=lm)
    near = month(3, datetime(2024, 4, 24, tzinfo=timezone.utc))  # posted 24 days after the month: the evidence is used
    late = month(4, datetime(2025, 9, 1, tzinfo=timezone.utc))  # re-posted much later: the first posting is estimated
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(bps.transform([near, late], tmp_path, w, {})))
    rows = con.execute("""SELECT period_end, category, first_available_from, quality_flags FROM observations
                          WHERE metric_code = 'bps_units_total' ORDER BY 1""").fetchall()
    assert [(str(r[0]), r[1], str(r[2])) for r in rows] == [("2024-03-31", "monthly", "2024-04-24"), ("2024-04-30", "monthly", "2024-06-29")]
    assert "monthly_county_estimate" in rows[0][3] and "first_available_estimated" not in rows[0][3]
    assert "first_available_estimated" in rows[1][3]
    assert s["months"] == 2 and s["monthly_first_available_estimated"] == 1


def test_bps_monthly_survey_month_checked(tmp_path, mk):
    p = tmp_path / "co2403c.txt"
    p.write_text(bps_file([ROW_A], 2024).replace("2024,", "202403,"))
    assert bps.payload_errors(p, 2024, 3) == []
    assert bps.payload_errors(p, 2024, 4)


def test_bps_monthly_catalog_range_and_exclusions():
    specs = catalog._bps({"base": "https://example.test/", "terms_url": "t", "annual_years": [2024],
                          "monthly": {"from": "2014-11", "through": "2015-05", "exclude": ["2015-04"]}})
    ids = [s.release_id for s in specs]
    assert ids == ["co2024a", "co1411c", "co1412c", "co1501c", "co1502c", "co1503c", "co1505c"]


# ---------- BLS QCEW ----------
QCEW_HDR = ",".join(f'"{c}"' for c in qcew.REQUIRED)


def qrow(area, agg, emp, wages, estabs=10, own="0", disc="", year=2024):
    pay = round(wages / emp) if emp else ""
    return f'"{area}","{own}","10","{agg}","{year}","A","{disc}",{estabs},{emp},{wages},{pay}'


def qcew_file(rows):
    return "\n".join([QCEW_HDR] + rows) + "\n"


def test_qcew_levels_metro_derivation_and_suppression(tmp_path, mk):
    rows = [qrow("US000", 10, 1000, 60000), qrow("48000", 50, 500, 30000), qrow("48453", 70, 300, 24000),
            qrow("48491", 70, 100, 6000), qrow("48999", 70, 5, 100), qrow("48453", 71, 50, 1, own="1"),
            qrow("01001", 70, "", "", disc="N")]
    m = mk("bls_qcew", "qcew_2024_annual", qcew_file(rows), {"kind": "bls_qcew_annual", "year": 2024})
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(qcew.transform([m], tmp_path, w, {"12420": {"48453", "48491"}, "99999": {"01001"}})))
    assert one(con, "SELECT value FROM observations WHERE geo_type='nation' AND geo_id='1' AND metric_code='qcew_employment'")[0] == 1000
    assert one(con, "SELECT value FROM observations WHERE geo_type='state' AND geo_id='48' AND metric_code='qcew_employment'")[0] == 500
    assert not con.execute("SELECT 1 FROM observations WHERE geo_id='48999'").fetchall()  # unknown county skipped
    assert one(con, "SELECT value FROM observations WHERE geo_type='metro' AND geo_id='12420' AND metric_code='qcew_employment'")[0] == 400
    assert one(con, "SELECT value FROM observations WHERE geo_type='metro' AND geo_id='12420' AND metric_code='qcew_avg_annual_pay'")[0] == 75.0
    assert one(con, "SELECT missing_reason FROM observations WHERE geo_type='county' AND geo_id='01001' AND metric_code='qcew_employment'")[0] == "suppressed_by_source"
    assert one(con, "SELECT missing_reason FROM observations WHERE geo_type='metro' AND geo_id='99999' AND metric_code='qcew_employment'")[0] == "incomplete_members"
    assert "place_of_work" in one(con, "SELECT quality_flags FROM observations WHERE geo_id='48453' AND metric_code='qcew_employment'")[0]
    assert s["suppressed"] == 1 and s["metro_incomplete"] == 1


def test_qcew_payload_checks(tmp_path):
    p = tmp_path / "q.csv"
    p.write_text(qcew_file([qrow("48453", 70, 300, 24000)]))
    assert qcew.payload_errors(p, 2024, min_counties=1) == []
    assert any("years" in e for e in qcew.payload_errors(p, 2025, min_counties=1))
    assert any("county totals" in e for e in qcew.payload_errors(p, 2024))
    p.write_text('"area_fips","year"\n"1","2024"\n')
    assert "schema drift" in qcew.payload_errors(p, 2024)[0]


def qqrow(area, agg, m1, m2, m3, own="0", disc="", year=2024, q=2):
    return f'"{area}","{own}","10","{agg}","{year}","{q}","{disc}",10,{m1},{m2},{m3},1000'


def test_qcew_quarterly_average_category_and_availability(tmp_path, mk):
    hdr = ",".join(f'"{c}"' for c in qcew.REQUIRED_Q)
    rows = [qqrow("US000", 10, 900, 1000, 1100), qqrow("48453", 70, 290, 300, 310), qqrow("48491", 70, 99, 100, 101),
            qqrow("01001", 70, "", "", "", disc="N")]
    m = mk("bls_qcew", "qcew_2024_q2", "\n".join([hdr] + rows) + "\n", {"kind": "bls_qcew_quarterly", "year": 2024, "quarter": 2})
    con = run_transform(tmp_path, lambda w: qcew.transform_quarterly([m], tmp_path, w, {"12420": {"48453", "48491"}}))
    v, cat, pe, fa, flags = one(con, """SELECT value, category, period_end, first_available_from, quality_flags FROM observations
                                        WHERE geo_type = 'county' AND geo_id = '48453' AND metric_code = 'qcew_employment'""")
    assert (v, cat, str(pe), str(fa)) == (300, "quarterly", "2024-06-30", "2024-12-17")
    assert {"place_of_work", "not_seasonally_adjusted", "revised_vintage_values"} <= set(flags)
    assert one(con, "SELECT value FROM observations WHERE geo_type='nation' AND geo_id='1' AND category='quarterly'")[0] == 1000
    assert one(con, "SELECT value FROM observations WHERE geo_type='metro' AND geo_id='12420' AND category='quarterly'")[0] == 400
    assert one(con, "SELECT missing_reason FROM observations WHERE geo_id='01001' AND category='quarterly'")[0] == "suppressed_by_source"
    p = tmp_path / "qq.csv"
    p.write_text("\n".join([hdr] + rows) + "\n")
    assert qcew.payload_errors_quarterly(p, 2024, 2, min_counties=1) == []
    assert qcew.payload_errors_quarterly(p, 2024, 3, min_counties=1)
    assert any("county totals" in e for e in qcew.payload_errors_quarterly(p, 2024, 2))


# ---------- Freddie Mac PMMS ----------
def pmms_xlsx(data_rows: list[list[str]]) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    head = [[None, None, None, "PRIMARY MORTGAGE MARKET SURVEY"], ["Week", "FRM", "points", "FRM", "points"]]
    xml_rows = []
    for i, r in enumerate(head + data_rows, start=1):
        cells = "".join(f'<c r="{chr(65 + j)}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for j, v in enumerate(r) if v is not None)
        xml_rows.append(f'<row r="{i}">{cells}</row>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return buf.getvalue()


def test_pmms_week_dates_availability_and_rounding(tmp_path, mk):
    # Excel serial dates: 46170 = 2026-05-28, 46177 = 2026-06-04
    data = [["46170", "6.8499999999999996", " ", "5.9", " "], ["46177", "6.81", " ", "", " "]]
    m = mk("freddie_pmms", "pmms_weekly", pmms_xlsx(data), {"kind": "freddie_pmms_weekly"}, suffix=".xlsx",
           last_modified=datetime(2026, 12, 3, tzinfo=timezone.utc))
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(pmms.transform([m], tmp_path, w)))
    v, avail, first, flags = one(con, "SELECT value, available_from, first_available_from, quality_flags FROM observations "
                                      "WHERE metric_code='pmms_30yr_fixed_rate' AND period_end=DATE '2026-05-28'")
    assert (v, avail, first) == (6.85, date(2026, 5, 28), date(2026, 5, 28)) and "available_from_release_week" in flags
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='pmms_15yr_fixed_rate'")[0] == 1  # blank not stored
    assert s["last_week"] == "2026-06-04"


def test_pmms_payload_errors(tmp_path):
    p = tmp_path / "p.xlsx"
    p.write_bytes(pmms_xlsx([["46168", "6.85"]]))
    assert "schema drift" in pmms.payload_errors(p)[0]  # too few weeks for a full history
    p.write_bytes(pmms_xlsx([[str(30000 + i * 7), "30.0" if i == 5 else "7.0"] for i in range(1200)]))
    assert pmms.payload_errors(p) == ["rate outside 0-25%"]
    p.write_bytes(b"not a zip")
    assert "unreadable" in pmms.payload_errors(p)[0]


# ---------- Realtor.com inventory (approval-gated) ----------
RDC_COLS = ["month_date_yyyymm", "county_fips", "county_name"] + [c for c, _ in inventory.METRICS.values()] + ["quality_flag"]


def rdc_file(rows):
    return "\n".join([",".join(RDC_COLS)] + [",".join(r) for r in rows]) + "\n"


def test_realtor_catalog_is_gated_until_owner_approval(tmp_path):
    doc = yaml.safe_load((catalog.ROOT / "configs" / "catalog.yaml").read_text())
    assert doc["realtor_inventory"]["approved"] is False
    assert not [s for s in catalog.catalog_specs() if s.source_id == "realtor_inventory"]
    approved = {**doc["realtor_inventory"], "approved": True}
    assert {s.release_id for s in catalog._realtor(approved)} == {"rdc_county", "rdc_metro"}


def test_realtor_transform_values_nulls_and_quality_flag(tmp_path, mk):
    vals = ["500", "120", "90", "45", "0.25", "450000", "0.18"]
    rows = [["202610", "8115", "x"] + vals + ["1.0"], ["202609", "08115", "x"] + ["", *vals[1:]] + ["0"],
            ["bad", "08115", "x"] + vals + ["0"]]
    m = mk("realtor_inventory", "rdc_county", rdc_file(rows), {"kind": "rdc_county"})
    s = {}
    con = run_transform(tmp_path, lambda w: s.update(inventory.transform([m], tmp_path, w, set())))
    v, flags, label = one(con, "SELECT value, quality_flags, period_label FROM observations WHERE metric_code='rdc_active_listing_count' AND period_label='2026-10'")
    assert v == 500 and "source_quality_flag" in flags and "revised_each_release" in flags and label == "2026-10"
    assert one(con, "SELECT missing_reason FROM observations WHERE metric_code='rdc_active_listing_count' AND period_label='2026-09'")[0] == "not_published"
    assert one(con, "SELECT DISTINCT geo_id FROM observations")[0] == "08115"
    assert s["county"]["skipped_rows"] == 1 and s["county"]["last_month"] == "2026-10-01"
