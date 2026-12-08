"""PEP, FHFA HPI and HMDA transforms on synthetic fixtures."""
from datetime import date, timedelta

import pytest

from backend.tests.conftest import one, run_transform
from pipelines.census import pep
from pipelines.fhfa import hpi
from pipelines.hmda import lar


def pep_file(mk, vintage, rows, lower=False):
    years = list(range(2020 if vintage > 2020 else 2010, vintage + 1))
    cols = ["SUMLEV", "STATE", "COUNTY", "STNAME", "CTYNAME"] + [f"POPESTIMATE{y}" for y in years] + \
           [f"{c}{y}" for c in ("INTERNATIONALMIG", "DOMESTICMIG", "NETMIG", "NATURALCHG") for y in years]
    hdr = ",".join(c.lower() if lower else c for c in cols)
    body = []
    for lvl, st, co, name, pops in rows:
        comps = [str(10 * (i + 1)) for _ in range(4) for i, _ in enumerate(years)]
        body.append(",".join([lvl, st, co, "Texas", name] + [str(p) for p in pops] + comps))
    return mk("population_estimates", f"co_est{vintage}", hdr + "\n" + "\n".join(body) + "\n", {"kind": "pep_county", "vintage": vintage})


def test_pep_vintages_nation_and_metro(tmp_path, mk):
    states = [("040", f"{s:02d}", "000", f"S{s}", [100, 110]) for s in [1, 2, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25,
                                                                         26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 44, 45, 46,
                                                                         47, 48, 49, 50, 51, 53, 54, 55, 56]]
    counties = [("050", "48", "001", "A County", [60, 66]), ("050", "48", "3", "B County", [40, 44])]
    m21 = pep_file(mk, 2021, states + counties, lower=True)
    con = run_transform(tmp_path, lambda w: pep.transform([m21], tmp_path, w, {}, {"99999": {"48001", "48003"}, "88888": {"48001", "48099"}}))
    assert one(con, "SELECT value FROM observations WHERE metric_code='pep_population' AND geo_type='nation' AND period_label='2021-07-01'") == (110.0 * 51,)
    assert one(con, "SELECT value FROM observations WHERE metric_code='pep_population' AND geo_type='metro' AND period_label='2021-07-01'") == (110.0,)
    assert one(con, "SELECT count(*) FROM observations WHERE geo_id='88888'") == (0,)  # incomplete metro not derived
    assert one(con, "SELECT value FROM observations WHERE metric_code='pep_population_growth_rate' AND geo_id='48001'")[0] == pytest.approx(10.0)
    flags, start = one(con, "SELECT quality_flags, period_start FROM observations WHERE metric_code='pep_international_migration' AND geo_id='48001' AND period_label='2020-04-01..2020-06-30'")
    assert "partial_period" in flags and start == date(2020, 4, 1)
    assert one(con, "SELECT release_id FROM observations WHERE geo_id='48003' LIMIT 1") == ("pep_v2021",)


def test_pep_rejects_vintage_mismatch(tmp_path, mk):
    m = pep_file(mk, 2021, [("050", "48", "001", "A", [1, 2])])
    m = m.model_copy(update={"attributes": {"kind": "pep_county", "vintage": 2022}})
    with pytest.raises(ValueError, match="vintage"):
        run_transform(tmp_path, lambda w: pep.transform([m], tmp_path, w, {}, {}))


HPI_HDR = "hpi_type,hpi_flavor,frequency,level,place_name,place_id,yr,period,index_nsa,index_sa,rstderr,note"


