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
