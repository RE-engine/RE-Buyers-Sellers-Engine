"""Snapshot rollback re-verifies artifacts before moving CURRENT; ingest --dry-run touches nothing."""
import subprocess
import sys
from pathlib import Path

import pytest

from backend.tests.conftest import make_manifest
from pipelines.common.snapshot import PromotionError, current_snapshot, promote_snapshot, rollback

ROOT = Path(__file__).resolve().parents[2]


def test_rollback_moves_current_only_after_verification(tmp_path):
    a = make_manifest(tmp_path, "acs", "r1", "one")
    first = promote_snapshot([a], tmp_path)
    b = make_manifest(tmp_path, "acs", "r2", "two")
    second = promote_snapshot([b], tmp_path, base=first)
    assert current_snapshot(tmp_path) == second
    assert rollback(tmp_path, first) == second and current_snapshot(tmp_path) == first
    assert rollback(tmp_path, second) == first  # and forward again: nothing was deleted
    with pytest.raises(PromotionError):
        rollback(tmp_path, "snap-0000000000000000")
    (tmp_path / a.artifact_path).write_text("tampered")
    with pytest.raises(PromotionError):
        rollback(tmp_path, first)
    assert current_snapshot(tmp_path) == second  # a refused rollback changes nothing


def test_ingest_dry_run_writes_nothing(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ingest.py"), "--source", "freddie_pmms", "--dry-run",
                        "--data-dir", str(tmp_path)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and '"to_download": 1' in r.stdout and '"action": "download"' in r.stdout
    assert list(tmp_path.iterdir()) == []  # no lock file, no raw or metadata directories
