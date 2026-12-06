"""Tests for school district intelligence: NCES CCD, EDGE GRF, SDRP comparability, flags, housing premium and API."""
import csv
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.intelligence.school_districts import (
    Unavailable,
    compare_enrollment_and_migration,
    district_change,
    districts_in_market,
    evaluate_institutional_flag,
    investigate_housing_premium,
)
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance
from pipelines.intelligence.school_districts import (
    build_boundary_comparability,
    export_school_district_artifacts,
    parse_ccd_membership_csv,
    parse_edge_grf_county,
    parse_urban_enrollment_json,
)


def test_edge_grf_county_and_metro_rollup(tmp_path):
    grf_csv = tmp_path / "GRF23_county.csv"
    with open(grf_csv, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["LEAID", "NAME_LEA23", "STATEFP", "COUNTYFP", "NAME_COUNTY23", "LANDAREA"])
        wr.writeheader()
        # District 4800001 spans Travis (48453) and Williamson (48491) -> both in Austin metro 12420
        wr.writerow({"LEAID": "4800001", "NAME_LEA23": "Round Rock ISD", "STATEFP": "48", "COUNTYFP": "453", "NAME_COUNTY23": "Travis County", "LANDAREA": "20.0"})
        wr.writerow({"LEAID": "4800001", "NAME_LEA23": "Round Rock ISD", "STATEFP": "48", "COUNTYFP": "491", "NAME_COUNTY23": "Williamson County", "LANDAREA": "80.0"})
        wr.writerow({"LEAID": "4800002", "NAME_LEA23": "Austin ISD", "STATEFP": "48", "COUNTYFP": "453", "NAME_COUNTY23": "Travis County", "LANDAREA": "200.0"})

    metro_members = {"12420": {"48453", "48491"}}
    links = parse_edge_grf_county(grf_csv, "sd2023", metro_members=metro_members, metro_titles={"12420": "Austin-Round Rock-San Marcos, TX"})

    travis = districts_in_market("county", "48453", "sd2023", links)
    assert len(travis) == 2
    rr_travis = next(d for d in travis if d["geo_id"] == "4800001")
    assert rr_travis["district_land_share"] == pytest.approx(0.2)

    austin_metro = districts_in_market("metro", "12420", "sd2023", links)
    assert len(austin_metro) == 2  # No double counting of Round Rock ISD!
    rr_metro = next(d for d in austin_metro if d["geo_id"] == "4800001")
    assert rr_metro["district_land_share"] == pytest.approx(1.0)


def test_boundary_comparability_and_district_change():
    v19 = [
        {"LEAID": "4800001", "NAME_LEA19": "District A", "LANDAREA": "100.0"},
        {"LEAID": "4800002", "NAME_LEA19": "District B", "LANDAREA": "100.0"},
        {"LEAID": "4800003", "NAME_LEA19": "District C", "LANDAREA": "100.0"},
    ]
    v24 = [
        {"LEAID": "4800001", "NAME_LEA24": "District A", "LANDAREA": "100.4"},  # 0.4% -> comparable
        {"LEAID": "4800002", "NAME_LEA24": "District B", "LANDAREA": "115.0"},  # 15% -> boundary_changed
        {"LEAID": "4800004", "NAME_LEA24": "District D", "LANDAREA": "50.0"},   # created
    ]
    comp = build_boundary_comparability("sd2019", v19, "sd2024", v24, area_change_threshold_pct=1.0)
    by_id = {c.geo_id: c for c in comp}
    assert by_id["4800001"].comparable is True and by_id["4800001"].status == "minor_adjustment"
    assert by_id["4800002"].comparable is False and by_id["4800002"].status == "boundary_changed"
    assert by_id["4800003"].comparable is False and by_id["4800003"].status == "retired"
    assert by_id["4800004"].comparable is False and by_id["4800004"].status == "created"

    obs = [
        {"geo_id": "4800001", "geo_vintage": "sd2019", "metric_code": "acs_moved_past_year_rate", "product": "acs5", "period_end": date(2019, 12, 31), "value": 12.0, "moe": 1.0},
        {"geo_id": "4800001", "geo_vintage": "sd2024", "metric_code": "acs_moved_past_year_rate", "product": "acs5", "period_end": date(2024, 12, 31), "value": 16.0, "moe": 1.2},
        {"geo_id": "4800002", "geo_vintage": "sd2019", "metric_code": "acs_moved_past_year_rate", "product": "acs5", "period_end": date(2019, 12, 31), "value": 10.0, "moe": 1.0},
        {"geo_id": "4800002", "geo_vintage": "sd2024", "metric_code": "acs_moved_past_year_rate", "product": "acs5", "period_end": date(2024, 12, 31), "value": 18.0, "moe": 1.0},
    ]
    ok = district_change(obs, "4800001", "acs_moved_past_year_rate", "sd2019", "sd2024", comp)
    assert ok.status == "available" and ok.change == 4.0 and ok.significant_90 is True
    blocked = district_change(obs, "4800002", "acs_moved_past_year_rate", "sd2019", "sd2024", comp)
    assert isinstance(blocked, Unavailable) and "exceeds" in blocked.reason


