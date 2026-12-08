"""Data freshness monitor: thresholds and the route contract."""
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from backend.app.api.freshness import assess
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture

POLICY = {"a": {"cadence": "weekly", "max_period_age_days": 14, "max_retrieval_age_days": 10},
          "b": {"cadence": "annual", "max_period_age_days": 400, "max_retrieval_age_days": 400},
          "gated": {"cadence": "monthly", "max_period_age_days": 60, "max_retrieval_age_days": 35}}


def test_assess_flags_stale_overdue_missing_and_unknown_sources():
    today = date(2026, 12, 6)
    got = {r["source_id"]: r for r in assess(
        POLICY, {"a": date(2026, 11, 1), "b": date(2025, 12, 31), "extra": date(2026, 1, 1)},
        {"a": datetime(2026, 12, 5, tzinfo=timezone.utc), "b": datetime(2025, 1, 1, tzinfo=timezone.utc)}, today)}
    assert got["a"]["status"] == "stale_period" and got["a"]["period_age_days"] == 35
    assert got["b"]["problems"] == ["refresh_overdue"]
    assert got["gated"]["status"] == "missing" and got["extra"]["status"] == "no_policy"


def test_freshness_route(tmp_path):
    sid = build_fixture(tmp_path)
    r = TestClient(create_app(tmp_path)).get("/api/v1/data/freshness", params={"checked_on": "2026-12-06"})
    assert r.status_code == 200, r.text
    body = r.json()
    rows = {s["source_id"]: s for s in body["data"]["sources"]}
    assert body["snapshot_id"] == sid and body["data"]["checked_on"] == "2026-12-06"
    # the fixture's newest ACS period is 2024: 705 days old, past the 700-day threshold
    assert rows["acs"]["latest_period_end"] == "2024-12-31" and rows["acs"]["status"] == "stale_period"
    assert rows["freddie_pmms"]["status"] == "missing"
    assert sum(body["data"]["summary"].values()) == len(rows)


def test_renamed_source_is_superseded_not_unpolicied():
    import yaml

    from backend.app.api.freshness import POLICY as POLICY_FILE
    got = {r["source_id"]: r for r in assess({**POLICY, "old": {"superseded_by": "a"}}, {},
                                              {"old": datetime(2026, 12, 5, tzinfo=timezone.utc)}, date(2026, 12, 6))}
    assert got["old"]["status"] == "superseded" and got["old"]["superseded_by"] == "a" and got["old"]["problems"] == []
    real = yaml.safe_load(POLICY_FILE.read_text())["sources"]
    assert real["fhfa_conforming_loan_limits"]["superseded_by"] == "fhfa_loan_limits" in real


def test_property_adapters_are_judged_on_download_age_only():
    import yaml

    from backend.app.api.freshness import POLICY as POLICY_FILE
    rule = {"cadence": "annual", "part_of": "p", "max_retrieval_age_days": 400}
    got = {r["source_id"]: r for r in assess({"ad": rule, "old": rule}, {"ad": date(2001, 1, 1)},
                                              {"ad": datetime(2026, 12, 5, tzinfo=timezone.utc),
                                               "old": datetime(2024, 1, 1, tzinfo=timezone.utc)}, date(2026, 12, 6))}
    assert got["ad"]["status"] == "fresh" and got["ad"]["part_of"] == "p"
    assert got["old"]["status"] == "refresh_overdue"
    policy = yaml.safe_load(POLICY_FILE.read_text())["sources"]
    adapters = yaml.safe_load((POLICY_FILE.parent / "property_sources.yaml").read_text())["sources"]
    approved = {k for k, v in adapters.items() if v.get("approved")}
    assert approved and all(policy[a]["part_of"] == "property_records" for a in approved)  # every approved adapter has a policy
