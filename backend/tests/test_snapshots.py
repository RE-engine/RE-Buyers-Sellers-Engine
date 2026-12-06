"""Incremental snapshots, availability policy, conditional downloads, concurrency and build atomicity."""
import fcntl
import subprocess
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from backend.tests.conftest import make_manifest
from pipelines import build as build_mod
from pipelines.common.download import fetch_release
from pipelines.common.manifest import SourceSpec
from pipelines.common.snapshot import (PromotionError, available_from, current_snapshot, list_snapshots,
                                       promote_snapshot, snapshot_releases)

ROOT = Path(__file__).resolve().parents[2]


def test_incremental_promotion_merges_and_replaces(tmp_path):
    a = make_manifest(tmp_path, "s", "a", "1")
    b = make_manifest(tmp_path, "s", "b", "2")
    s1 = promote_snapshot([a, b], tmp_path)
    b2 = make_manifest(tmp_path, "s", "b", "2-revised")
    c = make_manifest(tmp_path, "t", "c", "3")
    s2 = promote_snapshot([b2, c], tmp_path, base=s1)
    rel = {(r.source_id, r.release_id): r.sha256 for r in snapshot_releases(s2, tmp_path)}
    assert rel == {("s", "a"): a.sha256, ("s", "b"): b2.sha256, ("t", "c"): c.sha256}
    assert {r.release_id for r in snapshot_releases(s1, tmp_path)} == {"a", "b"}  # old snapshot unchanged
    assert current_snapshot(tmp_path) == s2 and set(list_snapshots(tmp_path)) == {s1, s2}


def test_corrupted_base_artifact_blocks_promotion(tmp_path):
    a = make_manifest(tmp_path, "s", "a", "1")
    s1 = promote_snapshot([a], tmp_path)
    (tmp_path / a.artifact_path).write_text("tampered")
    with pytest.raises(PromotionError, match="changed since validation"):
        promote_snapshot([make_manifest(tmp_path, "s", "b", "2")], tmp_path, base=s1)
    assert current_snapshot(tmp_path) == s1


def test_metadata_is_part_of_snapshot_identity(tmp_path):
    a = make_manifest(tmp_path, "s", "a", "1")
    s1 = promote_snapshot([a], tmp_path)
    assert promote_snapshot([a], tmp_path) == s1
    assert promote_snapshot([a.model_copy(update={"published_at": date(2024, 1, 1)})], tmp_path) != s1


def test_availability_policies(tmp_path):
    m = make_manifest(tmp_path, "s", "a", "1", published_at=date(2024, 9, 12),
                      last_modified=datetime(2024, 9, 20, tzinfo=timezone.utc))
    assert available_from(m) == date(2024, 9, 20)  # strict: the bytes held did not exist before Last-Modified
    assert available_from(m, "official") == date(2024, 9, 12)
    unknown = make_manifest(tmp_path, "s", "b", "2")
    assert available_from(unknown) is None
    lm_only = make_manifest(tmp_path, "s", "c", "3", last_modified=datetime(2021, 5, 25, tzinfo=timezone.utc))
    s = promote_snapshot([m, unknown, lm_only], tmp_path)
    assert {r.release_id for r in snapshot_releases(s, tmp_path, date(2024, 9, 15))} == {"c"}
    assert {r.release_id for r in snapshot_releases(s, tmp_path, date(2024, 9, 15), "official")} == {"a"}


@pytest.mark.parametrize("bad", ["../../etc/passwd", "snap-XYZ", "", "snap-0123456789abcdef/../x"])
def test_invalid_snapshot_ids_rejected(tmp_path, bad):
    with pytest.raises(KeyError):
        snapshot_releases(bad, tmp_path)


def test_conditional_request_reuses_and_recovers(tmp_path):
    calls = []
    body = b"h1,h2\n1,2\n"

    def handler(req: httpx.Request):
        calls.append(dict(req.headers))
        if "if-modified-since" in req.headers:
            return httpx.Response(304)
        return httpx.Response(200, content=body, headers={"last-modified": "Tue, 25 May 2021 02:11:16 GMT"})

    c = httpx.Client(transport=httpx.MockTransport(handler))
    spec = SourceSpec(source_id="s", release_id="r", url="https://example.test/r.csv")
    m1 = fetch_release(spec, tmp_path, client=c, backoff=0)
    m2 = fetch_release(spec, tmp_path, client=c, backoff=0)
    assert m1 == m2 and "if-modified-since" in calls[1]
    assert m1.last_modified == datetime(2021, 5, 25, 2, 11, 16, tzinfo=timezone.utc)
    (tmp_path / m1.artifact_path).write_bytes(b"corrupted")  # stored copy damaged: must not be reused
    with pytest.raises(Exception, match="corrupt"):
        fetch_release(spec, tmp_path, client=c, backoff=0)


def test_concurrent_promotions_stay_consistent(tmp_path):
    ms = [make_manifest(tmp_path, "s", f"r{i}", str(i)) for i in range(8)]
    errors = []

    def go(i):
        try:
            promote_snapshot([ms[i]], tmp_path)
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    cur = current_snapshot(tmp_path)
    assert cur in list_snapshots(tmp_path) and len(snapshot_releases(cur, tmp_path)) == 1
    assert not list((tmp_path / "metadata" / "snapshots").glob(".tmp-*"))


