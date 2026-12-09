"""Small-area store and API on synthetic summary-file, FHFA, Gazetteer and relationship fixtures. Invented values."""
import io
import json
import zipfile

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from pipelines import small_area
from pipelines.build import output_dir
from pipelines.geography.keys import parents

ATTRS = {"release": "acs5_2024", "product": "acs5", "end_year": 2024, "cbsa_vintage": "cbsa2023", "prototype": False,
         "column_style": "prefix"}
GEOS = [  # sumlevel, name, GEO_ID
    ("050", "Travis County, Texas", "0500000US48453"),
    ("140", "Census Tract 1.01; Travis County; Texas", "1400000US48453000101"),
    ("140", "Census Tract 1.02; Travis County; Texas", "1400000US48453000102"),
    ("150", "Block Group 1; Census Tract 1.01", "1500000US484530001011"),
    ("860", "ZCTA5 78701", "860Z200US78701"),
    ("860", "ZCTA5 00601", "860Z200US00601"),
    ("160", "Austin city, Texas", "1600000US4805000"),
    ("060", "Austin CCD, Travis County, Texas", "0600000US4845390475"),
    ("310", "Aberdeen, SD Micro Area", "310M700US10100"),
    ("310", "Austin-Round Rock-San Marcos, TX Metro Area", "310M700US12420"),
]
VALUES = {  # table -> {GEO_ID: [(est, moe), ...]}
    "B01003": {"1400000US48453000101": [(4000, 300)], "1400000US48453000102": [(3000, 900)],
               "1500000US484530001011": [(1200, 400)], "860Z200US78701": [(12000, 800)], "860Z200US00601": [(17000, 500)],
               "1600000US4805000": [(960000, 1000)], "0600000US4845390475": [(1100000, 2000)], "310M700US10100": [(42000, 100)],
               "0500000US48453": [(1300000, 100)], "310M700US12420": [(2400000, 100)]},
    "B25077": {"1400000US48453000101": [(450000, 20000)], "1400000US48453000102": [(2000001, "-333333333")],
               "860Z200US78701": [(600000, 400000)]},
}


def _tables(mk):
    ms = []
    for t, rows in VALUES.items():
        body = "\n".join(g + "|" + "|".join(f"{e}|{m}" for e, m in cells) for g, cells in rows.items())
        ms.append(mk("acs", f"acs5_2024_{t.lower()}", f"GEO_ID|{t}_E001|{t}_M001\n{body}\n", {**ATTRS, "kind": "acs_table", "table": t}, suffix=".dat"))
    geos = "FILEID|STUSAB|SUMLEVEL|COMPONENT|MEMI|NAME|GEO_ID\n" + "\n".join(f"ACSSF|US|{s}|00||{n}|{g}" for s, n, g in GEOS) + "\n"
    ms.append(mk("acs", "acs5_2024_geos", geos, {**ATTRS, "kind": "acs_geos"}, suffix=".txt"))
    tract = ("tract,state_abbr,year,annual_change,hpi,hpi1990,hpi2000\n48453000101,TX,1999,,100.00,,\n"
             "48453000101,TX,2000,5.0,105.00,,100.00\n48453000101,TX,2001,.,.,,.\n")
    ms.append(mk("fhfa_hpi", "hpi_tract_annual", tract, {"kind": "fhfa_tract_annual"}))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("2024_Gaz_tracts_national.txt", "USPS\tGEOID\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG             \n"
                   "TX\t48453000101\t2589988\t0\t1.0\t0\t30.27\t-97.74\nTX\t48453000102\t5179976\t0\t2.0\t0\t30.40\t-97.70\n")
    ms.append(mk("geography", "gaz_2024_tracts", buf.getvalue(), {"kind": "gazetteer_tract"}, suffix=".zip"))
    rel = ("OID_ZCTA5_20|GEOID_ZCTA5_20|AREALAND_ZCTA5_20|GEOID_COUNTY_20|AREALAND_COUNTY_20|AREALAND_PART\n"
           "1|78701|1000|48453|9000|800\n1|78701|1000|48491|7000|200\n")
    ms.append(mk("geography", "rel2020_zcta_county", rel, {"kind": "rel_zcta_county"}, suffix=".txt"))
    return ms


