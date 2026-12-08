"""County and state property sources added 2026-12-07: Cook, Allegheny, Massachusetts, King County, Twin Cities,
Connecticut.

Covers the CKAN fetcher, the personal-field filter, each source's sale typing and the publishing rule of its
history kind (full, last sale per parcel, rolling window)."""
import gzip

import duckdb
import httpx
import pytest
import yaml

from pipelines.common import paged
from pipelines.common.observations import load_observations
from pipelines.property import adapters
from pipelines.property import build as pb
from pipelines.property import sources as src

ATT = {"vintage": "2026-12"}


def _gz(lines: list[str]) -> bytes:
    return gzip.compress(("\n".join(lines) + "\n").encode(), mtime=0)


def _obs(out):
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    return con


def test_personal_filter_keeps_town_fields_and_refuses_owner_and_taxpayer_fields():
    for ok in ("TOWN_ID", "TOWN", "township_code", "PIN", "CO_CODE", "HOMESTEAD", "TAX_YEAR"):
        paged.check_fields([ok])
    for bad in ("OWNER1", "OWN_ADDR", "owner_name", "OWNERCODE", "TAX_NAME", "TAX_ADD_L1", "mail_address_full",
                "buyer_name", "Sellername", "grantee"):
        with pytest.raises(paged.PagedError, match="personal"):
            paged.check_fields([bad])


def test_ckan_paging_schema_and_count(tmp_path, monkeypatch):
    monkeypatch.setattr(paged.time, "sleep", lambda s: None)
    data = [{"_id": i, "PARID": f"P{i}", "PRICE": 1000 * i} for i in range(5)]
    state = {"total": 5, "fields": ["_id", "PARID", "PRICE"]}

    def handler(req):
        p = dict(req.url.params)
        assert p["resource_id"] == "abc" and p["sort"] == "_id" and req.url.path.endswith("/datastore_search")
        off, lim = int(p["offset"]), int(p["limit"])
        return httpx.Response(200, json={"success": True, "result": {
            "total": state["total"], "fields": [{"id": f} for f in state["fields"]], "records": data[off:off + lim]}})
    c = httpx.Client(transport=httpx.MockTransport(handler))
    url = "https://x.test/api/3/action/datastore_search?resource_id=abc"
    assert paged.fetch_to(tmp_path / "c.csv.gz", c, "ckan", url, ["PARID", "PRICE"], None, 2, "c") == 5
    assert gzip.decompress((tmp_path / "c.csv.gz").read_bytes()).decode().splitlines()[:2] == ["PARID,PRICE", "P0,0"]
    state["total"] = 50
    with pytest.raises(paged.PagedError, match="server counted"):
        paged.fetch_to(tmp_path / "c.csv.gz", c, "ckan", url, ["PARID", "PRICE"], None, 2, "c")
    state["total"], state["fields"] = 5, ["_id", "PARID"]
    with pytest.raises(paged.PagedError, match="schema drift"):
        paged.fetch_to(tmp_path / "c.csv.gz", c, "ckan", url, ["PARID", "PRICE"], None, 2, "c")
    with pytest.raises(paged.PagedError, match="resource_id"):
        paged.fetch_to(tmp_path / "c.csv.gz", c, "ckan", "https://x.test/api/3/action/package_show", ["PARID"], None, 2, "c")


def test_new_jurisdictions_are_registered_gated_by_terms_and_built():
    cfg = adapters.config()
    cat = yaml.safe_load((adapters.ROOT / "configs" / "catalog.yaml").read_text())["property_records"]["sources"]
    kinds = {k for ks, _ in pb.GROUPS.values() for k in ks}
    for sid in ("cook_county_sales", "cook_county_parcels", "allegheny_county_sales", "allegheny_county_assessments",
                "massgis_parcels", "massgis_towns", "king_county_sales", "metrogis_parcels", "ct_opm_sales"):
        assert cfg[sid]["approved"] is True and cfg[sid]["serve_records"] is False and cfg[sid]["terms_quote"]
        assert cat[sid]["kind"] in kinds
        paged.check_fields(cat[sid]["fields"])  # no personal field is ever requested
    assert cfg["philadelphia_opa"]["approved"] is False and "philadelphia_opa" not in cat
    with pytest.raises(adapters.NotApproved, match="written permission"):
        adapters.require("philadelphia_opa")


