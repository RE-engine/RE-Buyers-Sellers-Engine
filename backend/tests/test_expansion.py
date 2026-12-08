"""Corporate expansion contracts and event-study harness. All events and series are synthetic test data."""
from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError

from backend.app.intelligence.expansion import TransitionError, event_study, map_geographies, transition
from backend.app.schemas.intelligence import ExpansionEvent

EV = {"source_type": "company_release", "url": "https://example.test/a", "published_on": date(2024, 3, 1), "retrieved_on": date(2024, 3, 2)}
NEWS = {**EV, "source_type": "news_report", "url": "https://news.example.org/b"}


def event(**kw) -> ExpansionEvent:
    return ExpansionEvent(**{"event_id": "synthetic-1", "organization": "Synthetic Manufacturing AG", "headquarters_country": "DE",
                             "event_type": "new_facility", "announced_on": date(2024, 3, 1), "county": "48453",
                             "evidence": [EV], **kw})


def test_event_contract():
    e = event()
    assert e.international and e.status == "reported"
    assert not event(headquarters_country="US").international
    for bad in ({"county": None}, {"county": "4845"}, {"headquarters_country": "Germany"}, {"evidence": []},
                {"expected_start": date(2023, 1, 1)}, {"jobs_announced": -5}, {"event_id": "Bad Id"}):
        with pytest.raises(ValidationError):
            event(**bad)


def test_status_lifecycle():
    e = event()
    with pytest.raises(ValidationError):
        transition(e, "corroborated", date(2024, 3, 5))  # one host is not corroboration
    e2 = transition(event(evidence=[EV, NEWS]), "corroborated", date(2024, 3, 5))
    e3 = transition(e2, "confirmed", date(2024, 4, 1))
    e4 = transition(e3, "operational", date(2025, 6, 1))
    assert [s for s, _ in e4.status_history] == ["corroborated", "confirmed", "operational"]
    with pytest.raises(TransitionError):
        transition(e4, "cancelled", date(2025, 7, 1))  # terminal
    with pytest.raises(TransitionError):
        transition(e, "operational", date(2024, 5, 1))  # must be confirmed first
    with pytest.raises(TransitionError):
        transition(e2, "confirmed", date(2024, 3, 1))  # dates cannot go backwards
    with pytest.raises(ValidationError):
        transition(event(evidence=[NEWS]), "confirmed", date(2024, 4, 1))  # news alone cannot confirm


def test_geography_mapping():
    members = {"12420": {"48453", "48491"}, "19100": {"48113"}}
    assert map_geographies(event(), members) == [("county", "48453", "census"), ("metro", "12420", "cbsa2023")]
    assert map_geographies(event(county="48301"), members) == [("county", "48301", "census")]  # not in a metro
    with pytest.raises(ValueError):
        map_geographies(event(metro="19100"), members)
    with pytest.raises(ValueError):
        map_geographies(event(county=None, metro="99999"), members)


def synthetic_panel(n=150, T=40, seed=3):
    rng = np.random.default_rng(seed)
    return {f"{10000 + i}": np.cumsum(0.01 + 0.004 * (i % 5) / 5 + 0.01 * rng.standard_normal(T)) for i in range(n)}


def test_event_study_recovers_injected_effect():
    panel = synthetic_panel()
    events = [(f"{10000 + i}", 20 + i % 8) for i in range(0, 60, 2)]
    for g, t0 in events:
        panel[g][t0:] += 0.05  # labeled synthetic effect: +5 log points from t0 onward
    r = event_study(panel, events, pre=4, post=4)
    assert r.n_events == 30 and r.mean_abnormal == pytest.approx(0.05, abs=0.015)
    assert r.p_value < 0.01 and abs(r.mean_pre_gap) < 0.01
    assert any("association only" in w for w in r.warnings)


