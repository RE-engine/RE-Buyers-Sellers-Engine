"""IRS SOI migration transform on synthetic county and state files."""
import pytest

from backend.tests.conftest import one, run_transform
from pipelines.irs import migration

IN_HDR = "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi"
OUT_HDR = "y1_statefips,y1_countyfips,y2_statefips,y2_countyfips,y2_state,y2_countyname,n1,n2,agi"
ST_IN = "y2_statefips,y1_statefips,y1_state,y1_state_name,n1,n2,AGI"
ST_OUT = "y1_statefips,y2_statefips,y2_state,y2_state_name,n1,n2,AGI"


def county_files(mk, rel="2122", extra_in=(), extra_out=()):
    # County A (48001) and B (48003) form a synthetic metro; 30 people move A -> B inside it.
    # A: external in 120 (domestic 100 + foreign 20), out 80 + 30 to B. B: external in 50 (+30 from A), out 70.
    inflow = [
        "48,1,96,000,TX,A Total Migration-US and Foreign,60,120,5000", "48,1,97,000,TX,A Total Migration-US,50,100,4000",
        "48,1,98,000,TX,A Total Migration-Foreign,10,20,1000", "48,1,48,001,TX,A Non-migrants,500,1000,90000",
        "48,3,96,000,TX,B Total Migration-US and Foreign,40,80,3000", "48,3,97,000,TX,B Total Migration-US,40,80,3000",
        "48,3,98,000,TX,B Total Migration-Foreign,-1,-1,-1", "48,3,48,003,TX,B Non-migrants,300,600,50000",
        "48,3,48,001,TX,A,15,30,900",
        # county C has no published totals (disclosure), only a non-migrant row
        "48,5,48,005,TX,C Non-migrants,26,52,1500",
        *extra_in]
    outflow = [
        "48,1,96,000,TX,A Total Migration-US and Foreign,55,110,4500", "48,1,97,000,TX,A Total Migration-US,50,100,4000",
        "48,1,98,000,TX,A Total Migration-Foreign,5,10,500", "48,1,48,003,TX,B,15,30,900",
        "48,3,96,000,TX,B Total Migration-US and Foreign,35,70,2500", "48,3,97,000,TX,B Total Migration-US,30,60,2000",
        "48,3,98,000,TX,B Total Migration-Foreign,5,10,500",
        *extra_out]
    attrs = {"release": rel, "year1": 2021, "year2": 2022}
    return [mk("irs_soi_migration", f"countyinflow{rel}", "\n".join([IN_HDR, *inflow]) + "\n", {**attrs, "kind": "irs_countyinflow"}),
            mk("irs_soi_migration", f"countyoutflow{rel}", "\n".join([OUT_HDR, *outflow]) + "\n", {**attrs, "kind": "irs_countyoutflow"})]


def test_net_rate_and_missing(tmp_path, mk):
    ms = county_files(mk)
    con = run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {}))
    get = lambda m, g="48001": one(con, "SELECT value, missing_reason FROM observations WHERE metric_code=? AND geo_id=?", m, g)
    assert get("irs_inflow_individuals") == (120.0, None) and get("irs_outflow_individuals") == (110.0, None)
    assert get("irs_net_migration_individuals") == (10.0, None)
    assert get("irs_year2_matched_individuals") == (1120.0, None)
    assert get("irs_net_migration_rate_filer")[0] == pytest.approx(100 * 10 / 1120)
    assert get("irs_net_international_migration_individuals") == (10.0, None)
    # suppressed foreign row: null with the source reason, never zero
    assert get("irs_foreign_inflow_individuals", "48003") == (None, "suppressed_by_source")
    assert get("irs_net_international_migration_individuals", "48003") == (None, "suppressed_by_source")
    # county without published totals: null not_published
    assert get("irs_net_migration_individuals", "48005") == (None, "not_published")
    assert get("irs_nonmigrant_individuals", "48005") == (52.0, None)
    # the blocked mixed-universe population rate is never produced
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='net_migration_rate_population'") == (0,)


