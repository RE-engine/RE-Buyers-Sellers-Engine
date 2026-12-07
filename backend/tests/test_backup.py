"""Backup, restore and integrity verification of the data record (scripts/backup.py)."""
import fcntl
import importlib.util
import tarfile
from pathlib import Path

import pytest

from backend.tests.api_fixture import build_fixture

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("backup", ROOT / "scripts" / "backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


def test_backup_restore_verify_and_tamper(tmp_path):
    data = tmp_path / "data"
    build_fixture(data)
    assert backup.verify(data)["problems"] == []
    out = tmp_path / "b.tar"
    res = backup.create(data, out)
    assert res["files"] > 0 and out.is_file() and not list(tmp_path.glob(".b.tar.*"))
    restored = tmp_path / "restored"
    with tarfile.open(out) as tar:
        names = tar.getnames()
        assert all(n.split("/")[0] in ("raw", "metadata") for n in names)  # processed output is rebuilt, not backed up
        tar.extractall(restored, filter="data")
    r = backup.verify(restored)
    assert r["problems"] == [] and r["current"] and r["artifacts"] > 0
    raw = next(p for p in (restored / "raw").rglob("*") if p.is_file())
    raw.write_bytes(raw.read_bytes() + b"x")
    next(p for p in (restored / "raw").rglob("*") if p.is_file() and p != raw).unlink()
    assert {p["problem"] for p in backup.verify(restored)["problems"]} >= {"hash_mismatch", "artifact_missing"}


def test_backup_refuses_during_ingest(tmp_path):
    data = tmp_path / "data"
    build_fixture(data)
    with open(data / ".ingest.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)  # a running refresh
        with pytest.raises(SystemExit):
            backup.create(data, tmp_path / "b.tar")
    # The file outlives every refresh; once nobody holds it, backups work again.
    assert (data / ".ingest.lock").exists() and backup.create(data, tmp_path / "b.tar")["files"] > 0
