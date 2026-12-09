"""Census LEHD LODES8 Workplace Area Characteristics (WAC): jobs located in an area, by earnings band and industry.

Source: https://lehd.ces.census.gov/data/lodes/LODES8/ (Census Bureau, public; technical document LODESTechDoc8.5,
rev. 2026-10-19, read 2026-12-07). Files `<st>_wac_S000_JT00_<year>.csv.gz`: all jobs (JT00, primary and secondary;
federal jobs included from 2010) counted at the workplace's 2020 census block. Blocks are summed to 2020 tracts,
counties and states; nothing is published below the tract.

- Earnings bands are monthly: $1,250 or less, $1,251-$3,333, more than $3,333 (category of `lodes_jobs_by_earnings`).
- Industry is the NAICS sector (`lodes_jobs_by_industry`, categories naics_11 ... naics_92), counties and states only.
- Race, ethnicity, sex, education and age breakdowns are not ingested (fair-housing safeguard).
- The tech document lists the states without WAC data: Alaska from 2017 and Michigan from 2022. For those two the
  latest available year is fetched as well, so each has a recent figure; no national total is published because
  the states' latest years differ.
- These are jobs by workplace, a demand-side context measure; they are not resident workers or employment rates.
- One release per data year (all states holding that year; lineage lists each state file), so rankings and
  comparisons read a single release.

Commuting flows (Origin-Destination files, `<st>_od_{main,aux}_JT00_<year>.csv.gz`, catalog `od_years`): main holds
jobs whose home and workplace are both in the state, aux those whose home is in another state, so the union over
states counts each job once. Block pairs are summed to county pairs in the stage and only county statistics are
published: residents' jobs, jobs held by residents of the same county, inbound and outbound commuters, and the
ten largest origin and destination counties (category = the other county's FIPS). Raw OD files stay in raw storage
only. States without OD files for a year (Alaska, Michigan in 2024) have no workplace-side or resident-side figures,
and their residents' or workers' flows to and from neighbours are missing there too (flag od_excludes_ak_mi when so).

Outputs (in `out`, a cached build stage): small_area/geo_type=tract/lodes.parquet, lodes_releases.parquet and
core_rows.tsv.gz (county and state rows for the core load).
"""
import csv
import gzip
import hashlib
from datetime import date
from pathlib import Path

import duckdb

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.common.sql import path_literal
from pipelines.geography.keys import STATE_FIPS
from pipelines.property.build import _write_releases

CE = {"CE01": "earnings_le_1250", "CE02": "earnings_1251_3333", "CE03": "earnings_gt_3333"}
CNS = {f"CNS{i:02d}": f"naics_{n}" for i, n in enumerate(
    ["11", "21", "22", "23", "31_33", "42", "44_45", "48_49", "51", "52", "53", "54", "55", "56", "61", "62", "71",
     "72", "81", "92"], start=1)}
HEADER = ["w_geocode", "C000", "CA01", "CA02", "CA03", *CE, *CNS]
FLAGS = ["lodes8_all_jobs", "workplace_based"]
OD_HEADER = ["w_geocode", "h_geocode", "S000", "SA01", "SA02", "SA03", "SE01", "SE02", "SE03", "SI01", "SI02", "SI03"]
OD_TOP = 10


def od_payload_errors(path: Path, state_fips: str, part: str) -> list[str]:
    """Header; workplaces in the file's state (main: homes too, aux: homes elsewhere); totals add up by age band."""
    try:
        with gzip.open(path, "rt", newline="") as f:
            r = csv.reader(f)
            head = next(r, [])
            if head[:len(OD_HEADER)] != OD_HEADER:
                return [f"schema drift: header {head[:len(OD_HEADER)]}"]
            n = 0
            for row in r:
                n += 1
                w, h = row[0], row[1]
                if len(w) != 15 or len(h) != 15 or w[:2] != state_fips or (h[:2] == state_fips) != (part == "main"):
                    return [f"block pair {w!r}/{h!r} does not fit a {part} file of state {state_fips}"]
                if int(row[2]) != int(row[3]) + int(row[4]) + int(row[5]):
                    return [f"pair {w}/{h}: S000 is not the sum of the age bands"]
            if n == 0:
                return ["no block pairs (header only)"]
    except (OSError, EOFError, ValueError, IndexError) as e:
        return [f"unreadable file: {type(e).__name__}"]
    return []


