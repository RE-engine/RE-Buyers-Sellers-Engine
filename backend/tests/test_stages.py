"""Build reliability: stage cache (keying, reuse, seeding, failure cleanup), progress file, parallel fetch, paged resume."""
import json
import os
from types import SimpleNamespace

import httpx
import pytest

from pipelines import stages


def _m(source_id, release_id, sha, kind=None):
    return SimpleNamespace(source_id=source_id, release_id=release_id, sha256=sha, attributes={"kind": kind} if kind else {})


def test_stage_key_depends_only_on_the_stage_inputs():
    base = [_m("acs", "a1", "x"), _m("property_records", "p1", "y", "property_dc_sales")]
    k = stages.stage_key("small_area", base)
    assert stages.stage_key("small_area", base + [_m("property_records", "p2", "z", "property_md")]) == k
    assert stages.stage_key("small_area", list(reversed(base))) == k
    assert stages.stage_key("small_area", [_m("acs", "a1", "changed")]) != k
    assert stages.stage_key("property", base) != stages.stage_key("property", base[:1])


def test_cached_produces_once_then_reuses_read_only_files(tmp_path):
    calls = []

    def produce(d):
        calls.append(d)
        (d / "sub").mkdir()
        (d / "sub" / "a.txt").write_text("A")
        (d / "core_rows.tsv.gz").write_text("core")
        return {"rows": 1}

    d1, s1, r1 = stages.cached("property", "k1", tmp_path, produce)
    d2, s2, r2 = stages.cached("property", "k1", tmp_path, produce)
    assert len(calls) == 1 and d1 == d2 and s1 == s2 == {"rows": 1} and (r1, r2) == (False, True)
    assert not os.access(d1 / "sub" / "a.txt", os.W_OK)
    assert json.loads((d1 / "stage.json").read_text())["version"] == stages.STAGE_VERSIONS["property"]
    out = tmp_path / "out"
    linked = stages.link_tree(d1, out, exclude=("core_rows.tsv.gz",))
    assert linked == ["sub/a.txt"] and (out / "sub" / "a.txt").stat().st_ino == (d1 / "sub" / "a.txt").stat().st_ino
    assert not (out / "stage.json").exists() and not (out / "core_rows.tsv.gz").exists()


def test_cached_seed_and_failed_produce_leave_no_entry(tmp_path):
    def boom(d):
        (d / "partial").write_text("x")
        raise RuntimeError("stage failed")

    with pytest.raises(RuntimeError):
        stages.cached("small_area", "k2", tmp_path, boom)
    root = tmp_path / "cache" / "stages" / "small_area"
    assert list(root.iterdir()) == []  # no entry and no temp dir: the next build recomputes

    def seed(d):
        (d / "data.parquet").write_text("seeded")
        return {"seeded_from": "v8"}

    d, s, reused = stages.cached("small_area", "k2", tmp_path, lambda d: pytest.fail("must not produce"), seed=seed)
    assert reused and s == {"seeded_from": "v8"} and (d / "data.parquet").read_text() == "seeded"
    d, s, reused = stages.cached("small_area", "k3", tmp_path, lambda d: {"made": 1}, seed=lambda d: None)
    assert not reused and s == {"made": 1}


def test_progress_records_stage_status_and_failure(tmp_path, capsys):
    p = stages.Progress(tmp_path, "snap-x")
    with p.stage("load"):
        pass
    with p.stage("small_area") as e:
        e["status_override"] = "reused"
    with pytest.raises(ValueError):
        with p.stage("coverage"):
            raise ValueError("bad")
    p.finish("failed")
    st = json.loads((tmp_path / "metadata" / "build_progress.json").read_text())
    assert [(s["stage"], s["status"]) for s in st["stages"]] == [("load", "done"), ("small_area", "reused"), ("coverage", "failed")]
    assert st["status"] == "failed" and "ValueError: bad" in st["stages"][2]["error"]
    err = capsys.readouterr().err
    assert "[build] small_area reused" in err and "[build] coverage failed" in err


def test_fetch_all_keeps_spec_order_and_isolates_failures(tmp_path, monkeypatch):
    from pipelines import refresh
    from pipelines.common.manifest import SourceSpec
    specs = [SourceSpec(source_id=f"s{i}", release_id="r", url=f"https://host{i % 3}.test/x") for i in range(6)]

    def fetch(s, data, client=None):
        if s.source_id == "s4":
            raise RuntimeError("outage")
        return SimpleNamespace(sid=s.source_id)

    monkeypatch.setattr(refresh, "fetch_release", fetch)
    monkeypatch.setattr(refresh, "validate_release", lambda m, s, d: SimpleNamespace(status="valid"))
    out = list(refresh._fetch_all(specs, tmp_path, None))
    assert [s.source_id for s, *_ in out] == [s.source_id for s in specs]
    assert [type(e).__name__ if e else None for *_, e in out] == [None] * 4 + ["RuntimeError", None]


def test_paged_release_resumes_from_intact_artifact(tmp_path, monkeypatch):
    from pipelines.common import download, paged
    from pipelines.common.manifest import SourceSpec
    spec = SourceSpec(source_id="property_records", release_id="dc_otr_sales_2026-12", url="https://example.test/layer",
                      attributes={"kind": "property_dc_sales", "fetcher": "arcgis", "fields": "SSL,SALE_PRICE"})
    calls = []

    def fake_fetch(path, *a, **k):
        calls.append(path)
        import gzip
        path.write_bytes(gzip.compress(b"SSL,SALE_PRICE\n0001 0001,100\n", mtime=0))
        return 1

    monkeypatch.setattr(paged, "fetch_to", fake_fetch)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    m1 = download.fetch_release(spec, tmp_path, client=client)
    m2 = download.fetch_release(spec, tmp_path, client=client)
    assert len(calls) == 1 and m1.sha256 == m2.sha256  # second run reuses the held release
    (tmp_path / m1.artifact_path).chmod(0o644)
    (tmp_path / m1.artifact_path).write_bytes(b"corrupt")
    m3 = download.fetch_release(spec, tmp_path, client=client)
    assert len(calls) == 2 and m3.sha256 == m1.sha256  # a damaged artifact is fetched again
