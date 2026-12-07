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
"""
from pathlib import Path

import duckdb

from pipelines.common.sql import SPILL_CAP, path_literal
from pipelines.geography.keys import STATES_AND_DC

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
            parts.append(f"""SELECT CASE WHEN o.metric_code LIKE 'fhfa_hpi%' THEN 'fhfa_hpi' WHEN o.metric_code LIKE 'uad_%' THEN 'fhfa_uad'
                                         WHEN o.metric_code LIKE 'bps_%' THEN 'building_permits'
                                         ELSE 'acs' END AS source_id, r.product, o.metric_code, o.geo_type, o.geo_vintage, o.geo_id,
                                    o.category, o.period_end, o.release_id, o.value, o.quality_flags
                             FROM read_parquet({path_literal(out / 'small_area' / '*' / 'data.parquet')}, hive_partitioning = true) o
                             JOIN read_parquet({path_literal(out / 'small_area_releases.parquet')}) r USING (release_id)""")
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
        con.execute(f"""
            COPY (SELECT r.* EXCLUDE (states), u.n AS universe,
                         CASE WHEN u.n > 0 THEN round(r.latest_with_value / u.n, 4) END AS coverage_share,
                         len(list_filter(r.states, lambda s: s IN {tuple(sorted(STATES_AND_DC))})) AS states_50_dc,
                         list_contains(r.states, '72') AS puerto_rico,
                         CASE WHEN r.geo_type IN ('zip', 'zip3', 'nation', 'metro', 'micro') THEN NULL
                              ELSE list_sort(list_filter({sorted(STATES_AND_DC)}, lambda s: NOT list_contains(r.states, s))) END AS missing_states
                  FROM reg r LEFT JOIN uni u USING (geo_type, geo_vintage)
                  ORDER BY source_id, metric_code, geo_type, geo_vintage, product)
            TO {path_literal(out / 'coverage_registry.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
        n = con.execute(f"SELECT count(*) FROM read_parquet({path_literal(out / 'coverage_registry.parquet')})").fetchone()[0]
    finally:
        con.close()
        import shutil
        shutil.rmtree(out / "spill_coverage", ignore_errors=True)
    return {"series": n}