def test_nces_ccd_membership_parser_and_suppression(tmp_path):
    ccd_csv = tmp_path / "ccd_lea_052_2324.csv"
    with open(ccd_csv, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["SCHOOL_YEAR", "LEAID", "GRADE", "RACE_ETHNICITY", "SEX", "STUDENT_COUNT", "TOTAL_INDICATOR"])
        wr.writeheader()
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800001", "GRADE": "PK", "RACE_ETHNICITY": "Not Specified", "SEX": "Not Specified", "STUDENT_COUNT": "1000", "TOTAL_INDICATOR": "Derived - Subtotal by Grade"})
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800001", "GRADE": "07", "RACE_ETHNICITY": "Not Specified", "SEX": "Not Specified", "STUDENT_COUNT": "2000", "TOTAL_INDICATOR": "Derived - Subtotal by Grade"})
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800001", "GRADE": "10", "RACE_ETHNICITY": "Not Specified", "SEX": "Not Specified", "STUDENT_COUNT": "3000", "TOTAL_INDICATOR": "Derived - Subtotal by Grade"})
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800001", "GRADE": "TOTAL", "RACE_ETHNICITY": "Not Specified", "SEX": "Not Specified", "STUDENT_COUNT": "6000", "TOTAL_INDICATOR": "Education Unit Total"})
        # Suppressed district (-1)
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800009", "GRADE": "TOTAL", "RACE_ETHNICITY": "Not Specified", "SEX": "Not Specified", "STUDENT_COUNT": "-1", "TOTAL_INDICATOR": "Education Unit Total"})

    recs = parse_ccd_membership_csv(ccd_csv)
    by_id = {r.geo_id: r for r in recs}
    assert by_id["4800001"].total_enrollment == 6000
    assert (by_id["4800001"].pk_5_enrollment, by_id["4800001"].grades_6_8_enrollment, by_id["4800001"].grades_9_12_enrollment) == (1000, 2000, 3000)
    assert by_id["4800009"].total_enrollment is None and by_id["4800009"].missing_reason == "suppressed_by_source"

    urban = parse_urban_enrollment_json({"results": [{"leaid": 4800001, "year": 2022, "grade": 99, "race": 99, "sex": 99, "enrollment": 5800}]})
    assert urban[0].total_enrollment == 5800 and urban[0].school_year == "2022-2023"

    cmp = compare_enrollment_and_migration(urban + [by_id["4800001"]], {"acs_moved_past_year_rate": {"value": 15.0}})
    assert cmp["nces_enrollment"]["cumulative_change"]["change"] == 200
    assert "distinct universes" in cmp["universe_warning"]


def test_institutional_population_flag_10pct_threshold():
    # Military-base district (e.g. >10% armed forces)
    mil = evaluate_institutional_flag("4826520", armed_forces=600, pop_16_plus=1200, group_quarters=200, total_pop=1800,
                                    armed_forces_moe=50, pop_16_moe=80, group_quarters_moe=30, total_pop_moe=100)
    assert mil.flagged is True
    assert mil.armed_forces_share_pct == pytest.approx(50.0)
    assert mil.group_quarters_share_pct == pytest.approx(11.11, abs=0.05)
    assert len(mil.reasons) == 2

    normal = evaluate_institutional_flag("4800001", armed_forces=10, pop_16_plus=5000, group_quarters=50, total_pop=7000)
    assert normal.flagged is False and normal.reasons == []


