"""HUD FMR and Income Limits (HUD USER API): token gating, documented response layout, county rows only."""
import gzip
import json

from backend.tests.conftest import make_manifest
from pipelines.common.catalog import catalog_specs
from pipelines.common.observations import ObservationWriter
from pipelines.hud import fmr_il

# Shapes follow HUD's documented examples (fmr/statedata/MA, il/data/0100199999), with county rows added.
FMR = {"data": {"year": "2027", "metroareas": [{"code": "METRO33860M33860", "name": "Montgomery, AL MSA"}], "counties": [
    {"county_name": "Autauga County", "fips_code": "0100199999", "Efficiency": 801, "One-Bedroom": 900, "Two-Bedroom": "1,120.0",
     "Three-Bedroom": 1400, "Four-Bedroom": 1650, "FMR Percentile": 40, "statecode": "AL", "smallarea_status": 0},
    {"county_name": "Baldwin County", "fips_code": "0100399999", "Efficiency": 950, "One-Bedroom": 1000, "Two-Bedroom": 1250,
     "Three-Bedroom": 1600, "Four-Bedroom": 1900},
    {"county_name": "Elsewhere", "fips_code": "4800199999", "Efficiency": 1, "One-Bedroom": 1, "Two-Bedroom": 1,
     "Three-Bedroom": 1, "Four-Bedroom": 1}]}}
IL = {"data": {"year": "2026", "counties": [
    {"county_name": "Autauga County, AL", "fips_code": "0100199999", "median_income": 65900,
     "very_low": {"il50_p4": 32950}, "extremely_low": {"il30_p4": 25750}, "low": {"il80_p4": 52700}}]}}
TOWNS = {"data": {"year": "2027", "counties": [{"town_name": "Abington town", "fips_code": "2502300170", "Efficiency": 1064,
                                                 "One-Bedroom": 1160, "Two-Bedroom": 1528, "Three-Bedroom": 1918, "Four-Bedroom": 2240}]}}


def test_token_gates_the_catalog(monkeypatch):
    monkeypatch.delenv("HUD_API_TOKEN", raising=False)
    assert not [s for s in catalog_specs() if s.source_id == "hud_fmr_il"]
    monkeypatch.setenv("HUD_API_TOKEN", "t0ken")
    specs = [s for s in catalog_specs() if s.source_id == "hud_fmr_il"]
    assert len(specs) == 52 * 7 and all(s.key_header == "Authorization" and "t0ken" not in s.url for s in specs)
    assert {s.attributes["kind"] for s in specs} == {"hud_fmr_statedata", "hud_il_statedata"}


def test_payload_checks(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps(FMR))
    assert fmr_il.payload_errors(p, "hud_fmr_statedata", "01") == []
    p.write_text(json.dumps(TOWNS))
    assert fmr_il.payload_errors(p, "hud_fmr_statedata", "25") == []  # New England: towns only, nothing to check
    p.write_text(json.dumps({"data": {"metroareas": []}}))
    assert "no data.counties" in fmr_il.payload_errors(p, "hud_fmr_statedata", "01")[0]
    renamed = {"data": {"counties": [{**r, "Two-Bedroom": None, "two_bedroom": 1} for r in FMR["data"]["counties"]]}}
    p.write_text(json.dumps(renamed))
    assert "schema drift" in fmr_il.payload_errors(p, "hud_fmr_statedata", "01")[0]
    p.write_text(json.dumps(IL))
    assert fmr_il.payload_errors(p, "hud_il_statedata", "01") == []


def test_transform_county_rows_one_release_per_year(tmp_path):
    att = {"year": "2027", "state": "AL", "kind": "hud_fmr_statedata"}
    al = make_manifest(tmp_path, "hud_fmr_il", "hud_fmr_2027_al", json.dumps(FMR), att, suffix=".json")
    ma = make_manifest(tmp_path, "hud_fmr_il", "hud_fmr_2027_ma", json.dumps(TOWNS), {**att, "state": "MA"}, suffix=".json")
    il = make_manifest(tmp_path, "hud_fmr_il", "hud_il_2026_al", json.dumps(IL),
                       {"year": "2026", "state": "AL", "kind": "hud_il_statedata"}, suffix=".json")
    w = ObservationWriter(tmp_path / "rows.tsv.gz")
    s = fmr_il.transform([al, ma, il], tmp_path, w)
    w.close()
    assert s == {"releases": 2, "rows": 2 * 5 + 4, "counties": 3, "subcounty_rows": 1}  # Texas row in AL file ignored
    lines = [r.split("\t") for r in gzip.decompress((tmp_path / "rows.tsv.gz").read_bytes()).decode().splitlines()]
    rec = [dict(zip(lines[0], r)) for r in lines[1:]]
    v = {(r["geo_id"], r["metric_code"], r["category"]): float(r["value"]) for r in rec}
    assert v[("01001", "hud_fair_market_rent", "br2")] == 1120 and v[("01003", "hud_fair_market_rent", "br4")] == 1900
    assert v[("01001", "hud_median_family_income", "")] == 65900 and v[("01001", "hud_income_limit_4person", "very_low_50")] == 32950
    fmr_rows = [r for r in rec if r["metric_code"] == "hud_fair_market_rent"]
    assert {r["period_label"] for r in fmr_rows} == {"FY2027"} and fmr_rows[0]["period_start"] == "2026-10-01"
    assert len({r["release_id"] for r in fmr_rows}) == 1 and "program_benchmark_not_market_rent" in fmr_rows[0]["quality_flags"]
