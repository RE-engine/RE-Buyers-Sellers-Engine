"""Parcel/transaction contracts and statistics on invented records; adapters stay gated."""
from datetime import date

import pytest

from pipelines.property import adapters
from pipelines.property.schema import Licence, ParcelKey, PrivacyError, TransactionRecord, refuse_personal_fields
from pipelines.property.transactions import MIN_SALES, area_statistics, clean

LIC = Licence("test", "https://example.test/terms", "A", "none", date(2026, 12, 7))


def key(pid, county="06065"):
    return ParcelKey(county[:2], county, "county", pid)


def tx(i, price, *, county="06065", parcels=None, ttype="arms_length", rec=date(2026, 1, 10), supersedes=None, area=None):
    return TransactionRecord(f"D{i}", county, parcels or (key(f"P{i}", county),), date(2026, 1, 1), rec, price, "sfr", LIC,
                             transfer_type=ttype, supersedes=supersedes, building_area_sqft=area)


def test_parcel_ids_are_jurisdiction_scoped_and_text():
    a, b = key("001-23", "06065"), key("001-23", "06071")
    assert a.uid != b.uid  # same published id in two counties is two parcels
    with pytest.raises(ValueError):
        ParcelKey("6", "06065", "county", "1")  # leading zero required
    with pytest.raises(ValueError):
        ParcelKey("06", "48453", "county", "1")  # county outside the state


def test_personal_fields_refused():
    with pytest.raises(PrivacyError):
        refuse_personal_fields(["APN", "Owner_Name", "sale_price"])
    refuse_personal_fields(["APN", "sale_price", "year_built"])


def test_cleaning_rules():
    recs = [tx(1, 500_000), tx(2, 10), tx(3, 400_000, ttype="non_market"), tx(4, None),
            tx(5, 900_000, parcels=(key("A"), key("B"))), tx(6, 300_000), tx(7, 310_000, supersedes="D6"),
            tx(8, 500_000, parcels=(key("P1"),)), tx(9, 250_000, rec=date(2026, 9, 1))]
    c = clean(recs)
    assert c.counts["superseded"] == 1 and c.counts["duplicate"] == 1  # D8 repeats D1's parcel, date and price
    assert c.counts["excluded_nominal_price"] == 1 and c.counts["excluded_non_market"] == 1
    assert c.counts["excluded_missing_price"] == 1 and c.counts["excluded_multi_parcel"] == 1
    assert sorted(r.transaction_id for r in c.usable) == ["D7", "D8", "D9"]  # deterministic: later id wins a tie
    assert "delayed_recording" in next(r for r in c.usable if r.transaction_id == "D9").quality_flags


def test_minimum_sample_and_no_substitution():
    few = [tx(i, 100_000 + i) for i in range(MIN_SALES - 1)]
    s = area_statistics(few)
    assert s["median_price"] is None and s["missing_reason"] == "below_display_threshold" and s["sales"] == MIN_SALES - 1
    many = [tx(i, 100_000 + 1000 * i, area=1000) for i in range(MIN_SALES)]
    s = area_statistics(many)
    assert s["median_price"] == pytest.approx(114_500) and s["median_price_per_sqft"] == pytest.approx(114.5)


def test_adapters_gated_by_default():
    approved = {x["source_id"] for x in adapters.status() if x["approved"]}
    # licensed or undecided sources stay gated; approved ones are open-data jurisdictions with quoted terms
    assert not approved & {"regrid_parcels", "attom_transactions", "county_open_data_csv", "redfin_data_center", "hud_fmr"}
    for sid in approved:
        e = adapters.config()[sid]
        assert (e["category"] == "A" or e["category"] == "B" and e["terms_note"]) and e["terms_url"].startswith("https://") and e["terms_quote"] and e["serve_records"] is False
    with pytest.raises(adapters.NotApproved, match="decision"):
        adapters.require("regrid_parcels")


# --- jurisdiction open data: paged fetchers, parsers, property stage -------------------------------------------------

