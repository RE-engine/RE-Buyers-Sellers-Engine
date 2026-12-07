"""ACS transform on synthetic summary-file fixtures."""
import pytest

from backend.tests.conftest import one, run_transform
from pipelines.census import acs

GEOS_HDR = "FILEID|STUSAB|SUMLEVEL|COMPONENT|MEMI|NAME|GEO_ID"
SHELLS_HDR = "Table ID|Line|Indent|Unique ID|Label|Title|Universe|Type"
SHELLS = {
    "B11001": [(1, 0, "Total:")], "B25001": [(1, 0, "Total")],
    "B25003": [(1, 0, "Total:"), (2, 1, "Owner occupied"), (3, 1, "Renter occupied")],
    "B19013": [(1, 0, "Median household income in the past 12 months (in {year} inflation-adjusted dollars)")],
    "B25077": [(1, 0, "Median value (dollars)")],
}
GEOS = [("010", "00", "", "United States", "0100000US"), ("040", "00", "", "Texas", "0400000US48"),
        ("040", "01", "", "Texas -- Urban", "0400001US48"), ("050", "00", "", "Travis County, Texas", "0500000US48453"),
        ("050", "00", "", "Legacy County", "0500000US09003"), ("050", "00", "", "Planning Region", "0500000US09110"),
        ("310", "00", "", "Austin-Round Rock-San Marcos, TX Metro Area", "310M700US12420"),
        ("310", "00", "", "Aberdeen, SD Micro Area", "310M700US10100"),
        ("970", "00", "", "Austin Independent School District, Texas", "9700000US4808940")]


def release(mk, rel, product, year, values: dict, shells_override=None, cbsa="cbsa2023", with_shells=True):
    """values: table -> {geo_id: [(est, moe), ...]} in line order."""
    attrs = {"release": rel, "product": product, "end_year": year, "cbsa_vintage": cbsa, "prototype": False, "column_style": "prefix"}
    ms = []
    for t, rows in values.items():
        n = len(next(iter(rows.values())))
        hdr = "GEO_ID|" + "|".join(f"{t}_E{i:03d}|{t}_M{i:03d}" for i in range(1, n + 1))
        body = "\n".join(g + "|" + "|".join(f"{e}|{m}" for e, m in cells) for g, cells in rows.items())
        ms.append(mk("acs", f"{rel}_{t.lower()}", f"{hdr}\n{body}\n", {**attrs, "kind": "acs_table", "table": t}, suffix=".dat"))
    geos = GEOS_HDR + "\n" + "\n".join(f"ACSSF|US|{s}|{c}|{memi}|{name}|{g}" for s, c, memi, name, g in GEOS) + "\n"
    ms.append(mk("acs", f"{rel}_geos", geos, {**attrs, "kind": "acs_geos"}, suffix=".txt"))
    if with_shells:
        sh = dict(SHELLS, **(shells_override or {}))
        lines = [SHELLS_HDR] + [f"{t}|{ln}.0|{ind}|{t}_{ln:03d}|{lab.replace('{year}', str(year))}|T|U|int" for t, rows in sh.items() for ln, ind, lab in rows]
        ms.append(mk("acs", f"{rel}_shells", "\n".join(lines) + "\n", {**attrs, "kind": "acs_shells"}, suffix=".txt"))
    return ms


def base_values(hh=100, hu=100):
    return {
        "B11001": {"0500000US48453": [(hh, 5)], "310M700US12420": [(hh * 3, 9)], "310M700US10100": [(7, 1)],
                   "0400000US48": [(hh * 10, 20)], "0400001US48": [(999, 1)], "9700000US4808940": [(50, 4)]},
        "B25001": {"0500000US48453": [(hu, 5)], "310M700US12420": [(hu * 3, 9)], "0400000US48": [(hu * 10, 20)]},
        "B25003": {"0500000US48453": [(1000, 50), (600, 40), (400, 30)]},
        "B19013": {"0500000US48453": [(75000, 1000)], "0400000US48": [("-666666666", "-222222222")]},
        "B25077": {"0500000US48453": [(300000, 5000)], "0400000US48": [(2000001, "-555555555")]},
    }


