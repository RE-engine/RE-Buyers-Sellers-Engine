"""Point-in-time feature panel: no value known after its as-of date, latest known release per period, both clocks."""
from datetime import date, timedelta

import duckdb
import pytest

from backend.app.forecasting import panel as P


def _con(rows):
    con = duckdb.connect()
    con.execute("""CREATE TABLE observations (geo_type VARCHAR, geo_id VARCHAR, metric_code VARCHAR, category VARCHAR,
                   product VARCHAR, period_end DATE, value DOUBLE, release_id VARCHAR, available_from DATE, first_available_from DATE)""")
    con.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    return con


def _q(y, q):
    return date(y + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)


def test_panel_uses_only_releases_known_at_as_of_and_the_latest_revision():
    rows = []
    for y in (2022, 2023):
        for q in (1, 2, 3, 4):
            pe = _q(y, q)
            rows.append(("county", "01001", "qcew_employment", "quarterly", "qcew", pe, 100.0 * (1.1 if y == 2023 else 1.0),
                         f"r{y}{q}", date(2026, 1, 1), pe + timedelta(days=170)))
    # a revision of 2023Q1 first known in 2024-06: before then the original value counts
    rows.append(("county", "01001", "qcew_employment", "quarterly", "qcew", _q(2023, 1), 121.0, "rev", date(2026, 1, 1), date(2024, 6, 1)))
    con = _con(rows)
    P.build_panel(con, [date(2023, 12, 31), date(2024, 6, 30)], "first_publication")
    got = dict(((r[0], r[1]), r[2:]) for r in con.execute(
        "SELECT as_of, feature, value, period_end, known_from FROM panel WHERE feature = 'employment_change'").fetchall())
    v, pe, kf = got[(date(2023, 12, 31), "employment_change")]
    assert pe == _q(2023, 2) and v == pytest.approx(10.0) and kf <= date(2023, 12, 31)  # 2023Q3 not known until 2024-03
    v, pe, _ = got[(date(2024, 6, 30), "employment_change")]
    assert pe == _q(2023, 4) and v == pytest.approx(10.0)
    # strict clock: everything was held from 2026 only, so nothing is known in 2023-2024
    P.build_panel(con, [date(2023, 12, 31), date(2024, 6, 30)], "strict")
    assert con.execute("SELECT count(*) FROM panel").fetchone()[0] == 0


def test_revision_is_used_only_after_it_became_known():
    pe = _q(2023, 1)
    rows = [("county", "01001", "pep_population_growth_rate", "", "pep", pe, 1.0, "v1", date(2023, 5, 1), None),
            ("county", "01001", "pep_population_growth_rate", "", "pep", pe, 2.0, "v2", date(2024, 5, 1), None)]
    con = _con(rows)
    P.build_panel(con, [date(2023, 12, 31), date(2024, 6, 30)], "strict")
    assert con.execute("SELECT as_of, value FROM panel ORDER BY 1").fetchall() == [(date(2023, 12, 31), 1.0), (date(2024, 6, 30), 2.0)]


def test_quarter_ends():
    assert P.quarter_ends(date(2015, 3, 31), date(2015, 12, 30)) == [date(2015, 3, 31), date(2015, 6, 30), date(2015, 9, 30)]


def test_export_reasons_validation_and_drift(tmp_path):
    rows = []
    for g in ("01001", "01003"):
        for y in (2022, 2023):
            for q in (1, 2, 3, 4):
                pe = _q(y, q)
                rows.append(("county", g, "qcew_employment", "quarterly", "qcew", pe, 100.0 + (y - 2022) * (5 if g == "01001" else 1),
                             f"r{y}{q}", pe + timedelta(days=100), None))
    rows.append(("county", "01001", "acs_median_gross_rent", "", "acs5", date(2023, 12, 31), 1200.0, "acs5", date(2024, 12, 1), None))
    con = _con(rows)
    P.build_panel(con, [date(2023, 12, 31), date(2024, 12, 31)], "strict")
    P.export(con, tmp_path, "strict")
    ex = duckdb.connect().execute(f"""SELECT geo_id, as_of, employment_change, gross_rent, gross_rent__missing, hpi_annual_change__missing,
                                      schema_version FROM '{tmp_path / "feature_training.parquet"}' ORDER BY 1, 2""").fetchall()
    assert len(ex) == 4 and all(r[6] == P.FEATURE_SCHEMA_VERSION for r in ex)
    by = {(r[0], r[1]): r for r in ex}
    assert by[("01001", date(2023, 12, 31))][4] == "not_yet_published"          # no county had rent by then
    assert by[("01001", date(2024, 12, 31))][3] == 1200.0
    assert by[("01003", date(2024, 12, 31))][4] == "not_published_for_geography"  # never published for 01003
    assert all(r[5] == "not_yet_published" for r in ex)
    inf = duckdb.connect().execute(f"SELECT DISTINCT as_of FROM '{tmp_path / 'feature_inference.parquet'}'").fetchall()
    assert inf == [(date(2024, 12, 31),)]
    con.execute("UPDATE ex SET gross_rent__missing = 'not_yet_published' WHERE gross_rent IS NOT NULL")
    with pytest.raises(AssertionError):
        P.validate(con, "ex")  # a value with a missing reason
    assert P.drift(con)["employment_change"]["reason"].startswith("fewer than 100")


def test_schema_lists_lineage_and_unavailable_families():
    con = _con([("county", "01001", "acs_median_gross_rent", "", "acs5", date(2023, 12, 31), 1.0, "r", date(2024, 1, 1), None)])
    sc = P.schema(con)
    assert sc["schema_version"] == P.FEATURE_SCHEMA_VERSION and "inventory" in sc["unavailable_families"]
    assert sc["features"]["loan_to_income"]["inputs"] == ["hmda_median_loan_amount", "hmda_median_applicant_income"]
    assert sc["features"]["recorded_sales_change"]["evidence_level"] == "transaction_records"
    assert sc["features"]["gross_rent"]["evidence_level"] == "published_aggregate"
