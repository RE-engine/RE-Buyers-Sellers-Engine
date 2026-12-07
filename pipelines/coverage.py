"""Coverage registry: measured coverage of every source, product, metric, geography type and vintage in one build.

Written once per build to coverage_registry.parquet (served by GET /api/v1/coverage/registry). Everything is counted
from the processed rows; nothing is assumed. Products are kept apart (ACS 1-year covers only areas of 65,000+
people, the 5-year every area), so a series is source x product x metric x type x vintage. For each series:
- geographies: areas with any row; with_value: areas with a non-null value in any release;
- latest_*: the same for the latest period's release only (the cross-section a user sees);
- universe: areas of that type and vintage in the build's geography lists (ACS geography lists, Gazetteer, FHFA files),
  so coverage_share = latest_with_value / universe. Null where no independent list exists (USPS ZIP codes);
- states_50_dc: how many of the 50 states and DC have at least one value; missing_states lists the rest;
- unreliable: latest values graded CV over 30% (ACS only).
States are derived from GEOIDs (nested types), from the ZCTA-county relationship file (ZCTAs) or not at all (ZIPs).

Each series also carries `evidence_level`, so transaction-level coverage is never confused with aggregate coverage:
- transaction_records: statistics this engine computed from every recorded sale of approved jurisdictions (full
  history, a roll year's sales file or a rolling window);
- latest_sale_records: the same from rolls that keep only each parcel's most recent sale (survivorship-biased);
- parcel_roll: assessment-roll characteristics and assessed values of those jurisdictions (never prices);
- loan_records: statistics computed here from loan-level HMDA records (loans, not sales);
- modeled_estimate: values a publisher's model produces rather than counts (Census population estimates, FEMA risk
  index); this engine's forecasts are modeled too and are served apart (/forecasts);
- published_aggregate: statistics and indexes as the publisher released them (surveys, administrative totals,
  sample statistics, price indexes, benchmarks).
transaction_coverage.parquet lists, per county, the recorded-sales statistics actually published: jurisdiction
group, history kind (full, last sale per parcel, roll-year file, rolling window), evidence level, first and last
year, the latest year's sales count, whether tract statistics exist, and the county's denominators.
coverage_denominators.parquet holds the aligned national denominators (50 states and DC, current county-equivalents,
so Connecticut's planning regions): population (PEP), housing units (ACS 5-year) and home-purchase loan
originations (HMDA, a proxy for transaction volume that leaves out cash sales). Each is taken at its latest period
that covers at least NATIONWIDE_SHARE of the counties the metric ever covers (HMDA files of single research
counties do not count as a nationwide year).
"""
from pathlib import Path

import duckdb

from pipelines.common.sql import SPILL_CAP, path_literal
from pipelines.geography.keys import STATES_AND_DC

SALE_METRICS = ("property_recorded_sales", "property_median_price_per_sqft", "property_turnover_rate")
MODELED_SOURCES = ("population_estimates", "fema_nri")
EVIDENCE_LEVELS = ("transaction_records", "latest_sale_records", "parcel_roll", "loan_records", "modeled_estimate",
                   "published_aggregate")
EVIDENCE_EXPR = f"""CASE WHEN r.source_id = 'property_records' AND (r.metric_code IN {SALE_METRICS} OR r.metric_code LIKE 'property_%sale_price')
                         THEN CASE WHEN list_contains(ls.products, r.product) THEN 'latest_sale_records' ELSE 'transaction_records' END
                         WHEN r.source_id = 'property_records' THEN 'parcel_roll'
                         WHEN r.source_id = 'hmda' THEN 'loan_records'
                         WHEN r.source_id IN {MODELED_SOURCES} THEN 'modeled_estimate'
                         ELSE 'published_aggregate' END"""
# measure -> (source_id, metric_code, product or None)
DENOMINATORS = {"population": ("population_estimates", "pep_population", None),
                "housing_units": ("acs", "acs_housing_units", "acs5"),
                "hmda_purchase_originations": ("hmda", "hmda_purchase_originations", None)}
NATIONWIDE_SHARE = 0.9
HISTORY_FLAGS = (("last_sale_per_parcel", "last_sale_per_parcel"), ("roll_year_sales_file", "roll_year_sales_file"),
                 ("rolling_window_sales_file", "rolling_window"))
STATE_EXPR = """CASE WHEN geo_type = 'state' THEN geo_id
                     WHEN geo_type IN ('county', 'tract', 'block_group', 'county_subdivision', 'place', 'permit_office',
                                       'school_district_unified', 'school_district_elementary', 'school_district_secondary')
                          THEN left(geo_id, 2) END"""