def test_rates_moe_special_values_and_types(tmp_path, mk):
    ms = release(mk, "acs1_2024", "acs1", 2024, base_values())
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    v, moe = one(con, "SELECT value, moe FROM observations WHERE metric_code='acs_homeownership_rate' AND geo_id='48453'")
    assert v == pytest.approx(60.0) and moe == pytest.approx(100 * (40**2 - 0.36 * 50**2) ** 0.5 / 1000)
    v, moe = one(con, "SELECT value, moe FROM observations WHERE metric_code='acs_price_to_income' AND geo_id='48453'")
    assert v == pytest.approx(4.0) and moe == pytest.approx((5000**2 + 16 * 1000**2) ** 0.5 / 75000)
    # derived rates and ratios are graded from their propagated MOE, like survey estimates (CV about 2.7% and 1.3%)
    for metric in ("acs_homeownership_rate", "acs_price_to_income"):
        flags = one(con, f"SELECT quality_flags FROM observations WHERE metric_code='{metric}' AND geo_id='48453'")[0]
        assert "cv:reliable" in flags, (metric, flags)
    # special estimate codes become null with the source reason, never zero
    assert one(con, "SELECT value, missing_reason FROM observations WHERE metric_code='acs_median_household_income' AND geo_type='state'") == (None, "not_computable")
    # top-coded median is flagged and blocks the ratio of medians
    v, flags = one(con, "SELECT value, quality_flags FROM observations WHERE metric_code='acs_median_home_value' AND geo_type='state'")
    assert v == 2000001 and "top_coded" in flags and "moe_controlled" in flags
    assert one(con, "SELECT missing_reason FROM observations WHERE metric_code='acs_price_to_income' AND geo_type='state'") == ("not_computable",)
    # types: state component rows dropped, micro excluded, school district typed
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='acs_households' AND geo_type='state'") == (1,)
    assert one(con, "SELECT count(*) FROM observations WHERE geo_id='10100'") == (0,)
    assert one(con, "SELECT geo_type, geo_vintage FROM observations WHERE geo_id='4808940'") == ("school_district_unified", "sd2024")
    assert one(con, "SELECT geo_vintage FROM observations WHERE geo_type='metro' AND metric_code='acs_households'") == ("cbsa2023",)
    # survey MOE and universe metadata survive the transform
    assert one(con, "SELECT unit, moe, observation_type FROM observations WHERE metric_code='acs_households' AND geo_id='48453'") == ("households", 5.0, "survey")


def test_growth_only_between_comparable_releases(tmp_path, mk):
    ms = (release(mk, "acs1_2023", "acs1", 2023, base_values(100, 100))
          + release(mk, "acs1_2024", "acs1", 2024, base_values(103, 101))
          + release(mk, "acs1_2021", "acs1", 2021, base_values(90, 90), cbsa="cbsa2020")
          + release(mk, "acs5_2023", "acs5", 2023, base_values(80, 80))
          + release(mk, "acs5_2024", "acs5", 2024, base_values(81, 81)))
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    v, label = one(con, "SELECT value, period_label FROM observations WHERE metric_code='household_growth_rate' AND geo_type='county' AND release_id='acs1_2023..acs1_2024'")
    assert v == pytest.approx(3.0) and label == "2023->2024"
    assert one(con, "SELECT value FROM observations WHERE metric_code='demand_pressure' AND geo_type='county' AND release_id='acs1_2023..acs1_2024'")[0] == pytest.approx(2.0)
    # 2021 -> 2023 is not consecutive; overlapping 5-year windows are never compared
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='household_growth_rate' AND release_id LIKE '%2021%'") == (0,)
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='household_growth_rate' AND product='acs5'") == (0,)
    # acs1 and acs5 observations of the same year never share a key
    assert one(con, "SELECT count(DISTINCT release_id) FROM observations WHERE metric_code='acs_households' AND geo_id='48453' AND period_end='2024-12-31'") == (2,)


def test_metro_growth_requires_same_delineation(tmp_path, mk):
    ms = release(mk, "acs1_2022", "acs1", 2022, base_values(100, 100), cbsa="cbsa2020") + release(mk, "acs1_2023", "acs1", 2023, base_values(110, 100))
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='household_growth_rate' AND geo_type='metro'") == (0,)
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='household_growth_rate' AND geo_type='county'") == (1,)


