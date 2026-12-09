"""Property-records stage: recorded sales and parcel rolls of approved jurisdictions -> cleaned records and statistics.

Inputs are the approved paged releases (configs/property_sources.yaml); one release per jurisdiction group and
retrieval month. Cleaning follows pipelines/property/transactions.py, in SQL so millions of rows fit the memory cap:
1. duplicates: the same county and transaction id, then the same parcel, date and price, are kept once (a sale in
   both NYC files counts once);
2. exclusions from price statistics, each counted: missing date, missing price, nominal price (< NOMINAL_PRICE),
   non-market transfer (source code), one price recorded on several parcels on the same date (multi-parcel);
3. statistics use usable residential sales only; a price statistic needs MIN_SALES sales, price per square foot
   MIN_SALES_PER_SQFT sales with building area; otherwise the value is null with `below_display_threshold`.
Sources holding each parcel's most recent sale only (Maryland, New Jersey, Massachusetts, Twin Cities) publish only
the last covered year and are flagged `last_sale_per_parcel`; Florida's Sale Data File holds the roll year's sales
(month precision) and also publishes the last complete year only (`roll_year_sales_file`); King County's rolling
three-year window publishes its complete years (`rolling_window_sales_file`); full-history sources (DC, NYC, Cook,
Allegheny) publish every complete year from FIRST_YEAR.
Assessments are published as assessments and never fill a sale price. Records stay local; only statistics are served.

Outputs (in `out`): property_sales.parquet, property_parcels.parquet, property_releases.parquet,
small_area/geo_type=tract/property.parquet, and core_rows.tsv.gz (state and county rows for the core load).
"""
import calendar
import csv
import gzip
from dataclasses import replace
from datetime import date
from pathlib import Path

import duckdb

from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.common.sql import SPILL_CAP, path_literal
from pipelines.property import adapters
from pipelines.property import sources as src
from pipelines.property.transactions import MIN_SALES, MIN_SALES_PER_SQFT, NOMINAL_PRICE

SOURCE_ID = "property_records"
FIRST_YEAR = 2000
GROUPS = {  # jurisdiction group -> (kinds, whole-state FIPS or None)
    "dc": (("property_dc_sales", "property_dc_cama_residential"), "11"),
    "nyc": (("property_nyc_sales", "property_nyc_pluto"), None),
    "md": (("property_md_parcels",), "24"),
    "nj": (("property_nj_parcels",), "34"),
    "fl": (("property_fl_sdf",), "12"),
    "cook": (("property_cook_sales", "property_cook_parcels"), None),
    "allegheny": (("property_allegheny_sales", "property_allegheny_assessments"), None),
    "ma": (("property_ma_parcels", "property_ma_towns"), "25"),
    "king": (("property_king_sales",), None),
    "mn": (("property_mn_parcels",), None),
    "ct": (("property_ct_sales",), "09"),
    "il": (("property_il_ptax",), None),  # declarative (parse: in configs/property_sources.yaml); Cook stays with the Assessor
    "co_adams": (("property_co_adams_sales", "property_co_adams_values"), None),  # declarative, with a lookup join
    "ne_sarpy": (("property_ne_sarpy_sales",), None),  # declarative; latest sale per parcel, layer no longer updated
}
# Counties that joined an electronic filing system at different times (Illinois MyDec): a county's years start at its
# onset, the first year whose usable residential sales reach ONSET_RATIO of the median of that and every later year.
ONSET_RATIO = 0.85
# A source whose consistent coverage starts after FIRST_YEAR. Connecticut: list year 2001 starts in October 2001 and
# list years 2001-2005 carry no property type, so residential sales are complete from calendar 2007.
FIRST_YEARS = {"ct": 2007}
# Groups whose towns report separately and may skip a year (Connecticut: a town is excused for the twelve months after
# a revaluation). A county or state year missing a town that reports in other published years is flagged.
TOWN_REPORTING = {"ct"}
LIST_YEAR_FILES = {"ct"}
HISTORY_FLAGS = {"full": [], "last_sale_per_parcel": ["last_sale_per_parcel"], "roll_year_sales_file": ["roll_year_sales_file"],
                 "rolling_window": ["rolling_window_sales_file"]}