def test_fhfa_periods_lag_and_exclusions(tmp_path, mk):
    rows = ["traditional,purchase-only,quarterly,MSA,\"Austin-Round Rock-San Marcos, TX\",12420,2026,2,692.56,679.56,,",
            "traditional,purchase-only,quarterly,MSA,\"Dallas-Plano-Irving, TX (MSAD)\",19124,2026,2,500,501,,",
            "traditional,purchase-only,quarterly,State,Texas,TX,2026,3,400,401,,",
            "traditional,purchase-only,monthly,USA or Census Division,United States,USA,2026,9,450,449,,",
            "traditional,purchase-only,monthly,USA or Census Division,East North Central Division,DV_ENC,2026,9,1,1,,",
            "traditional,all-transactions,quarterly,State,Texas,TX,2026,3,300,,,"]
    m = mk("fhfa_hpi", "hpi_master", HPI_HDR + "\n" + "\n".join(rows) + "\n", {"kind": "fhfa_master", "release_lag_days": 63, "release_lag_evidence": "x"})
    summary = {}
    con = run_transform(tmp_path, lambda w: summary.update(hpi.transform([m], tmp_path, w, {}, {"12420": "Austin-Round Rock-San Marcos, TX"})))
    v, end, first = one(con, "SELECT value, period_end, first_available_from FROM observations WHERE geo_type='metro'")
    assert v == 679.56 and end == date(2026, 6, 30) and first == end + timedelta(days=63)
    assert one(con, "SELECT geo_id, value FROM observations WHERE geo_type='state' AND metric_code='fhfa_hpi_po_sa'") == ("48", 401.0)
    assert one(con, "SELECT period_label, period_end FROM observations WHERE geo_type='nation'") == ("2026-09", date(2026, 9, 30))
    assert one(con, "SELECT value FROM observations WHERE metric_code='fhfa_hpi_at_nsa'") == (300.0,)
    assert summary["excluded"] == {"msa_not_2023_cbsa": 1}  # DV_ENC is kept as census_division 3
    assert con.execute("SELECT count(*) FROM observations WHERE geo_type = 'census_division' AND geo_id = '3'").fetchone()[0] == 1


LAR_HDR = ("activity_year,lei,state_code,county_code,derived_dwelling_category,derived_race,derived_sex,action_taken,loan_purpose,lien_status,"
           "reverse_mortgage,open-end_line_of_credit,business_or_commercial_purpose,loan_amount,occupancy_type,income,applicant_age,applicant_race-1")
SF = "Single Family (1-4 Units):Site-Built"


def lar_row(county, year=2023, income="100", amount="305000", occ="1", age="35-44", lien="1", dwelling=SF):
    return f"{year},LEI,{county[:2]},{county},{dwelling},White,Female,1,1,{lien},2,2,2,{amount},{occ},{income},{age},5"


def test_hmda_filters_medians_and_metro(tmp_path, mk):
    a = [lar_row("48001", income="100"), lar_row("48001", income="NA", occ="3"), lar_row("48001", lien="2"),
         lar_row("48001", lien="1111"), lar_row("48001", dwelling="Multifamily:Site-Built"), lar_row("48001", income="-5", age="8888")]
    b = [lar_row("48003", income="200", amount="405000", occ="2", age="<25")]
    prev = [lar_row("48001", year=2022), lar_row("48001", year=2022)]
    ms = [mk("hmda", "lar_2023_48001", LAR_HDR + "\n" + "\n".join(a) + "\n", {"kind": "hmda_lar_county", "year": 2023, "county": "48001"}),
          mk("hmda", "lar_2023_48003", LAR_HDR + "\n" + "\n".join(b) + "\n", {"kind": "hmda_lar_county", "year": 2023, "county": "48003"}),
          mk("hmda", "lar_2022_48001", LAR_HDR + "\n" + "\n".join(prev) + "\n", {"kind": "hmda_lar_county", "year": 2022, "county": "48001"})]
    con = run_transform(tmp_path, lambda w: lar.transform(ms, tmp_path, w, {"99999": {"48001", "48003"}}))
    q = lambda m, gt="county", g="48001", y="2023": one(con, "SELECT value, quality_flags FROM observations WHERE metric_code=? AND geo_type=? AND geo_id=? AND period_label=? AND category=''", m, gt, g, y)
    v, flags = q("hmda_purchase_originations")
    assert v == 3.0 and "excluded_unknown_filters:1" in flags  # lien 2 and multifamily excluded; exempt counted
    assert q("hmda_median_applicant_income")[0] == pytest.approx(47.5)  # median of 100 and -5; NA excluded
    assert q("hmda_owner_occupied_share")[0] == pytest.approx(200 / 3)
    assert q("hmda_purchase_originations", "metro", "99999")[0] == 4.0
    assert q("hmda_median_loan_amount", "metro", "99999")[0] == 305000.0
    assert one(con, "SELECT value FROM observations WHERE metric_code='hmda_applicant_age_distribution' AND geo_id='48001' AND category='35-44' AND period_label='2023'") == (2.0,)
    g, flags = one(con, "SELECT value, quality_flags FROM observations WHERE metric_code='hmda_purchase_origination_growth' AND geo_id='48001'")
    assert g == pytest.approx(50.0) and flags == ["first_published_calendar"]  # hmda_2023 is in configs/release_calendar.yaml
    # metro 2022 lacks member 48003: no metro row rather than a partial sum
    assert one(con, "SELECT count(*) FROM observations WHERE geo_type='metro' AND period_label='2022'") == (0,)
    # protected characteristics never reach outputs
    assert one(con, "SELECT count(*) FROM observations WHERE category ILIKE '%white%' OR category ILIKE '%female%' OR metric_code ILIKE '%race%' OR metric_code ILIKE '%sex%'") == (0,)


