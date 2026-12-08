"""Task 9 refresh: the pipeline step (ingest, build, forecast) and the operator endpoints. Invented data."""
import threading
from datetime import UTC

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services.jobs import JobStore
from backend.tests.test_end_to_end import pep_csv, serve, spec
from pipelines.build import output_dir
from pipelines.common.snapshot import current_snapshot
from pipelines.refresh import Busy, refresh, writer_lock

API = "/api/v1"


def test_refresh_ingests_builds_forecasts_and_is_idempotent(tmp_path):
    s = spec(2021)
    out = refresh(tmp_path, [s], {}, client=serve({s.url: pep_csv(2021)}))
    snap = current_snapshot(tmp_path)
    assert (out["status"], out["current_snapshot"], out["built"], out["forecast"]) == ("succeeded", snap, True, True)
    assert (output_dir(tmp_path, snap) / "build.json").is_file() and (output_dir(tmp_path, snap) / "forecast_run.json").is_file()
    again = refresh(tmp_path, [s], {}, client=serve({s.url: pep_csv(2021)}))  # same payload: same snapshot, no rebuild
    assert (again["status"], again["current_snapshot"], again["built"], again["forecast"]) == ("succeeded", snap, False, False)
    recent = refresh(tmp_path, [s], {"population_estimates": 24}, client=serve({}))  # not due: no request at all
    assert recent["skipped_recent"] == ["population_estimates/co_est2021"] and recent["status"] == "succeeded"
    jobs = JobStore(tmp_path / "metadata" / "jobs.sqlite")
    assert [jobs.get(o["job"]).kind for o in (out, again, recent)] == ["refresh"] * 3
    jobs.close()


def test_unavailable_source_fails_the_job_and_keeps_the_snapshot(tmp_path):
    s = spec(2021)
    refresh(tmp_path, [s], {}, client=serve({s.url: pep_csv(2021)}))
    snap = current_snapshot(tmp_path)
    s2 = spec(2022)
    out = refresh(tmp_path, [s2], {}, client=serve({s2.url: httpx.Response(503, content=b"down")}))
    assert out["status"] == "failed" and "503" in out["error"] and current_snapshot(tmp_path) == snap


def test_refresh_refuses_to_overlap_another_writer(tmp_path):
    with writer_lock(tmp_path), pytest.raises(Busy):
        refresh(tmp_path, [spec(2021)], {})


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_ADMIN_TOKEN", "t0ken-for-tests")
    app = create_app(tmp_path, ui_dir=tmp_path / "no-ui")
    gate = threading.Event()
    calls = []

    def fake_run(data, job_id, sources):
        calls.append(sources)
        js = JobStore(data / "metadata" / "jobs.sqlite")
        js.start(job_id)
        gate.wait(5)
        if sources == ["boom"]:
            js.close()
            raise RuntimeError("source unavailable: https://example.test/x?api_key=SECRET")
        js.succeed(job_id, None)
        js.close()
    app.state.refresh._run = fake_run
    return TestClient(app), app.state.refresh, gate, calls


AUTH = {"Authorization": "Bearer t0ken-for-tests"}


def test_refresh_endpoint_requires_the_token(api, monkeypatch):
    c, *_ = api
    assert c.post(f"{API}/data/refresh").status_code == 401
    assert c.post(f"{API}/data/refresh", headers={"Authorization": "Bearer wrong"}).json()["error"]["code"] == "unauthorized"
    assert c.get(f"{API}/jobs/1", headers={"Authorization": "Basic t0ken-for-tests"}).status_code == 401
    monkeypatch.delenv("RE_ADMIN_TOKEN")
    assert c.post(f"{API}/data/refresh", headers=AUTH).status_code == 404  # disabled without a configured token


def test_one_refresh_at_a_time_and_job_status(api):
    c, runner, gate, calls = api
    r = c.post(f"{API}/data/refresh", headers=AUTH, json={"sources": ["bls_laus"]})
    assert r.status_code == 202
    job = r.json()["job_id"]
    assert c.post(f"{API}/data/refresh", headers=AUTH).status_code == 409
    gate.set()
    runner.wait(5)
    assert calls == [["bls_laus"]]
    assert c.get(f"{API}/jobs/{job}", headers=AUTH).json()["status"] == "succeeded"
    assert c.get(f"{API}/jobs/999", headers=AUTH).status_code == 404
    assert c.post(f"{API}/data/refresh", headers=AUTH, json={"sources": ["../etc"]}).status_code == 422


def test_failed_refresh_is_recorded_without_secrets(api):
    c, runner, gate, _ = api
    gate.set()
    job = c.post(f"{API}/data/refresh", headers=AUTH, json={"sources": ["boom"]}).json()["job_id"]
    runner.wait(5)
    j = c.get(f"{API}/jobs/{job}", headers=AUTH).json()
    assert j["status"] == "failed" and "SECRET" not in j["error"] and "source unavailable" in j["error"]


def test_refresh_endpoint_conflicts_with_a_cli_ingest(api, tmp_path):
    c, *_ = api
    with writer_lock(tmp_path):
        assert c.post(f"{API}/data/refresh", headers=AUTH).status_code == 409


def test_store_picks_up_forecasts_written_after_it_opened_the_snapshot(tmp_path):
    import duckdb

    from backend.app.services.store import Store
    s = spec(2021)
    refresh(tmp_path, [s], {}, client=serve({s.url: pep_csv(2021)}))
    store = Store(tmp_path)
    first = store.get()
    views = lambda snap: {r[0] for r in snap.con.execute("SELECT view_name FROM duckdb_views() WHERE NOT internal").fetchall()}
    assert "forecasts" not in views(first)
    f = output_dir(tmp_path, first.snapshot_id) / "forecasts.parquet"
    duckdb.execute(f"COPY (SELECT 1 AS x) TO '{f}' (FORMAT parquet)")
    second = store.get()
    assert second is not first and "forecasts" in views(second) and store.get() is second


def test_release_prefix_interval_overrides_source(tmp_path, mk):
    from datetime import datetime, timedelta

    from pipelines.common.manifest import SourceSpec, manifest_path, write_atomic
    from pipelines.refresh import due
    specs = [SourceSpec(source_id="fhfa_hpi", release_id=r, url=f"https://example.test/{r}") for r in ("hpi_master", "hpi_tract_annual")]
    for s in specs:  # both downloaded two days ago
        m = mk("fhfa_hpi", s.release_id, "x" + s.release_id)
        m = m.model_copy(update={"retrieved_at": datetime.now(UTC) - timedelta(days=2)})
        write_atomic(manifest_path(tmp_path, m), m.model_dump_json())
    got = [s.release_id for s in due(specs, tmp_path, {"fhfa_hpi": 24, "fhfa_hpi/hpi_tract": 720})]
    assert got == ["hpi_master"]  # the tract file waits 30 days; the master file is due daily