def test_renumbered_county_breaks_series(tmp_path, mk):
    a = base_values(100, 100)
    a["B11001"]["0500000US09003"], a["B25001"]["0500000US09003"] = [(500, 5)], [(500, 5)]
    b = base_values(101, 100)
    b["B11001"]["0500000US09110"], b["B25001"]["0500000US09110"] = [(400, 5)], [(400, 5)]
    ms = release(mk, "acs1_2021", "acs1", 2021, a, cbsa="cbsa2020") + release(mk, "acs1_2022", "acs1", 2022, b, cbsa="cbsa2020")
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT count(*) FROM observations WHERE metric_code='household_growth_rate' AND geo_id IN ('09003','09110')") == (0,)


def test_label_mismatch_blocks_metric(tmp_path, mk):
    ms = release(mk, "acs1_2024", "acs1", 2024, base_values(), shells_override={"B25003": [(1, 0, "Total:"), (2, 1, "Renter occupied"), (3, 1, "Owner occupied")]})
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    v, reason, flags = one(con, "SELECT value, missing_reason, quality_flags FROM observations WHERE metric_code='acs_homeownership_rate' AND geo_id='48453'")
    assert v is None and reason == "schema_drift" and "label_mismatch" in flags
    assert one(con, "SELECT value FROM observations WHERE metric_code='acs_households' AND geo_id='48453'") == (100.0,)


def test_missing_shells_flagged(tmp_path, mk):
    ms = release(mk, "acs1_2019p", "acs1", 2019, base_values(), with_shells=False, cbsa="unverified_2019")
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    assert "labels_unverified" in one(con, "SELECT quality_flags FROM observations WHERE metric_code='acs_households' AND geo_id='48453'")[0]


def test_decode_rules():
    assert acs.decode("-999999999", "-222222222").reason == "suppressed_by_source"
    c = acs.decode("1200", "-555555555")
    assert c.est == 1200 and c.moe == 0 and "moe_controlled" in c.flags
    c = acs.decode("1200", "-222222222")
    assert c.est == 1200 and c.moe is None and c.flags == ("moe_unavailable:not_computable",)
    assert acs.decode("", "").reason == "not_published"
    assert acs.decode("0", "11").est == 0.0  # true zero stays a value


def test_decode_marks_unparseable_cells_as_schema_drift():
    assert acs.decode("12a", "5").reason == "schema_drift"
    c = acs.decode("12", "n/a")
    assert c.est == 12 and c.moe is None and c.flags == ("moe_unavailable:schema_drift",)
    assert acs.decode("(X)", "(X)").reason == "not_published"


@pytest.mark.parametrize("row,needle", [
    ("0500000US48453|1|2|3", "malformed row"),  # a column short: never silently shifted
    ("0500000US48453|100|5\n0500000US48453|101|5", "duplicate GEO_ID"),
])
def test_malformed_or_duplicate_rows_fail_the_release(tmp_path, mk, row, needle):
    ms = release(mk, "acs1_2024", "acs1", 2024, {"B11001": {"0500000US48453": [(100, 5)]}})
    t = next(m for m in ms if m.attributes.get("table") == "B11001")
    (tmp_path / t.artifact_path).write_text(f"GEO_ID|B11001_E001|B11001_M001\n{row}\n")
    with pytest.raises(ValueError, match=needle):
        run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))


def test_rate_and_ratio_inputs_that_cannot_give_a_value(tmp_path, mk):
    v = base_values()
    v["B25003"] = {"0500000US48453": [(0, 5), (0, 5), (0, 5)], "0400000US48": [(100, 5), ("-666666666", "-222222222"), (40, 3)]}
    v["B19013"]["0500000US48453"] = [(0, 1)]
    ms = release(mk, "acs1_2024", "acs1", 2024, v)
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    q = "SELECT value, missing_reason FROM observations WHERE metric_code=? AND geo_id=?"
    assert one(con, q, "acs_homeownership_rate", "48453") == (None, "zero_denominator")
    assert one(con, q, "acs_homeownership_rate", "48") == (None, "not_computable")  # the input's own reason carries over
    assert one(con, q, "acs_price_to_income", "48453") == (None, "zero_denominator")