def test_cook_filters_multi_parcel_and_tract_join(tmp_path, mk):
    hdr = ("pin,year,class,sale_date,sale_price,doc_no,deed_type,is_multisale,num_parcels_sale,"
           "sale_filter_same_sale_within_365,sale_filter_less_than_10k,sale_filter_deed_type,row_id")
    sales = [hdr] + [f"P{i:03d},2024,203,2024-03-{1 + i % 28:02d}T00:00:00.000,{200000 + 1000 * i},D{i},Warranty,False,1,False,False,False,{i}"
                     for i in range(31)]
    sales += ["P100,2024,203,2024-04-01T00:00:00.000,150000,D100,Quit claim,False,1,False,False,True,100",  # Assessor filter
              "P101,2024,203,2024-04-02T00:00:00.000,400000,D101,Warranty,True,2,False,False,False,101",   # multi-sale
              "P102,2024,318,2024-04-03T00:00:00.000,900000,D102,Warranty,False,1,False,False,False,102",  # not a home
              "P000,2024,203,2024-03-01T00:00:00.000,200000,D0,Warranty,False,1,False,False,False,0"]      # duplicate
    parcels = ["pin,year,class,census_tract_geoid,zip_code"] + [f"P{i:03d},2026,203,17031010100,60626" for i in range(31)]
    m1 = mk("cook_county_sales", "cook_county_sales_2026-12", _gz(sales), {**ATT, "kind": "property_cook_sales"}, suffix=".csv.gz")
    m2 = mk("cook_county_parcels", "cook_county_parcels_2026-12", _gz(parcels), {**ATT, "kind": "property_cook_parcels"}, suffix=".csv.gz")
    out = tmp_path / "out"
    j = pb.build([m1, m2], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["cook"]
    assert j["usable"] == 32 and j["usable_residential"] == 31 and j["excluded_non_market"] == 1
    assert j["excluded_multi_parcel"] == 1 and j["duplicates"] == 1
    con = _obs(out)
    got = dict(con.execute("""SELECT metric_code, value FROM observations WHERE geo_type = 'county' AND geo_id = '17031'
                              AND period_label = '2024'""").fetchall())
    assert got["property_recorded_sales"] == 31 and got["property_median_sale_price"] == pytest.approx(215000)
    assert con.execute("SELECT count(*) FROM observations WHERE geo_type = 'state'").fetchone()[0] == 0  # one county of Illinois
    tract = dict(con.execute(f"""SELECT metric_code, value FROM read_parquet('{out}/small_area/geo_type=tract/property.parquet')
                                 WHERE geo_id = '17031010100' AND period_label = '2024'""").fetchall())
    assert tract["property_recorded_sales"] == 31


def test_allegheny_sale_codes(tmp_path):
    p = tmp_path / "a.csv.gz"
    p.write_bytes(_gz(["PARID,PROPERTYZIP,MUNICODE,RECORDDATE,SALEDATE,PRICE,DEEDBOOK,DEEDPAGE,SALECODE,SALEDESC,INSTRTYP",
                       "A1,15129,945,2024-07-06,2024-06-21,250000,1,2,0,VALID SALE,DE",
                       "A2,15129,945,2024-07-06,2024-06-21,1,1,3,H,MULTI-PARCEL SALE,DE",
                       "A3,15129,945,2024-07-06,2024-06-21,90000,1,4,3,LOVE AND AFFECTION SALE,DE",
                       "A4,15129,945,2024-07-06,2024-06-21,90000,1,5,AA,SALE NOT ANALYZED,DE"]))
    rows = {r["parcel_id"]: r for r in src.allegheny_sales(p, {"A1": (True, 1400.0)})}
    assert rows["A1"]["transfer_type"] == "arms_length" and rows["A1"]["residential"] and rows["A1"]["building_area_sqft"] == 1400
    assert rows["A2"]["multi_parcel"] and rows["A3"]["transfer_type"] == "non_market" and rows["A4"]["transfer_type"] == "unknown"
    assert rows["A1"]["instrument"] == "deed:1/2" and rows["A1"]["county_fips"] == "42003" and rows["A1"]["zip"] == "15129"


def test_massgis_towns_last_sale_and_state_rows(tmp_path, mk):
    towns = mk("massgis_towns", "massgis_towns_2026-12", _gz(["TOWN_ID,TOWN,FIPS_STCO", "198,NATICK,25017", "35,BOSTON,25025"]),
               {**ATT, "kind": "property_ma_towns"}, suffix=".csv.gz")
    hdr = "LOC_ID,PROP_ID,TOWN_ID,USE_CODE,FY,YEAR_BUILT,RES_AREA,UNITS,LOT_SIZE,LOT_UNITS,LAND_VAL,BLDG_VAL,TOTAL_VAL,LS_DATE,LS_PRICE,LS_BOOK,LS_PAGE,ZIP"
    rows = [hdr] + [f"F_{i},39-{i:04d},198,1010,2027,1950,{0 if i == 0 else 2000},1,0.25,Acres,300000,400000,700000,2025{1 + i % 12:02d}10,{600000 + 1000 * i},85{i},1,01760"
                    for i in range(32)]
    rows += [f"F_9{i},40-{i:04d},198,101,2027,1950,2000,1,0.25,Acres,1,1,1,2018{1 + i % 12:02d}10,{500000 + i},70{i},1,01760" for i in range(32)]
    rows += ["F_X,41-0001,198,101,2027,1950,2000,1,0.25,Acres,1,1,1,20291231,999999,1,1,01760",  # future date: not a sale
             "F_Y,42-0001,999,101,2027,1950,2000,1,0.25,Acres,1,1,1,20250101,999999,1,2,01760",  # unknown town: dropped
             "F_C,43-0001,35,3400,2027,1950,9000,1,5000,Sq. Ft.,1,1,1,20250105,5000000,9,9,02110"]  # commercial
    m = mk("massgis_parcels", "massgis_parcels_2026-12", _gz(rows), {**ATT, "kind": "property_ma_parcels"}, suffix=".csv.gz")
    out = tmp_path / "out"
    j = pb.build([m, towns], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["ma"]
    assert j["parcels"] == 66 and j["input_sales"] == 65
    con = _obs(out)
    years = {r[0] for r in con.execute("SELECT DISTINCT period_label FROM observations WHERE metric_code = 'property_recorded_sales'").fetchall()}
    assert years == {"2025"}  # a last-sale roll: only the latest covered year
    st = dict(con.execute("""SELECT metric_code, value FROM observations WHERE geo_type = 'state' AND geo_id = '25'
                             AND period_label = '2025'""").fetchall())
    assert st["property_recorded_sales"] == 32 and st["property_median_sale_price"] == pytest.approx(615500)
    # RES_AREA 0 is "not recorded", not a zero-size home: 31 sales carry an area, one short of nothing
    assert st["property_median_price_per_sqft"] == pytest.approx(616000 / 2000)
    flags = con.execute("SELECT quality_flags FROM observations WHERE geo_type = 'county' AND geo_id = '25017' LIMIT 1").fetchone()[0]
    assert "last_sale_per_parcel" in flags


def test_king_rolling_window_publishes_complete_years_only(tmp_path, mk):
    hdr = "PIN,ExciseTaxNum,SaleDate,SalePrice,Property_Type,Principal_Use,Property_Class"
    rows = [hdr] + [f"K{i:03d},{1000 + i},2023-12-{5 + i % 20:02d},{700000 + i},NA,RESIDENTIAL,Res-Improved property" for i in range(31)]
    rows += [f"K{100 + i:03d},{2000 + i},2024-{1 + i % 12:02d}-10,{800000 + 1000 * i},NA,RESIDENTIAL,Res-Improved property" for i in range(31)]
    rows += [f"K{200 + i:03d},{3000 + i},2025-{1 + i % 12:02d}-10,{900000 + 1000 * i},NA,RESIDENTIAL,Res-Improved property" for i in range(31)]
    rows += ["K900,9999,2025-05-05,2000000,LAND WITH PREV USED BLDG,RESIDENTIAL,Res-Improved property",  # one affidavit,
             "K901,9999,2025-05-05,2000000,LAND WITH PREV USED BLDG,RESIDENTIAL,Res-Improved property",  # two parcels
             "K902,9998,2025-05-06,0,NA,RESIDENTIAL,Res-Improved property",
             "K903,9997,2025-05-07,3000000,NA,COMMERCIAL,C/I-Imp prop; no condo/MH"]
    m = mk("king_county_sales", "king_county_sales_2026-12", _gz(rows), {**ATT, "kind": "property_king_sales"}, suffix=".csv.gz")
    out = tmp_path / "out"
    j = pb.build([m], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["king"]
    assert j["excluded_multi_parcel"] == 2 and j["excluded_nominal_price"] == 1
    con = _obs(out)
    got = dict(con.execute("""SELECT period_label, value FROM observations WHERE metric_code = 'property_recorded_sales'
                              AND geo_type = 'county' AND geo_id = '53033'""").fetchall())
    assert got == {"2024": 31.0, "2025": 31.0}  # December 2023 starts the window: that year is incomplete
    flags = con.execute("SELECT quality_flags FROM observations WHERE geo_id = '53033' LIMIT 1").fetchone()[0]
    assert "rolling_window_sales_file" in flags


def test_twin_cities_land_use_keywords_and_future_dates(tmp_path):
    for home in ("Residential", "1a RESIDENTIAL SINGLE UNIT", "Res 1 unit     ", "Condominium (also Market Rate Cooperative)",
                 "Townhouse", "Double Bungalow", "Residential Lake Shore", "201 1A/4BB(1) RESIDENTIAL SINGLE UNIT"):
        assert src.mn_residential(home), home
    for other in ("Vacant Land - Residential", "Condo - Garage/Miscellaneous", "Commercial", "Apartment",
                  "Cooperative (Limited Equity)", "140 Res V Land", "Exempt", "3A COMMERCIAL LAND AND BUILDING"):
        assert not src.mn_residential(other), other
    from datetime import date
    p = tmp_path / "mn.csv.gz"
    p.write_bytes(_gz(["PIN,CO_CODE,ZIP,USECLASS1,DWELL_TYPE,YEAR_BUILT,FIN_SQ_FT,NUM_UNITS,ACRES_POLY,EMV_LAND,EMV_BLDG,EMV_TOTAL,TAX_YEAR,SALE_DATE,SALE_VALUE",
                       "053-1,27053,55401,Residential,,1950,1500,1,0.2,100000,200000,300000,2025,2024-06-01,350000",
                       "003-1,27003,55303,Residential,,1950,0,1,0.2,100000,200000,300000,2025,3010-01-01,350000",
                       "999-1,27999,55303,Residential,,1950,0,1,0.2,100000,200000,300000,2025,2024-01-01,350000"]))
    got = list(src.mn_parcels(p, date(2026, 12, 7)))
    assert [w for w, _ in got] == ["parcel", "sale", "parcel"]  # year-3010 sale dropped; county 27999 is not in the metro
    assert got[1][1]["history"] == "last_sale_per_parcel" and got[2][1]["building_area_sqft"] is None


def test_every_build_group_has_a_display_name():
    from backend.app.api.property import GROUP_NAMES
    assert set(GROUP_NAMES) == set(pb.GROUPS)
    assert all(GROUP_NAMES[g][0] == st for g, (_, st) in pb.GROUPS.items() if st)


def test_connecticut_towns_map_to_the_nine_planning_regions():
    assert len(src.CT_TOWN_REGION) == 169 and len(src.CT_REGIONS) == 9
    assert src.CT_TOWN_REGION["Hartford"] == "09110" and src.CT_TOWN_REGION["Stamford"] == "09190"
    assert [src.ct_nonuse(c) for c in ("14 - Foreclosure", "7", "", None, "X - ?")] == [14, 7, None, None, -1]


def test_connecticut_list_years_nonuse_codes_and_town_gaps(tmp_path, mk):
    def row(serial, ly, day, price, code="", town="Hartford", ptype="Residential", rtype="Single Family"):
        return f"{serial},{ly},{day}T00:00:00.000,{town},{price},{ptype},{rtype},{code}"
    rows = ["serialnumber,listyear,daterecorded,town,saleamount,propertytype,residentialtype,nonusecode"]
    for y in (2022, 2023, 2024):  # calendar years; list year y-1 holds Jan-Sep, list year y Oct-Dec
        rows += [row(f"{y}{i}", y - 1, f"{y}-0{1 + i % 9}-{1 + i % 28:02d}", 300000 + 1000 * i) for i in range(30)]
        if y != 2023:  # Bridgeport skips 2023 (the year after a revaluation)
            rows.append(row(f"B{y}", y - 1, f"{y}-03-03", 450000, town="Bridgeport", ptype="Single Family"))
    rows += [row(9001, 2024, "2025-09-30", 500000),  # list year 2024 ends 2025-09-30
             row(9002, 2023, "2023-11-01", 310000, "14 - Foreclosure"),
             row(9003, 2023, "2023-11-02", 320000, "07 - Change in Property"),
             row(9004, 2023, "2023-11-03", 330000, "17"),
             row(9005, 2023, "0023-11-04", 340000),
             row(9006, 2023, "2023-11-05", 350000, ptype="Commercial", rtype=""),
             row(9007, 2023, "2023-11-06", 360000), row(9008, 2023, "2023-11-06", 360000),
             row(9009, 2023, "2023-11-07", 370000),
             row(9010, 2023, "2023-11-08", 380000, ptype="", rtype=""),
             row(9011, 2023, "2023-12-01", 390000, town="***Unknown***")]
    m = mk("ct_opm_sales", "ct_opm_sales_2026-12", _gz(rows), {**ATT, "kind": "property_ct_sales"}, suffix=".csv.gz")
    out = tmp_path / "out"
    j = pb.build([m], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["ct"]
    assert j["input_sales"] == len(rows) - 2  # the unknown town is dropped
    assert j["excluded_non_market"] == 1  # foreclosure; 07 (change in property) stays a market price
    assert j["excluded_multi_parcel"] == 3  # code 17, and one price on one date in one town twice
    assert j["excluded_missing_date"] == 1  # year 0023
    con = _obs(out)
    got = dict(con.execute("""SELECT period_label, value FROM observations WHERE metric_code = 'property_recorded_sales'
                              AND geo_type = 'county' AND geo_id = '09110'""").fetchall())
    assert got == {"2022": 30.0, "2023": 32.0, "2024": 30.0}  # 2025 ends with list year 2024 in September: not published
    flags = dict(con.execute("""SELECT period_label, quality_flags FROM observations WHERE metric_code = 'property_recorded_sales'
                                AND geo_type = 'state' AND geo_id = '09'""").fetchall())
    assert "incomplete_town_reporting" in flags["2023"] and "incomplete_town_reporting" not in flags["2022"]
    assert con.execute("""SELECT count(*) FROM observations WHERE geo_id = '09120' AND period_label = '2023'
                          AND metric_code = 'property_recorded_sales'""").fetchone()[0] == 0
    # OPM has no assessor parcel id: parcel_id is null (no repeat-sale link), the sale-record id stays unique
    ids = duckdb.connect().execute(f"""SELECT count(*) FILTER (WHERE parcel_id IS NOT NULL), count(*), count(DISTINCT transaction_id)
                                       FROM '{out / "property_sales.parquet"}' WHERE grp = 'ct'""").fetchone()
    assert ids[0] == 0 and ids[1] == ids[2] == j["input_sales"]


def test_build_refuses_a_county_shared_by_two_groups(tmp_path, mk, monkeypatch):
    # The sales table is built one group at a time; that equals one pass only while no county is in two groups.
    monkeypatch.setitem(src.CT_TOWN_REGION, "Hartford", "53033")
    ct = mk("ct_opm_sales", "ct_opm_sales_2026-12", _gz([
        "serialnumber,listyear,daterecorded,town,saleamount,propertytype,residentialtype,nonusecode",
        "1,2023,2023-11-01T00:00:00.000,Hartford,300000,Residential,Single Family,"]),
        {**ATT, "kind": "property_ct_sales"}, suffix=".csv.gz")
    king = mk("king_county_sales", "king_county_sales_2026-12", _gz([
        "PIN,ExciseTaxNum,SaleDate,SalePrice,Property_Type,Principal_Use,Property_Class",
        "K1,1,2025-05-05,700000,NA,RESIDENTIAL,Res-Improved property"]), {**ATT, "kind": "property_king_sales"}, suffix=".csv.gz")
    with pytest.raises(ValueError, match="two jurisdiction groups"):
        pb.build([ct, king], tmp_path, tmp_path / "out", tmp_path / "scratch")


def test_sales_file_is_in_county_order_across_groups(tmp_path, mk):
    king = mk("king_county_sales", "king_county_sales_2026-12", _gz([
        "PIN,ExciseTaxNum,SaleDate,SalePrice,Property_Type,Principal_Use,Property_Class",
        "K2,2,2025-06-05,700000,NA,RESIDENTIAL,Res-Improved property",
        "K1,1,2025-05-05,700000,NA,RESIDENTIAL,Res-Improved property"]), {**ATT, "kind": "property_king_sales"}, suffix=".csv.gz")
    ct = mk("ct_opm_sales", "ct_opm_sales_2026-12", _gz([
        "serialnumber,listyear,daterecorded,town,saleamount,propertytype,residentialtype,nonusecode",
        "2,2023,2023-11-01T00:00:00.000,Stamford,300000,Residential,Single Family,",
        "1,2023,2023-11-01T00:00:00.000,Hartford,300000,Residential,Single Family,"]),
        {**ATT, "kind": "property_ct_sales"}, suffix=".csv.gz")
    out = tmp_path / "out"
    pb.build([king, ct], tmp_path, out, tmp_path / "scratch")
    got = duckdb.sql(f"SELECT county_fips, sale_date::VARCHAR FROM read_parquet('{out / 'property_sales.parquet'}')").fetchall()
    assert got == [("09110", "2023-11-01"), ("09190", "2023-11-01"), ("53033", "2025-05-05"), ("53033", "2025-06-05")]
