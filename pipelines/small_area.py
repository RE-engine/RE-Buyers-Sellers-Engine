"""Small-area ACS store: micropolitan areas, county subdivisions, places, ZCTAs, tracts and block groups.

The ACS 5-year table-based summary files already hold every summary level, so this stage reads the artifacts the core
build reads (no extra download) and streams them row by row. Output, inside the build directory:

  small_area/geo_type=<type>/data.parquet   observations, zstd, ordered by metric_code then geo_id
  small_area_releases.parquet               provenance once per release (lineage, availability), not on every row
  small_area_geographies.parquet            names, vintages and the parents implied by the GEOID
  small_area_members.parquet                micropolitan area -> member county (OMB 2023 delineation)

Ordering by (metric, GEOID) keeps row groups narrow in both directions: one area's metrics are one small row group per
metric, and one metric across a state is a contiguous GEOID range. Values are never aggregated upward: counties and
larger areas use their own published estimates (core build). ZCTAs and places do not nest in counties, and a ZCTA is
a Census approximation of a ZIP code's area, never the ZIP itself.
"""
import csv
import gzip
import shutil
from datetime import date
from pathlib import Path

import duckdb

from pipelines.census import acs, bps_place
from pipelines.fhfa import small_area as fhfa_small_area
from pipelines.fhfa import uad
from pipelines.common.observations import Provenance
from pipelines.common.sql import SPILL_CAP, copy_sorted, path_literal
from pipelines.geography.keys import SMALL_AREA_SUMLEVELS, SMALL_AREA_TYPES, parents
from pipelines.geography.gazetteer import GAZETTEER, SQM_PER_SQMI, iter_gazetteer, iter_relationships
from pipelines.geography.reference import load_acs_geos

SCOPE = acs.Scope(
    sumlevels=frozenset(SMALL_AREA_SUMLEVELS),
    load_geos=lambda p: load_acs_geos(p, SMALL_AREA_SUMLEVELS, cbsa_kind="micro"),
    products=frozenset({"acs1", "acs5"}),  # 1-year adds annual values for micro areas, places and towns over 65,000
    growth=False,  # vintages differ between releases (decennial tracts, annual place boundaries): nothing pairs
)
COLUMNS = {
    "geo_id": "VARCHAR", "geo_vintage": "VARCHAR", "state_fips": "VARCHAR", "county_fips": "VARCHAR",
    "metric_code": "VARCHAR", "category": "VARCHAR", "period_start": "DATE", "period_end": "DATE",
    "period_label": "VARCHAR", "value": "DOUBLE", "moe": "DOUBLE", "unit": "VARCHAR", "release_id": "VARCHAR",
    "observation_type": "VARCHAR", "quality_flags": "VARCHAR", "missing_reason": "VARCHAR",
}
KEY = ["geo_id", "geo_vintage", "metric_code", "category", "period_end", "release_id"]
NULL = r"\N"


def _fmt(v) -> str:
    if v is None:
        return NULL
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, date):
        return v.isoformat()
    s = str(v)
    if "\t" in s or "\n" in s or s == NULL:
        raise ValueError(f"unsafe text in small-area field: {s!r}")
    return s


