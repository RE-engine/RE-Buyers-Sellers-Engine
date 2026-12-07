"""Task 11 end-to-end: synthetic sources served by httpx.MockTransport go through ingestion, validation, promotion,
the real build and the API (search, profile, series, comparison, CSV export), then through failure cases. Invented data."""
import csv
import io
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from pipelines.build import build
from pipelines.common.download import DownloadError, fetch_release
from pipelines.common.manifest import SourceSpec
from pipelines.common.snapshot import PromotionError, current_snapshot, promote_snapshot
from pipelines.common.validation import validate_release

API = "/api/v1"
LM = "Wed, 25 Mar 2026 12:00:00 GMT"


def pep_csv(vintage: int, scale: int = 1) -> bytes:
    years = list(range(2020, vintage + 1))
    cols = ["SUMLEV", "STATE", "COUNTY", "STNAME", "CTYNAME"] + [f"POPESTIMATE{y}" for y in years] + \
           [f"{c}{y}" for c in ("INTERNATIONALMIG", "DOMESTICMIG", "NETMIG", "NATURALCHG") for y in years]
    rows = [("050", "48", "453", "Travis County", 1000), ("050", "48", "491", "Williamson County", 600)]
    body = [",".join([lvl, st, co, "Texas", name] + [str(base * scale + 10 * i) for i, _ in enumerate(years)] +
                     ["5"] * (4 * len(years))) for lvl, st, co, name, base in rows]
    return (",".join(cols) + "\n" + "\n".join(body) + "\n").encode()


def spec(vintage: int) -> SourceSpec:
    return SourceSpec(source_id="population_estimates", release_id=f"co_est{vintage}", url=f"https://example.test/co-est{vintage}.csv",
                      required_columns=["SUMLEV", "STATE", "COUNTY", f"POPESTIMATE{vintage}"],
                      attributes={"kind": "pep_county", "vintage": vintage})


def serve(routes: dict[str, bytes | httpx.Response]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        v = routes[str(request.url)]
        return v if isinstance(v, httpx.Response) else httpx.Response(200, content=v, headers={"last-modified": LM})
    return httpx.Client(transport=httpx.MockTransport(handler))


def ingest(specs: list[SourceSpec], data: Path, client: httpx.Client) -> str:
    """The scripts/ingest.py sequence: fetch, validate, promote on top of CURRENT only if every release is valid."""
    manifests = []
    for s in specs:
        m = fetch_release(s, data, client=client, backoff=0)
        assert validate_release(m, s, data).status == "valid"
        manifests.append(m)
    return promote_snapshot(manifests, data, base=current_snapshot(data))


@pytest.fixture
def served(tmp_path):
    sid = ingest([spec(2021)], tmp_path, serve({spec(2021).url: pep_csv(2021)}))
    build(sid, tmp_path)
    return tmp_path, sid, TestClient(create_app(tmp_path, ui_dir=tmp_path / "no-ui"))


def test_ingest_build_and_journey(served):
    data, sid, c = served
    h = c.get(f"{API}/health").json()
    assert (h["data_status"], h["current_snapshot"]) == ("ready", sid)
    hits = c.get(f"{API}/geographies", params={"q": "Travis"}).json()["data"]
    assert [(h["geo_type"], h["geo_id"]) for h in hits] == [("county", "48453")]
    prof = c.get(f"{API}/geographies/county/48453/profile").json()
    pop = next(o for o in prof["data"]["population_estimates"] if o["metric_code"] == "pep_population")
    assert pop["value"] == 1010 and pop["available_from"] == "2026-03-25" and pop["release_id"] == "pep_v2021"
    seg = c.get(f"{API}/geographies/county/48453/series", params={"metric": "pep_population"}).json()["data"]["segments"]
    assert [p["value"] for p in seg[0]["points"]] == [1000, 1010]
    cmp = c.get(f"{API}/compare", params=[("geo", "county:48453"), ("geo", "county:48491"), ("metric", "pep_population")]).json()["data"]
    assert cmp["release_id"] == "pep_v2021" and [v["value"] for v in cmp["values"]] == [1010, 610]
    assert cmp["differences"][0]["difference"] == 400 and cmp["differences"][0]["significant_90"] is None  # no MOE, not testable
    r = c.get(f"{API}/export.csv", params={"geo_type": "county", "geo_id": "48453", "metric": "pep_population"})
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and all(x["snapshot_id"] == sid and "Population Estimates Program" in x["attribution"] for x in rows)
    # As of before the source's Last-Modified date nothing was available yet.
    assert c.get(f"{API}/geographies/county/48453/profile", params={"as_of": "2026-03-01"}).status_code == 404


def test_source_outage_keeps_serving_the_last_snapshot(served):
    data, sid, c = served
    down = serve({spec(2022).url: httpx.Response(503, content=b"maintenance")})
    with pytest.raises(DownloadError):
        ingest([spec(2022)], data, down)
    assert current_snapshot(data) == sid
    assert c.get(f"{API}/geographies/county/48453/profile").status_code == 200


def test_corrupted_artifact_blocks_promotion(served):
    data, sid, c = served
    raw = next((data / "raw" / "population_estimates").rglob("*.csv"))
    raw.write_bytes(raw.read_bytes().replace(b"1010", b"9999"))  # tampered after promotion
    with pytest.raises(PromotionError):
        ingest([spec(2022)], data, serve({spec(2022).url: pep_csv(2022)}))
    assert current_snapshot(data) == sid
    assert c.get(f"{API}/geographies/county/48453/profile").json()["data"]["population_estimates"]  # built data still served


def test_new_snapshot_is_picked_up_and_old_one_stays_readable(served):
    data, old, c = served
    assert c.get(f"{API}/geographies/county/48453/profile").json()["snapshot_id"] == old  # opens and caches old
    new = ingest([spec(2022)], data, serve({spec(2022).url: pep_csv(2022, scale=2)}))
    assert new != old
    # Promoted but not built: the running API reports it instead of serving stale or partial data.
    assert c.get(f"{API}/health").json()["data_status"] == "not_built"
    assert c.get(f"{API}/geographies/county/48453/profile").status_code == 409
    build(new, data)
    p = c.get(f"{API}/geographies/county/48453/profile").json()
    assert p["snapshot_id"] == new
    assert {o["release_id"] for o in p["data"]["population_estimates"]} == {"pep_v2022"}
    old_p = c.get(f"{API}/geographies/county/48453/profile", params={"snapshot_id": old}).json()
    assert {o["release_id"] for o in old_p["data"]["population_estimates"]} == {"pep_v2021"}


def test_fresh_install_starts_with_clear_status(tmp_path):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<!doctype html><title>ui</title>")
    c = TestClient(create_app(tmp_path / "empty-data", ui_dir=ui))
    assert c.get(f"{API}/health").json()["data_status"] == "no_snapshot"
    assert c.get(f"{API}/geographies").json()["error"]["code"] == "snapshot_not_found"
    assert c.get("/").status_code == 200  # the UI loads and explains the missing data
