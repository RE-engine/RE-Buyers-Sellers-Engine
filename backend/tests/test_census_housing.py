"""Census new-home sales/construction and HVS state rates: parsing, labelling, region geography."""
import io
import zipfile
from datetime import date

import pytest

from pipelines.census import newhomes as nh


def _xlsx(sheets: dict[str, list[list[str]]]) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, rows in sheets.items():
            body = "".join(f'<row r="{i + 1}">' + "".join(
                f'<c r="{chr(65 + j)}{i + 1}" t="inlineStr"><is><t>{v}</t></is></c>' for j, v in enumerate(r) if v != "")
                + "</row>" for i, r in enumerate(rows))
            z.writestr(f"xl/worksheets/{name}.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
    return buf.getvalue()


def _sold(months: int = 120) -> bytes:
    rows = [["New Privately-Owned Houses Sold"], ["(Thousands of units.)"], ["Monthly"],
            ["Month", "Not seasonally adjusted", "", "", "", "", "Seasonally adjusted annual rate"],
            ["", "United States", "Northeast", "Midwest", "South", "West", "United States", "Northeast", "Midwest", "South", "West"]]
    for i in range(months):
        serial = str((date(2016, 1, 1) - nh.EXCEL_EPOCH).days + 31 * i)
        rows.append([serial, "52", "(NA)", "5", "39", "7", "700", "(S)", "60", "500", "100"])
    rows.append(["Footnotes:"])
    return _xlsx({"sheet1": [["annual"]], "sheet2": rows})


def test_new_home_sales_parse_by_region_and_skip_withheld(tmp_path):
    p = tmp_path / "sold.xlsx"
    p.write_bytes(_sold())
    assert nh.payload_errors(p, "nrs_sold") == []
    d = nh.parse_series(p, "nrs_sold")
    first = [x for x in d if x[3] == date(2016, 1, 1)]
    got = {(x[0], x[1], x[2]): x[5] for x in first}
    assert got[("census_new_homes_sold", "nation", "1")] == 52 and ("census_new_homes_sold", "region", "1") not in got
    assert got[("census_new_homes_sold", "region", "3")] == 39 and ("census_new_homes_sold_saar", "region", "1") not in got
    assert all(x[4].day >= 28 and x[3].day == 1 for x in d)  # whole calendar months
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(_xlsx({"sheet2": [["Something else"]]}))
    assert "schema drift" in nh.payload_errors(bad, "nrs_sold")[0]


def test_hvs_state_blocks_use_each_years_header(tmp_path):
    def block(year_header):
        b = [["Table 1. Rental Vacancy Rates by State: 2005 to 2026"]] + year_header
        b += [[f"{n}.........", "5.5", "1.2", "6", "1.3", "7", "1", "(NA)", ""] for n in nh.STATE_NAMES]
        return b
    rows = []
    for y in range(2026, 2012, -1):  # newer layout: year inside the quarter label
        rows += block([["State", f"First         Quarter       {y}", "Margin of Error1", f"Second Quarter {y}", "Margin of Error1"]])
    rows += block([["State", "", "Margin of Error2"], ["", "First", "", "Second"], ["", "Quarter", "", "Quarter"], ["", "2005", "", "2005"]])
    rows += [["1 This is the 90 percent confidence interval from the first quarter 2005 through 2016."]]
    p = tmp_path / "hvs.xlsx"
    p.write_bytes(_xlsx({"sheet1": rows}))
    assert nh.payload_errors(p, "hvs_state_rental_vacancy") == []
    d = nh.parse_hvs_state(p)
    assert {x[1].year for x in d} == set(range(2013, 2027)) | {2005}
    tx = [x for x in d if x[0] == "48" and x[1].year == 2005]
    assert tx == [("48", date(2005, 1, 1), date(2005, 3, 31), 5.5, 1.2), ("48", date(2005, 4, 1), date(2005, 6, 30), 6.0, 1.3),
                  ("48", date(2005, 7, 1), date(2005, 9, 30), 7.0, 1.0)]  # (NA) fourth quarter left out


def test_transform_flags_new_construction_and_names_regions(tmp_path):
    from types import SimpleNamespace

    class W:
        rows = []

        def add(self, prov, **k):
            self.rows.append((prov, k))

    (tmp_path / "a.xlsx").write_bytes(_sold())
    m = SimpleNamespace(source_id="census_new_residential_sales", release_id="nrs_sold", attributes={"kind": "nrs_sold"},
                        artifact_path="a.xlsx", sha256="0" * 64, retrieved_at=1, published_at=None, last_modified=None)
    import pipelines.census.newhomes as mod
    names, w = {}, W()
    orig = mod.Provenance.of
    mod.Provenance.of = classmethod(lambda cls, ms, rid, product, flags=None: SimpleNamespace(flags=flags, release_id=rid))
    try:
        s = nh.transform([m], tmp_path, w, names)
    finally:
        mod.Provenance.of = orig
    assert s["nrs_sold"] == len(w.rows) > 0
    assert all("new_construction_only" in p.flags for p, _ in w.rows)
    assert names[("region", "3", "census")] == "South"


def test_region_geography_and_overlap():
    from backend.app.api.v1 import ApiError, check_geo, overlap
    from pipelines.geography.keys import REGION_STATES, STATE_FIPS, normalize_geoid
    assert sorted(s for sts in REGION_STATES.values() for s in sts) == sorted(v for k, v in STATE_FIPS.items() if k != "PR")
    assert check_geo("region", "3") == "3" and normalize_geoid("region", "4") == "4"
    with pytest.raises(ApiError):
        check_geo("region", "5")
    assert overlap(("region", "3"), ("state", "48"), {}) is True and overlap(("county", "06037"), ("region", "3"), {}) is False
    assert overlap(("region", "1"), ("metro", "35620"), {"35620": {"36061", "34003"}}) is True
    assert overlap(("region", "1"), ("metro", "99999"), {}) is None