def test_second_ingest_process_is_refused(tmp_path):
    with open(tmp_path / ".ingest.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ingest.py"), "--release", "hpi_master", "--data-dir", str(tmp_path)],
                           capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "another ingest or refresh is running" in r.stderr


def test_build_is_atomic_and_reused(tmp_path, monkeypatch):
    hdr = "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi"
    ohdr = "y1_statefips,y1_countyfips,y2_statefips,y2_countyfips,y2_state,y2_countyname,n1,n2,agi"
    attrs = {"release": "2122"}
    ms = [make_manifest(tmp_path, "irs_soi_migration", "countyinflow2122", f"{hdr}\n48,453,96,000,TX,T,1,120,1\n48,453,48,453,TX,N,1,880,1\n", {**attrs, "kind": "irs_countyinflow"}),
          make_manifest(tmp_path, "irs_soi_migration", "countyoutflow2122", f"{ohdr}\n48,453,96,000,TX,T,1,80,1\n", {**attrs, "kind": "irs_countyoutflow"})]
    snap = promote_snapshot(ms, tmp_path)
    out = build_mod.build(snap, tmp_path)
    assert (out / "observations.parquet").is_file() and (out / "build.json").is_file()
    import duckdb
    listed = duckdb.sql(f"SELECT geo_id FROM '{out / 'series_breaks.parquet'}' WHERE event = 'boundary_changed' ORDER BY 1").fetchall()
    assert [g for (g,) in listed] == sorted(b["geo_id"] for b in build_mod.boundary_changes())  # the Census change list
    # The metric-ordered copy holds exactly the same rows.
    q = "SELECT * FROM '{}' EXCEPT ALL SELECT * FROM '{}'"
    by_metric = out / "observations_by_metric.parquet"
    assert duckdb.sql(f"SELECT count(*) FROM '{by_metric}'").fetchall() == duckdb.sql(f"SELECT count(*) FROM '{out / 'observations.parquet'}'").fetchall()
    assert duckdb.sql(q.format(by_metric, out / "observations.parquet")).fetchall() == []
    assert duckdb.sql(q.format(out / "observations.parquet", by_metric)).fetchall() == []
    from backend.app.services.store import Store
    assert Store(tmp_path).get(snap).cursor().execute("SELECT count(*) FROM observations_by_metric").fetchone()[0] > 0
    by_metric.unlink()  # a snapshot built before the copy existed: the view falls back to the observations file
    s2 = Store(tmp_path).get(snap)
    assert s2.cursor().execute("SELECT count(*) FROM observations_by_metric").fetchone() == s2.cursor().execute("SELECT count(*) FROM observations").fetchone()
    stamp = (out / "build.json").stat().st_mtime_ns
    assert build_mod.build(snap, tmp_path) == out and (out / "build.json").stat().st_mtime_ns == stamp

    def boom(*a, **k):
        raise RuntimeError("transform failed")
    monkeypatch.setattr(build_mod.migration, "transform", boom)
    with pytest.raises(RuntimeError):
        build_mod.build(snap, tmp_path, force=True)
    assert (out / "build.json").stat().st_mtime_ns == stamp  # previous good build kept
    assert [p.name for p in out.parent.iterdir()] == [out.name]  # and no half-built directory left behind
    monkeypatch.undo()
    assert build_mod.build(snap, tmp_path, force=True) == out and (out / "build.json").stat().st_mtime_ns != stamp


def test_build_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["build", "--data-dir", str(tmp_path)])
    assert build_mod.main() == 2 and "no current snapshot" in capsys.readouterr().err
    m = make_manifest(tmp_path, "irs_soi_migration", "countyinflow2122",
                      "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi\n48,453,96,000,TX,T,1,120,1\n",
                      {"release": "2122", "kind": "irs_countyinflow"})
    promote_snapshot([m], tmp_path)
    assert build_mod.main() == 0 and '"snapshot_id"' in capsys.readouterr().out


def test_data_directory_with_an_apostrophe(tmp_path):
    """Parquet paths go into DuckDB SQL as literals; a quote in the data directory must not end the string."""
    from fastapi.testclient import TestClient

    from backend.app.forecasting import run as forecast_run
    from backend.app.main import create_app
    from backend.tests.api_fixture import build_fixture
    from pipelines.common.sql import path_literal

    assert path_literal(Path("/a/o'brien/x.parquet")) == "'/a/o''brien/x.parquet'"
    data = tmp_path / "o'brien data"
    data.mkdir()
    sid = build_fixture(data)
    assert forecast_run.run(sid, data)["snapshot_id"] == sid  # views and Parquet writes under the quoted path
    c = TestClient(create_app(data))
    r = c.get("/api/v1/observations", params={"metric": "acs_homeownership_rate", "geo_type": "county"})
    assert r.status_code == 200 and r.json()["data"]
    import duckdb
    import numpy as np
    out = data / "w.parquet"
    forecast_run._write(duckdb.connect(), "t", {"a": np.array([1, 2])}, out)  # COPY ... TO under the quoted path
    assert duckdb.connect().execute("SELECT sum(a) FROM read_parquet(?)", [str(out)]).fetchone()[0] == 3


def test_school_district_export_under_a_quoted_path(tmp_path):
    from pipelines.intelligence.school_districts import export_school_district_artifacts
    out = tmp_path / "o'brien data"
    out.mkdir()
    export_school_district_artifacts(out, [], [], [])
    assert (out / "school_district_crosswalk.parquet").is_file()
