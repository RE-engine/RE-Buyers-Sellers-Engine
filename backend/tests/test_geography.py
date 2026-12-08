import io
import json
import zipfile

import pytest
import shapefile

from pipelines.geography.aggregate import CrosswalkNotApproved, aggregate_members, apply_crosswalk
from pipelines.geography.boundaries import shapefile_zip_to_geojson
from pipelines.geography.keys import (
    GeographyError,
    canonical_acs_geo,
    county_geoid,
    key,
    normalize_geoid,
    parse_acs_geo_id,
)
from pipelines.geography.reference import parse_delineation, series_breaks


def test_leading_zeros_preserved():
    assert normalize_geoid("county", 1001) == "01001"
    assert normalize_geoid("state", "6") == "06"
    assert county_geoid("9", "110") == "09110"
    assert county_geoid(1, 1) == "01001"
    with pytest.raises(GeographyError):
        normalize_geoid("county", "480453")  # never truncated to fit
    with pytest.raises(GeographyError):
        normalize_geoid("county", "48A53")


def test_county_and_metro_ids_never_collide():
    county, metro = key("county", "12420", "census"), key("metro", "12420", "cbsa2023")
    assert county.id == metro.id and county != metro
    assert len({county, metro}) == 2


def test_acs_geo_ids_ignore_components_and_variants():
    assert parse_acs_geo_id("0500000US48453") == ("county", "48453")
    assert parse_acs_geo_id("310M700US12420") == ("metro", "12420")
    assert parse_acs_geo_id("0400001US15") is None  # urban component of a state is not the state
    assert parse_acs_geo_id("04000A0US15") is None
    assert parse_acs_geo_id("1400000US48453000101") is None  # tracts are not tracked yet
    assert canonical_acs_geo("31000US10380") == canonical_acs_geo("310M400US10380")


def test_series_breaks_detect_renumbering():
    breaks = series_breaks({"2021": {"09003", "48453"}, "2022": {"09110", "48453"}})
    assert {(b["geo_id"], b["event"]) for b in breaks} == {("09003", "retired"), ("09110", "created")}


def test_sum_aggregation_preserves_totals_and_requires_all_members():
    members = {"a": (100.0, 10.0), "b": (50.0, 5.0)}
    agg = aggregate_members("sum", members, {"a", "b"})
    assert agg.value == 150 and agg.moe == pytest.approx((10**2 + 5**2) ** 0.5)
    assert "moe_approximate" in agg.flags
    incomplete = aggregate_members("sum", {"a": (100.0, 10.0)}, {"a", "b"})
    assert incomplete.value is None and incomplete.missing_reason == "incomplete_members"
    nulled = aggregate_members("sum", {"a": (100.0, 10.0), "b": (None, None)}, {"a", "b"})
    assert nulled.value is None


def test_component_medians_cannot_be_averaged():
    agg = aggregate_members("none", {"a": (50000.0, 100.0), "b": (70000.0, 100.0)}, {"a", "b"})
    assert agg.value is None and agg.missing_reason == "unaggregatable"


def test_crosswalk_gated_and_total_preserving():
    weights = {("09003", "09110"): 0.8, ("09003", "09130"): 0.2, ("09013", "09110"): 1.0}
    with pytest.raises(CrosswalkNotApproved):
        apply_crosswalk("sum", {"09003": 100.0, "09013": 50.0}, weights, approved=False)
    out = apply_crosswalk("sum", {"09003": 100.0, "09013": 50.0}, weights, approved=True)
    assert out["09110"].value == pytest.approx(130.0) and out["09130"].value == pytest.approx(20.0)
    assert sum(a.value for a in out.values()) == pytest.approx(150.0)
    with pytest.raises(ValueError):
        apply_crosswalk("sum", {"09003": 1.0}, {("09003", "09110"): 0.5}, approved=True)
    with pytest.raises(ValueError):
        apply_crosswalk("none", {"09003": 1.0}, {("09003", "09110"): 1.0}, approved=True)
    assert apply_crosswalk("sum", {"09003": None}, {("09003", "09110"): 1.0}, approved=True)["09110"].value is None


