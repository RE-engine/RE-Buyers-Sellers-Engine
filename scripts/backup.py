"""Back up and verify the data record (docs/operations.md, "Backups and recovery").

The record is data/raw (content-addressed source files) and data/metadata (manifests, validation reports,
snapshots, CURRENT, the forecast ledger and the job database). data/processed and data/cache are rebuilt from it.

  uv run python scripts/backup.py create --out /backups/re-2026-12-06.tar   # tar of raw/ and metadata/, atomic
  uv run python scripts/backup.py verify [--data-dir data]                  # integrity check (also after a restore)

verify re-hashes every raw file named by a manifest or a snapshot entry, checks that CURRENT names a snapshot and
checks the forecast ledger's hashes. Exit 0 = intact, 1 = problems (listed as JSON).
"""
import argparse
import fcntl
import json
import os
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipelines.common.manifest import sha256_file  # noqa: E402

RECORD = ("raw", "metadata")


def verify(data_dir: Path) -> dict:
    problems: list[dict] = []
    expected: dict[str, str] = {}  # artifact path -> sha256, from manifest files and snapshot entries (full manifests)

    def expect(m: dict, where: str) -> None:
        if expected.setdefault(m["artifact_path"], m["sha256"]) != m["sha256"]:
            problems.append({"problem": "conflicting_sha256", "path": m["artifact_path"], "in": where})

    manifests = list((data_dir / "metadata" / "manifests").glob("*/*/*.json"))
    for mp in manifests:
        expect(json.loads(mp.read_text()), str(mp.relative_to(data_dir)))
    snaps = data_dir / "metadata" / "snapshots"
    current = (snaps / "CURRENT").read_text().strip() if (snaps / "CURRENT").is_file() else None
    ids = sorted(p.stem for p in snaps.glob("snap-*.json"))
    if current and current not in ids:
        problems.append({"problem": "current_snapshot_missing", "snapshot": current})
    for sid in ids:
        for rel in json.loads((snaps / f"{sid}.json").read_text()):
            expect(rel, sid)
    for path, sha in sorted(expected.items()):
        art = data_dir / path
        if not art.is_file():
            problems.append({"problem": "artifact_missing", "path": path})
        elif sha256_file(art) != sha:
            problems.append({"problem": "hash_mismatch", "path": path})
    from backend.app.forecasting import ledger
    ledger_ok, ledger_problems = ledger.verify(data_dir, adopt=False)
    problems += [{"problem": f"ledger_{p['problem']}", **{k: v for k, v in p.items() if k != "problem"}} for p in ledger_problems]
    return {"data_dir": str(data_dir), "manifests": len(manifests), "artifacts": len(expected), "snapshots": len(ids), "current": current,
            "ledger_files": len(ledger_ok), "problems": problems}


def create(data_dir: Path, out: Path) -> dict:
    # The lock file stays on disk after every refresh; only an flock on it means a writer is running. Holding it for the
    # whole backup also keeps a refresh from promoting a snapshot halfway through the archive.
    with open(data_dir / ".ingest.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("an ingest or refresh holds data/.ingest.lock; back up when it has finished") from None
        return _archive(data_dir, out)


def _archive(data_dir: Path, out: Path) -> dict:
    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    n = 0
    with tarfile.open(tmp, "w") as tar:
        for part in RECORD:
            for p in sorted((data_dir / part).rglob("*")):
                if p.is_file() and not p.name.startswith("."):
                    tar.add(p, arcname=str(p.relative_to(data_dir)), recursive=False)
                    n += 1
    os.replace(tmp, out)
    return {"out": str(out), "files": n, "bytes": out.stat().st_size}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["create", "verify"])
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    data_dir = a.data_dir.resolve()
    if a.command == "create":
        if not a.out:
            ap.error("create needs --out")
        result = create(data_dir, a.out.resolve())
        print(json.dumps(result))
        return 0
    result = verify(data_dir)
    print(json.dumps(result, indent=1))
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
