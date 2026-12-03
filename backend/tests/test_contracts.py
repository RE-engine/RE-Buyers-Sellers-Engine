from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.main import create_app
from backend.app.schemas.data import Observation
from backend.app.services.store import Store
from pipelines.census.acs import ingest_bytes


def seed(root):
    ingest_bytes(
        Path("tests/fixtures/acs_counties_synthetic.json").read_bytes(),
        year=2023,
        root=root,
        synthetic=True,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"unit": "housing_units"},
        {"metric_code": "unknown"},
        {"value": -1},
        {"period_start": "2024-01-01"},
        {"value": None, "missing_reason": None},
        {"value": 10, "missing_reason": "missing"},
    ],
)
def test_observation_rejects_inconsistent_contract(tmp_path, change):
    seed(tmp_path)
    row = next(r for r in Store(tmp_path).observations() if r["metric_code"] == "population")
    with pytest.raises(ValidationError):
        Observation.model_validate({**row, **change})


def test_api_has_typed_models_and_uniform_errors(tmp_path):
    client = TestClient(create_app(tmp_path))
    spec = client.get("/openapi.json").json()
    schema = spec["paths"]["/api/v1/geographies"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert schema["$ref"].endswith("/GeographyPage")
    for url, code in [
        ("/api/v1/geographies?limit=0", "validation_error"),
        ("/api/v1/markets/nope/profile", "not_found"),
    ]:
        response = client.get(url)
        assert response.json()["error"]["code"] == code
        assert isinstance(response.json()["error"]["message"], str)
    invalid = client.get("/api/v1/geographies?limit=secret-input").json()
    assert "secret-input" not in str(invalid)


def test_metric_catalog_and_snapshot_preserving_filtered_pagination(tmp_path):
    seed(tmp_path)
    client = TestClient(create_app(tmp_path))
    catalog = client.get("/api/v1/metrics").json()
    assert {m["code"]: m["unit"] for m in catalog["items"]} == {
        "population": "persons",
        "households": "households",
        "housing_units": "housing_units",
        "migration_inflow": "persons",
        "migration_outflow": "persons",
    }
    first = client.get("/api/v1/geographies?limit=1").json()
    assert first["next_offset"] == 1
    snapshot = first["snapshot_id"]
    ingest_bytes(
        Path("tests/fixtures/acs_counties_synthetic.json").read_bytes(),
        year=2022,
        root=tmp_path,
        synthetic=True,
    )
    second = client.get(f"/api/v1/geographies?limit=1&offset=1&snapshot_id={snapshot}").json()
    assert second["snapshot_id"] == snapshot and second["items"][0]["year"] == 2023
    assert second["next_offset"] is None
    search = client.get("/api/v1/geographies?q=valley").json()
    assert search["total"] == 1 and search["items"][0]["id"] == "county:06065"


def test_schema_stays_stable_across_new_year_but_runtime_bound_updates(tmp_path, monkeypatch):
    from datetime import date

    from backend.app import main

    original = create_app(tmp_path).openapi()

    monkeypatch.setattr(main, "current_year", lambda: date.today().year + 1)
    assert create_app(tmp_path).openapi() == original
    client = TestClient(create_app(tmp_path))
    response = client.get(f"/api/v1/markets/missing/profile?year={date.today().year + 2}")
    assert response.status_code == 422


def test_export_contract_is_csv(tmp_path):
    spec = create_app(tmp_path).openapi()
    content = spec["paths"]["/api/v1/markets/{market}/export.csv"]["get"]["responses"]["200"][
        "content"
    ]
    assert "text/csv" in content and "application/json" not in content


def test_profile_and_csv_reject_invalid_stored_observation(tmp_path, monkeypatch):
    seed(tmp_path)
    original = Store.observations

    def bad_rows(self, *args, **kwargs):
        rows = original(self, *args, **kwargs)
        rows[0]["value"] = -42
        return rows

    monkeypatch.setattr(Store, "observations", bad_rows)
    client = TestClient(create_app(tmp_path), raise_server_exceptions=False)
    for suffix in ["profile", "export.csv"]:
        response = client.get("/api/v1/markets/county:06037/" + suffix)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "storage_unavailable"