QUANTILES = {"property_p10_sale_price": 0.10, "property_p25_sale_price": 0.25, "property_median_sale_price": 0.5,
             "property_p75_sale_price": 0.75, "property_p90_sale_price": 0.90}
SMALL_COLUMNS = ["geo_type", "geo_id", "geo_vintage", "state_fips", "county_fips", "metric_code", "category", "period_start",
                 "period_end", "period_label", "value", "moe", "unit", "release_id", "observation_type", "quality_flags",
                 "missing_reason"]


def _cell(v) -> str:
    """Staging TSV cell: no quoting or escaping, so text loses tabs, line breaks and backslashes; None is \\N."""
    if v is None:
        return "\\N"
    return str(v).replace("\t", " ").replace("\n", " ").replace("\r", " ").replace("\\", "/")


def _write(path: Path, columns: list[str], rows) -> int:
    n = 0
    with gzip.open(path, "wt", compresslevel=1, newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, quotechar=None)
        w.writerow(columns)
        for r in rows:
            w.writerow([_cell(r.get(c)) for c in columns])
            n += 1
    return n


def _records(groups: dict, data_dir: Path, today: date, specs: dict):
    """Yield ('sale' | 'parcel', group, row) across the approved releases."""
    for g, ms in groups.items():
        if all(m.source_id in specs for m in ms):  # declarative sources: lookups first, then sales
            lookups = {m.source_id: src.generic_lookup(data_dir / m.artifact_path, specs[m.source_id])
                       for m in ms if specs[m.source_id].get("role") == "lookup"}
            for m in ms:
                if specs[m.source_id].get("role") != "lookup":
                    for row in src.generic_sales(data_dir / m.artifact_path, specs[m.source_id], lookups):
                        yield "sale", g, row
            continue
        by_kind = {}
        for m in ms:
            by_kind.setdefault(m.attributes["kind"], []).append(m)
        if g == "dc":
            cama = {}
            for m in by_kind.get("property_dc_cama_residential", []):
                for p in src.dc_cama(data_dir / m.artifact_path):
                    cama[p["parcel_id"]] = p["building_area_sqft"]
                    yield "parcel", g, p
            for m in by_kind.get("property_dc_sales", []):
                for s in src.dc_sales(data_dir / m.artifact_path, m.release_id, cama):
                    yield "sale", g, s
        elif g == "fl":
            for m in by_kind.get("property_fl_sdf", []):
                for s in src.fl_sdf(data_dir / m.artifact_path):
                    yield "sale", g, s
        elif g == "cook":
            where = {}
            for m in by_kind.get("property_cook_parcels", []):
                for p in src.cook_parcels(data_dir / m.artifact_path):
                    where[p["parcel_id"]] = (p["tract"], p["zip"])
                    yield "parcel", g, p
            for m in by_kind.get("property_cook_sales", []):
                for s in src.cook_sales(data_dir / m.artifact_path, where):
                    yield "sale", g, s
        elif g == "allegheny":
            homes = {}
            for m in by_kind.get("property_allegheny_assessments", []):
                for p in src.allegheny_assessments(data_dir / m.artifact_path):
                    homes[p["parcel_id"]] = (p["residential"], p["building_area_sqft"])
                    yield "parcel", g, p
            for m in by_kind.get("property_allegheny_sales", []):
                for s in src.allegheny_sales(data_dir / m.artifact_path, homes):
                    yield "sale", g, s
        elif g == "ma":
            towns = {}
            for m in by_kind.get("property_ma_towns", []):
                towns.update(src.ma_towns(data_dir / m.artifact_path))
            for m in by_kind.get("property_ma_parcels", []):
                for what, row in src.ma_parcels(data_dir / m.artifact_path, towns, today):
                    yield what, g, row
        elif g == "king":
            for m in by_kind.get("property_king_sales", []):
                for s in src.king_sales(data_dir / m.artifact_path):
                    yield "sale", g, s
        elif g == "mn":
            for m in by_kind.get("property_mn_parcels", []):
                for what, row in src.mn_parcels(data_dir / m.artifact_path, today):
                    yield what, g, row
        elif g == "ct":
            for m in by_kind.get("property_ct_sales", []):
                for s in src.ct_sales(data_dir / m.artifact_path):
                    yield "sale", g, s
        elif g == "nyc":
            for m in by_kind.get("property_nyc_sales", []):
                for s in src.nyc_sales(data_dir / m.artifact_path):
                    yield "sale", g, s
            for m in by_kind.get("property_nyc_pluto", []):
                for p in src.nyc_pluto(data_dir / m.artifact_path):
                    yield "parcel", g, p
        else:
            parse = src.md_parcels if g == "md" else (lambda p: src.nj_parcels(p, today))
            for m in ms:
                for what, row in parse(data_dir / m.artifact_path):
                    yield what, g, row