def payload_errors(path: Path, state_fips: str) -> list[str]:
    """Header, 15-digit blocks of the file's state, and the published totals adding up (earnings and industry)."""
    try:
        with gzip.open(path, "rt", newline="") as f:
            r = csv.reader(f)
            head = next(r, [])
            if head[:len(HEADER)] != HEADER:
                return [f"schema drift: header {head[:len(HEADER)]}"]
            ix = {c: i for i, c in enumerate(head)}
            n = 0
            for row in r:
                n += 1
                g = row[0]
                if len(g) != 15 or not g.isdigit() or g[:2] != state_fips:
                    return [f"block {g!r} is not a 2020 block of state {state_fips}"]
                total = int(row[ix["C000"]])
                if total != sum(int(row[ix[c]]) for c in CE) or total != sum(int(row[ix[c]]) for c in CNS):
                    return [f"block {g}: totals do not add up"]
            if n == 0:
                return ["no blocks (header only)"]
    except (OSError, EOFError, ValueError, IndexError) as e:  # quarantine, never crash
        return [f"unreadable file: {type(e).__name__}"]
    return []


def _manifests(manifests: list[ReleaseManifest], kind: str = "lodes_wac") -> list[ReleaseManifest]:
    latest: dict[str, ReleaseManifest] = {}
    for m in manifests:
        if m.source_id == "lehd_lodes" and m.attributes.get("kind", "lodes_wac") == kind and (m.release_id not in latest or m.retrieved_at > latest[m.release_id].retrieved_at):
            latest[m.release_id] = m
    return [latest[k] for k in sorted(latest)]