def test_hmda_rejects_rows_outside_request(tmp_path, mk):
    m = mk("hmda", "lar_2023_48001", LAR_HDR + "\n" + lar_row("48003") + "\n", {"kind": "hmda_lar_county", "year": 2023, "county": "48001"})
    with pytest.raises(ValueError, match="outside"):
        run_transform(tmp_path, lambda w: lar.transform([m], tmp_path, w, {}))


def test_fhfa_parent_metro_derived_from_its_divisions(tmp_path, mk):
    """Synthetic: FHFA publishes metro 19100 only as two divisions. The parent chains the owner-unit-weighted mean of
    the divisions' log changes, on FHFA's base (the weighted geometric mean of division levels); a parent missing a division, or published by FHFA itself, is not derived."""
    import math

    import duckdb

    from pipelines.common.observations import ObservationWriter, load_observations
    from pipelines.fhfa import divisions
    import csv
    import io
    div_titles = {"19124": "Dallas-Plano-Irving, TX", "23104": "Fort Worth-Arlington-Grapevine, TX", "99994": "Lonely, TX"}
    buf = io.StringIO()
    out_csv = csv.writer(buf, lineterminator="\n")
    for q in range(1, 5):
        for name, pid, v in (("Dallas-Plano-Irving, TX (MSAD)", "19124", 100 * 1.02 ** q),
                             ("Fort Worth-Arlington-Grapevine, TX (MSAD)", "23104", 200 * 1.01 ** q),
                             ("Austin-Round Rock-San Marcos, TX", "12420", 300)):
            out_csv.writerow(["traditional", "all-transactions", "quarterly", "MSA", name, pid, 2024, q, v, "", "", ""])
    out_csv.writerow(["traditional", "all-transactions", "quarterly", "MSA", "Lonely, TX (MSAD)", "99994", 2024, 1, 100, "", "", ""])
    csv_rows = buf.getvalue().splitlines()
    m = mk("fhfa_hpi", "hpi_master", HPI_HDR + "\n" + "\n".join(csv_rows) + "\n",
           {"kind": "fhfa_master", "release_lag_days": 63, "release_lag_evidence": "x"})
    collect: dict = {}
    w = ObservationWriter(tmp_path / "obs.tsv")
    summary = hpi.transform([m], tmp_path, w, {}, {"12420": "Austin-Round Rock-San Marcos, TX"}, div_titles, collect)
    w.close()
    con = duckdb.connect()
    load_observations(con, tmp_path / "obs.tsv")
    assert "metropolitan_division_for_parent" not in summary["excluded"]
    assert summary["metropolitan_division_rows"] == 9 and summary["metropolitan_divisions"] == 3  # published as metro_division
    assert con.execute("SELECT count(*) FROM observations WHERE geo_type = 'metro_division' AND geo_vintage = 'cbsa2023'").fetchone()[0] == 9
    assert set(collect["series"][("fhfa_hpi_at_nsa", "quarterly")]) == {"19124", "23104", "99994"}
    assert ("12420", "fhfa_hpi_at_nsa", "quarterly") in collect["published"]
    parents = {"19100": {"19124": {"48113"}, "23104": {"48439"}}, "88888": {"99994": {"48001"}, "99995": {"48003"}},
               "12420": {"12421": {"48453"}}}
    weights = {"19100": ({"19124": 0.75, "23104": 0.25}, "acs5_2019p"), "88888": ({"99994": 0.5, "99995": 0.5}, "acs5_2019p"),
               "12420": ({"12421": 1.0}, "acs5_2019p")}
    w2 = ObservationWriter(tmp_path / "derived.tsv")
    out = divisions.derive(collect["series"], parents, weights, collect["periods"], collect["lag"], collect["provenance"], w2,
                           collect["published"])
    w2.close()
    load_observations(con, tmp_path / "derived.tsv", append=True)
    assert out["not_derived"] == {"88888:fhfa_hpi_at_nsa:quarterly": "division_not_published"}
    assert "12420:fhfa_hpi_at_nsa:quarterly" not in out["derived"]  # published by FHFA: left alone
    d = out["derived"]["19100:fhfa_hpi_at_nsa:quarterly"]
    assert (d["from"], d["to"], d["weights_release"]) == ("2024Q1", "2024Q4", "acs5_2019p")
    vals = [v for (v,) in con.execute("SELECT value FROM observations WHERE geo_id='19100' ORDER BY period_end").fetchall()]
    step = 0.75 * math.log(1.02) + 0.25 * math.log(1.01)
    assert abs(vals[0] - 102 ** 0.75 * 202 ** 0.25) < 1e-5 and all(abs(math.log(b / a) - step) < 1e-7 for a, b in zip(vals, vals[1:]))  # values are rounded to 6 decimals
    t, flags, fa = one(con, "SELECT observation_type, quality_flags, first_available_from FROM observations WHERE geo_id='19100' AND period_label='2024Q4'")
    assert t == "derived" and {"derived_from_metropolitan_divisions", "division_weights:acs5_2019p", "revised_vintage_values"} <= set(flags)
    assert str(fa) == "2025-03-04"  # same first-publication lag as published series