def build(manifests, data_dir: Path, out: Path, scratch: Path) -> dict:
    groups = {g: [m for m in manifests if m.attributes.get("kind") in kinds] for g, (kinds, _) in GROUPS.items()}
    groups = {g: ms for g, ms in groups.items() if ms}
    if not groups:
        return {"jurisdictions": {}}
    out.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    vintage = {g: str(ms[0].attributes.get("vintage") or "") for g, ms in groups.items()}
    release = {g: f"property_{g}_{vintage[g]}" for g in groups}
    # Most jurisdictions are paged queries (no publication date or Last-Modified): available from the retrieval date.
    prov = {g: replace(Provenance.of(ms, release[g], f"property_{g}", ["records_not_redistributed"]).with_retrieval_fallback(),
                       source_id=SOURCE_ID)
            for g, ms in groups.items()}
    today = max(m.retrieved_at for ms in groups.values() for m in ms).date()
    sale_cols = ["grp"] + src.PROPERTY_SALE[2:]
    parcel_cols = ["grp"] + src.PROPERTY_PARCEL[2:]
    sales_tsv, parcels_tsv = scratch / "sales.tsv.gz", scratch / "parcels.tsv.gz"
    with gzip.open(sales_tsv, "wt", compresslevel=1, newline="") as fs, gzip.open(parcels_tsv, "wt", compresslevel=1, newline="") as fp:
        ws = csv.writer(fs, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, quotechar=None)
        wp = csv.writer(fp, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, quotechar=None)
        ws.writerow(sale_cols)
        wp.writerow(parcel_cols)
        specs = adapters.parse_specs()
        for what, g, row in _records(groups, data_dir, today, specs):
            row = {**row, "grp": g}
            (ws if what == "sale" else wp).writerow([_cell(row.get(c)) for c in (sale_cols if what == "sale" else parcel_cols)])
    con = duckdb.connect(str(scratch / "property.duckdb"), config={"memory_limit": "1GB", "temp_directory": str(scratch / "spill"),
                                                                   "max_temp_directory_size": SPILL_CAP})
    try:
        opts = "delim='\t', header=true, nullstr='\\N', quote='', escape='', all_varchar=true"
        con.execute(f"CREATE TABLE raw_s AS SELECT * FROM read_csv({path_literal(sales_tsv)}, {opts})")
        con.execute(f"CREATE TABLE raw_p AS SELECT * FROM read_csv({path_literal(parcels_tsv)}, {opts})")
        sales_sql = f"""
            WITH t AS (
              SELECT grp, county_fips, jurisdiction, parcel_id, transaction_id, TRY_CAST(sale_date AS DATE) AS sale_date,
                     TRY_CAST(sale_price AS DOUBLE) AS sale_price, transfer_type, source_code, residential = 'True' AS residential,
                     property_type, TRY_CAST(building_area_sqft AS DOUBLE) AS building_area_sqft, tract, zip, history,
                     instrument, coalesce(multi_parcel = 'True', false) AS multi_parcel
              FROM raw_s WHERE grp = ?),
            -- d1 drops only the same record twice (same transaction id and parcel). Rows that share a transaction id
            -- across parcels are one instrument on several parcels: kept and typed multi-parcel below, never collapsed
            -- into one row that would carry the whole price.
            d1 AS (SELECT *, row_number() OVER (PARTITION BY county_fips, transaction_id, parcel_id ORDER BY sale_date, sale_price) AS r1 FROM t),
            d2 AS (SELECT *, row_number() OVER (PARTITION BY county_fips, jurisdiction, coalesce(parcel_id, transaction_id), sale_date, sale_price
                                                ORDER BY transaction_id) AS r2 FROM d1 WHERE r1 = 1),
            -- one price on several parcels in one recorded instrument (or, without an instrument id, on one date)
            m AS (SELECT *, count(*) OVER (PARTITION BY county_fips, jurisdiction, coalesce(instrument, CAST(sale_date AS VARCHAR)),
                                                        sale_price) AS same_price_parcels,
                         count(*) OVER (PARTITION BY county_fips, transaction_id) AS txn_parcels
                  FROM d2 WHERE r2 = 1)
            SELECT * EXCLUDE (r1, r2, txn_parcels),
                   CASE WHEN sale_date IS NULL OR sale_date > DATE '{today}' THEN 'excluded_missing_date'
                        WHEN sale_price IS NULL THEN 'excluded_missing_price'
                        WHEN sale_price < {NOMINAL_PRICE} THEN 'excluded_nominal_price'
                        WHEN transfer_type = 'non_market' THEN 'excluded_non_market'
                        WHEN multi_parcel OR same_price_parcels > 1 OR txn_parcels > 1 THEN 'excluded_multi_parcel'
                        ELSE 'usable' END AS status
            FROM m"""
        # One group at a time: every dedup and multi-parcel window is keyed by county and no county is in two groups, so
        # the result is the same as one pass, and the spill stays within SPILL_CAP (about 10 million sales in v11).
        shared = con.execute("SELECT county_fips FROM raw_s GROUP BY 1 HAVING count(DISTINCT grp) > 1 LIMIT 5").fetchall()
        if shared:
            raise ValueError(f"counties in two jurisdiction groups: {[c for c, in shared]}")
        # Groups go in county order, each sorted, so the tables are in (county, ...) order without one global sort
        # (a group's counties lie in one state; insertion order is preserved by the plain COPY below).
        order = lambda t: [g for g, in con.execute(f"SELECT grp FROM {t} GROUP BY 1 ORDER BY min(county_fips)").fetchall()]
        con.execute("CREATE TABLE s AS " + sales_sql, [None])  # typed and empty (grp = NULL matches nothing)
        for g in order("raw_s"):
            con.execute("INSERT INTO s " + sales_sql + " ORDER BY county_fips, sale_date, parcel_id", [g])
        parcels_sql = """SELECT grp, county_fips, jurisdiction, parcel_id, residential = 'True' AS residential,
                       property_type, TRY_CAST(year_built AS DOUBLE) AS year_built, TRY_CAST(building_area_sqft AS DOUBLE) AS building_area_sqft,
                       TRY_CAST(land_area_sqft AS DOUBLE) AS land_area_sqft, TRY_CAST(assessed_land AS DOUBLE) AS assessed_land,
                       TRY_CAST(assessed_improvements AS DOUBLE) AS assessed_improvements, TRY_CAST(assessed_total AS DOUBLE) AS assessed_total,
                       TRY_CAST(assessment_year AS INTEGER) AS assessment_year, tract, zip FROM raw_p
                         WHERE grp = ? ORDER BY county_fips, parcel_id"""
        con.execute("CREATE TABLE p AS " + parcels_sql.replace("WHERE grp = ?", "WHERE false"))  # typed, also when empty
        for g in order("raw_p"):
            con.execute("INSERT INTO p " + parcels_sql, [g])
        summary = {g: {"input_sales": 0, "parcels": 0, "usable": 0, **{f"excluded_{k}": 0 for k in
                                                                  ("missing_date", "missing_price", "nominal_price", "non_market", "multi_parcel")}}
                   for g in groups}
        for g, n in con.execute("SELECT grp, count(*) FROM raw_s GROUP BY 1").fetchall():
            summary[g]["input_sales"] = n
        for g, status, n in con.execute("SELECT grp, status, count(*) FROM s GROUP BY 1, 2").fetchall():
            summary[g][status] = n
        for g, n in con.execute("SELECT grp, count(*) FROM raw_p GROUP BY 1").fetchall():
            summary[g]["parcels"] = n
        # Every input row is accounted for: kept (usable or excluded with a reason) or dropped as a duplicate, split into
        # the same record twice and the same sale under another transaction id. Kept rows are unique per record.
        for g, n in con.execute("""SELECT grp, count(*) - count(DISTINCT (county_fips, transaction_id, parcel_id))
                                    FROM raw_s GROUP BY 1""").fetchall():
            summary[g]["duplicate_records"] = n
        repeated = con.execute("""SELECT grp, county_fips, transaction_id, parcel_id FROM s
                                   GROUP BY ALL HAVING count(*) > 1 LIMIT 3""").fetchall()
        if repeated:
            raise ValueError(f"sale records repeated after deduplication: {repeated}")
        for g in groups:
            summary[g]["duplicates"] = summary[g]["input_sales"] - sum(v for k, v in summary[g].items()
                                                                       if k.startswith(("excluded_", "usable")))
            summary[g]["duplicate_sales"] = summary[g]["duplicates"] - summary[g].get("duplicate_records", 0)
            summary[g]["usable_residential"] = con.execute("SELECT count(*) FROM s WHERE grp = ? AND status = 'usable' AND residential", [g]).fetchone()[0]
        con.execute(f"COPY s TO {path_literal(out / 'property_sales.parquet')} (FORMAT parquet, COMPRESSION zstd)")
        con.execute(f"COPY p TO {path_literal(out / 'property_parcels.parquet')} (FORMAT parquet, COMPRESSION zstd)")
        onset_groups = {g for g, ms in groups.items() if any((specs.get(m.source_id) or {}).get("onset") == "county" for m in ms)}
        spec_flags = {g: sorted({f for m in ms for f in (specs.get(m.source_id) or {}).get("quality_flags") or []}) for g, ms in groups.items()}
        ended = {g for g, ms in groups.items() if any((specs.get(m.source_id) or {}).get("complete_years_only") for m in ms)}
        stats = _statistics(con, groups, vintage, onset_groups, spec_flags, ended)
    finally:
        con.close()
        for f in ("property.duckdb", "sales.tsv.gz", "parcels.tsv.gz"):
            (scratch / f).unlink(missing_ok=True)
    core = ObservationWriter(out / "core_rows.tsv.gz")
    small = []
    for st in stats:
        g = st.pop("grp")
        if st["geo_type"] == "tract":
            small.append({**st, "release_id": release[g], "state_fips": st["geo_id"][:2], "county_fips": st["geo_id"][:5],
                          "quality_flags": ";".join(sorted(set(prov[g].flags + st["flags"])))})
        else:
            core.add(prov[g], geo_type=st["geo_type"], geo_id=st["geo_id"], geo_vintage=st["geo_vintage"],
                     metric_code=st["metric_code"], period_start=st["period_start"], period_end=st["period_end"],
                     period_label=st["period_label"], value=st["value"], unit=st["unit"],
                     observation_type=st["observation_type"], flags=st["flags"], missing_reason=st["missing_reason"])
    core.close()
    _write_small(out, small)
    _write_releases(out, prov)
    return {"jurisdictions": summary, "releases": release, "core_rows": core.rows, "tract_rows": len(small)}


