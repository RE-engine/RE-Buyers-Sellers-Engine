"""One background refresh at a time inside the API process (POST /api/v1/data/refresh)."""
import fcntl
import threading
from collections.abc import Callable
from pathlib import Path

from backend.app.services.jobs import JobStore
from pipelines.common.snapshot import current_snapshot
from pipelines.refresh import Busy


def _default_run(data: Path, job_id: int, sources: list[str]) -> None:
    from pipelines.common.catalog import all_specs, select
    from pipelines.refresh import policy, refresh
    pol = policy()
    specs = select(all_specs(), set(sources) or set(pol), set(), ())
    refresh(data, specs, {k: v.get("min_interval_hours", 0) for k, v in pol.items()}, job_id)


class RefreshRunner:
    def __init__(self, data_dir: Path, run: Callable[[Path, int, list[str]], None] = _default_run):
        self.data_dir, self._run = data_dir, run
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _jobs(self) -> JobStore:
        return JobStore(self.data_dir / "metadata" / "jobs.sqlite")  # one connection per use: sqlite is per-thread

    def _writer_free(self) -> bool:
        """Probe the cross-process ingest lock (a CLI ingest or refresh may hold it)."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with open(self.data_dir / ".ingest.lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            fcntl.flock(f, fcntl.LOCK_UN)
            return True

    def submit(self, sources: list[str]) -> int:
        with self._lock:
            if (self._thread and self._thread.is_alive()) or not self._writer_free():
                raise Busy("a refresh or ingest is already running")
            js = self._jobs()
            try:
                job_id = js.create("refresh", input_snapshot_id=current_snapshot(self.data_dir)).id
            finally:
                js.close()
            self._thread = threading.Thread(target=self._work, args=(job_id, sources), name=f"refresh-{job_id}", daemon=True)
            self._thread.start()
            return job_id

    def _work(self, job_id: int, sources: list[str]) -> None:
        try:
            self._run(self.data_dir, job_id, sources)
        except Exception as e:  # the job record, not a log on the server console, is where failures are reported
            js = self._jobs()
            try:
                if js.get(job_id).status in ("queued", "running"):
                    js.fail(job_id, f"{type(e).__name__}: {e}")
            finally:
                js.close()

    def job(self, job_id: int):
        js = self._jobs()
        try:
            return js.get(job_id)
        finally:
            js.close()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)
