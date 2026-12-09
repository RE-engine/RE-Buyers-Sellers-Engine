"""Real-data sweep of every GET route: no server errors, no look-ahead, property-value horizons under 12 months.

Calls each read route in-process for a set of geographies and as-of dates against the current (or given) snapshot
and checks every response:
- status below 500;
- with as_of, every `available_from` in the response is on or before it;
- every property-value forecast is under 12 months ahead and every forecast response says it is experimental.

Usage: uv run python scripts/sweep.py [--data-dir data] [--snapshot snap-...] [--json]
Exit status 1 if any check fails. The token-protected operator routes (POST /data/refresh, GET /jobs/{id}) are not
called; the backend tests cover them.
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

AS_OF = (None, "2023-06-30", "2019-01-01")
GEOS = [("nation", "1"), ("region", "3"), ("state", "48"), ("county", "48453"), ("county", "51019"), ("metro", "12420"), ("metro", "19100")]
METRIC = "acs_median_home_value"


SCREEN = {"geo_type": "county", "filter": ["acs_median_home_value:lt:400000", "pep_population:gte:50000"],
          "column": "acs_median_household_income", "sort": ["acs_median_home_value:asc"], "limit": 20}


def requests(geos: list[tuple[str, str]], snapshot: str) -> list[tuple[str, dict]]:
    """(path, params) pairs; as_of is added by the caller where the route takes it."""
    out = [("/health", {}), ("/snapshots", {}), (f"/snapshots/{snapshot}/releases", {}), ("/metrics", {}),
           ("/geographies", {"q": "Texas"}), ("/observations", {"metric": METRIC, "geo_type": "county", "limit": 50}),
           ("/compare", {"geo": ["metro:12420", "metro:19100", "county:48453"], "metric": METRIC}),
           ("/coverage", {"metric": METRIC}), ("/export.csv", {"metric": METRIC, "geo_type": "state"}),
           ("/boundaries/state", {}), ("/rankings", {"metric": METRIC, "geo_type": "county", "state": "48"}),
           ("/map/county", {"metric": METRIC}), ("/forecasts/targets", {}), ("/forecasts/evaluations", {"limit": 20}),
           ("/forecasts/prospective", {}), ("/scenarios/mortgage", {"rate_pct": 6.5, "geo_type": "county", "geo_id": "48453"}),
           ("/segments", {}), ("/intelligence/expansion/events", {"limit": 5}), ("/intelligence/expansion/summary", {}),
           ("/intelligence/expansion/event-study", {}), ("/intelligence/expansion/power", {"trials": 5}),
           ("/intelligence/school-districts/status", {}), ("/intelligence/school-districts/rankings", {"state": "48"}),
           ("/intelligence/school-districts/premium-analysis", {}), ("/indices", {}), ("/data/freshness", {}),
           ("/screen", SCREEN), ("/screen.csv", SCREEN), ("/data/quality", {}), ("/data/quality", {"state": "unreliable"}),
           ("/analytics/distribution", {"metric": "acs_median_home_value"}),
           ("/calculators/seller-proceeds", {"sale_price": 400000, "commission_pct": 5}),
           ("/calculators/rent-vs-buy", {"price": 300000, "monthly_rent": 2000, "rate_pct": 6.5, "appreciation_pct": 3,
                                         "rent_growth_pct": 3, "investment_return_pct": 5, "horizon_years": 10}),
           ("/analytics/relationship", {"x": "acs_median_home_value", "y": "acs_median_household_income", "points": "false"}),
           ("/screen", {"geo_type": "metro", "filter": ["bls_unemployment_rate:lt:5", "fhfa_hpi_po_sa@quarterly:gt:0"],
                        "sort": "bls_unemployment_rate:asc", "limit": 20})]
    out += [(f"/indices/{i}", {"geo_type": gt, "limit": 20}) for i in ("buyer_demand", "seller_pressure", "market_liquidity",
            "migration_momentum", "affordability", "supply_demand_imbalance", "market_risk", "opportunity") for gt in ("county", "metro")]
    for t, g in geos:
        out += [(f"/geographies/{t}/{g}", {}), (f"/geographies/{t}/{g}/profile", {}), (f"/geographies/{t}/{g}/migration", {}),
                (f"/geographies/{t}/{g}/signals", {}), (f"/geographies/{t}/{g}/series", {"metric": METRIC}),
                (f"/geographies/{t}/{g}/forecasts", {}), (f"/reports/market/{t}/{g}", {"format": "json"})]
        if t in ("county", "metro"):
            out += [(f"/geographies/{t}/{g}/segment", {}), (f"/geographies/{t}/{g}/indices", {}),
                    ("/intelligence/school-districts/in-market", {"geo_type": t, "geo_id": g})]
        if not t.startswith("school_district"):
            out.append((f"/geographies/{t}/{g}/risk", {}))
        if t.startswith("school_district"):
            out.append((f"/intelligence/school-districts/{t}/{g}/detail", {}))
    return out


def small_area_requests(cur) -> list[tuple[str, dict]]:
    """Small-area and coverage-registry routes for one Travis County area of each type (none before transform v6)."""
    out = [("/coverage/sources", {}), ("/coverage/diagnostics", {}), ("/coverage/registry", {"geo_type": "tract"}), ("/small-areas/types", {}),
           ("/small-areas/geographies", {"geo_type": "tract", "county": "48453", "limit": 20}),
           ("/small-areas/geographies", {"geo_type": "zcta", "county": "48453"}),
           ("/small-areas/near", {"geo_type": "tract", "lat": 30.27, "lon": -97.74, "radius_miles": 3}),
           ("/small-areas/rankings", {"geo_type": "tract", "metric": METRIC, "state": "48", "limit": 20}),
           ("/small-areas/rankings", {"geo_type": "zip", "metric": "fhfa_hpi_zip5_annual_change", "limit": 20}),
           ("/small-areas/export.csv", {"geo_type": "block_group", "metric": METRIC, "county": "48453"})]
    if cur is None:
        return out
    for t, like in (("tract", "48453%"), ("block_group", "48453%"), ("zcta", "787%"), ("place", "48%"),
                    ("county_subdivision", "48453%"), ("zip", "787%"), ("permit_office", "48%"), ("micro", "%")):
        row = cur.execute("SELECT geo_id FROM small_area_geographies WHERE geo_type = ? AND geo_id LIKE ? ORDER BY geo_id LIMIT 1",
                          [t, like]).fetchone()
        if row:
            out += [(f"/small-areas/{t}/{row[0]}", {}), (f"/small-areas/{t}/{row[0]}/series", {"metric": METRIC})]
    return out


# Record-level property routes must refuse (records stay local); the sweep fails on any other status.
EXPECT_STATUS = {"/parcels/search": 403, "/transactions": 403}


def property_requests(cur) -> list[tuple[str, dict]]:
    """Property aggregates (transform v9): status, summaries at each level, refusals, and Census region metrics."""
    out = [("/parcels/status", {}), ("/parcels/search", {"q": "0001", "state": "11"}), ("/transactions", {"geo_type": "county", "geo_id": "11001"}),
           ("/observations", {"metric": "census_new_homes_sold", "geo_type": "region", "limit": 20}),
           ("/observations", {"metric": "census_rental_vacancy_rate", "geo_type": "state", "limit": 20}),
           ("/rankings", {"metric": "property_median_sale_price", "geo_type": "county", "state": "12"})]
    for gt, gid in (("state", "12"), ("state", "34"), ("county", "12086"), ("county", "24031"), ("county", "36061"),
                    ("county", "11001"), ("county", "48453")):
        out.append(("/transactions/summary", {"geo_type": gt, "geo_id": gid}))
    if cur is not None:
        row = cur.execute("""SELECT geo_id FROM small_area_observations WHERE geo_type = 'tract' AND metric_code = 'property_median_sale_price'
                             AND value IS NOT NULL ORDER BY geo_id LIMIT 1""").fetchone()
        if row:
            out += [("/transactions/summary", {"geo_type": "tract", "geo_id": row[0]}), (f"/small-areas/tract/{row[0]}", {})]
    return out


def v10_requests() -> list[tuple[str, dict]]:
    """Transform v10: FHFA NMDB (including metropolitan divisions), conforming loan limits, LODES workplace jobs."""
    return [("/geographies/metro_division/35614", {}), ("/geographies/metro_division/35614/profile", {}),
            ("/observations", {"metric": "nmdb_share_90_plus_days_past_due", "geo_type": "metro_division", "limit": 40}),
            ("/observations", {"metric": "nmdb_share_rate_below_3", "geo_type": "state", "geo_id": "06"}),
            ("/observations", {"metric": "nmdb_first_time_buyer_share", "geo_type": "region", "category": "purchase"}),
            ("/rankings", {"metric": "nmdb_share_30_89_days_past_due", "geo_type": "metro"}),
            ("/compare", {"metric": "nmdb_share_90_plus_days_past_due", "geo": ["state:36", "metro_division:35614", "metro_division:35004"]}),
            ("/rankings", {"metric": "fhfa_conforming_loan_limit", "geo_type": "county", "state": "06"}),
            ("/observations", {"metric": "lodes_jobs", "geo_type": "county", "geo_id": "48453"}),
            ("/observations", {"metric": "lodes_jobs_by_industry", "geo_type": "state", "geo_id": "26"}),
            ("/small-areas/rankings", {"geo_type": "tract", "metric": "lodes_jobs", "state": "48", "limit": 20})]


def _walk(x, key: str):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v, key)


def check(body, as_of: str | None, path: str) -> list[str]:
    problems = []
    if as_of:
        late = sorted({str(v)[:10] for v in _walk(body, "available_from") if v and str(v)[:10] > as_of})
        if late:
            problems.append(f"available_from after as_of {as_of}: {late[:3]}")
        if isinstance(body, dict) and "available_as_of" in body and not isinstance(body.get("excluded_undated_releases"), list):
            problems.append("as-of envelope without excluded_undated_releases")
    if "forecast" in path and isinstance(body, dict) and isinstance(body.get("data"), list):
        # Every published forecast of every target: per forecast (months_ahead) or the target's maximum.
        recs = [r for r in body["data"] if isinstance(r, dict) and r.get("target")
                and ({"months_ahead", "max_months_ahead", "point"} & r.keys())]
        long = [(r["target"], r.get("months_ahead", r.get("max_months_ahead"))) for r in recs
                if r.get("months_ahead", r.get("max_months_ahead")) is None or r.get("months_ahead", r.get("max_months_ahead")) >= 12]
        if long:
            problems.append(f"forecast not under 12 months: {long[:3]}")
        if recs and not any("xperimental" in n for n in body.get("notes") or []):
            problems.append("forecast response without the experimental note")
    return problems


def v11_requests() -> list[tuple[str, dict]]:
    """Transform v11: new property groups, transaction coverage, evidence levels, FEMA NRI, CFPB MPT, LODES OD."""
    out = [("/coverage/transactions", {}), ("/coverage/transactions", {"state": "09"}),
           ("/coverage/registry", {"evidence_level": "transaction_records"}),
           ("/observations", {"metric": "fema_nri_risk_score", "geo_type": "county", "geo_id": "06037"}),
           ("/observations", {"metric": "fema_nri_hazard_risk_score", "geo_type": "county", "geo_id": "12086"}),
           ("/rankings", {"metric": "fema_nri_expected_annual_loss", "geo_type": "county", "state": "22"}),
           ("/observations", {"metric": "cfpb_mortgages_90_plus_days_delinquent_pct", "geo_type": "state", "geo_id": "48"}),
           ("/rankings", {"metric": "cfpb_mortgages_30_89_days_delinquent_pct", "geo_type": "metro"}),
           ("/observations", {"metric": "lodes_commuters_outbound_to", "geo_type": "county", "geo_id": "34003"}),
           ("/rankings", {"metric": "lodes_commuters_inbound", "geo_type": "county", "state": "36"})]
    for gt, gid in (("county", "17031"), ("county", "42003"), ("state", "25"), ("county", "53033"), ("county", "27053"),
                    ("state", "09"), ("county", "09190")):
        out.append(("/transactions/summary", {"geo_type": gt, "geo_id": gid}))
    return out


def v12_requests() -> list[tuple[str, dict]]:
    """Transform v12: jurisdiction registry, aligned denominators, new evidence levels, Illinois declarations."""
    out = [("/coverage/jurisdictions", {}), ("/coverage/jurisdictions", {"status": "nondisclosure"}),
           ("/coverage/registry", {"evidence_level": "latest_sale_records"}),
           ("/coverage/registry", {"evidence_level": "modeled_estimate"}),
           ("/rankings", {"metric": "property_median_sale_price", "geo_type": "county", "state": "17"})]
    for gid in ("17043", "17167", "17201"):
        out.append(("/transactions/summary", {"geo_type": "county", "geo_id": gid}))
    return out


def v13_requests(has_panel: bool) -> list[tuple[str, dict]]:
    """Transform v13: Adams County, survey statuses, nondisclosure alternatives, the research feature panel."""
    out = [("/coverage/jurisdictions", {"status": "no_source_found"}), ("/coverage/jurisdictions", {"status": "candidate"}),
           ("/coverage/transactions", {"state": "08"}), ("/transactions/summary", {"geo_type": "county", "geo_id": "08001"})]
    if has_panel:
        out += [("/features/panel", {"geo_id": "08001"}), ("/features/panel", {"geo_id": "48201", "as_of": "2022-06-30"}),
                ("/features/panel", {"geo_id": "17031", "feature": "employment_change"}), ("/features/backtest", {}), ("/features/schema", {}),
                ("/features/panel", {"geo_id": "08001", "feature": "recorded_sales_change"})]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--snapshot")
    ap.add_argument("--json", action="store_true", help="print every result as JSON lines")
    a = ap.parse_args()
    from fastapi.testclient import TestClient

    from backend.app.main import create_app
    app = create_app(a.data_dir.resolve())
    __import__("logging").getLogger("re").setLevel("WARNING")  # no per-request access lines in the report
    store = app.state.store
    snap = store.get(a.snapshot)
    geos = list(GEOS)
    sd = snap.cursor().execute("SELECT geo_type, geo_id FROM geographies WHERE geo_type = 'school_district_unified' "
                               "AND geo_id LIKE '48%' ORDER BY geo_id LIMIT 1").fetchone()
    if sd:
        geos.append(sd)
    api_paths = app.openapi()["paths"]
    takes_as_of = {p.removeprefix("/api/v1"): any(x["name"] == "as_of" for x in ops.get("get", {}).get("parameters", []))
                   for p, ops in api_paths.items()}
    c = TestClient(app, raise_server_exceptions=False)
    status, failures, n = Counter(), [], 0
    extra = small_area_requests(snap.cursor() if snap.has_small_area() else None)
    if snap.has("property_releases"):
        extra += property_requests(snap.cursor() if snap.has_small_area() else None)
        extra += v10_requests()
        if snap.has("transaction_coverage"):
            extra += v11_requests()
        if snap.has("coverage_denominators"):
            extra += v12_requests()
            extra += v13_requests(snap.has("feature_panel"))
    for path, params in requests(geos, snap.snapshot_id) + extra:
        template = next((t for t in takes_as_of if _matches(t, path)), None)
        for as_of in AS_OF if template and takes_as_of[template] else (None,):
            p = dict(params, snapshot=snap.snapshot_id) if template and template != "/health" else dict(params)
            if as_of:
                p["as_of"] = as_of
            r = c.get(f"/api/v1{path}", params=p)
            n += 1
            status[r.status_code] += 1
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else None
            probs = ([f"status {r.status_code}"] if r.status_code >= 500 else []) + \
                ([f"status {r.status_code}, expected {EXPECT_STATUS[path]}"] if path in EXPECT_STATUS and r.status_code != EXPECT_STATUS[path] else []) + (check(body, as_of, path) if r.status_code == 200 else [])
            code = (body or {}).get("error", {}).get("code") if isinstance(body, dict) and r.status_code >= 400 else None
            if a.json:
                print(json.dumps({"path": path, "as_of": as_of, "status": r.status_code, "code": code, "problems": probs}))
            if probs:
                failures.append((path, as_of, probs))
    # Every metric the build produced has a catalog entry; the API serves only catalogued metrics.
    uncatalogued = [m for (m,) in snap.cursor().execute("SELECT DISTINCT metric_code FROM observations_by_metric ORDER BY 1").fetchall()
                    if m not in store.metric_catalog]
    if uncatalogued:
        failures.append(("configs/metrics.yaml", None, [f"metrics without a catalog entry: {uncatalogued}"]))
    summary = {"snapshot_id": snap.snapshot_id, "requests": n, "status": dict(sorted(status.items())),
               "geographies": [f"{t}:{g}" for t, g in geos], "as_of": [x or "none" for x in AS_OF], "failures": failures,
               "checked_on": str(date.today())}
    print(json.dumps(summary, indent=2))
    return 1 if failures else 0


def _matches(template: str, path: str) -> bool:
    t, p = template.split("/"), path.split("/")
    return len(t) == len(p) and all(a == b or (a.startswith("{") and a.endswith("}")) for a, b in zip(t, p))


if __name__ == "__main__":
    sys.exit(main())
