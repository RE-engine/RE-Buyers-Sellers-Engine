"""FRED series (keyed) and credential handling for GET APIs: the key is sent only at request time, never stored."""
import json

import httpx
import pytest

from backend.tests.conftest import make_manifest
from pipelines.common import download
from pipelines.common.catalog import catalog_specs
from pipelines.common.manifest import SourceSpec
from pipelines.common.observations import ObservationWriter
from pipelines.fred import series as fred

KEY = "abcdef0123456789abcdef0123456789"


def test_no_key_no_fred_releases(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    assert not [s for s in catalog_specs() if s.source_id == "fred"]
    monkeypatch.setenv("FRED_API_KEY", KEY)
    specs = [s for s in catalog_specs() if s.source_id == "fred"]
    assert len(specs) == 2 * len(fred.SERIES) and all(KEY not in s.url and s.key_param == "api_key" for s in specs)


def test_key_param_sent_at_request_time_and_never_recorded(tmp_path, monkeypatch):
    seen = []

    def handler(req):
        seen.append(dict(req.url.params))
        return httpx.Response(200, json={"observations": []})
    spec = SourceSpec(source_id="fred", release_id="fred_obs_gs10", url="https://api.test/fred/series/observations?series_id=GS10",
                      key_env="FRED_API_KEY", key_param="api_key")
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(download.DownloadError, match="FRED_API_KEY is not set"):
        download.fetch_release(spec, tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv("FRED_API_KEY", KEY)
    m = download.fetch_release(spec, tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert seen[-1]["api_key"] == KEY and seen[-1]["series_id"] == "GS10"
    stored = "".join(p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())
    assert KEY not in stored and KEY not in m.model_dump_json()


def test_errors_are_redacted(tmp_path, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", KEY)
    spec = SourceSpec(source_id="fred", release_id="r", url="https://api.test/fred/x", key_env="FRED_API_KEY", key_param="api_key")
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403)))
    with pytest.raises(download.DownloadError) as e:
        download.fetch_release(spec, tmp_path, client=client, backoff=0)
    assert KEY not in str(e.value) and "***" in str(e.value) and e.value.__cause__ is None


def test_bearer_header(tmp_path, monkeypatch):
    monkeypatch.setenv("HUD_API_TOKEN", "tok123")
    seen = []

    def handler(req):
        seen.append(req.headers.get("authorization"))
        return httpx.Response(200, json={"data": {}})
    spec = SourceSpec(source_id="x", release_id="r", url="https://api.test/x", key_env="HUD_API_TOKEN", key_header="Authorization")
    download.fetch_release(spec, tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert seen == ["Bearer tok123"]


def _meta(sid, notes="", freq="M"):
    return json.dumps({"seriess": [{"id": sid, "notes": notes, "frequency_short": freq, "seasonal_adjustment_short": "SA"}]})


def test_payload_checks_refuse_copyrighted_series(tmp_path):
    p = tmp_path / "m.json"
    p.write_text(_meta("GS10", "Copyright, 2026, Somebody. Used with permission."))
    assert "copyrighted" in fred.payload_errors(p, "fred_series_meta", "GS10")[0]
    p.write_text(_meta("GS10", freq="D"))
    assert "monthly" in fred.payload_errors(p, "fred_series_meta", "GS10")[0]
    p.write_text(_meta("GS10"))
    assert fred.payload_errors(p, "fred_series_meta", "GS10") == []
    p.write_text(json.dumps({"observations": [{"date": "2026-01-01"}]}))
    assert "schema drift" in fred.payload_errors(p, "fred_observations", "GS10")[0]


def test_transform_monthly_values_and_missing_marker(tmp_path):
    meta = make_manifest(tmp_path, "fred", "fred_meta_gs10", _meta("GS10"), {"kind": "fred_series_meta", "series": "GS10"}, suffix=".json")
    obs = make_manifest(tmp_path, "fred", "fred_obs_gs10", json.dumps({"observations": [
        {"date": "2026-01-01", "value": "4.25"}, {"date": "2026-02-01", "value": "."}]}),
        {"kind": "fred_observations", "series": "GS10"}, suffix=".json")
    orphan = make_manifest(tmp_path, "fred", "fred_obs_fedfunds", json.dumps({"observations": [{"date": "2026-01-01", "value": "4"}]}),
                           {"kind": "fred_observations", "series": "FEDFUNDS"}, suffix=".json")
    w = ObservationWriter(tmp_path / "rows.tsv.gz")
    s = fred.transform([meta, obs, orphan], tmp_path, w)
    w.close()
    assert s == {"series": 1, "rows": 2, "missing": 1}  # FEDFUNDS has no metadata release: not ingested
    import gzip
    rows = [r.split("\t") for r in gzip.decompress((tmp_path / "rows.tsv.gz").read_bytes()).decode().splitlines()]
    rec = [dict(zip(rows[0], r)) for r in rows[1:]]
    assert {r["period_label"] for r in rec} == {"2026-01", "2026-02"} and rec[0]["period_end"] == "2026-01-31"
    assert rec[0]["metric_code"] == "fred_treasury_10y_rate" and rec[0]["geo_id"] == "1" and float(rec[0]["value"]) == 4.25
