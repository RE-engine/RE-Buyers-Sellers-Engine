"""Declarative property adapter (parse: specs), Illinois PTAX-203 and the county filing-onset rule (v12)."""
import gzip

import duckdb
import pytest
import yaml

from pipelines.common import paged
from pipelines.common.observations import load_observations
from pipelines.property import adapters
from pipelines.property import build as pb
from pipelines.property import sources as src

SPEC = adapters.parse_specs()["il_ptax_declarations"]
FIELDS = yaml.safe_load((adapters.ROOT / "configs" / "catalog.yaml").read_text())["property_records"]["sources"]["il_ptax_declarations"]["fields"]
FLAGS = SPEC["non_market_if_true"]


def _row(decl, county, day, price, use="B", flag=None, parcels="1", split="false", doc=None):
    v = {f: "" for f in FIELDS}
    v.update(declaration_id=str(decl), document_number=doc or f"R{decl}", date_recorded=f"{day}T00:00:00.000",
             line_1_county=county, line_1_primary_pin=f"P{decl}", line_1_split_parcel=split, line_2_total_parcels=parcels,
             line_5_instrument_type="Warranty Deed", line_8_current_use=use, line_11_full_consideration=f"{price}.0")
    for f in FLAGS:
        v[f] = "true" if f == flag else "false"
    return ",".join(v[f] for f in FIELDS)


def _gz(rows):
    return gzip.compress(("\n".join([",".join(FIELDS)] + rows) + "\n").encode(), mtime=0)


def test_exemption_is_exact_and_values_must_be_booleans(tmp_path):
    paged.check_fields(FIELDS)  # the PTAX check boxes pass by exact name
    for bad in ("step_4_buyer_name", "step_4_seller_name", "line_10j_seller_buyer_is_name", "buyer_flag"):
        with pytest.raises(paged.PagedError, match="personal"):
            paged.check_fields([bad])
    p = tmp_path / "il.csv.gz"
    p.write_bytes(_gz([_row(1, "DuPage", "2024-05-01", 300000)]))
    assert src.payload_errors(p, FIELDS) == []
    i = FIELDS.index("line_10k_seller_buyer_is")
    row = _row(2, "DuPage", "2024-05-01", 300000).split(",")
    row[i] = "First Bank of Somewhere"  # a name where a check box belongs
    p.write_bytes(_gz([",".join(row)]))
    assert any("non-boolean" in e for e in src.payload_errors(p, FIELDS))


def test_generic_parser_types_from_the_form_and_skips_cook(tmp_path):
    p = tmp_path / "il.csv.gz"
    p.write_bytes(_gz([_row(1, "DuPage", "2024-05-01", 300000), _row(2, "DuPage", "2024-05-02", 1, flag="line_10k_seller_buyer_is"),
                       _row(3, "La Salle", "2024-05-03", 150000, parcels="2"), _row(4, "Cook", "2024-05-04", 400000),
                       _row(5, "Nowhere", "2024-05-05", 1), _row(6, "DuPage", "2024-05-06", 500000, use="H", split="true")]))
    got = list(src.generic_sales(p, SPEC))
    assert [r["county_fips"] for r in got] == ["17043", "17043", "17099", "17043"]  # Cook and unknown names skipped
    assert got[0]["transfer_type"] == "unknown" and got[0]["residential"] and got[0]["instrument"] == "doc:R1"
    assert got[1]["transfer_type"] == "non_market" and got[2]["multi_parcel"] and got[3]["multi_parcel"] and not got[3]["residential"]


def test_county_onset_drops_years_before_electronic_filing(tmp_path, mk):
    rows, i = [], 0
    for y, n_dupage, n_sang in ((2017, 10, 40), (2018, 31, 40), (2019, 35, 40), (2020, 33, 40), (2021, 40, 40), (2022, 34, 38)):
        for county, n in (("DuPage", n_dupage), ("Sangamon", n_sang)):
            for k in range(n):
                i += 1
                rows.append(_row(i, county, f"{y}-{1 + k % 12:02d}-{1 + k % 28:02d}", 200000 + 1000 * k))
    m = mk("il_ptax_declarations", "il_ptax_declarations_2026-12", _gz(rows), {"vintage": "2023-12", "kind": "property_il_ptax"},
           suffix=".csv.gz")
    out = tmp_path / "out"
    pb.build([m], tmp_path, out, tmp_path / "scratch")
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    got = con.execute("""SELECT geo_id, min(period_label), max(period_label), any_value(quality_flags) FROM observations
                         WHERE metric_code = 'property_recorded_sales' GROUP BY 1 ORDER BY 1""").fetchall()
    assert [g[:3] for g in got] == [("17043", "2018", "2022"), ("17167", "2017", "2022")]  # DuPage's partial 2017 dropped
    assert "county_filing_onset" in got[0][3]
    # a paged query has no file dates: rows are available from the retrieval day (never earlier), not dropped from as-of views
    av = con.execute("SELECT DISTINCT available_from, availability_basis FROM observations").fetchall()
    assert av == [(m.retrieved_at.date(), "retrieval_date")] and "available_from_retrieval" in got[0][3]