def test_housing_premium_regression_wls_exclusions_and_guardrails():
    rng = np.random.default_rng(99)
    rows = []
    # Construct 3 markets x 12 districts each with known within-market relationship:
    # log(HV) = mkt_fe + 0.85 * log(Income) + 0.004 * homeownership - 0.01 * vacancy + eps
    for m_idx, mkt in enumerate(("12420", "19100", "26420")):
        mkt_fe = 1.6 + 0.15 * m_idx
        for d_idx in range(12):
            inc = 55000 + 8000 * d_idx + rng.normal(0, 2000)
            own = 50.0 + 2.5 * d_idx
            vac = 4.0 + 0.3 * (d_idx % 4)
            kids = 25.0 + 0.8 * d_idx
            log_hv = mkt_fe + 0.85 * np.log(inc) + 0.004 * own - 0.01 * vac + rng.normal(0, 0.04)
            hv = float(np.exp(log_hv))
            rows.append({
                "geo_id": f"48{m_idx:02d}{d_idx:03d}",
                "geo_type": "school_district_unified",
                "district_name": f"District {m_idx}-{d_idx}",
                "market_id": mkt,
                "median_home_value": hv,
                "median_home_value_moe": hv * 0.05,  # ~3% CV (reliable)
                "median_household_income": inc,
                "homeownership_rate": own,
                "vacancy_rate": vac,
                "households_with_children_share": kids,
                "institutional_flagged": False,
            })

    # Add districts that MUST be excluded & counted: censored top-code, CV > 30%, and institutional >= 10%
    rows.append({"geo_id": "4899001", "market_id": "12420", "median_home_value": 2000001, "home_value_censored": True,
                 "median_home_value_moe": 10000, "median_household_income": 250001, "homeownership_rate": 80, "vacancy_rate": 2})
    rows.append({"geo_id": "4899002", "market_id": "12420", "median_home_value": 300000,
                 "median_home_value_moe": 200000, "median_household_income": 70000, "homeownership_rate": 60, "vacancy_rate": 5})  # CV > 30%
    rows.append({"geo_id": "4899003", "market_id": "12420", "median_home_value": 280000,
                 "median_home_value_moe": 15000, "median_household_income": 65000, "homeownership_rate": 30, "vacancy_rate": 6,
                 "institutional_flagged": True})

    res = investigate_housing_premium(rows, market_col="market_id", include_institutional=False)
    assert res["status"] == "completed_descriptive_only"
    assert res["school_performance_deferred"] is True
    assert res["causal_premium_not_identified"] is True
    assert res["protected_characteristics_excluded"] is True
    assert res["usable_districts"] == 36
    assert res["markets_count"] == 3
    assert res["excluded_counts"]["censored_home_value"] == 1
    assert res["excluded_counts"]["unreliable_home_value_cv30"] == 1
    assert res["excluded_counts"]["institutional_flagged"] == 1
    assert res["wls_within_r2"] > 0.85
    inc_coef = next(c["coef"] for c in res["wls_coefficients"] if c["feature"] == "log_median_household_income")
    assert inc_coef == pytest.approx(0.85, abs=0.2)