def test_parents_follow_nesting_rules():
    assert parents("tract", "48453000101") == {"state": "48", "county": "48453", "tract": None}
    assert parents("block_group", "484530001011")["tract"] == "48453000101"
    assert parents("zcta", "78701") == {"state": None, "county": None, "tract": None}  # ZCTAs do not nest
    assert parents("place", "4805000") == {"state": "48", "county": None, "tract": None}  # places cross counties


def test_small_area_store(tmp_path, mk):
    out = tmp_path / "out"
    summary = small_area.build(_tables(mk), tmp_path, out, {}, tmp_path / "scratch")
    assert set(summary["rows_by_type"]) == {"tract", "block_group", "zcta", "place", "county_subdivision", "micro"}
    con = duckdb.connect()
    obs = f"read_parquet('{out}/small_area/*/data.parquet', hive_partitioning = true)"
    # metros and counties stay in the core build; leading zeros kept (Puerto Rico ZCTA 00601)
    types = {r[0] for r in con.execute(f"SELECT DISTINCT geo_type FROM {obs}").fetchall()}
    assert "metro" not in types and "county" not in types
    assert con.execute(f"SELECT value FROM {obs} WHERE geo_id = '00601' AND metric_code = 'acs_population'").fetchone()[0] == 17000
    v, vint, county, flags = con.execute(f"""SELECT value, geo_vintage, county_fips, quality_flags FROM {obs}
                                             WHERE geo_id = '48453000101' AND metric_code = 'acs_median_home_value'""").fetchone()
    assert v == 450000 and vint == "census2020" and county == "48453" and "cv:reliable" in flags
    flags = con.execute(f"SELECT quality_flags FROM {obs} WHERE geo_id = '48453000102' AND metric_code = 'acs_median_home_value'").fetchone()[0]
    assert "top_coded" in flags
    # FHFA tract index: suppressed '.' kept as a null with a reason, blank first-year change skipped
    rows = con.execute(f"""SELECT metric_code, period_label, value, missing_reason FROM {obs}
                           WHERE geo_type = 'tract' AND metric_code LIKE 'fhfa%' ORDER BY 1, 2""").fetchall()
    assert ("fhfa_hpi_tract_annual_change", "2000", 5.0, None) in rows
    assert ("fhfa_hpi_tract_annual_change", "2001", None, "suppressed_by_source") in rows
    assert not any(r[0] == "fhfa_hpi_tract_annual_change" and r[1] == "1999" for r in rows)
    geo = con.execute(f"SELECT aland_sqmi, lat FROM read_parquet('{out}/small_area_geographies.parquet') WHERE geo_id = '48453000101'").fetchone()
    assert geo[0] == pytest.approx(1.0, rel=1e-3) and geo[1] == 30.27
    shares = con.execute(f"SELECT to_id, share_of_from_land FROM read_parquet('{out}/small_area_relationships.parquet') ORDER BY 1").fetchall()
    assert shares == [("48453", 0.8), ("48491", 0.2)]
    rel = con.execute(f"SELECT lineage, product FROM read_parquet('{out}/small_area_releases.parquet') WHERE release_id = 'acs5_2024'").fetchone()
    assert rel[1] == "acs5" and "acs5_2024_geos@" in rel[0]


