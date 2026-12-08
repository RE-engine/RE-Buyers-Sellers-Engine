"""The OpenAPI document lists every third-pass route with a tag."""
from backend.app.main import create_app

NEW = ["/api/v1/screen", "/api/v1/screen.csv", "/api/v1/analytics/distribution", "/api/v1/analytics/relationship",
       "/api/v1/data/quality", "/api/v1/geographies/{geo_type}/{geo_id}/risk", "/api/v1/calculators/rent-vs-buy",
       "/api/v1/calculators/seller-proceeds"]


def test_new_routes_are_documented(tmp_path):
    doc = create_app(tmp_path).openapi()
    for p in NEW:
        assert p in doc["paths"] and doc["paths"][p]["get"].get("tags"), p
