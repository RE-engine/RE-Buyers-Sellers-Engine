"""Shared synthetic fixtures. Every payload here is invented test data, not source data."""
import hashlib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import ValidationReport, report_path, write_atomic

if TYPE_CHECKING:
    import duckdb


def make_manifest(data_dir: Path, source_id: str, release_id: str, content: bytes | str, attributes: dict | None = None,
                  suffix: str = ".csv", published_at: date | None = None, last_modified: datetime | None = None,
                  validated: bool = True) -> ReleaseManifest:
    raw = content.encode() if isinstance(content, str) else content
    sha = hashlib.sha256(raw).hexdigest()
    rel = Path("raw") / source_id / release_id / f"{sha}{suffix}"
    (data_dir / rel).parent.mkdir(parents=True, exist_ok=True)
    (data_dir / rel).write_bytes(raw)
    m = ReleaseManifest(source_id=source_id, release_id=release_id, source_url=f"https://example.test/{release_id}",
                        sha256=sha, retrieved_at=datetime(2026, 12, 5, tzinfo=UTC), published_at=published_at,
                        availability_status="available", schema_version="1", artifact_path=str(rel), bytes=len(raw),
                        last_modified=last_modified, attributes=attributes or {})
    if validated:
        write_atomic(report_path(data_dir, m), ValidationReport(
            source_id=source_id, release_id=release_id, sha256=sha, status="valid", errors=[],
            checked_at=datetime(2026, 12, 5, tzinfo=UTC)).model_dump_json())
    return m


@pytest.fixture
def mk(tmp_path):
    def _mk(*a, **kw):
        return make_manifest(tmp_path, *a, **kw)
    return _mk


def run_transform(tmp_path: Path, fn) -> "duckdb.DuckDBPyConnection":
    """Run a transform into a fresh writer and return a DuckDB connection with table `observations`."""
    import duckdb

    from pipelines.common.observations import ObservationWriter, load_observations

    w = ObservationWriter(tmp_path / "obs.tsv")
    fn(w)
    w.close()
    con = duckdb.connect()
    load_observations(con, tmp_path / "obs.tsv")
    return con


def one(con, sql: str, *params):
    rows = con.execute(sql, list(params)).fetchall()
    assert len(rows) == 1, rows
    return rows[0]