def test_small_area_api(tmp_path, mk):
    sid = build_fixture(tmp_path)
    out = output_dir(tmp_path, sid)
    small_area.build(_tables(mk), tmp_path, out, {}, tmp_path / "scratch")
    c = TestClient(create_app(tmp_path))
    r = c.get("/api/v1/small-areas/tract/48453000101").json()["data"]
    assert r["vintages"][0]["county_fips"] == "48453"
    latest = {x["metric_code"]: x for x in r["latest"]}
    assert latest["acs_median_home_value"]["value"] == 450000
    z = c.get("/api/v1/small-areas/zcta/78701").json()["data"]
    assert [o["to_id"] for o in z["overlaps"]] == ["48453", "48491"]
    assert "Not a ZIP code" in z["description"]
    assert c.get("/api/v1/small-areas/tract/4845300010").status_code == 422  # leading-zero-safe width check
    assert c.get("/api/v1/small-areas/county/48453").status_code == 422  # counties are core, not small-area
    rk = c.get("/api/v1/small-areas/rankings", params={"geo_type": "tract", "metric": "acs_median_home_value"}).json()["data"]
    assert rk["excluded_censored"] == 1 and [x["geo_id"] for x in rk["rows"]] == ["48453000101"]
    zr = c.get("/api/v1/small-areas/rankings", params={"geo_type": "zcta", "metric": "acs_median_home_value"}).json()["data"]
    assert zr["excluded_unreliable"] == 1 and zr["rows"] == []  # CV over 30% is left out by default
    zr = c.get("/api/v1/small-areas/rankings", params={"geo_type": "zcta", "metric": "acs_median_home_value", "include_unreliable": "true"}).json()["data"]
    assert [x["geo_id"] for x in zr["rows"]] == ["78701"]
    s = c.get("/api/v1/small-areas/geographies", params={"geo_type": "zcta", "county": "48491"}).json()
    assert [x["geo_id"] for x in s["data"]] == ["78701"]
    n = c.get("/api/v1/small-areas/near", params={"geo_type": "tract", "lat": 30.27, "lon": -97.74, "radius_miles": 3}).json()["data"]
    assert [x["geo_id"] for x in n] == ["48453000101"]
    assert c.get("/api/v1/small-areas/export.csv", params={"geo_type": "block_group", "metric": "acs_population"}).status_code == 422
    csv_text = c.get("/api/v1/small-areas/export.csv", params={"geo_type": "tract", "metric": "acs_population", "state": "48"}).text
    assert "48453000101" in csv_text and "acs5_2024" in csv_text
    # regression: one FHFA release holds many years; a ranking pins one period (latest with a value), never all
    fr = c.get("/api/v1/small-areas/rankings", params={"geo_type": "tract", "metric": "fhfa_hpi_tract_annual_change"}).json()
    assert fr["page"]["total"] == 1 and [x["period_label"] for x in fr["data"]["rows"]] == ["2000"]
    t = c.get("/api/v1/small-areas/types").json()["data"]
    assert {x["geo_type"] for x in t} >= {"zcta", "zip", "tract"}
    ser = c.get("/api/v1/small-areas/tract/48453000101/series", params={"metric": "fhfa_hpi_tract_annual_change"}).json()
    assert ser["page"]["total"] == 2 and ser["data"][0]["available_from"] is None  # no date evidence: not guessed
    from pipelines import coverage
    assert c.get("/api/v1/coverage/registry").status_code == 409
    coverage.build_registry(out)
    c = TestClient(create_app(tmp_path))  # reopen: the snapshot's file set changed
    reg = c.get("/api/v1/coverage/registry", params={"metric": "acs_population", "geo_type": "tract"}).json()["data"]
    assert len(reg) == 1 and reg[0]["product"] == "acs5" and reg[0]["universe"] == 2 and reg[0]["latest_with_value"] == 2 and reg[0]["complete"]
    assert reg[0]["states_50_dc"] == 1 and "06" in reg[0]["missing_states"] and reg[0]["usage"]["category"] == "A"
    z = c.get("/api/v1/coverage/registry", params={"metric": "acs_population", "geo_type": "zcta"}).json()["data"][0]
    assert z["states_50_dc"] == 1 and not z["puerto_rico"]  # 78701 -> TX via the relationship file; 00601 has no link here
    t = {x["geo_type"]: x for x in c.get("/api/v1/small-areas/types").json()["data"]}  # now read from the registry
    assert any(m["metric_code"] == "acs_population" for m in t["tract"]["metrics"])
    src = c.get("/api/v1/coverage/sources", params={"category": "D"}).json()["data"]
    assert {x["source_id"] for x in src} >= {"redfin_data_center", "regrid_parcels"}