def test_inflow_120_minus_outflow_80(tmp_path, mk):
    attrs = {"release": "2122"}
    ms = [mk("irs_soi_migration", "countyinflow2122", f"{IN_HDR}\n9,110,96,000,CT,X,1,120,1\n9,110,9,110,CT,N,1,900,1\n", {**attrs, "kind": "irs_countyinflow"}),
          mk("irs_soi_migration", "countyoutflow2122", f"{OUT_HDR}\n9,110,96,000,CT,X,1,80,1\n", {**attrs, "kind": "irs_countyoutflow"})]
    con = run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT value FROM observations WHERE metric_code='irs_net_migration_individuals' AND geo_id='09110'") == (40.0,)


def test_metro_net_is_exact_and_gross_is_not(tmp_path, mk):
    ms = county_files(mk)
    con = run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {"99999": {"48001", "48003"}, "88888": {"48001", "48007"}}))
    get = lambda m, g="99999": one(con, "SELECT value, missing_reason FROM observations WHERE metric_code=? AND geo_type='metro' AND geo_id=?", m, g)
    # external in = A 120 + B (80 - 30 from A) = 170; external out = A (110 - 30 to B) + B 70 = 150; net 20
    assert get("irs_net_migration_individuals") == (20.0, None)
    assert get("irs_year2_matched_individuals") == (1120.0 + 680.0, None)
    assert get("irs_inflow_individuals") == (None, "unaggregatable")
    assert get("irs_foreign_inflow_individuals") == (None, "suppressed_by_source")
    assert get("irs_net_migration_individuals", "88888") == (None, "incomplete_members")


def test_state_files_skip_same_state_rows(tmp_path, mk):
    attrs = {"release": "2122"}
    sin = "\n".join([ST_IN, "48,96,TX,TX Total Migration-US and Foreign,100,200,1", "48,97,TX,TX Total Migration-US,90,180,1",
                     "48,98,TX,TX Total Migration-Foreign,10,20,1", "48,97,TX,TX Total Migration-Same State,500,900,1",
                     "48,48,TX,TX Non-migrants,1000,2000,1"]) + "\n"
    sout = "\n".join([ST_OUT, "48,96,TX,TX Total Migration-US and Foreign,50,150,1", "48,97,TX,TX Total Migration-US,45,140,1",
                      "48,98,TX,TX Total Migration-Foreign,5,10,1", "48,97,TX,TX Total Migration-Same State,500,900,1"]) + "\n"
    ms = [mk("irs_soi_migration", "stateinflow2122", sin, {**attrs, "kind": "irs_stateinflow"}),
          mk("irs_soi_migration", "stateoutflow2122", sout, {**attrs, "kind": "irs_stateoutflow"})]
    con = run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT value FROM observations WHERE metric_code='irs_net_migration_individuals' AND geo_type='state'") == (50.0,)
    assert one(con, "SELECT value FROM observations WHERE metric_code='irs_domestic_inflow_individuals' AND geo_type='state'") == (180.0,)
    # national foreign flows need all 51 states
    assert one(con, "SELECT missing_reason FROM observations WHERE geo_type='nation' AND metric_code='irs_foreign_inflow_individuals'") == ("incomplete_members",)


def test_duplicate_summary_rows_rejected(tmp_path, mk):
    ms = county_files(mk, extra_in=["48,1,96,000,TX,A dup,1,1,1"])
    with pytest.raises(ValueError, match="duplicate"):
        run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {}))


def test_isolated_negative_agi_kept(tmp_path, mk):
    ms = county_files(mk, extra_in=["48,7,96,000,TX,D Total,30,40,-1", "48,7,48,007,TX,D Non-migrants,10,10,10"],
                      extra_out=["48,7,96,000,TX,D Total,1,2,3"])
    con = run_transform(tmp_path, lambda w: migration.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT value FROM observations WHERE metric_code='irs_inflow_agi' AND geo_id='48007'") == (-1.0,)
    assert one(con, "SELECT value FROM observations WHERE metric_code='irs_inflow_individuals' AND geo_id='48007'") == (40.0,)