def build(manifests: list[ReleaseManifest], data_dir: Path, out: Path, scratch: Path) -> dict:
    ms = _manifests(manifests)
    out.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    # One release per data year across every state that has it, so a nationwide or state ranking reads one release;
    # its lineage lists each state file.
    by_year: dict[int, list[ReleaseManifest]] = {}
    for m in ms:
        by_year.setdefault(int(m.attributes["year"]), []).append(m)
    year_prov = {y: Provenance.of(g, f"lodes_wac_{y}_{hashlib.sha256(''.join(sorted(m.sha256 for m in g)).encode()).hexdigest()[:12]}",
                                  "lodes_wac", list(FLAGS)) for y, g in by_year.items()}
    prov = {m.release_id: year_prov[int(m.attributes["year"])] for m in ms}
    files = {str(data_dir / m.artifact_path): m for m in ms}
    summary: dict = {"files": len(ms), "years": sorted({int(m.attributes["year"]) for m in ms}), "blocks": 0}
    od = _manifests(manifests, "lodes_od")
    if not ms and not od:  # no LODES releases in this snapshot: the stage adds nothing
        return summary
    con = duckdb.connect(str(scratch / "lodes.duckdb"), config={"memory_limit": "1GB", "temp_directory": str(scratch / "spill")})
    core = ObservationWriter(out / "core_rows.tsv.gz")
    names = ["C000", *CE, *CNS]
    counts: dict[str, int] = {}
    try:
        if od:
            od_prov = _commuting(con, od, data_dir, core, summary, counts)
            year_prov.update({f"od_{y}": p for y, p in od_prov.items()})
        if ms:
            con.execute(f"""CREATE TABLE b AS SELECT filename, w_geocode, {', '.join(names)}
                            FROM read_csv([{', '.join(path_literal(Path(f)) for f in files)}], header = true, filename = true,
                                          compression = 'gzip', types = {{'w_geocode': 'VARCHAR'}})""")
            summary["blocks"] = con.execute("SELECT count(*) FROM b").fetchone()[0]
            con.execute("CREATE TABLE f (filename VARCHAR, release_id VARCHAR, year INTEGER, flags VARCHAR[])")
            con.executemany("INSERT INTO f VALUES (?, ?, ?, ?)", [(fn, prov[m.release_id].release_id, int(m.attributes["year"]),
                                                                   sorted(prov[m.release_id].flags)) for fn, m in files.items()])
            sums = ", ".join(f"sum({c})::DOUBLE AS {c}" for c in names)
            # Tracts straight to parquet (about a million rows): total and earnings bands, in the small-area row layout.
            con.execute(f"CREATE TABLE t AS SELECT filename, left(w_geocode, 11) AS geo_id, {sums} FROM b GROUP BY 1, 2")
            series = [("lodes_jobs", "", "C000")] + [("lodes_jobs_by_earnings", cat, c) for c, cat in CE.items()]
            union = " UNION ALL ".join(f"SELECT filename, geo_id, '{m}' AS metric_code, '{cat}' AS category, {c} AS value FROM t"
                                       for m, cat, c in series)
            d = out / "small_area" / "geo_type=tract"
            d.mkdir(parents=True, exist_ok=True)
            con.execute(f"""COPY (SELECT u.geo_id, 'census2020' AS geo_vintage, left(u.geo_id, 2) AS state_fips, left(u.geo_id, 5) AS county_fips,
                                         u.metric_code, u.category, make_date(f.year, 1, 1) AS period_start,
                                         make_date(f.year, 12, 31) AS period_end, f.year::VARCHAR AS period_label, u.value,
                                         NULL::DOUBLE AS moe, 'jobs' AS unit, f.release_id, 'observed' AS observation_type,
                                         f.flags AS quality_flags, NULL::VARCHAR AS missing_reason
                                  FROM ({union}) u JOIN f USING (filename)
                                  ORDER BY metric_code, geo_id, category, period_end, release_id)
                            TO {path_literal(d / 'lodes.parquet')} (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 16384)""")
            summary["tract_rows"] = con.execute(f"SELECT count(*) * {len(series)} FROM t").fetchone()[0]
            for (y, n) in con.execute("SELECT f.year, count(*) FROM t JOIN f USING (filename) GROUP BY 1 ORDER BY 1").fetchall():
                counts[f"tract_{y}"] = n
            for level, width in (("county", 5), ("state", 2)):
                for fn, g, *vals in con.execute(f"SELECT filename, left(w_geocode, {width}), {sums} FROM b GROUP BY 1, 2 ORDER BY 1, 2").fetchall():
                    m = files[fn]
                    y = int(m.attributes["year"])
                    v = dict(zip(names, vals))
                    rows = [("lodes_jobs", "", v["C000"])] + [("lodes_jobs_by_earnings", cat, v[c]) for c, cat in CE.items()] + \
                           [("lodes_jobs_by_industry", cat, v[c]) for c, cat in CNS.items()]
                    for metric, cat, value in rows:
                        core.add(prov[m.release_id], geo_type=level, geo_id=g, geo_vintage="census", metric_code=metric,
                                 category=cat, period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y),
                                 value=float(value), unit="jobs", observation_type="observed")
                    counts[f"{level}_{y}"] = counts.get(f"{level}_{y}", 0) + 1
    finally:
        con.close()
        core.close()
        (scratch / "lodes.duckdb").unlink(missing_ok=True)
    _write_releases(out, year_prov, "lodes")
    summary.update(core_rows=core.rows, areas=counts)
    return summary