def _arcgis_transport(rows, max_rec=2, fail_first=False):
    import json as _json

    import httpx
    state = {"fails": 1 if fail_first else 0, "calls": 0}

    def handler(req):
        state["calls"] += 1
        p = dict(req.url.params)
        if p.get("f") == "json" and "where" not in p:
            return httpx.Response(200, json={"objectIdField": "OBJECTID", "maxRecordCount": max_rec, "fields": [
                {"name": "OBJECTID", "type": "esriFieldTypeOID"}, {"name": "SSL", "type": "esriFieldTypeString"},
                {"name": "SALE_DATE", "type": "esriFieldTypeDate"}, {"name": "SALE_PRICE", "type": "esriFieldTypeDouble"}]})
        if p.get("returnCountOnly") == "true":
            return httpx.Response(200, json={"count": len(rows)})
        if state["fails"]:
            state["fails"] -= 1
            return httpx.Response(503)
        last = int(p["where"].split(">")[-1])
        page = [r for r in rows if r["OBJECTID"] > last][: int(p["resultRecordCount"])]
        return httpx.Response(200, content=_json.dumps({"features": [{"attributes": r} for r in page]}))
    return httpx.MockTransport(handler), state


def test_arcgis_paging_keyset_dates_retry_and_count(tmp_path, monkeypatch):
    import gzip

    import httpx

    from pipelines.common import paged
    monkeypatch.setattr(paged.time, "sleep", lambda s: None)
    rows = [{"OBJECTID": i, "SSL": f"0001 {i:04d}", "SALE_DATE": 1700000000000 + i, "SALE_PRICE": 1000.0 * i} for i in range(1, 6)]
    t, state = _arcgis_transport(rows, fail_first=True)
    out = tmp_path / "a.csv.gz"
    n = paged.fetch_to(out, httpx.Client(transport=t), "arcgis", "https://x.test/MapServer/1", ["SSL", "SALE_DATE", "SALE_PRICE"],
                       None, 1000, "t")
    lines = gzip.open(out, "rt").read().splitlines()
    assert n == 5 and lines[0] == "SSL,SALE_DATE,SALE_PRICE" and lines[1] == "0001 0001,2023-11-14,1000.0"
    assert state["calls"] >= 6  # page size capped at the layer's maxRecordCount (2): 3 pages + the 503 retry
    first = out.read_bytes()
    t2, _ = _arcgis_transport(rows)
    paged.fetch_to(out, httpx.Client(transport=t2), "arcgis", "https://x.test/MapServer/1", ["SSL", "SALE_DATE", "SALE_PRICE"], None, None, "t")
    assert out.read_bytes() == first  # no timestamp in the gzip header: same rows, same hash
    with pytest.raises(paged.PagedError, match="personal"):
        paged.fetch_to(out, httpx.Client(transport=t2), "arcgis", "https://x.test/MapServer/1", ["SSL", "SALE_CURR_OWNER"], None, None, "t")
    with pytest.raises(paged.PagedError, match="schema drift"):
        paged.fetch_to(out, httpx.Client(transport=t2), "arcgis", "https://x.test/MapServer/1", ["SSL", "MISSING"], None, None, "t")


def test_socrata_paging_and_count_mismatch(tmp_path, monkeypatch):
    import httpx

    from pipelines.common import paged
    monkeypatch.setattr(paged.time, "sleep", lambda s: None)
    data = [{"borough": "1", "sale_price": str(i)} for i in range(5)]

    def handler(req, claimed=[5]):  # noqa: B006 - mutable default is the intended per-test call counter
        p = dict(req.url.params)
        if p["$select"].startswith("count"):
            return httpx.Response(200, json=[{"n": str(claimed[0])}])
        off, lim = int(p["$offset"]), int(p["$limit"])
        return httpx.Response(200, json=data[off:off + lim])
    c = httpx.Client(transport=httpx.MockTransport(handler))
    assert paged.fetch_to(tmp_path / "s.csv.gz", c, "socrata", "https://x.test/r.json", ["borough", "sale_price"], None, 2, "s") == 5
    handler.__defaults__[0][0] = 50
    with pytest.raises(paged.PagedError, match="server counted"):
        paged.fetch_to(tmp_path / "s.csv.gz", c, "socrata", "https://x.test/r.json", ["borough", "sale_price"], None, 2, "s")


def test_source_parsers():
    from datetime import date

    from pipelines.property import sources as src
    today = date(2026, 12, 7)
    assert src._nj_deed_date("200306", today) == date(2020, 3, 6) and src._nj_deed_date("941008", today) == date(1994, 10, 8)
    assert src._nj_deed_date("271201", today) == date(1927, 12, 1) and src._nj_deed_date("201399", today) is None
    assert src._ymd("19811013") == date(1981, 10, 13) and src._ymd("00000000") is None


