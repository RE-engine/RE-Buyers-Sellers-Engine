"""FHFA conforming loan limits: header and number formats across years, island areas, plausibility checks."""
from datetime import date
from types import SimpleNamespace

from pipelines.fhfa import loan_limits as ll

NEW = 'FIPS State Code,FIPS County Code,County Name,State,CBSA Number,"One-Unit\nLimit","Two-Unit\nLimit","Three-Unit\nLimit","Four-Unit\nLimit"\r\n'
OLD = "﻿FIPS_State_Code,FIPS_County_Code,County_Name,State,CBSA_Number,One_Unit_Limit,Two_Unit_Limit,Three_Unit_Limit,Four_Unit_Limit\r\n"


def _new_row(st, co, one):
    return f'{st},{co},X COUNTY,AL,,"${one:,} ","${one * 2:,} ","${one * 3:,} ","${one * 4:,} "\r\n'


def test_reads_both_formats_and_validates(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text(NEW + _new_row("01", "001", 832750) + _new_row("09", "110", 977500) + _new_row("78", "010", 1249125))
    b = tmp_path / "b.csv"
    b.write_text(OLD + "1,1,AUTAUGA COUNTY,AL,33860,766550,981500,1186350,1474400\r\n")
    assert ll.read(a)[1] == ("09110", {"fhfa_conforming_loan_limit": 977500.0, "fhfa_conforming_loan_limit_2unit": 1955000.0,
                                       "fhfa_conforming_loan_limit_3unit": 2932500.0, "fhfa_conforming_loan_limit_4unit": 3910000.0})
    assert ll.read(b) == [("01001", {"fhfa_conforming_loan_limit": 766550.0, "fhfa_conforming_loan_limit_2unit": 981500.0,
                                     "fhfa_conforming_loan_limit_3unit": 1186350.0, "fhfa_conforming_loan_limit_4unit": 1474400.0})]
    assert "3 counties" in ll.payload_errors(a)[0]
    many = tmp_path / "m.csv"
    many.write_text(NEW + "".join(_new_row("01", f"{i:03d}", 766550) for i in range(3200)) + '01,999,Y,AL,,"$900000","$800000","$1000000","$1100000"\r\n')
    assert "implausible" in ll.payload_errors(many)[0]  # two-unit below one-unit
    (tmp_path / "junk.csv").write_text("a,b\n1,2\n")
    assert "columns not found" in ll.payload_errors(tmp_path / "junk.csv")[0]


def test_transform_keeps_counties_and_skips_island_areas(tmp_path, monkeypatch):
    (tmp_path / "a.csv").write_text(NEW + _new_row("01", "001", 832750) + _new_row("72", "001", 832750) + _new_row("66", "010", 1249125))
    monkeypatch.setattr(ll.Provenance, "of", classmethod(lambda cls, ms, rid, product, flags=None: SimpleNamespace(flags=flags)))
    rows = []
    w = SimpleNamespace(add=lambda prov, **k: rows.append(k))
    m = SimpleNamespace(source_id="fhfa_loan_limits", attributes={"year": "2027"}, artifact_path="a.csv", sha256="0" * 64, retrieved_at=1)
    s = ll.transform([m], tmp_path, w)
    assert s[2027] == {"counties": 2, "skipped_island_areas": 1}
    one = [r for r in rows if r["metric_code"] == "fhfa_conforming_loan_limit"]
    assert [r["geo_id"] for r in one] == ["01001", "72001"] and one[0]["period_end"] == date(2027, 12, 31) and one[0]["value"] == 832750.0


def test_catalog_lists_each_year():
    from pipelines.common.catalog import catalog_specs
    specs = {s.release_id: s.url for s in catalog_specs() if s.source_id == "fhfa_loan_limits"}
    assert specs["cll_2023"].endswith("2023_hera-based_final_flat.xlsx") and specs["cll_2027"].endswith("2027_hera-based_final_flat.csv")