def test_parse_specs_feed_the_stage_key():
    from pipelines import stages
    assert stages.stage_key("property", [], "a") != stages.stage_key("property", [], "b")
    assert len(adapters.fingerprint()) == 16


def test_generic_lookup_join_and_fee_check(tmp_path):
    import gzip

    from pipelines.property import sources as src
    vals = tmp_path / "v.csv.gz"
    with gzip.open(vals, "wt") as f:
        f.write("ACCOUNTNO,ACCTTYPE\nR1,Residential\nR1,Residential\nR2,Commercial\nR3,Residential\nR3,Exempt\n")
    sales = tmp_path / "s.csv.gz"
    with gzip.open(sales, "wt") as f:
        f.write("accountno,recptno,deedtype,saledt,salep,docfee\n"
                "R1,A1,WD,2024-05-01,400000,40\n"    # fee matches: market candidate
                "R1,A2,WD,2023-05-01,400000,0\n"     # no fee paid: unverified consideration
                "R2,A3,WD,2024-06-01,900000,90\n"    # commercial
                "R3,A4,QC,2024-07-01,300000,30\n"    # quitclaim code; R3's type is ambiguous
                "R9,A5,WD,2024-08-01,200000,20\n")   # no lookup match
    spec = {"jurisdiction": "co_adams", "county": {"fixed": "08001"}, "lookup": {"source": "vals", "key": "accountno"},
            "parcel_id": "accountno", "transaction_id": "recptno", "instrument": "recptno", "sale_date": "saledt",
            "sale_price": "salep", "property_type": "ACCTTYPE", "source_code": "deedtype",
            "residential": {"field": "ACCTTYPE", "in": ["Residential"]}, "non_market": {"field": "deedtype", "in": ["QC"]},
            "fee_check": {"field": "docfee", "per": 10000, "tolerance": 1, "min_price": 500}}
    lk = {"vals": src.generic_lookup(vals, {"key": "ACCOUNTNO", "fields": ["ACCTTYPE"]})}
    assert lk["vals"]["R3"]["ACCTTYPE"] is None  # conflicting rows: no type
    out = {r["transaction_id"]: r for r in src.generic_sales(sales, spec, lk)}
    assert (out["A1"]["transfer_type"], out["A1"]["residential"]) == ("unknown", True)
    assert out["A2"]["transfer_type"] == "non_market"
    assert out["A3"]["residential"] is False and out["A3"]["property_type"] == "Commercial"
    assert out["A4"]["transfer_type"] == "non_market" and out["A4"]["residential"] is False
    assert out["A5"]["residential"] is False and out["A5"]["property_type"] is None
    import pytest
    with pytest.raises(ValueError):
        list(src.generic_sales(sales, spec, {}))


def test_ended_source_publishes_complete_years_only(tmp_path, mk):
    """Sarpy's layer stopped in late 2025: a latest-sale source then publishes 2024, flagged source_data_ends."""
    fields = yaml.safe_load((adapters.ROOT / "configs" / "catalog.yaml").read_text())["property_records"]["sources"]["sarpy_county_sales"]["fields"]
    rows, i = [], 0
    for y, n, last_month in ((2023, 30, 12), (2024, 30, 12), (2025, 25, 10)):
        for k in range(n):
            i += 1
            v = dict(ROWID=str(i), PIN=f"0111{i:05d}", SaleDate=f"{y}-{1 + k % last_month:02d}-{1 + k % 28:02d}",
                     SalePrice=str(250000 + 1000 * k), BookPage=f"{y}-{i}", Qualified="No" if k == 0 else "Yes",
                     PropertyType="RESIDENTIAL AND SUBURBAN RESIDENTIAL", PropertyClass="1000")
            rows.append(",".join(v[f] for f in fields))
    body = gzip.compress(("\n".join([",".join(fields)] + rows) + "\n").encode(), mtime=0)
    m = mk("sarpy_county_sales", "sarpy_county_sales_2026-12", body, {"vintage": "2026-12", "kind": "property_ne_sarpy_sales"}, suffix=".csv.gz")
    out = tmp_path / "out"
    j = pb.build([m], tmp_path, out, tmp_path / "scratch")["jurisdictions"]["ne_sarpy"]
    assert j["excluded_non_market"] == 3  # Qualified = No
    con = duckdb.connect()
    load_observations(con, out / "core_rows.tsv.gz")
    got = con.execute("""SELECT period_label, value, quality_flags FROM observations WHERE metric_code = 'property_recorded_sales'
                         AND geo_id = '31153'""").fetchall()
    assert [(p, v) for p, v, _ in got] == [("2024", 29.0)]
    assert {"source_data_ends", "last_sale_per_parcel"} <= set(got[0][2])