def _sd_fixture(w):
    data_dir = w.path.parents[3]
    m19 = make_manifest(data_dir, "acs", "acs5_2019", "a19", published_at=date(2020, 12, 10))
    m24 = make_manifest(data_dir, "acs", "acs5_2024", "a24", published_at=date(2026, 1, 29))
    p19 = Provenance.of([m19], "acs5_2019", "acs5")
    p24 = Provenance.of([m24], "acs5_2024", "acs5")

    districts = [
        ("4800001", "sd2019", "sd2024", 12.0, 18.0, 420000, 95000, 68.0, 4.0, 34.0, 0.5, 0.8),
        ("4800002", "sd2019", "sd2024", 10.0, 16.0, 310000, 72000, 58.0, 6.0, 29.0, 0.3, 0.6),
        ("4800003", "sd2019", "sd2024", 9.0, 11.0, 260000, 61000, 54.0, 7.0, 26.0, 0.4, 0.9),
        ("4800004", "sd2019", "sd2024", 11.0, 14.0, 360000, 82000, 63.0, 5.0, 31.0, 0.2, 0.5),
        ("4800005", "sd2019", "sd2024", 8.5, 10.5, 290000, 68000, 56.0, 6.5, 28.0, 0.6, 0.7),
        ("4800006", "sd2019", "sd2024", 13.0, 17.5, 470000, 105000, 72.0, 3.5, 36.0, 0.3, 0.4),
        ("4800007", "sd2019", "sd2024", 10.5, 12.0, 240000, 57000, 51.0, 7.5, 25.0, 0.7, 1.1),
        ("4826520", "sd2019", "sd2024", 55.0, 58.7, 210000, 58000, 18.0, 8.0, 40.0, 42.0, 15.0),  # Military base ISD >= 10%
    ]
    for gid, v19, v24, m19_val, m24_val, hv, inc, own, vac, kids, af_s, gq_s in districts:
        w.add(p19, geo_type="school_district_unified", geo_id=gid, geo_vintage=v19, metric_code="acs_moved_from_different_state_rate",
              period_start=date(2015, 1, 1), period_end=date(2019, 12, 31), period_label="2015-2019", value=m19_val, moe=1.5, unit="percent", observation_type="derived")
        for mc, val, moe, unit in (
            ("acs_moved_from_different_state_rate", m24_val, 1.5, "percent"),
            ("acs_median_home_value", hv, 12000, "USD"),
            ("acs_median_household_income", inc, 4000, "USD"),
            ("acs_homeownership_rate", own, 2.0, "percent"),
            ("acs_vacancy_rate", vac, 1.0, "percent"),
            ("acs_households_with_children_share", kids, 2.0, "percent"),
            ("acs_armed_forces_share", af_s, 0.5, "percent"),
            ("acs_group_quarters_share", gq_s, 0.5, "percent"),
        ):
            w.add(p24, geo_type="school_district_unified", geo_id=gid, geo_vintage=v24, metric_code=mc,
                  period_start=date(2020, 1, 1), period_end=date(2024, 12, 31), period_label="2020-2024",
                  value=val, moe=moe, unit=unit, observation_type="derived")


def test_school_district_api_end_to_end(tmp_path):
    sid = build_fixture(tmp_path, _sd_fixture)
    out = tmp_path / "processed" / sid / "v1"

    grf = tmp_path / "grf.csv"
    with open(grf, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["LEAID", "NAME_LEA24", "STATEFP", "COUNTYFP", "LANDAREA"])
        wr.writeheader()
        for gid, nm in (
            ("4800001", "District One"), ("4800002", "District Two"), ("4800003", "District Three"),
            ("4800004", "District Four"), ("4800005", "District Five"), ("4800006", "District Six"),
            ("4800007", "District Seven"), ("4826520", "Lackland ISD"),
        ):
            wr.writerow({"LEAID": gid, "NAME_LEA24": nm, "STATEFP": "48", "COUNTYFP": "453", "LANDAREA": "50.0"})

    links = parse_edge_grf_county(grf, "sd2024", metro_members={"12420": {"48453", "48491"}})
    comp = build_boundary_comparability(
        "sd2019",
        [{"LEAID": "4800001", "LANDAREA": "50.0"}, {"LEAID": "4800002", "LANDAREA": "50.0"}],
        "sd2024",
        [{"LEAID": "4800001", "LANDAREA": "50.0"}, {"LEAID": "4800002", "LANDAREA": "70.0"}],
    )
    ccd = tmp_path / "ccd.csv"
    with open(ccd, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["SCHOOL_YEAR", "LEAID", "GRADE", "STUDENT_COUNT", "TOTAL_INDICATOR"])
        wr.writeheader()
        wr.writerow({"SCHOOL_YEAR": "2022-2023", "LEAID": "4800001", "GRADE": "TOTAL", "STUDENT_COUNT": "4000", "TOTAL_INDICATOR": "Education Unit Total"})
        wr.writerow({"SCHOOL_YEAR": "2023-2024", "LEAID": "4800001", "GRADE": "TOTAL", "STUDENT_COUNT": "4200", "TOTAL_INDICATOR": "Education Unit Total"})
    enr = parse_ccd_membership_csv(ccd)
    export_school_district_artifacts(out, links, comp, enr)

    client = TestClient(create_app(tmp_path))

    st = client.get("/api/v1/intelligence/school-districts/status").json()["data"]
    assert st["school_performance_deferred"] is True
    assert st["ingested_auxiliary_tables"] == {"crosswalk": True, "comparability": True, "enrollment": True}

    mkt = client.get("/api/v1/intelligence/school-districts/in-market", params={"geo_type": "metro", "geo_id": "12420"}).json()["data"]
    assert len(mkt["districts"]) == 8

    rnk = client.get("/api/v1/intelligence/school-districts/rankings", params={"state": "48"}).json()["data"]
    assert rnk["flagged_institutional_count"] == 1
    assert rnk["rows"][0]["geo_id"] == "4826520" and rnk["rows"][0]["institutional_flag"]["flagged"] is True

    rnk_excl = client.get("/api/v1/intelligence/school-districts/rankings", params={"state": "48", "exclude_institutional": True}).json()["data"]
    assert all(r["geo_id"] != "4826520" for r in rnk_excl["rows"])

    det1 = client.get("/api/v1/intelligence/school-districts/school_district_unified/4800001/detail",
                      params={"from_vintage": "sd2019", "to_vintage": "sd2024", "change_metric": "acs_moved_from_different_state_rate"}).json()["data"]
    assert det1["cross_vintage_change"]["status"] == "available" and det1["cross_vintage_change"]["change"] == 6.0
    assert det1["enrollment_vs_migration"]["nces_enrollment"]["cumulative_change"]["growth_pct"] == 5.0

    det2 = client.get("/api/v1/intelligence/school-districts/school_district_unified/4800002/detail",
                      params={"from_vintage": "sd2019", "to_vintage": "sd2024", "change_metric": "acs_moved_from_different_state_rate"}).json()["data"]
    assert det2["cross_vintage_change"]["status"] == "unavailable"

    # The home-value differential analysis is outside the approved spec (steering risk): the route refuses, whatever the
    # parameters. investigate_housing_premium itself stays unit-tested above for a future owner and legal decision.
    prem = client.get("/api/v1/intelligence/school-districts/premium-analysis", params={"market_type": "metro", "market_id": "12420"})
    assert prem.status_code == 403 and prem.json()["error"]["code"] == "out_of_approved_scope"