def test_api_without_small_area_store(tmp_path):
    build_fixture(tmp_path)
    c = TestClient(create_app(tmp_path))
    r = c.get("/api/v1/small-areas/types")
    assert r.status_code == 409 and json.loads(r.text)["error"]["code"] == "small_area_not_built"


def test_uad_selective_read(tmp_path, mk):
    from backend.tests.conftest import run_transform
    from pipelines.fhfa import uad
    hdr = "SOURCE,APPRAISALSOURCE,SERIES,SERIESID,FREQUENCY,GEOLEVEL,GEONAME,STATEPOSTAL,STATEFIPS,FIPS,TRACT,METRO,PURPOSE,YEAR,QUARTER,CHARACTERISTIC1,CATEGORY1,SUPPRESSED,VALUE"
    rows = [
        "UAD,E,Median,MEDIAN,Quarterly,County,,TX,48,48453,,,Purchase,2023,5,No Characteristic,All Appraisals,0,410000",
        "UAD,E,Median,MEDIAN,Quarterly,County,,TX,48,48453,,,Purchase,2023,1,No Characteristic,All Appraisals,0,400000",
        "UAD,E,Median,MEDIAN,Quarterly,County,,TX,48,48453,,,Refinance,2023,5,No Characteristic,All Appraisals,0,1",
        "UAD,E,Pct below,PERBEL,Quarterly,County,,TX,48,48453,,,Purchase,2023,5,No Characteristic,All Appraisals,0,0.086",
        "UAD,E,Count,COUNT,Quarterly,County,,TX,48,48453,,,Both,2023,5,Tract Largest Race/Ethnicity Group,X,0,5",
        "UAD,E,Count,COUNT,Quarterly,County,,TX,48,48453,,,Both,2023,5,No Characteristic,All Appraisals,1,",
        "UAD,E,Mean dist,COMDIS,Quarterly,County,,TX,48,48453,,,Both,2023,5,No Characteristic,All Appraisals,0,1.4",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("UADAggs_ent_sf_county_v3_3.csv", hdr + "\n" + "\n".join(rows) + "\n")
    m = mk("fhfa_uad", "uad_ent_sf_county", buf.getvalue(), {"kind": "fhfa_uad", "level": "county"}, suffix=".zip")
    con = run_transform(tmp_path, lambda w: uad.transform([m], tmp_path, core=w))
    got = con.execute("SELECT metric_code, category, period_label, value, missing_reason FROM observations ORDER BY 1, 2, 3").fetchall()
    assert got == [
        ("uad_appraisal_count", "all_purposes", "2023", None, "suppressed_by_source"),
        ("uad_appraised_below_contract_share", "purchase", "2023", pytest.approx(8.6), None),
        ("uad_median_appraised_value", "purchase", "2023", 410000.0, None),
        ("uad_median_appraised_value", "purchase", "2023Q1", 400000.0, None),
    ]  # refinance-only, comparables and race/ethnicity breakdowns are never read


BPS_HEAD = ("Survey,State,6-Digit,County,Census Place,FIPS Place,FIPS MCD,Pop,CSA,CBSA,Footnote,Central,Zip,Region,Division,Number of,Place,,1-unit,,,2-units,,,3-4 units,,,5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,,5+ units rep\n"
            "Date,Code,ID,Code,Code,Code,Code,  ,Code,Code,Code,City,Code,Code,Code,Months Rep,Name" + ",Bldgs,Units,Value" * 8 + "\n \n")


def _bps_row(st, office, county, place, mcd, name, u1, u2, u34, u5):
    vals = [0, u1, 0, 0, u2, 0, 0, u34, 0, 0, u5, 0] + [0] * 12
    return f"2024,{st},{office},{county},0001,{place} ,{mcd} ,1000 ,999,99999, , ,00000      ,3,7,12,{name}," + ",".join(map(str, vals)) + "\n"


def test_permit_offices(tmp_path, mk):
    from pipelines.census import bps_place
    so = mk("building_permits", "so2024a", BPS_HEAD + _bps_row("48", "000123", "453", "05000", "00000", "Austin", 10, 2, 0, 100),
            {"kind": "bps_place_annual", "year": 2024, "region": "so"}, suffix=".txt")
    ne = mk("building_permits", "ne2024a", BPS_HEAD + _bps_row("09", "000456", "003", "00000", "37070", "Hartford town", 3, 0, 0, 0),
            {"kind": "bps_place_annual", "year": 2024, "region": "ne"}, suffix=".txt")
    assert bps_place.payload_errors(tmp_path / so.artifact_path, 2024) == []
    assert bps_place.payload_errors(tmp_path / so.artifact_path, 2023) != []
    out = tmp_path / "out"
    small_area.build(_tables(mk) + [so, ne], tmp_path, out, {}, tmp_path / "scratch")
    con = duckdb.connect()
    # The year's regional files are one release with one lineage naming both.
    rel = con.execute(f"SELECT lineage FROM read_parquet('{out}/small_area_releases.parquet') WHERE release_id = 'bps_place_2024a'").fetchall()
    assert len(rel) == 1 and "so2024a" in rel[0][0] and "ne2024a" in rel[0][0]
    obs = f"read_parquet('{out}/small_area/geo_type=permit_office/data.parquet')"
    got = dict(con.execute(f"SELECT metric_code, value FROM {obs} WHERE geo_id = '48000123'").fetchall())
    assert got == {"bps_units_total": 112.0, "bps_units_single_family": 10.0, "bps_units_multifamily_5plus": 100.0}
    assert con.execute(f"SELECT DISTINCT county_fips FROM {obs} WHERE geo_id = '48000123'").fetchone()[0] == "48453"
    links = con.execute(f"SELECT from_id, to_type, to_id FROM read_parquet('{out}/small_area_relationships.parquet') WHERE from_type = 'permit_office' ORDER BY 1, 2").fetchall()
    assert ("48000123", "place", "4805000") in links and ("09000456", "county_subdivision", "0900337070") in links
    assert not any(t == "place" and f == "09000456" for f, t, _ in links)  # no place code: no place link
    geo = con.execute(f"SELECT county_fips FROM read_parquet('{out}/small_area_geographies.parquet') WHERE geo_type = 'permit_office' AND geo_id = '48000123'").fetchall()
    assert geo == [("48453",)]  # from the BPS row: the county filter on permit offices depends on it


def test_copy_sorted_chunks_keep_global_order(tmp_path):
    """Chunked sort (bounded spill) writes exactly the rows of one ORDER BY, in the same order, NULL chunk keys included."""
    import random

    import duckdb

    from pipelines.common.sql import copy_sorted
    con = duckdb.connect(str(tmp_path / "t.duckdb"), config={"threads": 4})
    rnd = random.Random(7)
    rows = [(rnd.choice(["county", "metro", "state", None]), f"{rnd.randint(1, 56):02d}{rnd.randint(0, 999):03d}",
             rnd.choice(["m1", "m2", "m3"]), rnd.random()) for _ in range(5000)]
    con.execute("CREATE TABLE t (geo_type VARCHAR, geo_id VARCHAR, metric VARCHAR, v DOUBLE)")
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?)", rows)
    order = "geo_type, geo_id, metric, v"
    copy_sorted(con, "t", ["geo_type", "left(geo_id, 2)"], order, tmp_path / "a.parquet", "FORMAT parquet")
    got = con.execute(f"SELECT * FROM read_parquet('{tmp_path / 'a.parquet'}')").fetchall()
    assert got == con.execute(f"SELECT * FROM t ORDER BY {order}").fetchall()
    assert not con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = '_sorted'").fetchone()[0]