def _commuting(con, od: list[ReleaseManifest], data_dir: Path, core: ObservationWriter, summary: dict, counts: dict) -> dict:
    """County commuting statistics from OD block pairs; one release per data year."""
    by_year: dict[int, list[ReleaseManifest]] = {}
    for m in od:
        by_year.setdefault(int(m.attributes["year"]), []).append(m)
    provs = {}
    all_states = {v for k, v in STATE_FIPS.items() if k != "PR"}
    for y, ms in sorted(by_year.items()):
        covered = {STATE_FIPS[str(m.attributes["state"]).upper()] for m in ms if m.attributes.get("part") == "main"}
        missing = all_states - covered
        flags = ["lodes8_all_jobs", "commuting_flows"] + (["od_excludes_ak_mi"] if missing else [])
        tag = hashlib.sha256("".join(sorted(m.sha256 for m in ms)).encode()).hexdigest()[:12]
        prov = provs[y] = Provenance.of(ms, f"lodes_od_{y}_{tag}", "lodes_od", flags)
        files = ", ".join(path_literal(data_dir / m.artifact_path) for m in ms)
        con.execute("DROP TABLE IF EXISTS od")
        con.execute(f"""CREATE TABLE od AS SELECT left(h_geocode, 5) AS home, left(w_geocode, 5) AS work, sum(S000)::DOUBLE AS jobs
                        FROM read_csv([{files}], header = true, compression = 'gzip',
                                      types = {{'w_geocode': 'VARCHAR', 'h_geocode': 'VARCHAR'}})
                        GROUP BY 1, 2""")
        cov = "(" + ", ".join(f"'{s}'" for s in sorted(covered)) + ")"
        per = dict(period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y))

        def add(county, metric, value, category="", prov=prov, per=per):
            core.add(prov, geo_type="county", geo_id=county, geo_vintage="census", metric_code=metric, category=category,
                     value=float(value), unit="jobs", observation_type="observed", **per)  # LODES counts jobs, not people
        # resident side: only home states whose within-state flows (main file) exist
        for c, total, same in con.execute(f"""SELECT home, sum(jobs), sum(jobs) FILTER (WHERE home = work) FROM od
                                             WHERE left(home, 2) IN {cov} GROUP BY 1""").fetchall():
            add(c, "lodes_resident_workers", total)
            add(c, "lodes_commuters_outbound", total - (same or 0))
        for c, total, same in con.execute("SELECT work, sum(jobs), sum(jobs) FILTER (WHERE home = work) FROM od GROUP BY 1").fetchall():
            add(c, "lodes_live_and_work_in_county", same or 0)
            add(c, "lodes_commuters_inbound", total - (same or 0))
        for c, other, jobs in con.execute(f"""SELECT work, home, jobs FROM od WHERE home <> work
                                              QUALIFY row_number() OVER (PARTITION BY work ORDER BY jobs DESC, home) <= {OD_TOP}""").fetchall():
            add(c, "lodes_commuters_inbound_from", jobs, other)
        for c, other, jobs in con.execute(f"""SELECT home, work, jobs FROM od WHERE home <> work AND left(home, 2) IN {cov}
                                              QUALIFY row_number() OVER (PARTITION BY home ORDER BY jobs DESC, work) <= {OD_TOP}""").fetchall():
            add(c, "lodes_commuters_outbound_to", jobs, other)
        pairs, jobs = con.execute("SELECT count(*), sum(jobs) FROM od").fetchone()
        summary.setdefault("od", {})[str(y)] = {"files": len(ms), "county_pairs": pairs, "jobs": jobs,
                                                "states_without_od": sorted(missing)}
        counts[f"od_county_{y}"] = con.execute("SELECT count(DISTINCT work) FROM od").fetchone()[0]
    con.execute("DROP TABLE IF EXISTS od")
    return provs


def specs_for(cfg: dict) -> list[tuple[str, str, int]]:
    """(release id, state postal code, year) for every published state-year the catalog asks for."""
    out = []
    for st in sorted(k.lower() for k in STATE_FIPS if k != "PR"):
        years = [y for y in cfg["years"] if y not in cfg.get("unavailable", {}).get(st, [])]
        years += [cfg["latest_available"][st]] if st in cfg.get("latest_available", {}) else []
        out += [(f"lodes_wac_{st}_{y}", st, y) for y in sorted(set(years))]
    return out


def od_specs_for(cfg: dict) -> list[tuple[str, str, str, int]]:
    """(release id, state, part, year) for the OD years the catalog asks for, skipping states without files."""
    return [(f"lodes_od_{part}_{st}_{y}", st, part, y) for y in cfg.get("od_years", [])
            for st in sorted(k.lower() for k in STATE_FIPS if k != "PR")
            if y not in cfg.get("unavailable", {}).get(st, []) for part in ("main", "aux")]
