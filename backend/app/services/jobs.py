"""SQLite job state for the single local ingestion writer."""
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from backend.app.schemas.jobs import Job

_SECRET = re.compile(r"(?i)([?&](?:key|api_key|apikey|token|access_token)=)[^&\s'\"]+")


def sanitize_error(text: str, limit: int = 500) -> str:
    return _SECRET.sub(r"\1***", text)[:limit]


class JobStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY, kind TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed')),
                created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT,
                input_snapshot_id TEXT, output_snapshot_id TEXT)"""
        )
        self.db.commit()

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def get(self, job_id: int) -> Job:
        return Job(**dict(self.db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()))

    def create(self, kind: str, input_snapshot_id: str | None = None) -> Job:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO jobs (kind, status, created_at, input_snapshot_id) VALUES (?, 'queued', ?, ?)",
                (kind, self._now(), input_snapshot_id),
            )
        return self.get(cur.lastrowid)

    def start(self, job_id: int) -> Job:
        with self.db:
            self.db.execute("UPDATE jobs SET status='running', started_at=? WHERE id=?", (self._now(), job_id))
        return self.get(job_id)

    def succeed(self, job_id: int, output_snapshot_id: str | None) -> Job:
        with self.db:
            self.db.execute(
                "UPDATE jobs SET status='succeeded', finished_at=?, output_snapshot_id=? WHERE id=?",
                (self._now(), output_snapshot_id, job_id),
            )
        return self.get(job_id)

    def fail(self, job_id: int, error: str) -> Job:
        with self.db:
            self.db.execute(
                "UPDATE jobs SET status='failed', finished_at=?, error=? WHERE id=?",
                (self._now(), sanitize_error(error), job_id),
            )
        return self.get(job_id)

    def close(self) -> None:
        self.db.close()