COVERAGE_RATIO = 0.5


def _covered_year(con, g: str, last_year: int) -> int:
    counts = dict(con.execute("""SELECT year(sale_date), count(*) FROM s WHERE grp = ? AND status = 'usable' AND residential
                                 GROUP BY 1""", [g]).fetchall())
    y = last_year
    while y > FIRST_YEAR and counts.get(y - 1) and counts.get(y, 0) < COVERAGE_RATIO * counts[y - 1]:
        y -= 1
    return y


def _onsets(con, g: str, years: tuple[int, int]) -> dict[str, int]:
    """county -> first published year (ONSET_RATIO rule); a county that never qualifies starts after the last year."""
    import statistics
    by: dict[str, dict[int, int]] = {}
    for c, y, n in con.execute("""SELECT county_fips, year(sale_date), count(*) FROM s WHERE grp = ? AND status = 'usable'
                                  AND residential AND year(sale_date) BETWEEN ? AND ? GROUP BY 1, 2""", [g, *years]).fetchall():
        by.setdefault(c, {})[y] = n
    ys = range(years[0], years[1] + 1)
    return {c: next((y for y in ys if n.get(y, 0) > 0 and n.get(y, 0) >= ONSET_RATIO * statistics.median(n.get(z, 0) for z in ys if z >= y)),
                    years[1] + 1) for c, n in by.items()}