def test_division_weights_use_the_earliest_acs5_release_covering_every_county():
    import duckdb

    from pipelines.fhfa import divisions
    con = duckdb.connect()
    con.execute("CREATE TABLE observations (geo_type VARCHAR, geo_id VARCHAR, release_id VARCHAR, product VARCHAR, metric_code VARCHAR, "
                "category VARCHAR, value DOUBLE)")
    for rel, data in (("acs5_2019p", {"48113": (100, 50.0), "48439": (100, 70.0)}), ("acs5_2024", {"48113": (300, 50.0), "48439": (100, 70.0)}),
                      ("acs5_2015", {"48113": (100, 50.0)})):  # 2015 lacks a county: not usable
        for g, (hh, rate) in data.items():
            con.execute("INSERT INTO observations VALUES ('county', ?, ?, 'acs5', 'acs_households', '', ?)", [g, rel, hh])
            con.execute("INSERT INTO observations VALUES ('county', ?, ?, 'acs5', 'acs_homeownership_rate', '', ?)", [g, rel, rate])
    share, rel = divisions.owner_unit_weights(con, {"19100": {"19124": {"48113"}, "23104": {"48439"}}})["19100"]
    assert rel == "acs5_2019p" and abs(share["19124"] - 50 / 120) < 1e-12 and abs(share["23104"] - 70 / 120) < 1e-12


