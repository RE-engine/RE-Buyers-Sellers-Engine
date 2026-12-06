"""The guards that keep bad data out: validation, the observation writer, promotion and atomic writes.

Coverage measurement (docs/progress.md) showed these failure paths untested; each test drives one guard to its
rejection and checks that nothing partial is left behind.
"""
import io
import zipfile
from datetime import date

import duckdb
import pytest

from backend.tests.conftest import make_manifest
from pipelines.common import manifest as manifest_mod
from pipelines.common.manifest import SourceSpec, write_atomic
from pipelines.common.observations import ObservationWriter, Provenance, load_observations
from pipelines.common.snapshot import PromotionError, promote_snapshot, snapshot_releases
from pipelines.common.validation import validate_release


def spec(release_id="r1", **kw) -> SourceSpec:
    return SourceSpec(source_id="src", release_id=release_id, url="https://example.test/f", **kw)


def zipped(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in members.items():
            z.writestr(k, v)
    return buf.getvalue()


@pytest.mark.parametrize("make,sp,needle", [
    (lambda mk: mk("src", "other", "a,b\n1,2\n"), spec(), "manifest does not match spec"),
    (lambda mk: mk("src", "r1", "a,b\n1,2\n"), spec(expected_sha256="0" * 64), "pinned sha256"),
    (lambda mk: mk("src", "r1", "a,b\n1,2\n"), spec(expected_columns=["a", "c"]), "schema drift: header"),
    (lambda mk: mk("src", "r1", "A,b\n1,2\n"), spec(required_columns=["a", "z"]), "missing required columns ['z']"),
    (lambda mk: mk("src", "r1", zipped({"x.csv": b"1"}), suffix=".zip"), spec(required_members=["x.csv", "y.csv"]), "missing members ['y.csv']"),
    (lambda mk: mk("src", "r1", b"PK\x03\x04garbage", suffix=".zip"), spec(required_members=["x.csv"]), "not a valid zip archive"),
])
def test_validation_quarantines_each_kind_of_bad_release(tmp_path, mk, make, sp, needle):
    m = make(mk)
    r = validate_release(m, sp, tmp_path)
    assert r.status == "quarantined" and any(needle in e for e in r.errors), r.errors


def test_validation_catches_a_corrupt_member_and_a_changed_or_missing_artifact(tmp_path, mk):
    raw = bytearray(zipped({"x.csv": b"a,b\n" + b"1,2\n" * 2000}))
    good = mk("src", "r1", bytes(raw), suffix=".zip")
    assert validate_release(good, spec(required_members=["x.csv"]), tmp_path).status == "valid"
    # Flip bytes inside the compressed member: the archive still opens, but its CRC check must fail.
    i = raw.index(b"x.csv") + 40
    raw[i:i + 16] = bytes(16)
    bad = mk("src", "r1", bytes(raw), suffix=".zip")
    r = validate_release(bad, spec(required_members=["x.csv"]), tmp_path)
    assert r.status == "quarantined" and any("corrupt" in e or "not a valid zip" in e for e in r.errors), r.errors
    # The artifact changed on disk after its manifest was written, or vanished.
    p = tmp_path / good.artifact_path
    p.write_bytes(b"tampered")
    assert "artifact hash differs from manifest" in validate_release(good, spec(), tmp_path).errors
    p.unlink()
    assert validate_release(good, spec(), tmp_path).errors == ["artifact missing"]


def _prov(tmp_path) -> Provenance:
    m = make_manifest(tmp_path, "src", "r1", "x", published_at=date(2026, 1, 1))
    return Provenance.of([m], "r1", "p")


BASE = dict(geo_type="county", geo_id="48453", geo_vintage="census", metric_code="m", period_start=date(2024, 1, 1),
            period_end=date(2024, 12, 31), period_label="2024", unit="x", observation_type="observed")


@pytest.mark.parametrize("kw,needle", [
    (dict(value=None), "needs a missing_reason"),
    (dict(value=1.0, missing_reason="suppressed_by_source"), "value with missing_reason"),
    (dict(value=float("nan")), "NaN value"),
    (dict(value=1.0, category="a\tb"), "unsafe text"),
    (dict(value=1.0, period_label="2024\n"), "unsafe text"),
    (dict(value=1.0, category="\\N"), "unsafe text"),  # the TSV null marker can never be a real category
])
def test_observation_writer_rejects_values_that_would_misrepresent_data(tmp_path, kw, needle):
    w = ObservationWriter(tmp_path / "o.tsv")
    with pytest.raises(ValueError, match=needle):
        w.add(_prov(tmp_path), **{**BASE, **kw})
    w.close()
    assert w.rows == 0


def test_duplicate_observation_keys_fail_the_load(tmp_path):
    w = ObservationWriter(tmp_path / "o.tsv")
    p = _prov(tmp_path)
    w.add(p, **BASE, value=1.0)
    w.add(p, **BASE, value=2.0)  # same key, different value: never silently de-duplicated
    w.close()
    with pytest.raises(ValueError, match="duplicate observation keys"):
        load_observations(duckdb.connect(), tmp_path / "o.tsv")


def test_promotion_refuses_empty_conflicting_and_unknown_inputs(tmp_path):
    with pytest.raises(PromotionError, match="no releases"):
        promote_snapshot([], tmp_path)
    a = make_manifest(tmp_path, "src", "r1", "one")
    b = make_manifest(tmp_path, "src", "r1", "two")
    with pytest.raises(PromotionError, match="conflicting payloads"):
        promote_snapshot([a, b], tmp_path)
    with pytest.raises(KeyError, match="invalid snapshot"):
        snapshot_releases("../etc/passwd", tmp_path)
    with pytest.raises(KeyError, match="unknown snapshot"):
        snapshot_releases("snap-0000000000000000", tmp_path)
    unvalidated = make_manifest(tmp_path, "src", "r2", "three", validated=False)
    with pytest.raises(PromotionError, match="not validated"):
        promote_snapshot([unvalidated], tmp_path)


def test_atomic_write_leaves_the_old_file_and_no_temporary_on_failure(tmp_path, monkeypatch):
    target = tmp_path / "f.json"
    write_atomic(target, "old")

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(manifest_mod.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        write_atomic(target, "new")
    assert target.read_text() == "old" and [p.name for p in tmp_path.iterdir()] == ["f.json"]