class SmallAreaWriter:
    """Same `add` contract as ObservationWriter; rows go to one gzip TSV per geography type."""

    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.dir = directory
        self._files: dict[str, tuple] = {}
        self.releases: dict[str, Provenance] = {}
        self.rows = 0

    def _writer(self, geo_type: str):
        if geo_type not in SMALL_AREA_TYPES:
            raise ValueError(f"not a small-area type: {geo_type}")
        if geo_type not in self._files:
            f = gzip.open(self.dir / f"{geo_type}.tsv.gz", "wt", compresslevel=1, newline="")
            w = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar=None, lineterminator="\n")
            w.writerow(COLUMNS)
            self._files[geo_type] = (f, w)
        return self._files[geo_type][1]

    def add(self, prov: Provenance, *, geo_type: str, geo_id: str, geo_vintage: str, metric_code: str,
            period_start: date, period_end: date, period_label: str, value: float | None, unit: str,
            observation_type: str, moe: float | None = None, category: str = "", flags: list[str] | None = None,
            missing_reason: str | None = None, county_fips: str | None = None, **_unused) -> None:
        if value is None and missing_reason is None:
            raise ValueError(f"{metric_code} {geo_type}:{geo_id}: null value needs a missing_reason")
        if value is not None and missing_reason is not None:
            raise ValueError(f"{metric_code}: value with missing_reason")
        if value is not None and value != value:
            raise ValueError(f"{metric_code}: NaN value")
        known = self.releases.setdefault(prov.release_id, prov)
        if known.lineage != prov.lineage:
            raise ValueError(f"release {prov.release_id}: two lineages in one build")
        par = parents(geo_type, geo_id)
        self._writer(geo_type).writerow([_fmt(x) for x in (
            geo_id, geo_vintage, par["state"], county_fips or par["county"], metric_code, category, period_start, period_end,
            period_label, None if value is None else float(value), None if moe is None else float(moe), unit,
            prov.release_id, observation_type, ";".join(sorted(set(prov.flags + (flags or [])))), missing_reason)])
        self.rows += 1

    def close(self) -> None:
        for f, _ in self._files.values():
            f.close()

    def finalize(self, con: duckdb.DuckDBPyConnection, out: Path) -> dict[str, int]:
        """Load each type, refuse duplicate keys, write ordered Parquet. Returns rows per type."""
        cols = ", ".join(f"'{k}': '{v}'" for k, v in COLUMNS.items())
        counts = {}
        for geo_type in self._files:
            src = self.dir / f"{geo_type}.tsv.gz"
            con.execute(f"""CREATE OR REPLACE TABLE sa AS SELECT * REPLACE (
                                CASE WHEN quality_flags IS NULL OR quality_flags = '' THEN []::VARCHAR[]
                                     ELSE string_split(quality_flags, ';') END AS quality_flags,
                                coalesce(category, '') AS category)
                            FROM read_csv(?, delim='\t', header=true, nullstr='\\N', quote='', escape='', columns={{{cols}}})""",
                        [str(src)])
            dup = con.execute(f"SELECT {', '.join(KEY)}, count(*) n FROM sa GROUP BY ALL HAVING n > 1 LIMIT 5").fetchall()
            if dup:
                raise ValueError(f"duplicate small-area keys ({geo_type}): {dup}")
            d = out / f"geo_type={geo_type}"
            d.mkdir(parents=True, exist_ok=True)
            copy_sorted(con, "sa", ["metric_code"], "metric_code, geo_id, category, period_end, release_id",
                        d / "data.parquet", "FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 16384")
            counts[geo_type] = con.execute("SELECT count(*) FROM sa").fetchone()[0]
            con.execute("DROP TABLE sa")
            src.unlink()
        return counts


def _parents(geo_type: str, geo_id: str, office_county: dict[str, str]) -> dict:
    """GEOID parents; a permit office's county is not in its ID but in its BPS row."""
    par = parents(geo_type, geo_id)
    return {**par, "county": office_county.get(geo_id)} if geo_type == "permit_office" else par