def test_division_derivation_skip_reasons(tmp_path):
    """A parent is never derived from a partial or broken set: each reason is recorded."""
    from datetime import date, timedelta

    from pipelines.common.observations import ObservationWriter, Provenance
    from pipelines.fhfa import divisions

    periods = {(2024, q, "quarterly"): (date(2024, 3 * q - 2, 1), date(2024, 3 * q, 28), f"2024Q{q}") for q in range(1, 5)}
    series = {("fhfa_hpi_at_nsa", "quarterly"): {
        "a1": {(2024, 1): 100.0, (2024, 2): 101.0}, "a2": {(2024, 3): 100.0, (2024, 4): 101.0},  # no common quarter
        "b1": {(2024, 1): 100.0, (2024, 3): 102.0}, "b2": {(2024, 1): 100.0, (2024, 3): 103.0},  # common, never consecutive
        "c1": {(2024, 1): 100.0, (2024, 2): 101.0}}}
    parents = {"A": {"a1": set(), "a2": set()}, "B": {"b1": set(), "b2": set()}, "C": {"c1": set()}}
    weights = {"A": ({"a1": 0.5, "a2": 0.5}, "r"), "B": ({"b1": 0.5, "b2": 0.5}, "r")}
    w = ObservationWriter(tmp_path / "d.tsv")
    from backend.tests.conftest import make_manifest
    prov = Provenance.of([make_manifest(tmp_path, "fhfa_hpi", "hpi_master", "x")], "hpi_master", "fhfa_hpi")
    out = divisions.derive(series, parents, weights, periods, timedelta(days=63), prov, w)
    w.close()
    assert out["derived"] == {}
    assert out["not_derived"] == {"A:fhfa_hpi_at_nsa:quarterly": "no_common_period", "B:fhfa_hpi_at_nsa:quarterly": "no_common_run",
                                  "C:fhfa_hpi_at_nsa:quarterly": "no_acs5_weights"}
    assert divisions._step((2024, 4), "quarterly") == (2025, 1) and divisions._step((2024, 12), "monthly") == (2025, 1)


def test_division_summary_keys_carry_the_frequency(tmp_path):
    """Two frequencies of one metric are separate derivations; the build summary must not merge them."""
    from datetime import date, timedelta

    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import ObservationWriter, Provenance
    from pipelines.fhfa import divisions

    periods = {(2024, q, "quarterly"): (date(2024, 3 * q - 2, 1), date(2024, 3 * q, 28), f"2024Q{q}") for q in (1, 2)}
    periods |= {(2024, m, "monthly"): (date(2024, m, 1), date(2024, m, 28), f"2024-{m:02d}") for m in (1, 2)}
    s = {"d1": {(2024, 1): 100.0, (2024, 2): 101.0}, "d2": {(2024, 1): 100.0, (2024, 2): 102.0}}
    series = {("fhfa_hpi_po_sa", "quarterly"): s, ("fhfa_hpi_po_sa", "monthly"): s,
              ("fhfa_hpi_at_nsa", "quarterly"): {"d1": {(2024, 1): 100.0}}}  # d2 missing: not derived
    prov = Provenance.of([make_manifest(tmp_path, "fhfa_hpi", "hpi_master", "x")], "hpi_master", "fhfa_hpi")
    w = ObservationWriter(tmp_path / "d.tsv")
    out = divisions.derive(series, {"P": {"d1": set(), "d2": set()}}, {"P": ({"d1": 0.5, "d2": 0.5}, "r")}, periods,
                           timedelta(days=63), prov, w)
    w.close()
    assert set(out["derived"]) == {"P:fhfa_hpi_po_sa:quarterly", "P:fhfa_hpi_po_sa:monthly"}
    assert out["not_derived"] == {"P:fhfa_hpi_at_nsa:quarterly": "division_not_published"}
