"""Descriptive drawdown history (backend/app/analytics/risk.py) and its route. Invented values."""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from backend.app.analytics import risk
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from backend.tests.conftest import make_manifest
from pipelines.common.observations import Provenance


def test_drawdown_by_hand():
    p = [f"q{i}" for i in range(9)]
    d = risk.drawdown(p, [100, 110, 120, 90, 96, 108, 120, 126, 120])
    assert d["max_drawdown_pct"] == -25.0 and (d["peak_period"], d["trough_period"]) == ("q2", "q3")
    assert d["decline_quarters"] == 1 and d["recovered_period"] == "q6" and d["recovery_quarters"] == 3
    assert d["current_from_high_pct"] == round(100 * (120 / 126 - 1), 2)
    assert d["worst_four_quarter_change_pct"] == -4.0  # 96 against 100 four quarters earlier
    assert risk.drawdown(p[:3], [100, 101, 102])["max_drawdown_pct"] == 0.0


def test_shock_context_withheld_for_few_markets():
    ctx = risk.shock_context([-20, -10], [-5.0] * 6 + [-15.0] * 3 + [-30.0])
    assert [c["markets_with_a_decline_this_deep_pct"] for c in ctx] == [10.0, 40.0]
    assert risk.shock_context([-10], [-30.0])[0]["markets_with_a_decline_this_deep_pct"] is None


def _fhfa(w):
    m = make_manifest(w.path.parents[3], "fhfa_hpi", "fhfa_hpi_master", "f")  # no dates, like the real master file
    prov = Provenance.of([m], "fhfa_hpi_master", "fhfa_hpi", ["revised_each_release"])
    for q, v in enumerate([100, 105, 110, 99, 95, 100, 112, 115, 118]):
        y, qq = 2018 + q // 4, q % 4 + 1
        end = date(y + (qq == 4), (3 * qq) % 12 + 1, 1) - timedelta(days=1)
        w.add(prov, geo_type="metro", geo_id="12420", geo_vintage="cbsa2023", metric_code="fhfa_hpi_po_sa", category="quarterly",
              period_start=date(y, 3 * qq - 2, 1), period_end=end, period_label=f"{y}Q{qq}", value=v, unit="index", observation_type="index")


def test_route_history_and_undated_as_of(tmp_path):
    build_fixture(tmp_path, _fhfa)
    c = TestClient(create_app(tmp_path))
    d = c.get("/api/v1/geographies/metro/12420/risk").json()["data"]
    assert d["history"]["max_drawdown_pct"] == round(100 * (95 / 110 - 1), 2) and d["history"]["recovered_period"] == "2019Q3"
    assert d["shock_context"][0]["withheld"] and d["flags"] == ["revised_each_release"]
    r = c.get("/api/v1/geographies/metro/12420/risk", params={"as_of": "2025-01-01"})
    assert r.status_code == 404 and "no availability date" in r.json()["error"]["message"]
    assert c.get("/api/v1/geographies/metro/12420/risk", params={"shock_pct": 5}).status_code == 422
