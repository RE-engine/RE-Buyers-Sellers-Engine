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