def build_registry(out: Path) -> dict:
    con = duckdb.connect(config={"memory_limit": "1GB", "temp_directory": str(out / "spill_coverage"),
                                 "max_temp_directory_size": SPILL_CAP})
    try:
        parts = [f"""SELECT source_id, product, metric_code, geo_type, geo_vintage, geo_id, category, period_end, release_id, value,
                            quality_flags FROM read_parquet({path_literal(out / 'observations.parquet')})"""]
        geos = [f"SELECT geo_type, geo_vintage, geo_id FROM read_parquet({path_literal(out / 'geographies.parquet')})"]
        zcta_state = "SELECT NULL::VARCHAR AS geo_id, NULL::VARCHAR AS st WHERE false"
        if (out / "small_area").is_dir():
            rel = [path_literal(out / "small_area_releases.parquet")] + \
                [path_literal(out / f"{n}_releases.parquet") for n in ("property", "lodes") if (out / f"{n}_releases.parquet").is_file()]
            parts.append(f"""SELECT r.source_id, r.product, o.metric_code, o.geo_type, o.geo_vintage, o.geo_id,
                                    o.category, o.period_end, o.release_id, o.value, o.quality_flags
                             FROM read_parquet({path_literal(out / 'small_area' / '*' / '*.parquet')}, hive_partitioning = true, union_by_name = true) o
                             JOIN read_parquet([{', '.join(rel)}]) r USING (release_id)""")
            geos.append(f"SELECT geo_type, geo_vintage, geo_id FROM read_parquet({path_literal(out / 'small_area_geographies.parquet')})")
            zcta_state = f"""SELECT DISTINCT from_id AS geo_id, left(to_id, 2) AS st
                             FROM read_parquet({path_literal(out / 'small_area_relationships.parquet')}) WHERE from_type = 'zcta'"""
        con.execute(f"CREATE TEMP VIEW obs AS {' UNION ALL '.join(parts)}")
        # Universe: areas the geography lists know, excluding areas that exist only because a source row named them.
        con.execute(f"CREATE TEMP TABLE uni AS SELECT geo_type, geo_vintage, count(DISTINCT geo_id) AS n FROM ({' UNION ALL '.join(geos)}) GROUP BY 1, 2")
        con.execute(f"CREATE TEMP TABLE zst AS {zcta_state}")
        con.execute(f"""
            CREATE TEMP TABLE latest AS
            SELECT source_id, product, metric_code, geo_type, geo_vintage, arg_max(release_id, period_end) AS release_id,
                   max(period_end) AS period_end
            FROM obs WHERE value IS NOT NULL GROUP BY 1, 2, 3, 4, 5""")
        # One geography type at a time: the distinct counts over every row at once spill several GB.
        types = [t for (t,) in con.execute("SELECT DISTINCT geo_type FROM obs ORDER BY 1").fetchall()]
        for i, gt in enumerate(types or [None]):  # no rows at all: one empty pass still creates the table
            con.execute(f"""
            {'INSERT INTO reg' if i else 'CREATE TEMP TABLE reg AS'}
            WITH base AS (
              SELECT o.*, coalesce({STATE_EXPR.replace('geo_type', 'o.geo_type').replace('geo_id', 'o.geo_id')}, z.st) AS st
              FROM obs o LEFT JOIN zst z ON o.geo_type = 'zcta' AND z.geo_id = o.geo_id WHERE o.geo_type = ?)
            SELECT b.source_id, b.product, b.metric_code, b.geo_type, b.geo_vintage,
                   count(*) AS observations, count(b.value) AS observations_with_value,
                   count(DISTINCT b.geo_id) AS geographies, count(DISTINCT b.geo_id) FILTER (WHERE b.value IS NOT NULL) AS with_value,
                   min(b.period_end) FILTER (WHERE b.value IS NOT NULL) AS first_period_end,
                   max(b.period_end) FILTER (WHERE b.value IS NOT NULL) AS last_period_end,
                   any_value(l.release_id) AS latest_release,
                   count(DISTINCT b.geo_id) FILTER (WHERE b.release_id = l.release_id AND b.period_end = l.period_end AND b.value IS NOT NULL) AS latest_with_value,
                   count(*) FILTER (WHERE b.release_id = l.release_id AND b.period_end = l.period_end AND list_contains(b.quality_flags, 'cv:unreliable')) AS latest_unreliable,
                   count(*) FILTER (WHERE b.release_id = l.release_id AND b.period_end = l.period_end AND b.value IS NOT NULL) AS latest_values,
                   list(DISTINCT b.st) FILTER (WHERE b.value IS NOT NULL AND b.st IS NOT NULL) AS states
            FROM base b LEFT JOIN latest l USING (source_id, product, metric_code, geo_type, geo_vintage)
            GROUP BY 1, 2, 3, 4, 5""", [gt])
        con.execute("""CREATE TEMP TABLE ls AS SELECT coalesce(list(DISTINCT product), []) AS products FROM obs
                       WHERE source_id = 'property_records' AND list_contains(quality_flags, 'last_sale_per_parcel')""")
        _denominators(con, out)
        con.execute(f"""
            COPY (SELECT r.* EXCLUDE (states), {EVIDENCE_EXPR} AS evidence_level, u.n AS universe,
                         CASE WHEN u.n > 0 THEN round(r.latest_with_value / u.n, 4) END AS coverage_share,
                         len(list_filter(r.states, lambda s: s IN {tuple(sorted(STATES_AND_DC))})) AS states_50_dc,
                         list_contains(r.states, '72') AS puerto_rico,
                         CASE WHEN r.geo_type IN ('zip', 'zip3', 'nation', 'region', 'census_division', 'metro', 'metro_division', 'micro') THEN NULL
                              ELSE list_sort(list_filter({sorted(STATES_AND_DC)}, lambda s: NOT list_contains(r.states, s))) END AS missing_states
                  FROM reg r LEFT JOIN uni u USING (geo_type, geo_vintage) CROSS JOIN ls
                  ORDER BY source_id, metric_code, geo_type, geo_vintage, product)
            TO {path_literal(out / 'coverage_registry.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
        n = con.execute(f"SELECT count(*) FROM read_parquet({path_literal(out / 'coverage_registry.parquet')})").fetchone()[0]
        history = "CASE " + " ".join(f"WHEN list_contains(any_value(o.quality_flags), '{f}') THEN '{h}'" for f, h in HISTORY_FLAGS) + " ELSE 'full' END"
        tract = "SELECT NULL::VARCHAR AS county_fips WHERE false"
        if (out / "small_area" / "geo_type=tract" / "property.parquet").is_file():
            tract = f"""SELECT DISTINCT county_fips FROM read_parquet({path_literal(out / 'small_area' / 'geo_type=tract' / 'property.parquet')})
                        WHERE metric_code = 'property_recorded_sales'"""
        con.execute(f"""
            COPY (WITH s AS (SELECT geo_id, product, period_end, value, quality_flags FROM obs o
                             WHERE source_id = 'property_records' AND metric_code = 'property_recorded_sales' AND geo_type = 'county'),
                       t AS ({tract}),
                  c AS (SELECT o.geo_id AS county_fips, left(o.geo_id, 2) AS state_fips, replace(o.product, 'property_', '') AS jurisdiction_group,
                         {history} AS history,
                         min(year(o.period_end)) AS first_year, max(year(o.period_end)) AS last_year, count(*) AS years_published,
                         arg_max(o.value, o.period_end) AS latest_year_sales, bool_or(t.county_fips IS NOT NULL) AS tract_statistics
                  FROM s o LEFT JOIN t ON t.county_fips = o.geo_id
                  GROUP BY o.geo_id, o.product),
                  d AS (PIVOT (SELECT measure, county_fips, value FROM den) ON measure IN {tuple(DENOMINATORS)} USING any_value(value))
                  SELECT c.*, CASE WHEN c.history = 'last_sale_per_parcel' THEN 'latest_sale_records' ELSE 'transaction_records' END
                             AS evidence_level, {', '.join(f'd.{m}' for m in DENOMINATORS)}
                  FROM c LEFT JOIN d USING (county_fips) ORDER BY 1)
            TO {path_literal(out / 'transaction_coverage.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
        tc = con.execute(f"SELECT count(*) FROM read_parquet({path_literal(out / 'transaction_coverage.parquet')})").fetchone()[0]
    finally:
        con.close()
        import shutil
        shutil.rmtree(out / "spill_coverage", ignore_errors=True)
    return {"series": n, "transaction_counties": tc}


def _denominators(con, out: Path) -> None:
    """Per-county denominators (temp table `den`) and their national totals (coverage_denominators.parquet)."""
    spec = ", ".join(f"('{m}', '{src}', '{metric}', {repr(prod) if prod else 'NULL'})" for m, (src, metric, prod) in DENOMINATORS.items())
    con.execute(f"""
        CREATE TEMP TABLE den AS
        WITH c AS (SELECT d.measure, o.geo_id, o.period_end, o.release_id, o.value
                   FROM obs o JOIN (VALUES {spec}) d(measure, source_id, metric_code, product)
                     ON o.source_id = d.source_id AND o.metric_code = d.metric_code AND (d.product IS NULL OR o.product = d.product)
                   WHERE o.geo_type = 'county' AND o.value IS NOT NULL AND coalesce(o.category, '') = ''
                     AND left(o.geo_id, 2) IN {tuple(sorted(STATES_AND_DC))}),
             n AS (SELECT measure, period_end, count(DISTINCT geo_id) AS k FROM c GROUP BY 1, 2),
             pick AS (SELECT measure, max(period_end) AS period_end FROM n
                      WHERE k >= {NATIONWIDE_SHARE} * (SELECT max(k) FROM n m WHERE m.measure = n.measure) GROUP BY 1)
        SELECT measure, geo_id AS county_fips, period_end, arg_max(value, release_id) AS value, max(release_id) AS release_id
        FROM c JOIN pick USING (measure, period_end) GROUP BY 1, 2, 3""")
    con.execute(f"""
        COPY (SELECT measure, any_value(period_end) AS period_end, list(DISTINCT release_id ORDER BY release_id) AS releases,
                     count(*) AS counties, sum(value) AS total FROM den GROUP BY 1 ORDER BY 1)
        TO {path_literal(out / 'coverage_denominators.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
