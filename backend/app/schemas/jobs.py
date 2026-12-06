from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Job(BaseModel):
    id: int
    kind: str
    status: Literal["queued", "running", "succeeded", "failed"]
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None  # sanitized: no credentials, bounded length
    input_snapshot_id: str | None = None
    output_snapshot_id: str | None = None