def _load_rows(con: duckdb.DuckDBPyConnection, table: str, columns: dict[str, str], rows, path: Path) -> None:
    """Bulk-load Python rows through a TSV (executemany is far too slow for hundreds of thousands of rows)."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar=None, lineterminator="\n")
        w.writerow(columns)
        for r in rows:
            w.writerow([_fmt(x) for x in r])
    cols = ", ".join(f"'{k}': '{v}'" for k, v in columns.items())
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv(?, delim='\t', header=true, nullstr='\\N', quote='', escape='', columns={{{cols}}})",
                [str(path)])
    path.unlink()


def build(manifests, data_dir: Path, out: Path, cbsas: dict, scratch: Path) -> dict:
    """Write the small-area store into build directory `out`. `cbsas` is the parsed OMB delineation."""
    w = SmallAreaWriter(scratch / "small_area_tsv")
    names: dict[tuple[str, str, str], str] = {}
    try:
        summary = acs.transform(manifests, data_dir, w, names, SCOPE)
        fhfa = fhfa_small_area.transform(manifests, data_dir, w)
        fhfa["uad"] = uad.transform(manifests, data_dir, small=w)
        permits = bps_place.transform(manifests, data_dir, w)
        names.update({("permit_office", g, "bps"): n for g, n in permits.pop("names").items()})
        permit_links = permits.pop("links")
        office_county = permits.pop("county")
    finally:
        w.close()
    con = duckdb.connect(str(scratch / "small_area.duckdb"), config={"memory_limit": "1GB", "temp_directory": str(scratch / "spill_small_area"),
                                 "max_temp_directory_size": SPILL_CAP})
    try:
        counts = w.finalize(con, out / "small_area")
        if not counts:  # no ACS or FHFA small-area input in this snapshot: no store at all (the API reports 409)
            return {"rows_by_type": {}}
        con.execute("""CREATE TABLE rel (release_id VARCHAR, source_id VARCHAR, product VARCHAR, published_at DATE,
                       available_from DATE, retrieved_at TIMESTAMP, lineage VARCHAR, availability_basis VARCHAR, flags VARCHAR[])""")
        con.executemany("INSERT INTO rel VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (p.release_id, p.source_id, p.product, p.published_at, p.available_from, p.retrieved_at, p.lineage,
             p.availability_basis, sorted(p.flags)) for p in w.releases.values()])
        con.execute(f"COPY (SELECT * FROM rel ORDER BY release_id) TO {path_literal(out / 'small_area_releases.parquet')} (FORMAT parquet, COMPRESSION zstd)")
        _load_rows(con, "geo", {"geo_type": "VARCHAR", "geo_id": "VARCHAR", "geo_vintage": "VARCHAR", "name": "VARCHAR",
                                "state_fips": "VARCHAR", "county_fips": "VARCHAR", "tract": "VARCHAR"},
                   ((t, g, v, n, *_parents(t, g, office_county).values()) for (t, g, v), n in sorted(names.items()) if t in SMALL_AREA_TYPES),
                   scratch / "small_area_geographies.tsv")
        # FHFA ZIP and tract areas with no ACS name (USPS ZIPs have no Census name) still get a row.
        con.execute("""INSERT INTO geo SELECT DISTINCT o.geo_type, o.geo_id, o.geo_vintage, NULL, o.state_fips, o.county_fips,
                       CASE WHEN o.geo_type = 'block_group' THEN left(o.geo_id, 11) END
                       FROM read_parquet(?, hive_partitioning = true) o ANTI JOIN geo g USING (geo_type, geo_id, geo_vintage)""",
                    [str(out / "small_area" / "*" / "data.parquet")])
        gaz = {m.attributes["kind"]: m for m in manifests if m.attributes.get("kind") in GAZETTEER}
        _load_rows(con, "gaz", {"geo_type": "VARCHAR", "geo_id": "VARCHAR", "geo_vintage": "VARCHAR", "aland_sqmi": "DOUBLE",
                                "awater_sqmi": "DOUBLE", "lat": "DOUBLE", "lon": "DOUBLE", "gazetteer": "VARCHAR"},
                   ((GAZETTEER[k][0], g, GAZETTEER[k][1], None if al is None else al / SQM_PER_SQMI,
                     None if aw is None else aw / SQM_PER_SQMI, lat, lon, m.release_id)
                    for k, m in gaz.items() for g, al, aw, lat, lon in iter_gazetteer(data_dir / m.artifact_path)),
                   scratch / "gazetteer.tsv")
        con.execute(f"""COPY (SELECT geo.*, gaz.aland_sqmi, gaz.awater_sqmi, gaz.lat, gaz.lon, gaz.gazetteer
                              FROM geo LEFT JOIN gaz USING (geo_type, geo_id, geo_vintage)
                              ORDER BY geo_type, geo_id, geo_vintage)
                        TO {path_literal(out / 'small_area_geographies.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
        rels = [m for m in manifests if m.attributes.get("kind") in ("rel_zcta_county", "rel_tract20_tract10")]
        _load_rows(con, "rel_geo", {"from_type": "VARCHAR", "from_id": "VARCHAR", "from_vintage": "VARCHAR", "to_type": "VARCHAR",
                                    "to_id": "VARCHAR", "to_vintage": "VARCHAR", "aland_part_sqm": "DOUBLE",
                                    "share_of_from_land": "DOUBLE", "share_of_to_land": "DOUBLE"},
                   [*(r for m in rels for r in iter_relationships(data_dir / m.artifact_path, m.attributes["kind"])),
                    *(("permit_office", g, "bps", t, tid, tv, None, None, None) for g, t, tid, tv in sorted(permit_links))],
                   scratch / "relationships.tsv")
        con.execute(f"COPY (SELECT * FROM rel_geo ORDER BY from_type, from_id, to_id) TO {path_literal(out / 'small_area_relationships.parquet')} (FORMAT parquet, COMPRESSION zstd)")
        relationships = dict(con.execute("SELECT from_type || '->' || to_type || ':' || to_vintage, count(*) FROM rel_geo GROUP BY 1").fetchall())
        gazetteer = dict(con.execute("SELECT geo_type, count(*) FROM gaz GROUP BY 1").fetchall())
        con.execute("CREATE TABLE mem (parent_type VARCHAR, parent_id VARCHAR, child_type VARCHAR, child_id VARCHAR, geo_vintage VARCHAR, role VARCHAR, parent_title VARCHAR)")
        rows = [("micro", c.code, "county", cty, "cbsa2023", role, c.title)
                for c in cbsas.values() if c.kind == "micro" for cty, role in sorted(c.counties.items())]
        if rows:
            con.executemany("INSERT INTO mem VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        con.execute(f"COPY mem TO {path_literal(out / 'small_area_members.parquet')} (FORMAT parquet, COMPRESSION zstd)")
        geos = dict(con.execute("SELECT geo_type, count(*) FROM geo GROUP BY 1").fetchall())
    finally:
        con.close()
        shutil.rmtree(scratch / "small_area_tsv", ignore_errors=True)
        shutil.rmtree(scratch / "spill_small_area", ignore_errors=True)
        (scratch / "small_area.duckdb").unlink(missing_ok=True)
    releases = {k: v for k, v in summary.items() if isinstance(v, dict)}
    return {"rows_by_type": counts, "geographies_by_type": geos, "micro_member_links": len(rows), "fhfa": fhfa,
            "gazetteer_rows": gazetteer, "relationship_rows": relationships, "permits": permits,
            "releases": {k: {"rows": v["rows"], "label_failures": v["label_failures"]} for k, v in releases.items()}}