def _statistics(con, groups: dict, vintage: dict, onset_groups: frozenset | set = frozenset(), spec_flags: dict | None = None,
                ended_groups: set | None = None) -> list[dict]:
    """State, county and tract statistics for each published (group, year)."""
    rows = []
    q_list = list(QUANTILES.values())
    for g in groups:
        state = GROUPS[g][1]
        last_year = int(vintage[g][:4]) - 1  # the retrieval year is incomplete
        hist = con.execute("SELECT any_value(history) FROM s WHERE grp = ?", [g]).fetchone()[0]
        base_flags = flags = HISTORY_FLAGS[hist] + list((spec_flags or {}).get(g) or [])
        # A source that stopped updating (spec complete_years_only): a year counts only if the source has a usable sale
        # in its December or later. Opt-in, because a current source can simply have had no recent sale.
        last = con.execute("SELECT max(sale_date) FROM s WHERE grp = ? AND status = 'usable'", [g]).fetchone()[0]
        if last and g in (ended_groups or set()) and (last.year if last.month == 12 else last.year - 1) < last_year:
            last_year = last.year if last.month == 12 else last.year - 1
            base_flags = flags = flags + ["source_data_ends"]
        if hist != "full":
            # A roll lags the recorder: its latest year can be nearly empty (New Jersey's 2026 composite holds deeds
            # through 2024). Publish the latest complete year with at least COVERAGE_RATIO of the prior year's sales.
            last_year = _covered_year(con, g, last_year)
            base_flags = flags = flags + ["latest_covered_year"]
        if g in LIST_YEAR_FILES:
            # A file kept by list year (Connecticut: October-September) ends mid-year: complete calendar years only.
            last = con.execute("SELECT max(sale_date) FROM s WHERE grp = ? AND status = 'usable'", [g]).fetchone()[0]
            if last and last.month < 12:
                last_year = min(last_year, last.year - 1)
        if hist == "rolling_window":
            # A rolling window (King County: the last three years) starts mid-year: publish its complete years only.
            first = con.execute("SELECT min(sale_date) FROM s WHERE grp = ? AND status = 'usable'", [g]).fetchone()[0]
            years = ((first.year if (first.month, first.day) == (1, 1) else first.year + 1) if first else last_year + 1, last_year)
        else:
            years = (FIRST_YEARS.get(g, FIRST_YEAR), last_year) if hist == "full" else (last_year, last_year)
        onset = _onsets(con, g, years) if g in onset_groups else {}
        if onset:
            base_flags = flags = flags + ["county_filing_onset"]
        levels = [("county", "county_fips", "census")] + ([("state", f"'{state}'", "census")] if state else []) + \
                 [("tract", "tract", "census2020")]
        res_parcels = dict(con.execute("SELECT county_fips, count(*) FROM p WHERE grp = ? AND residential GROUP BY 1", [g]).fetchall())
        if state:
            res_parcels[state] = sum(res_parcels.values())
        tract_parcels = dict(con.execute("SELECT tract, count(*) FROM p WHERE grp = ? AND residential AND tract IS NOT NULL GROUP BY 1", [g]).fetchall())
        for geo_type, expr, vint in levels:
            data = con.execute(f"""
                SELECT {expr} AS geo_id, year(sale_date) AS y, count(*) AS n, quantile_cont(sale_price, {q_list}) AS q,
                       count(*) FILTER (WHERE building_area_sqft > 0) AS n_area,
                       median(sale_price / building_area_sqft) FILTER (WHERE building_area_sqft > 0) AS ppsf
                FROM s WHERE grp = ? AND status = 'usable' AND residential AND {expr} IS NOT NULL
                  AND year(sale_date) BETWEEN ? AND ? GROUP BY 1, 2""", [g, *years]).fetchall()
            gaps = set()
            if g in TOWN_REPORTING and geo_type != "tract":
                towns = con.execute(f"""
                    WITH t AS (SELECT {expr} AS geo_id, year(sale_date) AS y, count(DISTINCT jurisdiction) AS k FROM s
                               WHERE grp = ? AND year(sale_date) BETWEEN ? AND ? GROUP BY 1, 2),
                         a AS (SELECT {expr} AS geo_id, count(DISTINCT jurisdiction) AS k FROM s
                               WHERE grp = ? AND year(sale_date) BETWEEN ? AND ? GROUP BY 1)
                    SELECT t.geo_id, t.y FROM t JOIN a USING (geo_id) WHERE t.k < a.k""", [g, *years, g, *years]).fetchall()
                gaps = set(towns)
            for geo_id, y, n, q, n_area, ppsf in data:
                if onset and y < (max(onset.values()) if geo_type == "state" else onset.get(geo_id[:5], years[1] + 1)):
                    continue  # before the county joined electronic filing: incomplete
                flags = base_flags + (["incomplete_town_reporting"] if (geo_id, y) in gaps else [])
                base = {"grp": g, "geo_type": geo_type, "geo_id": geo_id, "geo_vintage": vint, "period_start": date(y, 1, 1),
                        "period_end": date(y, 12, 31), "period_label": str(y), "observation_type": "observed",
                        "category": "", "moe": None}
                rows.append({**base, "metric_code": "property_recorded_sales", "value": float(n), "unit": "sales",
                             "flags": flags, "missing_reason": None})
                for (code, _), v in zip(QUANTILES.items(), q):
                    ok = n >= MIN_SALES
                    rows.append({**base, "metric_code": code, "value": float(v) if ok else None, "unit": "USD", "flags": flags,
                                 "missing_reason": None if ok else "below_display_threshold"})
                ok = n_area >= MIN_SALES_PER_SQFT
                rows.append({**base, "metric_code": "property_median_price_per_sqft", "value": float(ppsf) if ok else None,
                             "unit": "USD_per_sqft", "flags": flags, "missing_reason": None if ok else "below_display_threshold"})
                denom = (tract_parcels if geo_type == "tract" else res_parcels).get(geo_id)
                if y == last_year and denom and g != "nyc":  # NYC condos: one PLUTO lot, many sold units
                    rows.append({**base, "metric_code": "property_turnover_rate", "value": round(100.0 * n / denom, 4),
                                 "unit": "percent", "flags": flags + ["parcel_count_current_roll"], "missing_reason": None})
        # Parcel roll characteristics and assessments (assessments, never prices), at the roll's retrieval month.
        y, mth = int(vintage[g][:4]), int(vintage[g][5:7])
        per = {"period_start": date(y, mth, 1), "period_end": date(y, mth, calendar.monthrange(y, mth)[1]), "period_label": vintage[g]}
        for geo_type, expr, vint in levels:
            data = con.execute(f"""
                SELECT {expr} AS geo_id, count(*) AS n, median(assessed_total) FILTER (WHERE assessed_total > 0),
                       count(*) FILTER (WHERE assessed_total > 0), median(year_built) FILTER (WHERE year_built > 1700),
                       count(*) FILTER (WHERE year_built > 1700), median(building_area_sqft) FILTER (WHERE building_area_sqft > 0),
                       count(*) FILTER (WHERE building_area_sqft > 0)
                FROM p WHERE grp = ? AND residential AND {expr} IS NOT NULL GROUP BY 1""", [g]).fetchall()
            for geo_id, n, av, n_av, yb, n_yb, ba, n_ba in data:
                base = {"grp": g, "geo_type": geo_type, "geo_id": geo_id, "geo_vintage": vint, **per, "category": "",
                        "observation_type": "observed", "moe": None, "flags": ["parcel_roll"]}
                rows.append({**base, "metric_code": "property_residential_parcels", "value": float(n), "unit": "parcels", "missing_reason": None})
                for code, v, k, unit in (("property_median_assessed_value", av, n_av, "USD"),
                                         ("property_median_year_built", yb, n_yb, "year"),
                                         ("property_median_building_sqft", ba, n_ba, "sqft")):
                    if k:  # a roll without the field (e.g. NJ building area) publishes nothing, not a null
                        ok = k >= MIN_SALES
                        rows.append({**base, "metric_code": code, "value": float(v) if ok else None, "unit": unit,
                                     "missing_reason": None if ok else "below_display_threshold"})
    return rows