def _gz(text: str) -> bytes:
    import gzip
    return gzip.compress(text.encode(), mtime=0)


def test_property_stage_cleaning_statistics_and_privacy(tmp_path, mk):
    import duckdb

    from pipelines.property import build as pb
    att = {"vintage": "2026-12"}
    # DC: 40 qualified residential sales in 2024, one unqualified, one nominal, one duplicate, two sharing a price/date
    sales = ["SSL,SALE_DATE,SALE_PRICE,QUALIFIED,SALE_CODE,ROW_NUMBER"]
    for i in range(40):
        sales.append(f"0001 {i:04d},2024-05-{1 + i % 28:02d},{300000 + 1000 * i},Q,01,{i}")
    sales += ["0001 0000,2024-05-01,300000,Q,01,0",  # same transaction id again -> duplicate
              "0001 0001,2024-06-01,250000,U,03,100", "0001 0002,2024-07-01,10,Q,01,101",
              "0002 0001,2024-08-01,900000,Q,01,102", "0002 0002,2024-08-01,900000,Q,01,103", "0003 0001,2026-11-01,1,Q,01,104"]
    cama = ["SSL,GBA,AYB,EYB,BEDRM,BATHRM,ROOMS,STORIES,STYLE_D,STRUCT_D,GRADE_D,CNDTN_D,USECODE,LANDAREA,NUM_UNITS"]
    cama += [f"0001 {i:04d},1500,1920,1960,3,2,7,2,2 Story,Row Inside,Good,Good,11,1200,1" for i in range(40)]
    m1 = mk("dc_otr_sales", "dc_otr_sales_2026-12", _gz("\n".join(sales) + "\n"), {**att, "kind": "property_dc_sales"}, suffix=".csv.gz")
    m2 = mk("dc_cama_residential", "dc_cama_residential_2026-12", _gz("\n".join(cama) + "\n"),
            {**att, "kind": "property_dc_cama_residential"}, suffix=".csv.gz")
    out = tmp_path / "out"
    s = pb.build([m1, m2], tmp_path, out, tmp_path / "scratch")
    j = s["jurisdictions"]["dc"]
    assert j["usable"] == 40 and j["excluded_non_market"] == 1 and j["excluded_nominal_price"] == 2
    assert j["excluded_multi_parcel"] == 2 and j["duplicates"] == 1 and j["excluded_missing_date"] == 0
    con = duckdb.connect()
    cols = {c[0] for c in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{out}/property_sales.parquet')").fetchall()}
    assert not {c for c in cols if "own" in c.lower() or "mail" in c.lower()}
    from pipelines.common.observations import load_observations
    load_observations(con, out / "core_rows.tsv.gz")
    got = dict(con.execute("""SELECT metric_code, value FROM observations WHERE geo_type = 'county' AND geo_id = '11001'
                              AND period_label = '2024'""").fetchall())
    assert got["property_recorded_sales"] == 40 and got["property_median_sale_price"] == pytest.approx(319500)
    assert got["property_median_price_per_sqft"] == pytest.approx(319500 / 1500)
    assert "property_turnover_rate" not in got  # turnover only for the latest complete year (2025)
    st = con.execute("SELECT count(*) FROM observations WHERE geo_type = 'state' AND geo_id = '11'").fetchone()[0]
    assert st > 0 and con.execute("SELECT count(*) FROM observations WHERE period_label = '2026'").fetchone()[0] == 0
    # assessed values never fill a sale price: the price metrics come from sales only
    assert con.execute("SELECT count(*) FROM observations WHERE metric_code LIKE '%sale_price' AND source_id <> 'property_records'").fetchone()[0] == 0


def test_last_sale_sources_publish_latest_complete_year_only(tmp_path, mk):
    import duckdb

    from pipelines.common.observations import load_observations
    from pipelines.property import build as pb
    hdr = "JURSCODE,ACCTID,CT2020,PREMZIP,RESITYP,LU,YEARBLT,SQFTSTRC,LANDAREA,LUOM,TRADATE,CONSIDR1,CONVEY1,NFMLNDVL,NFMIMPVL,NFMTTLVL,LASTASSD,SDATDATE"
    rows = [hdr] + [f"MONT,{i:010d},24031700100,20850,SF,R,1990,2000,0.25,A,2025{1 + i % 12:02d}15,{500000 + i},1,100000,300000,400000,202501,2026AUG"
                    for i in range(35)] + [f"MONT,{100 + i:010d},24031700100,20850,SF,R,1990,2000,0.25,A,2019{1 + i % 12:02d}15,{400000 + i},1,1,1,1,202501,2026AUG"
                                           for i in range(35)]
    m = mk("md_sdat_parcels", "md_sdat_parcels_2026-12", _gz("\n".join(rows) + "\n"),
           {"vintage": "2026-12", "kind": "property_md_parcels"}, suffix=".csv.gz")
    out = tmp_path / "out"
    pb.build([m], tmp_path, out, tmp_path / "scratch")
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    years = {r[0] for r in con.execute("SELECT DISTINCT period_label FROM observations WHERE metric_code = 'property_recorded_sales'").fetchall()}
    assert years == {"2025"}  # 2019 sales of a last-sale roll are survivors, not that year's activity
    flags = con.execute("SELECT quality_flags FROM observations WHERE metric_code = 'property_recorded_sales' AND geo_type = 'county'").fetchone()[0]
    assert "last_sale_per_parcel" in flags
    turnover = con.execute("SELECT value FROM observations WHERE metric_code = 'property_turnover_rate' AND geo_type = 'county'").fetchone()[0]
    assert turnover == pytest.approx(100 * 35 / 70)
    tract = con.execute(f"SELECT count(*) FROM read_parquet('{out}/small_area/geo_type=tract/property.parquet') WHERE geo_id = '24031700100'").fetchone()[0]
    assert tract > 0


def test_property_api_serves_aggregates_and_refuses_records(tmp_path, mk):
    import json

    import duckdb
    from fastapi.testclient import TestClient

    from backend.app.main import create_app
    from backend.tests.api_fixture import build_fixture
    from pipelines import stages
    from pipelines.build import output_dir
    from pipelines.common.observations import load_observations
    from pipelines.common.sql import path_literal
    from pipelines.property import build as pb
    sid = build_fixture(tmp_path)
    out = output_dir(tmp_path, sid)
    sales = ["SSL,SALE_DATE,SALE_PRICE,QUALIFIED,SALE_CODE,ROW_NUMBER"] + [
        f"0001 {i:04d},2024-05-{1 + i % 28:02d},{300000 + 1000 * i},Q,01,{i}" for i in range(40)] + ["0001 0001,2024-06-01,250000,U,03,100"]
    cama = ["SSL,GBA,AYB,EYB,BEDRM,BATHRM,ROOMS,STORIES,STYLE_D,STRUCT_D,GRADE_D,CNDTN_D,USECODE,LANDAREA,NUM_UNITS"]
    cama += [f"0001 {i:04d},1500,1920,1960,3,2,7,2,2 Story,Row Inside,Good,Good,11,1200,1" for i in range(40)]
    att = {"vintage": "2026-12"}
    ms = [mk("dc_otr_sales", "dc_otr_sales_2026-12", _gz("\n".join(sales) + "\n"), {**att, "kind": "property_dc_sales"}, suffix=".csv.gz"),
          mk("dc_cama_residential", "dc_cama_residential_2026-12", _gz("\n".join(cama) + "\n"),
             {**att, "kind": "property_dc_cama_residential"}, suffix=".csv.gz")]
    pdir = tmp_path / "pstage"
    summary = pb.build(ms, tmp_path, pdir, tmp_path / "scratch")
    stages.link_tree(pdir, out, exclude=("core_rows.tsv.gz",))
    con = duckdb.connect()
    con.execute(f"CREATE TABLE observations AS SELECT * FROM read_parquet({path_literal(out / 'observations.parquet')})")
    load_observations(con, pdir / "core_rows.tsv.gz", append=True)
    con.execute(f"COPY observations TO {path_literal(out / 'observations.parquet')} (FORMAT parquet)")
    con.close()
    b = json.loads((out / "build.json").read_text())
    (out / "build.json").write_text(json.dumps({**b, "transform_version": "9", "transforms": {"property": summary}}, default=str))

    c = TestClient(create_app(tmp_path))
    st = c.get("/api/v1/parcels/status").json()["data"]
    dcj = next(j for j in st["jurisdictions"] if j["group"] == "dc")
    assert st["records_served"] is False and dcj["usable"] == 40 and dcj["fips"] == "11" and dcj["parcel_count"] == 40
    assert dcj["effective_date"]
    assert {s["source_id"] for s in st["sources"]} >= {"dc_otr_sales", "nj_modiv_parcels"}
    assert "regrid_parcels" in {s["source_id"] for s in st["gated_sources"]}
    dc = next(x for x in st["counties"] if x["county_fips"] == "11001")
    assert dc["sales_usable"] == 40 and dc["residential_parcels"] == 40
    r = c.get("/api/v1/transactions/summary", params={"geo_type": "county", "geo_id": "11001"}).json()["data"]
    med = [x for x in r["metrics"]["property_median_sale_price"] if x["period_label"] == "2024"]
    assert med[0]["value"] == pytest.approx(319500)
    assert {"year": 2024, "status": "excluded_non_market", "sales": 1} in r["status_counts_by_year"]
    assert r["period_label"] == "2024" and r["transaction_count"] == 40 and r["arms_length_count"] == 40
    assert r["median_sale_price_usd"] == pytest.approx(319500) and r["total_volume_usd"] == sum(300000 + 1000 * i for i in range(40))
    assert r["small_sample_warning"] is False and r["release_id"]
    q = {"geo_type": "county", "geo_id": "11001"}
    assert c.get("/api/v1/transactions/summary", params={**q, "property_type": "condo"}).json()["error"]["code"] == "unsupported_filter"
    assert c.get("/api/v1/transactions/summary", params={**q, "arms_length": "false"}).status_code == 422
    empty = c.get("/api/v1/transactions/summary", params={**q, "since": "2025-01-01"}).json()["data"]
    assert empty["transaction_count"] == 0 and empty["median_sale_price_usd"] is None and empty["small_sample_warning"] is True
    body = json.dumps(r) + json.dumps(st)
    assert "0001 0005" not in body and "parcel_id" not in body  # no record identifiers leave the engine
    for path in ("/api/v1/parcels/search", "/api/v1/transactions"):
        e = c.get(path)
        assert e.status_code == 403 and e.json()["error"]["code"] == "records_not_served"
    assert c.get("/api/v1/transactions/summary", params={"geo_type": "county", "geo_id": "48453"}).status_code == 404
    assert c.get("/api/v1/transactions/summary", params={"geo_type": "county", "geo_id": "110"}).status_code == 422
    # coverage registry: transaction-level coverage is kept apart from aggregate coverage
    from pipelines import coverage
    assert c.get("/api/v1/coverage/transactions").status_code == 409
    assert coverage.build_registry(out)["transaction_counties"] == 1
    c = TestClient(create_app(tmp_path))
    t = c.get("/api/v1/coverage/transactions").json()["data"]
    assert t["summary"]["counties"] == 1 and t["summary"]["by_history"] == {"full": 1}
    row = t["counties"][0]
    assert row["county_fips"] == "11001" and row["jurisdiction_group"] == "dc" and row["history"] == "full"
    assert row["last_year"] == 2024 and row["latest_year_sales"] == 40
    assert c.get("/api/v1/coverage/transactions", params={"state": "48"}).json()["data"]["counties"] == []
    levels = {(x["metric_code"], x["evidence_level"]) for x in c.get("/api/v1/coverage/registry", params={"source": "property_records"}).json()["data"]}
    assert ("property_median_sale_price", "transaction_records") in levels and ("property_residential_parcels", "parcel_roll") in levels
    agg = c.get("/api/v1/coverage/registry", params={"evidence_level": "published_aggregate"}).json()["data"]
    assert agg and all(x["source_id"] != "property_records" for x in agg)
    j = c.get("/api/v1/coverage/jurisdictions").json()["data"]
    assert len(j["states"]) == 51 and sum(j["summary"]["status"].values()) == 51
    dcs = next(x for x in j["states"] if x["state_fips"] == "11")
    assert dcs["measured"]["counties"] == 1 and dcs["measured"]["by_evidence"] == {"transaction_records": 1}
    assert dcs["sources"][0]["category"] == "A" and dcs["sources"][0]["terms_url"]
    tx = c.get("/api/v1/coverage/jurisdictions", params={"disclosure": "nondisclosure"}).json()["data"]["states"]
    assert "48" in {x["state_fips"] for x in tx} and all(x["measured"] is None for x in tx)
    alts = j["nondisclosure_alternatives"]
    assert alts and all(a["is_not"] for a in alts)
    assert {a["evidence_level"] for a in alts if a["metric_code"]} <= {"published_aggregate", "loan_records"}  # never sale records


def _fl_zip(rows: list[str]) -> bytes:
    import io
    import zipfile
    hdr = ("CO_NO,PARCEL_ID,ASMNT_YR,ATV_STRT,GRP_NO,DOR_UC,NBRHD_CD,MKT_AR,CENSUS_BK,SALE_ID_CD,SAL_CHG_CD,VI_CD,OR_BOOK,"
           "OR_PAGE,CLERK_NO,QUAL_CD,SALE_YR,SALE_MO,SALE_PRC,MULTI_PAR_SAL,RS_ID,MP_ID,STATE_PARCEL_ID")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SDF47F202601.csv", "\n".join([hdr] + rows) + "\n")
    return buf.getvalue()


def test_florida_sdf_codes_instruments_and_month_dates(tmp_path, mk):
    import duckdb

    from pipelines.common.observations import load_observations
    from pipelines.property import build as pb
    from pipelines.property import sources as src
    cols = src.FL_SDF_COLUMNS
    # 35 qualified single-family sales in Leon (47 -> 12073), each its own instrument, many at one round price in one
    # month (not multi-parcel: different deeds); one deed covering two parcels; one disqualified; one pending.
    rows = [f'47,"P{i:04d}",2026,,,"001",,,,"S{i}",,"I","{9000 + i}","1",,"01",2025,"06",300000,,,,' for i in range(35)]
    rows += ['47,"Q0001",2026,,,"001",,,,"T1",,"I","870","34",,"05",2025,"07",500000,C,,,',
             '47,"Q0002",2026,,,"001",,,,"T1",,"I","870","34",,"05",2025,"07",500000,C,,,',
             '47,"R0001",2026,,,"001",,,,"U1",,"I","871","1",,"11",2025,"08",150000,,,,',
             '47,"R0002",2026,,,"001",,,,"U2",,"I","871","2",,"99",2025,"08",250000,,,,',
             '47,"V0001",2026,,,"000",,,,"V1",,"V","872","1",,"01",2025,"08",90000,,,,',
             '47,"W0001",2026,,,"001",,,,"W1",,"I","873","1",,"01",2026,"03",400000,,,,']
    p = tmp_path / "leon.zip"
    p.write_bytes(_fl_zip(rows))
    assert src.payload_errors(p, cols) == []
    recs = list(src.fl_sdf(p))
    assert recs[0]["county_fips"] == "12073" and recs[0]["sale_date"] == date(2025, 6, 1)
    by = {r["parcel_id"]: r for r in recs}
    assert by["Q0001"]["multi_parcel"] and by["R0001"]["transfer_type"] == "non_market" and by["R0002"]["transfer_type"] == "unknown"
    assert not by["V0001"]["residential"]
    m = mk("fl_dor_sdf", "fl_dor_sdf_47_2026-12", _fl_zip(rows), {"vintage": "2026-12", "kind": "property_fl_sdf"}, suffix=".zip")
    out = tmp_path / "out"
    s = pb.build([m], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["fl"]
    assert s["excluded_multi_parcel"] == 2 and s["excluded_non_market"] == 1 and s["usable"] == 38  # 35 + pending + vacant + 2026
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    got = dict(con.execute("SELECT metric_code || ':' || geo_type || ':' || period_label, value FROM observations").fetchall())
    # same price, same month, separate deeds: all 35 count (a date-only rule would have dropped them as multi-parcel)
    assert got["property_recorded_sales:county:2025"] == 36 and got["property_median_sale_price:county:2025"] == 300000
    assert "property_recorded_sales:county:2026" not in got and got["property_recorded_sales:state:2025"] == 36
    flags = con.execute("SELECT DISTINCT quality_flags FROM observations WHERE metric_code = 'property_recorded_sales'").fetchone()[0]
    assert "roll_year_sales_file" in flags and "last_sale_per_parcel" not in flags


def test_nyc_pluto_parcels_tracts_and_no_turnover(tmp_path, mk):
    import duckdb

    from pipelines.common.observations import load_observations
    from pipelines.property import build as pb
    from pipelines.property import sources as src
    hdr = "borocode,block,lot,bldgclass,landuse,unitsres,bldgarea,lotarea,yearbuilt,assessland,assesstot,bct2020,zipcode,version"
    lots = [f"2,{4200 + i},{i},A1,1,1,1800,5300,1925,17160,49440,2028800,10461,26v3" for i in range(40)]
    lots += ["2,9999,1,K1,5,0,9000,9000,1960,100,200,2028800,10461,26v3", "2,9999,2,A1,1,1,1800,5300,0,1,2,9028800,10461,26v3"]
    rows = list(src.nyc_pluto(_write_gz(tmp_path / "p.csv.gz", [hdr] + lots)))
    assert rows[0]["tract"] == "36005028800" and rows[0]["county_fips"] == "36005" and rows[0]["assessed_improvements"] == 32280
    assert not rows[40]["residential"] and rows[41]["tract"] is None and rows[41]["year_built"] is None
    sales_hdr = ("borough,block,lot,building_class_category,tax_class_at_time_of_sale,building_class_at_time_of,zip_code,"
                 "residential_units,commercial_units,total_units,land_square_feet,gross_square_feet,year_built,sale_price,sale_date")
    sales = [f"2,{4200 + i},{i},01 ONE FAMILY DWELLINGS,1,A1,10461,1,0,1,5300,1800,1925,{600000 + i},2025-0{1 + i % 9}-15T00:00:00.000"
             for i in range(35)]
    att = {"vintage": "2026-12"}
    m1 = mk("nyc_dof_rolling_sales", "nyc_dof_rolling_sales_2026-12", _gz("\n".join([sales_hdr] + sales) + "\n"),
            {**att, "kind": "property_nyc_sales"}, suffix=".csv.gz")
    m2 = mk("nyc_dcp_pluto", "nyc_dcp_pluto_2026-12", _gz("\n".join([hdr] + lots) + "\n"), {**att, "kind": "property_nyc_pluto"},
            suffix=".csv.gz")
    out = tmp_path / "out"
    s = pb.build([m1, m2], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["nyc"]
    assert s["parcels"] == 42 and s["usable"] == 35
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    got = dict(con.execute("SELECT metric_code || ':' || period_label, value FROM observations WHERE geo_id = '36005'").fetchall())
    assert got["property_residential_parcels:2026-12"] == 41 and got["property_recorded_sales:2025"] == 35
    assert not any(k.startswith("property_turnover_rate") for k in got)


def _write_gz(path, lines):
    path.write_bytes(_gz("\n".join(lines) + "\n"))
    return path


def test_lagging_roll_publishes_latest_covered_year(tmp_path, mk):
    import duckdb

    from pipelines.common.observations import load_observations
    from pipelines.property import build as pb
    hdr = "JURSCODE,ACCTID,CT2020,PREMZIP,RESITYP,LU,YEARBLT,SQFTSTRC,LANDAREA,LUOM,TRADATE,CONSIDR1,CONVEY1,NFMLNDVL,NFMIMPVL,NFMTTLVL,LASTASSD,SDATDATE"
    row = "MONT,{acct:010d},24031700100,20850,SF,R,1990,2000,0.25,A,{d},{p},1,1,1,1,202501,2026AUG"
    rows = [hdr] + [row.format(acct=i, d=f"2024{1 + i % 12:02d}15", p=400000 + i) for i in range(60)]
    rows += [row.format(acct=100 + i, d="20250310", p=500000 + i) for i in range(3)]  # the roll barely reaches 2025
    m = mk("md_sdat_parcels", "md_sdat_parcels_2026-12", _gz("\n".join(rows) + "\n"),
           {"vintage": "2026-12", "kind": "property_md_parcels"}, suffix=".csv.gz")
    out = tmp_path / "out"
    pb.build([m], tmp_path, out, tmp_path / "scratch")
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    got = con.execute("""SELECT period_label, value, quality_flags FROM observations
                         WHERE metric_code = 'property_recorded_sales' AND geo_type = 'county'""").fetchall()
    assert [(p, v) for p, v, _ in got] == [("2024", 60.0)] and "latest_covered_year" in got[0][2]
