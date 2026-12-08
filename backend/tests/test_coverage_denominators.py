"""Transaction coverage against aligned denominators and the evidence-level taxonomy (v12)."""
import duckdb
import pytest

from backend.app.api.coverage_registry import _shares
from pipelines import coverage

OBS = [  # source_id, product, metric_code, geo_id, period_end, release_id, value, flags
    ("population_estimates", "pep", "pep_population", "01001", "2025-07-01", "pep_v2025", 100, []),
    ("population_estimates", "pep", "pep_population", "01003", "2025-07-01", "pep_v2025", 300, []),
    ("population_estimates", "pep", "pep_population", "09110", "2025-07-01", "pep_v2025", 600, []),
    ("population_estimates", "pep", "pep_population", "01001", "2024-07-01", "pep_v2025", 90, []),
    ("population_estimates", "pep", "pep_population", "72001", "2025-07-01", "pep_v2025", 5000, []),  # not a state
    ("acs", "acs5", "acs_housing_units", "01001", "2024-12-31", "acs5_2024", 40, []),
    ("acs", "acs5", "acs_housing_units", "01003", "2024-12-31", "acs5_2024", 100, []),
    ("acs", "acs5", "acs_housing_units", "09110", "2024-12-31", "acs5_2024", 260, []),
    ("acs", "acs1", "acs_housing_units", "09110", "2025-12-31", "acs1_2025", 999, []),  # 1-year: not the denominator
    ("hmda", "hmda_lar", "hmda_purchase_originations", "01001", "2024-12-31", "hmda_2024", 1, []),
    ("hmda", "hmda_lar", "hmda_purchase_originations", "01003", "2024-12-31", "hmda_2024", 3, []),
    ("hmda", "hmda_lar", "hmda_purchase_originations", "09110", "2024-12-31", "hmda_2024", 6, []),
    ("hmda", "hmda_lar", "hmda_purchase_originations", "01001", "2025-12-31", "hmda_2025", 2, []),  # one research county
    ("property_records", "property_ct", "property_recorded_sales", "09110", "2024-12-31", "property_ct_2026-12", 50, []),
    ("property_records", "property_ct", "property_recorded_sales", "09110", "2023-12-31", "property_ct_2026-12", 40, []),
    ("property_records", "property_ma", "property_recorded_sales", "01003", "2025-12-31", "property_ma_2026-12", 20,
     ["last_sale_per_parcel"]),
    ("property_records", "property_ma", "property_median_sale_price", "01003", "2025-12-31", "property_ma_2026-12", 1e5,
     ["last_sale_per_parcel"]),
    ("fema_nri", "fema_nri", "fema_nri_risk_score", "01001", "2025-12-31", "fema_nri_2025-12", 50, []),
]


@pytest.fixture()
def out(tmp_path):
    con = duckdb.connect()
    con.execute("""CREATE TABLE o (source_id VARCHAR, product VARCHAR, metric_code VARCHAR, geo_id VARCHAR, period_end DATE,
                   release_id VARCHAR, value DOUBLE, quality_flags VARCHAR[])""")
    con.executemany("INSERT INTO o VALUES (?, ?, ?, ?, ?, ?, ?, ?)", OBS)
    con.execute(f"""COPY (SELECT source_id, product, metric_code, 'county' AS geo_type, 'census' AS geo_vintage, geo_id,
                         '' AS category, period_end, release_id, value, quality_flags FROM o) TO '{tmp_path / 'observations.parquet'}' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT DISTINCT 'county' AS geo_type, 'census' AS geo_vintage, geo_id FROM o)
                    TO '{tmp_path / 'geographies.parquet'}' (FORMAT parquet)""")
    coverage.build_registry(tmp_path)
    return tmp_path


def test_denominators_use_the_latest_nationwide_period_of_each_metric(out):
    d = {r[0]: r[1:] for r in duckdb.sql(f"SELECT measure, period_end::VARCHAR, counties, total FROM '{out / 'coverage_denominators.parquet'}'").fetchall()}
    assert d["population"] == ("2025-07-01", 3, 1000)  # Puerto Rico and older periods left out
    assert d["housing_units"] == ("2024-12-31", 3, 400)  # 5-year only
    assert d["hmda_purchase_originations"] == ("2024-12-31", 3, 10)  # 2025 has one research county: not nationwide


def _dicts(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_transaction_coverage_carries_evidence_level_and_denominators(out):
    con = duckdb.connect()
    rows = {r["county_fips"]: r for r in _dicts(con, f"SELECT * FROM '{out / 'transaction_coverage.parquet'}'")}
    assert rows["09110"]["evidence_level"] == "transaction_records" and rows["09110"]["population"] == 600
    assert rows["01003"]["evidence_level"] == "latest_sale_records" and rows["01003"]["hmda_purchase_originations"] == 3
    levels = dict(con.sql(f"SELECT source_id || ':' || product, evidence_level FROM '{out / 'coverage_registry.parquet'}' "
                          "WHERE metric_code IN ('property_median_sale_price', 'property_recorded_sales', 'fema_nri_risk_score', 'pep_population')").fetchall())
    assert levels["property_records:property_ma"] == "latest_sale_records"
    assert levels["property_records:property_ct"] == "transaction_records"
    assert levels["fema_nri:fema_nri"] == levels["population_estimates:pep"] == "modeled_estimate"
    den = {r["measure"]: r for r in _dicts(con, f"SELECT * FROM '{out / 'coverage_denominators.parquet'}'")}
    s = _shares(list(rows.values()), den)
    assert s["population"]["all"] == {"covered": 900, "share": 0.9, "unmatched": 0}
    assert s["population"]["latest_sale_records"]["share"] == 0.3 and s["hmda_purchase_originations"]["transaction_records"]["covered"] == 6
    rows["09190"] = {**rows["09110"], "county_fips": "09190", "population": None}  # a code the denominator does not know
    assert _shares(list(rows.values()), den)["population"]["all"]["unmatched"] == 1