def test_event_study_null_and_controls_ignore_post_period():
    panel = synthetic_panel()
    events = [(f"{10000 + i}", 20 + i % 8) for i in range(0, 60, 2)]
    r = event_study(panel, events, pre=4, post=4)
    assert abs(r.mean_abnormal) < 0.015 and r.p_value > 0.05
    # Changing control outcomes after the window start must not change which geographies are controls.
    for g in panel:
        if g not in dict(events):
            panel[g][27:] += np.linspace(0.1, 1, len(panel[g]) - 27)  # after every base period (max t0 - 1 = 26)
    r2 = event_study(panel, events, pre=4, post=4)
    assert [e["controls"] for e in r.per_event] == [e["controls"] for e in r2.per_event]


def test_event_study_exclusions_and_power_warning():
    panel = synthetic_panel(n=30, T=12)
    panel["10001"][5] = np.nan
    r = event_study(panel, [("10000", 2), ("10001", 6), ("99999", 6), ("10002", 6)], pre=4, post=4)
    reasons = {e["geo"]: e["reason"] for e in r.excluded}
    assert reasons == {"10000": "incomplete_window", "10001": "incomplete_window", "99999": "incomplete_window"}
    assert r.n_events == 1 and any("underpowered" in w for w in r.warnings)


def test_power_simulation_detects_large_effects_and_holds_size():
    from backend.app.intelligence.power import simulate
    panel = synthetic_panel(n=120, T=30)
    rows = {r["effect"]: r for r in simulate(panel, 25, [0, 0.05], pre=4, post=4, trials=30, seed=1)}
    assert rows[0.05]["detection_rate"] == 1.0 and abs(rows[0.05]["bias"]) < 0.01
    assert rows[0]["detection_rate"] <= 0.2 and abs(rows[0]["mean_estimate"]) < 0.01
    # The injected shift lives in copies: the caller's panel is unchanged.
    assert np.array_equal(panel["10000"], synthetic_panel(n=120, T=30)["10000"])
    with pytest.raises(ValueError, match="usable geographies"):
        simulate(synthetic_panel(n=30, T=30), 25, [0], 4, 4, trials=1)


def test_power_panel_loader_keeps_one_vintage(tmp_path):
    import duckdb

    from backend.app.intelligence.power import load_panel
    f = tmp_path / "obs.parquet"
    duckdb.connect().execute(f"""COPY (SELECT * FROM (VALUES
        ('a', 'pop', 'metro', '', '2010', 100.0, 'v1'), ('a', 'pop', 'metro', '', '2011', 110.0, 'v1'),
        ('a', 'pop', 'metro', '', '2011', 999.0, 'v2'), ('b', 'pop', 'metro', '', '2010', 50.0, 'v1'),
        ('b', 'pop', 'metro', '', '2010', 0.0, 'v2'))
        t(geo_id, metric_code, geo_type, category, period_label, value, release_id)) TO '{f}' (FORMAT parquet)""")
    panel, periods = load_panel(f, "pop", "metro", "", "v1")
    assert periods == ["2010", "2011"] and np.allclose(panel["a"], np.log([100, 110]))
    assert np.isnan(panel["b"][1]) and np.isclose(panel["b"][0], np.log(50))


def test_as_of_view_edge_rules():
    from backend.app.intelligence.expansion import as_of_view
    e = event(status="operational", operational_on=date(2024, 3, 1), jobs_announced=100, revised_on=date(2025, 1, 1),
              delay_reason="permits", verified_on=date(2026, 12, 1))
    assert as_of_view(e, date(2024, 2, 1)) is None  # not yet announced
    same_day = as_of_view(e, date(2024, 3, 1))
    assert same_day.status == "operational"  # the later stage wins on the same day
    assert same_day.jobs_announced is None and same_day.revised_on is None  # revised later; no initial figure recorded
    assert same_day.delay_reason is None  # no delay known then
    undated = event(status="under_construction", verified_on=date(2026, 12, 1))
    assert as_of_view(undated, date(2025, 1, 1)).status == "reported"
    assert as_of_view(undated, date(2026, 12, 1)).status == "under_construction"
    assert as_of_view(e, None) is e