def _xlsx(rows: list[list[str]]) -> bytes:
    def cell(ref, v):
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    sheet = "".join(
        f'<row r="{i + 1}">' + "".join(cell(f"{chr(65 + j)}{i + 1}", v) for j, v in enumerate(r) if v != "") + "</row>"
        for i, r in enumerate(rows))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rns}><sheets><sheet name="List 1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="worksheet"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{sheet}</sheetData></worksheet>")
    return buf.getvalue()


HDR = ["CBSA Code", "Metropolitan Division Code", "CSA Code", "CBSA Title", "Metropolitan/Micropolitan Statistical Area",
       "Metropolitan Division Title", "CSA Title", "County/County Equivalent", "State Name", "FIPS State Code",
       "FIPS County Code", "Central/Outlying County"]


def test_delineation_parsing(tmp_path):
    p = tmp_path / "list1.xlsx"
    p.write_bytes(_xlsx([["List 1. CORE BASED STATISTICAL AREAS"], HDR,
                         ["12420", "", "", "Austin-Round Rock-San Marcos, TX", "Metropolitan Statistical Area", "", "", "Travis County", "Texas", "48", "453", "Central"],
                         ["12420", "", "", "Austin-Round Rock-San Marcos, TX", "Metropolitan Statistical Area", "", "", "Bastrop County", "Texas", "48", "21", "Outlying"],
                         ["10100", "", "", "Aberdeen, SD", "Micropolitan Statistical Area", "", "", "Brown County", "South Dakota", "46", "13", "Central"],
                         ["19100", "19124", "", "Dallas-Fort Worth-Arlington, TX", "Metropolitan Statistical Area", "Dallas-Plano-Irving, TX", "", "Dallas County", "Texas", "48", "113", "Central"],
                         ["19100", "19124", "", "Dallas-Fort Worth-Arlington, TX", "Metropolitan Statistical Area", "Dallas-Plano-Irving, TX", "", "Collin County", "Texas", "48", "85", "Central"],
                         ["19100", "23104", "", "Dallas-Fort Worth-Arlington, TX", "Metropolitan Statistical Area", "Fort Worth-Arlington-Grapevine, TX", "", "Tarrant County", "Texas", "48", "439", "Central"],
                         ["Note: synthetic footnote"]]))
    d = parse_delineation(p)
    assert d["12420"].kind == "metro" and d["12420"].counties == {"48453": "Central", "48021": "Outlying"}
    assert d["12420"].divisions == {}
    assert d["19100"].divisions == {"19124": ("Dallas-Plano-Irving, TX", {"48113", "48085"}),
                                    "23104": ("Fort Worth-Arlington-Grapevine, TX", {"48439"})}
    assert d["10100"].kind == "micro"
    p.write_bytes(_xlsx([HDR, ["12420", "", "", "A", "Metropolitan Statistical Area", "", "", "X", "T", "48", "453", "Central"],
                         ["99999", "", "", "B", "Metropolitan Statistical Area", "", "", "X", "T", "48", "453", "Central"]]))
    with pytest.raises(ValueError, match="two CBSAs"):
        parse_delineation(p)


def test_boundaries_keep_string_geoids(tmp_path):
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    w = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON)
    w.field("GEOID", "C", 5)
    w.field("NAME", "C", 20)
    w.poly([[[-72.123456, 41.0], [-72.0, 41.0], [-72.0, 41.5], [-72.123456, 41.0]]])
    w.record("09110", "Capitol")
    w.poly([[[0, 0], [1, 0], [1, 1], [0, 0]]])
    w.record("99999", "Dropped")
    w.close()
    zp = tmp_path / "cb.zip"
    with zipfile.ZipFile(zp, "w") as z:
        for ext, b in ((".shp", shp), (".shx", shx), (".dbf", dbf)):
            z.writestr("cb_test" + ext, b.getvalue())
    out = tmp_path / "county.geojson"
    assert shapefile_zip_to_geojson(zp, out, "county", keep={"09110"}) == 1
    fc = json.loads(out.read_text())
    f = fc["features"][0]
    assert f["properties"] == {"geo_type": "county", "geo_id": "09110", "name": "Capitol"}
    assert f["geometry"]["coordinates"][0][0] == [-72.1235, 41.0]
    assert "Census" in fc["attribution"]
