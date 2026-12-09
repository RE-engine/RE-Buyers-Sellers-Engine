"""Citation corroboration and the descriptive jobs comparison for the expansion register (no network)."""
import importlib.util
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vx = load("verify_expansion_sources")
eo = load("expansion_outcomes")
EVENT = {"event_id": "e1", "organization": "Toyota Motor North America", "jobs_announced": 4000, "municipality": "Plano, TX",
         "state": "48", "county": "48085", "announced_on": "2014-04-28", "event_type": "headquarters_relocation", "status": "operational"}


def test_page_text_strips_markup_and_scripts():
    assert vx.page_text("<html><script>var toyota=1</script><p>Toyota&nbsp;moves  to <b>Plano</b></p></html>").strip() == "toyota moves to plano"


def test_check_requires_name_and_figure_or_place():
    assert vx.name_tokens("Toyota Motor North America") == ["toyota"]
    ok = vx.check("toyota will move about 4,000 employees", EVENT)
    assert ok == {"names_organization": True, "states_job_figure": True, "names_place": False, "corroborates": True}
    assert vx.check("toyota opens an office in plano", EVENT)["corroborates"]
    assert not vx.check("toyota reports earnings of 14,000,000", EVENT)["corroborates"]  # 4,000 inside a larger number
    assert not vx.check("a carmaker moves 4,000 jobs to plano", EVENT)["corroborates"]
    assert vx.check("toyota in texas", {**EVENT, "jobs_announced": None})["states_job_figure"] is None


def test_jobs_comparison_uses_year_before_announcement():
    con = duckdb.connect()
    con.execute("""CREATE TABLE observations_by_metric AS SELECT * FROM (VALUES
        ('qcew_employment', 'county', '48085', DATE '2013-12-31', 100000.0, ''), ('qcew_employment', 'county', '48085', DATE '2025-12-31', 150000.0, ''),
        ('qcew_employment', 'county', '48085', DATE '2025-06-30', 1.0, 'quarterly'),
        ('bps_units_total', 'county', '48085', DATE '2013-12-31', 2000.0, ''), ('bps_units_total', 'county', '48085', DATE '2025-12-31', 3000.0, ''))
        t(metric_code, geo_type, geo_id, period_end, value, category)""")
    rows = eo.outcomes(con, [EVENT, {**EVENT, "event_id": "e2", "county": None}, {**EVENT, "event_id": "e3", "announced_on": "2010-01-01"}])
    r = rows[0]
    assert (r["baseline_year"], r["latest_year"], r["county_job_change"], r["county_job_change_pct"]) == (2013, 2025, 50000.0, 50.0)
    assert r["announced_jobs_share_of_baseline_pct"] == 4.0 and r["permits_latest"] == 3000.0
    assert rows[1]["missing_reason"] == "no_county" and rows[2]["missing_reason"] == "baseline_year_not_in_qcew"


def test_job_figure_at_announcement_also_matches():
    ev = {"organization": "Acme Widgets", "jobs_announced": 8500, "initial_jobs_announced": 8100, "municipality": "", "state": None}
    v = load("verify_expansion_sources")
    assert v.check("acme widgets will create 8,100 jobs", ev)["states_job_figure"] is True
    assert v.check("acme widgets will create 900 jobs", ev)["states_job_figure"] is False


def test_register_revised_figures_carry_a_revision_date():
    """An initial figure that differs from the current one is a revision; without revised_on, as-of views would show
    the later figure before it was announced."""
    import json
    from pathlib import Path
    reg = json.loads((Path(__file__).resolve().parents[2] / "configs/intelligence/corporate_expansion_events.json").read_text())
    for e in reg["events"]:
        for cur, init in (("jobs_announced", "initial_jobs_announced"), ("investment_usd", "initial_investment_usd")):
            if e.get(init) is not None and e.get(cur) != e.get(init):
                assert e.get("revised_on"), e["event_id"]
            if e.get("revised_on") and e.get(cur) is not None:  # else as-of views before the revision show no figure
                assert e.get(init) is not None, (e["event_id"], init)


def test_review_queue_keeps_every_event_pending_until_an_analyst_reviews_it():
    from scripts.expansion_review_queue import build
    rows = build()
    assert rows and all(r["analyst_review"] == "pending" for r in rows)  # automated checks never count as analyst review
    assert len({r["event_id"] for r in rows}) == len(rows)
    assert [r["priority"] for r in rows] == sorted(r["priority"] for r in rows)
    assert all(r["checks_required"] for r in rows)


def test_calendar_hac_weights_overlapping_windows():
    import math

    from backend.app.intelligence.expansion import _calendar_hac
    far = [{"t0": 10 * i, "abnormal": a} for i, a in enumerate([0.01, -0.02, 0.03, 0.00, 0.02, -0.01])]
    m = sum(r["abnormal"] for r in far) / len(far)
    se, p = _calendar_hac(far, m, post=4, n_clusters=6)
    # windows that do not overlap are treated as independent: Var = sum e^2 / n^2
    assert math.isclose(se, math.sqrt(sum((r["abnormal"] - m) ** 2 for r in far)) / len(far))
    near = [{"t0": i, "abnormal": r["abnormal"]} for i, r in enumerate(sorted(far, key=lambda r: r["abnormal"]))]
    se_near, _ = _calendar_hac(near, m, post=4, n_clusters=6)
    assert se_near > se  # adjacent, positively correlated residuals widen the interval
    assert _calendar_hac(far[:3], m, post=4, n_clusters=3) == (None, None)
    assert 0 <= p <= 1
