"""Task 2 ingestion lifecycle tests. All payloads are synthetic fixtures served by httpx.MockTransport."""
from datetime import date
from pathlib import Path

import httpx
import pytest

from backend.app.services.jobs import JobStore, sanitize_error
from pipelines.common.download import DownloadError, fetch_release
from pipelines.common.manifest import SourceSpec, sha256_file
from pipelines.common.snapshot import PromotionError, current_snapshot, promote_snapshot, snapshot_releases
from pipelines.common.validation import validate_release

HEADER = "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi"
CSV = f"{HEADER}\n48,453,96,000,TX,Synthetic Total,120,200,1000\n".encode()
COLS = HEADER.split(",")


def spec(release="r1", url="https://example.test/a.csv", **kw) -> SourceSpec:
    return SourceSpec(source_id="irs_fixture", release_id=release, url=url, expected_columns=COLS, **kw)


def client_for(routes: dict[str, bytes | Exception | httpx.Response]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        v = routes[str(request.url)]
        if isinstance(v, Exception):
            raise v
        return v if isinstance(v, httpx.Response) else httpx.Response(200, content=v)

    return httpx.Client(transport=httpx.MockTransport(handler))


def ingest(s: SourceSpec, data: Path, client: httpx.Client):
    m = fetch_release(s, data, client=client, backoff=0)
    return m, validate_release(m, s, data)


def raw_files(data: Path) -> list[Path]:
    return sorted(p for p in (data / "raw").rglob("*") if p.is_file())


def test_repeat_ingest_preserves_hash(tmp_path):
    c = client_for({"https://example.test/a.csv": CSV})
    m1, r1 = ingest(spec(), tmp_path, c)
    snap1 = promote_snapshot([m1], tmp_path)
    m2, r2 = ingest(spec(), tmp_path, c)
    snap2 = promote_snapshot([m2, m2], tmp_path)  # duplicate input does not duplicate releases
    assert r1.status == r2.status == "valid"
    assert m1 == m2  # identical release identity, first manifest retained
    assert snap1 == snap2
    assert len(snapshot_releases(snap2, tmp_path)) == 1
    assert len(raw_files(tmp_path)) == 1
    assert sha256_file(tmp_path / m1.artifact_path) == m1.sha256


@pytest.mark.parametrize(
    "payload",
    [
        httpx.ReadError("connection reset"),
        httpx.Response(200, headers={"content-length": str(len(CSV) + 50)}, content=CSV),  # truncated body
        httpx.Response(503, content=b"unavailable"),
    ],
)
def test_interrupted_download_never_promotes(tmp_path, payload):
    with pytest.raises(DownloadError):
        fetch_release(spec(), tmp_path, client=client_for({"https://example.test/a.csv": payload}), backoff=0)
    assert raw_files(tmp_path) == []  # no partial or temporary file remains
    assert current_snapshot(tmp_path) is None


def test_schema_drift_quarantines(tmp_path):
    drifted = CSV.replace(b"agi", b"agi_thousands")
    c = client_for({"https://example.test/a.csv": drifted})
    m, report = ingest(spec(), tmp_path, c)
    assert report.status == "quarantined"
    assert any("schema drift" in e for e in report.errors)
    with pytest.raises(PromotionError, match="quarantined"):
        promote_snapshot([m], tmp_path)
    assert (tmp_path / m.artifact_path).read_bytes() == drifted  # original kept unchanged for inspection
    assert current_snapshot(tmp_path) is None


def test_unknown_publication_excluded_as_of(tmp_path):
    c = client_for({
        "https://example.test/a.csv": CSV,
        "https://example.test/b.csv": CSV + b"48,453,97,000,TX,Synthetic US,100,150,900\n",
        "https://example.test/c.csv": CSV + b"48,453,98,000,TX,Synthetic Foreign,20,50,100\n",
    })
    ms = [
        ingest(spec("dated", "https://example.test/a.csv", published_at=date(2021, 5, 25)), tmp_path, c)[0],
        ingest(spec("unknown", "https://example.test/b.csv"), tmp_path, c)[0],
        ingest(spec("later", "https://example.test/c.csv", published_at=date(2024, 6, 1)), tmp_path, c)[0],
    ]
    snap = promote_snapshot(ms, tmp_path)
    assert len(snapshot_releases(snap, tmp_path)) == 3
    assert [r.release_id for r in snapshot_releases(snap, tmp_path, date(2023, 1, 1))] == ["dated"]


def test_last_valid_snapshot_survives_failure(tmp_path):
    good = ingest(spec(), tmp_path, client_for({"https://example.test/a.csv": CSV}))[0]
    snap = promote_snapshot([good], tmp_path)
    snap_file = tmp_path / "metadata" / "snapshots" / f"{snap}.json"
    before = snap_file.read_bytes()

    # A revised payload that no longer matches its pinned hash is quarantined.
    revised = CSV.replace(b"120", b"121")
    pinned = spec("r2", "https://example.test/b.csv", expected_sha256=good.sha256)
    bad, report = ingest(pinned, tmp_path, client_for({"https://example.test/b.csv": revised}))
    assert report.status == "quarantined"
    with pytest.raises(PromotionError):
        promote_snapshot([good, bad], tmp_path)

    # Corruption after validation is caught at promotion time.
    other = ingest(spec("r3", "https://example.test/c.csv"), tmp_path, client_for({"https://example.test/c.csv": CSV + b"\n"}))[0]
    (tmp_path / other.artifact_path).write_bytes(b"tampered")
    with pytest.raises(PromotionError, match="changed since validation"):
        promote_snapshot([good, other], tmp_path)

    # Download outage leaves everything in place.
    with pytest.raises(DownloadError):
        fetch_release(spec("r4", "https://example.test/d.csv"), tmp_path,
                      client=client_for({"https://example.test/d.csv": httpx.ConnectError("down")}), backoff=0)

    assert current_snapshot(tmp_path) == snap
    assert snap_file.read_bytes() == before
    assert sha256_file(tmp_path / good.artifact_path) == good.sha256


def test_rejects_non_https_and_unvalidated(tmp_path):
    with pytest.raises(DownloadError, match="https"):
        fetch_release(spec(url="http://example.test/a.csv"), tmp_path)
    m = fetch_release(spec(), tmp_path, client=client_for({"https://example.test/a.csv": CSV}), backoff=0)
    with pytest.raises(PromotionError, match="not validated"):
        promote_snapshot([m], tmp_path)


def test_job_lifecycle_sanitizes_errors(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job = store.create("ingest", input_snapshot_id="snap-a")
    assert store.start(job.id).status == "running"
    failed = store.fail(job.id, "GET https://api.census.gov/data?get=NAME&key=SECRET123 failed")
    assert failed.status == "failed" and "SECRET123" not in failed.error and failed.finished_at
    ok = store.succeed(store.create("ingest").id, "snap-b")
    assert ok.status == "succeeded" and ok.output_snapshot_id == "snap-b"
    assert sanitize_error("x" * 1000) == "x" * 500
    store.close()