def _write_small(out: Path, rows: list[dict]) -> None:
    if not rows:
        return
    d = out / "small_area" / "geo_type=tract"
    d.mkdir(parents=True, exist_ok=True)
    tsv = out / "tract_rows.tsv.gz"
    cols = [c for c in SMALL_COLUMNS if c != "geo_type"]
    _write(tsv, cols, ({**r, "quality_flags": r["quality_flags"]} for r in rows))
    con = duckdb.connect()
    try:
        con.execute(f"""COPY (SELECT * REPLACE (CASE WHEN quality_flags IS NULL OR quality_flags = '' THEN []::VARCHAR[]
                                                     ELSE string_split(quality_flags, ';') END AS quality_flags,
                                                coalesce(category, '') AS category)
                              FROM read_csv({path_literal(tsv)}, delim='\t', header=true, nullstr='\\N', quote='', escape='',
                                            columns={{'geo_id': 'VARCHAR', 'geo_vintage': 'VARCHAR', 'state_fips': 'VARCHAR',
                                                      'county_fips': 'VARCHAR', 'metric_code': 'VARCHAR', 'category': 'VARCHAR',
                                                      'period_start': 'DATE', 'period_end': 'DATE', 'period_label': 'VARCHAR',
                                                      'value': 'DOUBLE', 'moe': 'DOUBLE', 'unit': 'VARCHAR', 'release_id': 'VARCHAR',
                                                      'observation_type': 'VARCHAR', 'quality_flags': 'VARCHAR',
                                                      'missing_reason': 'VARCHAR'}})
                              ORDER BY metric_code, geo_id, category, period_end, release_id)
                        TO {path_literal(d / 'property.parquet')} (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 16384)""")
    finally:
        con.close()
        tsv.unlink(missing_ok=True)


def _write_releases(out: Path, prov: dict, name: str = "property") -> None:
    con = duckdb.connect()
    try:
        con.execute("""CREATE TABLE rel (release_id VARCHAR, source_id VARCHAR, product VARCHAR, published_at DATE,
                       available_from DATE, retrieved_at TIMESTAMP, lineage VARCHAR, availability_basis VARCHAR, flags VARCHAR[])""")
        con.executemany("INSERT INTO rel VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (p.release_id, p.source_id, p.product, p.published_at, p.available_from, p.retrieved_at, p.lineage,
             p.availability_basis, sorted(p.flags)) for p in prov.values()])
        con.execute(f"COPY (SELECT * FROM rel ORDER BY release_id) TO {path_literal(out / f'{name}_releases.parquet')} (FORMAT parquet, COMPRESSION zstd)")
    finally:
        con.close()
