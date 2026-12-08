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