def test_flag_is_unknown_without_inputs_and_detail_respects_as_of(tmp_path):
    from backend.app.api.school_districts import _flag_for_geo
    f = _flag_for_geo("4800009", {})
    assert f["flagged"] is None and f["reasons"] == ["inputs_unavailable"]  # never reported as "not flagged"
    build_fixture(tmp_path, _sd_fixture)
    client = TestClient(create_app(tmp_path))
    url = "/api/v1/intelligence/school-districts/school_district_unified/4800001/detail"
    assert client.get(url).status_code == 200
    r = client.get(url, params={"as_of": "2000-01-01"})  # nothing was available then
    assert r.status_code == 404 and r.json()["error"]["code"] == "geography_not_found"


def test_nces_sources_are_not_fetched_until_approved_and_the_build_hook_uses_them(tmp_path):
    import yaml

    from pipelines import build as build_mod
    from pipelines.common.catalog import catalog_specs
    from pipelines.common.snapshot import promote_snapshot
    live = [s for s in catalog_specs() if s.source_id == "school_districts"]
    assert live == []  # configs/catalog.yaml: approved: false (0004 P2 D1)
    cat = tmp_path / "catalog.yaml"
    cat.write_text(yaml.safe_dump({"school_districts": {"approved": True, "releases": [
        {"release_id": "grf_county_2024", "kind": "edge_grf_county", "vintage": "sd2024", "url": "https://example.test/grf.csv"}]}}))
    (spec,) = catalog_specs(cat)
    assert spec.attributes["kind"] == "nces_edge_grf_county" and spec.attributes["vintage"] == "sd2024"

    data = tmp_path / "data"
    grf = "LEAID,NAME_LEA24,STATEFP,COUNTYFP,LANDAREA\n4808940,Austin ISD,48,453,100.0\n4800002,Other ISD,48,491,50.0\n"
    m = make_manifest(data, "school_districts", "grf_county_2024", grf, {"kind": "nces_edge_grf_county", "vintage": "sd2024"})
    sid = promote_snapshot([m], data)
    out = build_mod.build(sid, data)
    assert (out / "school_district_crosswalk.parquet").is_file()
    assert json.loads((out / "build.json").read_text())["transforms"]["school_districts"]
    r = TestClient(create_app(data)).get("/api/v1/intelligence/school-districts/in-market", params={"geo_type": "county", "geo_id": "48453"})
    assert r.status_code == 200 and [d["geo_id"] for d in r.json()["data"]["districts"]] == ["4808940"]
