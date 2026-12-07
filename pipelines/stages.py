"""Build stages: progress events and a content-keyed stage cache.

Progress: every stage prints `[build] <stage> started|done <s>|failed` to stderr (one line each, for log watchers)
and the build writes data/metadata/build_progress.json, so a long build is followed without polling for a marker
and a failure names its stage.

Cache: an expensive stage's outputs are stored once under data/cache/stages/<stage>/<key>/, where the key hashes the
stage's code version and the sha256 of every input release it reads. A later build with the same inputs (for example
after ingesting only property records) hardlinks those files instead of recomputing them, and a build that fails
after a stage finished resumes from it. Cached files are made read-only; nothing ever writes to a linked path.
Delete data/cache/stages to force a recompute; nothing else depends on it.
"""
import hashlib
import json
import os
import shutil
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Bump a stage's version when its code or output changes; the key changes and the stage is recomputed.
STAGE_VERSIONS = {"small_area": "8", "property": "4", "lodes": "3"}
STAGE_SOURCES = {
    "small_area": lambda m: m.source_id in {"acs", "fhfa_hpi", "fhfa_uad", "building_permits", "geography"},
    "property": lambda m: str(m.attributes.get("kind") or "").startswith("property_"),
    "lodes": lambda m: m.source_id == "lehd_lodes",
}


def stage_key(stage: str, manifests, extra: str = "") -> str:
    """`extra`: anything else the stage's output depends on (the property parse specs' fingerprint)."""
    ids = sorted(f"{m.source_id}/{m.release_id}@{m.sha256}" for m in manifests if STAGE_SOURCES[stage](m))
    return hashlib.sha256("\n".join([stage, STAGE_VERSIONS[stage], *ids] + ([extra] if extra else [])).encode()).hexdigest()[:24]


class Progress:
    def __init__(self, data_dir: Path, snapshot_id: str):
        self.path = data_dir / "metadata" / "build_progress.json"
        self.state = {"snapshot_id": snapshot_id, "pid": os.getpid(), "status": "running",
                      "started_at": datetime.now(timezone.utc).isoformat(), "stages": []}
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        os.replace(tmp, self.path)

    @contextmanager
    def stage(self, name: str):
        entry = {"stage": name, "status": "running", "started_at": datetime.now(timezone.utc).isoformat()}
        self.state["stages"].append(entry)
        self._save()
        print(f"[build] {name} started", file=sys.stderr, flush=True)
        t = time.perf_counter()
        try:
            yield entry
        except BaseException as e:
            entry.update(status="failed", seconds=round(time.perf_counter() - t, 1), error=f"{type(e).__name__}: {e}"[:500])
            self.state["status"] = "failed"
            self._save()
            print(f"[build] {name} failed after {entry['seconds']}s: {entry['error']}", file=sys.stderr, flush=True)
            raise
        entry.update(status=entry.get("status_override", "done"), seconds=round(time.perf_counter() - t, 1))
        entry.pop("status_override", None)
        self._save()
        print(f"[build] {name} {entry['status']} {entry['seconds']}s", file=sys.stderr, flush=True)

    def finish(self, status: str, out: Path | None = None) -> None:
        self.state.update(status=status, finished_at=datetime.now(timezone.utc).isoformat(), output=str(out) if out else None)
        self._save()


def link_tree(src: Path, dest: Path, exclude: tuple[str, ...] = ()) -> list[str]:
    """Hardlink every file under src into dest (same layout); falls back to a copy across file systems."""
    linked = []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        if rel.as_posix() in exclude or rel.name == "stage.json":
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(f, target)
        except OSError:
            shutil.copy2(f, target)
        linked.append(rel.as_posix())
    return linked


def cached(stage: str, key: str, data_dir: Path, produce, seed=None) -> tuple[Path, dict, bool]:
    """Return (cache dir, summary, reused). `produce(dir)` writes the stage's files into dir and returns a summary;
    `seed(dir)`, if given and no entry exists, may fill dir from an earlier build and return its summary (or None)."""
    root = data_dir / "cache" / "stages" / stage
    entry = root / key
    if (entry / "stage.json").is_file():
        return entry, json.loads((entry / "stage.json").read_text())["summary"], True
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".tmp-{key}-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        summary = seed(tmp) if seed else None
        reused = summary is not None
        if summary is None:
            shutil.rmtree(tmp)
            tmp.mkdir()
            summary = produce(tmp)
        for f in tmp.rglob("*"):
            if f.is_file():
                f.chmod(0o444)
        (tmp / "stage.json").write_text(json.dumps({"stage": stage, "key": key, "version": STAGE_VERSIONS[stage],
                                                     "created_at": datetime.now(timezone.utc).isoformat(),
                                                     "summary": summary}, indent=2, default=str))
        os.replace(tmp, entry)
        return entry, summary, reused
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