def test_release_without_geography_list_is_skipped(tmp_path, mk):
    ms = [m for m in release(mk, "acs1_2024", "acs1", 2024, base_values()) if m.attributes["kind"] != "acs_geos"]
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT count(*) FROM observations") == (0,)


def test_home_value_codes_from_2025_and_unknown_codes_block_the_ratio(tmp_path, mk):
    assert acs.censoring("B25077", 3000001) == acs.censoring("B25077", 2000001) == "top_coded"
    assert acs.censoring("B25077", 2894800) is None  # real values above the old top code exist from 2025
    assert acs.censoring("B25077", 4000001) == "unrecognized_censoring_code"  # off the $100 grid: a code, never a value
    assert acs.censoring("B19013", 180402) is None  # income medians are not rounded, so no grid check
    v = base_values()
    v["B25077"] = {"0500000US48453": [(3000001, "-222222222")], "0400000US48": [(4000001, "-222222222")]}
    v["B19013"]["0400000US48"] = [(70000, 500)]
    ms = release(mk, "acs1_2025", "acs1", 2025, v)
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    q = "SELECT quality_flags FROM observations WHERE metric_code='acs_median_home_value' AND geo_id=?"
    assert "top_coded" in one(con, q, "48453")[0] and "unrecognized_censoring_code" in one(con, q, "48")[0]
    for g in ("48453", "48"):
        assert one(con, "SELECT value, quality_flags FROM observations WHERE metric_code='acs_price_to_income' AND geo_id=?", g) == (None, ["censored_input"])


def test_rent_and_tax_medians_flag_cap_codes_and_unknown_open_intervals(tmp_path, mk):
    # Codes read from the held 2021-2025 summary files: rent 3,501/99, taxes 10,001/199 (MOE -333333333 on each).
    assert acs.censoring("B25064", 3501) == acs.censoring("B25103", 10001) == "top_coded"
    assert acs.censoring("B25064", 99) == acs.censoring("B25103", 199) == "bottom_coded"
    assert acs.censoring("B25064", 3476) is None and acs.censoring("B25103", 9999) is None  # real values below the caps
    assert acs.censoring("B25064", 4001, open_interval=True) == "unrecognized_censoring_code"  # a future cap change
    assert acs.censoring("B25077", 3000001, open_interval=True) == "top_coded"
    assert acs.decode("3501", "-333333333").open_interval and not acs.decode("3501", "-222222222").open_interval
    v = base_values()
    v["B25064"] = {"0500000US48453": [(1500, 40)], "0400000US48": [(3501, "-333333333")], "310M700US12420": [(4001, "-333333333")]}
    v["B25103"] = {"0500000US48453": [(6200, 300)], "0400000US48": [(199, "-333333333")]}
    shells = {"B25064": [(1, 0, "Median gross rent")], "B25103": [(1, 1, "Total:")]}
    ms = release(mk, "acs5_2024", "acs5", 2024, v, shells_override=shells)
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    q = "SELECT value, quality_flags FROM observations WHERE metric_code=? AND geo_id=?"
    assert one(con, q, "acs_median_gross_rent", "48453") == (1500, ["cv:reliable"])
    assert "top_coded" in one(con, q, "acs_median_gross_rent", "48")[1]
    assert "unrecognized_censoring_code" in one(con, q, "acs_median_gross_rent", "12420")[1]
    assert one(con, q, "acs_median_real_estate_taxes", "48453")[0] == 6200
    assert "bottom_coded" in one(con, q, "acs_median_real_estate_taxes", "48")[1]


def test_rent_label_mismatch_withholds_values(tmp_path, mk):
    v = base_values()
    v["B25064"] = {"0500000US48453": [(1500, 40)]}
    ms = release(mk, "acs5_2024", "acs5", 2024, v, shells_override={"B25064": [(1, 0, "Aggregate gross rent")]})
    con = run_transform(tmp_path, lambda w: acs.transform(ms, tmp_path, w, {}))
    assert one(con, "SELECT value, missing_reason FROM observations WHERE metric_code='acs_median_gross_rent' AND geo_id='48453'") == (None, "schema_drift")
