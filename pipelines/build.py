"""Build processed, queryable outputs for one promoted snapshot.

data/processed/<snapshot_id>/v<TRANSFORM_VERSION>/
  observations.parquet, geographies.parquet, metro_members.parquet, series_breaks.parquet, boundaries/*.geojson, build.json
The output directory is written under a temporary name and renamed into place, so a failed build never
replaces a good one, and a finished build for the same snapshot and transform version is reused as is.

Usage: uv run python -m pipelines.build [--snapshot snap-...] [--data-dir data] [--force]
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import yaml

from pipelines import coverage, small_area, stages
from pipelines.bls import laus, qcew
from pipelines.census import acs, bps, lodes, newhomes, pep
from pipelines.cfpb import mpt as cfpb_mpt
from pipelines.common.observations import ObservationWriter, load_observations
from pipelines.common.snapshot import current_snapshot, snapshot_releases
from pipelines.common.sql import SPILL_CAP, copy_sorted, path_literal
from pipelines.fema import nri as fema_nri
from pipelines.fhfa import county, divisions, hpi, loan_limits, nmdb, uad
from pipelines.fred import series as fred_series
from pipelines.freddie import pmms
from pipelines.geography.boundaries import ATTRIBUTION, shapefile_zip_to_geojson
from pipelines.geography.keys import DIVISION_NAMES
from pipelines.geography.reference import parse_delineation, series_breaks
from pipelines.hmda import lar
from pipelines.hud import fmr_il as hud_fmr_il
from pipelines.irs import migration
from pipelines.property import adapters as property_adapters
from pipelines.property import build as property_build
from pipelines.realtor import inventory

TRANSFORM_VERSION = "14"  # 2: FHFA division-derived metros; 3: BPS, QCEW, PMMS, Realtor.com; 4: monthly BPS, quarterly QCEW;
# 5: CV reliability flags on derived ACS rates and ratios; 6: small-area store (pipelines/small_area.py), new ACS housing
# tables, FHFA ZIP and tract indexes, Gazetteer and relationship files, coverage registry; 7: FHFA UAD, BPS permit
# offices, coverage registry keyed by product (ACS 1-year and 5-year apart); 8: permit offices' county in geographies;
# 9: property records (pipelines/property/build.py), stage cache (pipelines/stages.py); 10: FHFA NMDB (pipelines/fhfa/nmdb.py) and
# conforming loan limits (pipelines/fhfa/loan_limits.py), LEHD LODES (pipelines/census/lodes.py)
# 11: Cook, Allegheny, Massachusetts, King County, Twin Cities property records; FRED and HUD (keyed); FEMA NRI; CFPB MPT;
# LODES commuting flows; coverage evidence levels and transaction_coverage.parquet
# 12: latest_sale_records and modeled_estimate evidence levels; aligned coverage denominators (coverage_denominators.parquet)
# 13: first_available_from capped at verified availability; property dedup keeps shared instruments (multi-parcel); Adams County CO
# 14: Connecticut parcel_id null (no assessor id in the source); spec quality flags; complete_years_only (source_data_ends); Sarpy County NE
ROOT = Path(__file__).resolve().parents[1]


def boundary_changes(path: Path = ROOT / "configs" / "geography_changes.yaml") -> list[dict]:
    return yaml.safe_load(path.read_text())["boundary_changes"]


def output_dir(data_dir: Path, snapshot_id: str) -> Path:
    return data_dir / "processed" / snapshot_id / f"v{TRANSFORM_VERSION}"


def build(snapshot_id: str, data_dir: Path, force: bool = False) -> Path:
    out = output_dir(data_dir, snapshot_id)
    if (out / "build.json").is_file() and not force:
        return out
    manifests = snapshot_releases(snapshot_id, data_dir)
    tmp = out.parent / f".tmp-v{TRANSFORM_VERSION}-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    timings, summary = {}, {}
    progress = stages.Progress(data_dir, snapshot_id)
    try:
        t0 = time.perf_counter()
        geo = {m.attributes.get("kind"): m for m in manifests if m.source_id == "geography"}
        cbsas = parse_delineation(data_dir / geo["delineation_2023"].artifact_path) if "delineation_2023" in geo else {}
        metros = {c.code: set(c.counties) for c in cbsas.values() if c.kind == "metro"}
        titles = {c.code: c.title for c in cbsas.values() if c.kind == "metro"}
        names: dict[tuple[str, str, str], str] = {("metro", c, "cbsa2023"): t for c, t in titles.items()}
        names.update({("census_division", d, "census"): n for d, n in DIVISION_NAMES.items()})
        # 2023 metropolitan divisions (FHFA NMDB publishes 33 of its 100 metros as divisions): named, members below.
        names.update({("metro_division", d, "cbsa2023"): t for c in cbsas.values() if c.kind == "metro"
                      for d, (t, _) in c.divisions.items()})
        boundaries = {}
        for kind, gt in (("cb_state", "state"), ("cb_county", "county"), ("cb_cbsa", "metro")):
            if kind in geo:
                keep = set(metros) if gt == "metro" else None  # micropolitan areas are not a supported type
                boundaries[gt] = shapefile_zip_to_geojson(data_dir / geo[kind].artifact_path, tmp / "boundaries" / f"{gt}.geojson", gt, keep=keep)
        timings["geography"] = time.perf_counter() - t0

        # Metropolitan divisions of 2023 metros: FHFA publishes these instead of the parent (pipelines/fhfa/divisions.py).
        parents = {c.code: {d: cs for d, (_, cs) in c.divisions.items()} for c in cbsas.values() if c.kind == "metro" and c.divisions}
        division_titles = {d: t for c in cbsas.values() if c.kind == "metro" for d, (t, _) in c.divisions.items()}
        fhfa_divisions: dict = {}
        w = ObservationWriter(tmp / "observations.tsv.gz")
        for name, fn in (
            ("acs", lambda: acs.transform(manifests, data_dir, w, names)),
            ("irs", lambda: migration.transform(manifests, data_dir, w, metros)),
            ("pep", lambda: pep.transform(manifests, data_dir, w, names, metros)),
            ("fhfa", lambda: hpi.transform(manifests, data_dir, w, names, titles, division_titles, fhfa_divisions)),
            ("hmda", lambda: lar.transform(manifests, data_dir, w, metros)),
            ("bls", lambda: laus.transform(manifests, data_dir, w, titles)),
            ("fhfa_county", lambda: county.transform(manifests, data_dir, w)),
            ("bps", lambda: bps.transform(manifests, data_dir, w, metros)),
            ("qcew", lambda: qcew.transform(manifests, data_dir, w, metros)),
            ("qcew_quarterly", lambda: qcew.transform_quarterly(manifests, data_dir, w, metros)),
            ("pmms", lambda: pmms.transform(manifests, data_dir, w)),
            ("census_housing", lambda: newhomes.transform(manifests, data_dir, w, names)),
            ("fhfa_uad", lambda: uad.transform(manifests, data_dir, core=w)),
            ("fhfa_nmdb", lambda: nmdb.transform(manifests, data_dir, w, metros, division_titles)),
            ("fhfa_loan_limits", lambda: loan_limits.transform(manifests, data_dir, w)),
            ("fred", lambda: fred_series.transform(manifests, data_dir, w)),
            ("hud_fmr_il", lambda: hud_fmr_il.transform(manifests, data_dir, w)),
            ("fema_nri", lambda: fema_nri.transform(manifests, data_dir, w)),
            ("cfpb_mpt", lambda: cfpb_mpt.transform(manifests, data_dir, w, set(metros))),
            ("realtor", lambda: inventory.transform(manifests, data_dir, w, set(metros))),
        ):
            t = time.perf_counter()
            with progress.stage(name):
                summary[name] = fn()
            timings[name] = time.perf_counter() - t
        w.close()
        # Property records (approved jurisdictions only): cached by input hashes; its state and county rows join the
        # core load below, its files (records, parcel roll, tract statistics) are linked into the build.
        t = time.perf_counter()
        with progress.stage("property") as st:
            pdir, summary["property"], reused = stages.cached(
                "property", stages.stage_key("property", manifests, property_adapters.fingerprint()), data_dir,
                lambda d: property_build.build(manifests, data_dir, d, tmp / "property_scratch"))
            st["status_override"] = "reused" if reused else "done"
            stages.link_tree(pdir, tmp, exclude=("core_rows.tsv.gz",))
            shutil.rmtree(tmp / "property_scratch", ignore_errors=True)
        timings["property"] = time.perf_counter() - t
        # LEHD LODES workplace jobs (pipelines/census/lodes.py): cached like property; county and state rows join the core
        # load, tract rows are a file of the small-area tract partition.
        t = time.perf_counter()
        with progress.stage("lodes") as st:
            ldir, summary["lodes"], reused = stages.cached(
                "lodes", stages.stage_key("lodes", manifests), data_dir,
                lambda d: lodes.build(manifests, data_dir, d, tmp / "lodes_scratch"))
            st["status_override"] = "reused" if reused else "done"
            stages.link_tree(ldir, tmp, exclude=("core_rows.tsv.gz",))
            shutil.rmtree(tmp / "lodes_scratch", ignore_errors=True)
        timings["lodes"] = time.perf_counter() - t

        t = time.perf_counter()
        # An on-disk database keeps the loaded table compressed instead of spilling it whole; the spill cap makes a
        # build fail loudly rather than outgrow the temporary-storage budget (docs/nationwide/storage.md).
        con = duckdb.connect(str(tmp / "core.duckdb"), config={"memory_limit": "1GB", "temp_directory": str(tmp / "spill"),
                                                               "max_temp_directory_size": SPILL_CAP})
        with progress.stage("load"):
            load_observations(con, tmp / "observations.tsv.gz")
            for stage_dir in (pdir, ldir):
                if (stage_dir / "core_rows.tsv.gz").is_file():
                    load_observations(con, stage_dir / "core_rows.tsv.gz", append=True)
        if fhfa_divisions.get("series"):
            w2 = ObservationWriter(tmp / "derived.tsv.gz")
            summary["fhfa"]["division_parents"] = divisions.derive(
                fhfa_divisions["series"], parents,
                divisions.owner_unit_weights(con, parents), fhfa_divisions["periods"], fhfa_divisions["lag"],
                fhfa_divisions["provenance"], w2, fhfa_divisions.get("published", set()))
            w2.close()
            load_observations(con, tmp / "derived.tsv.gz", append=True)
            (tmp / "derived.tsv.gz").unlink()
        con.execute("CREATE TABLE geographies (geo_type VARCHAR, geo_id VARCHAR, geo_vintage VARCHAR, name VARCHAR)")
        if names:
            con.executemany("INSERT INTO geographies VALUES (?, ?, ?, ?)", [(*k, v) for k, v in sorted(names.items())])
        # Geographies that have observations but no name source keep a null name rather than being dropped.
        con.execute("""INSERT INTO geographies SELECT DISTINCT o.geo_type, o.geo_id, o.geo_vintage, NULL FROM observations o
                       ANTI JOIN geographies g USING (geo_type, geo_id, geo_vintage)""")
        con.execute("""CREATE TABLE metro_members (cbsa VARCHAR, county VARCHAR, geo_vintage VARCHAR, central_outlying VARCHAR,
                       cbsa_title VARCHAR, division VARCHAR)""")  # division: the county's metropolitan division (null if none)
        division_of = {cty: d for c in cbsas.values() if c.kind == "metro" for d, (_, cs) in c.divisions.items() for cty in cs}
        members = [(c.code, cty, role, c.title, division_of.get(cty)) for c in cbsas.values() if c.kind == "metro"
                   for cty, role in sorted(c.counties.items())]
        if members:
            con.executemany("INSERT INTO metro_members VALUES (?, ?, 'cbsa2023', ?, ?, ?)", members)
        ids = {}
        for rel, gid in con.execute("""SELECT release_id, geo_id FROM observations WHERE geo_type = 'county'
                                       AND metric_code IN ('acs_population', 'pep_population')""").fetchall():
            ids.setdefault(rel, set()).add(gid)
        breaks = []
        # ACS 1-year is excluded: counties enter and leave it at the 65,000 publication threshold, not on code changes.
        for family in ("acs5_", "pep_v"):
            fam = {r: s for r, s in ids.items() if r.startswith(family)}
            breaks += [{**b, "family": family.rstrip("_")} for b in series_breaks(fam)] if len(fam) > 1 else []
        # Boundary changes that kept the code come from the Census change list; `after`/`before` name the PEP vintages
        # on either side of the change.
        for b in boundary_changes():
            v = int(b["first_pep_vintage"])
            breaks.append({"geo_id": b["geo_id"], "event": "boundary_changed", "after": f"pep_v{v - 1}", "before": f"pep_v{v}",
                           "family": "census_change_list"})
        con.execute("CREATE TABLE series_breaks (geo_id VARCHAR, event VARCHAR, after VARCHAR, before VARCHAR, family VARCHAR)")
        if breaks:
            con.executemany("INSERT INTO series_breaks VALUES (?, ?, ?, ?, ?)", [(b["geo_id"], b["event"], b["after"], b["before"], b["family"]) for b in breaks])
        # School district crosswalk and enrollment (intelligence module), only from approved NCES releases in the
        # snapshot (catalog school_districts, 0004 P2 D1). Absent releases leave the module's no-crosswalk state.
        sd = [m for m in manifests if m.source_id == "school_districts"]
        if sd:
            t = time.perf_counter()
            from pipelines.intelligence import school_districts as sdi
            # District types (unified / elementary / secondary) from the CCD directory when one is approved.
            types = {k: v for m in sd if m.attributes.get("kind") == "nces_ccd_directory"
                     for k, v in sdi.parse_ccd_directory_csv(data_dir / m.artifact_path).items()} or None
            links = [x for m in sd if m.attributes.get("kind") == "nces_edge_grf_county"
                     for x in sdi.parse_edge_grf_county(data_dir / m.artifact_path, m.attributes["vintage"], metro_members=metros,
                                                        metro_titles=titles, district_types=types)]
            enrollment = [x for m in sd if m.attributes.get("kind") == "nces_ccd_membership"
                          for x in sdi.parse_ccd_membership_csv(data_dir / m.artifact_path, source_release=m.release_id,
                                                                available_from=m.published_at)]
            summary["school_districts"] = sdi.export_school_district_artifacts(tmp, links, [], enrollment)
            timings["school_districts"] = time.perf_counter() - t
        for table in ("geographies", "metro_members", "series_breaks"):
            con.execute(f"COPY {table} TO {path_literal(tmp / (table + '.parquet'))} (FORMAT parquet, COMPRESSION zstd)")
        copy_sorted(con, "observations", ["geo_type", "left(geo_id, 2)"], "geo_type, geo_id, metric_code, period_end",
                    tmp / "observations.parquet", "FORMAT parquet, COMPRESSION zstd")
        # The same rows ordered by metric, for cross-sectional reads (rankings, maps, peer percentiles). Row-group
        # statistics then skip every other metric; on the geography-ordered file each such read scans all rows.
        copy_sorted(con, "observations", ["metric_code"], "metric_code, geo_type, release_id, period_end, geo_id",
                    tmp / "observations_by_metric.parquet", "FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 32768")
        counts = dict(con.execute("SELECT source_id, count(*) FROM observations GROUP BY 1").fetchall())
        con.close()
        (tmp / "observations.tsv.gz").unlink()
        shutil.rmtree(tmp / "spill", ignore_errors=True)
        (tmp / "core.duckdb").unlink(missing_ok=True)
        timings["load"] = time.perf_counter() - t
        # Runs after the core connection closes, so the two DuckDB memory limits never overlap.
        # Small-area store: same ACS artifacts at tract, block group, ZCTA, place, county subdivision and micro level,
        # FHFA ZIP and tract indexes, Gazetteer attributes and relationship files. Skip with RE_SKIP_SMALL_AREA=1.
        if os.environ.get("RE_SKIP_SMALL_AREA") != "1":
            t = time.perf_counter()
            with progress.stage("small_area") as st:
                key = stages.stage_key("small_area", manifests)
                sdir, summary["small_area"], reused = stages.cached(
                    "small_area", key, data_dir, lambda d: small_area.build(manifests, data_dir, d, cbsas, tmp),
                    seed=lambda d: _seed_small_area(data_dir, key, d))
                st["status_override"] = "reused" if reused else "done"
                stages.link_tree(sdir, tmp)
            timings["small_area"] = time.perf_counter() - t
        t = time.perf_counter()
        with progress.stage("coverage_registry"):
            summary["coverage_registry"] = coverage.build_registry(tmp)
        timings["coverage_registry"] = time.perf_counter() - t
        report = {
            "snapshot_id": snapshot_id, "transform_version": TRANSFORM_VERSION,
            "built_at": datetime.now(UTC).isoformat(), "rows_by_source": counts,
            "boundaries": boundaries, "boundary_attribution": ATTRIBUTION, "series_breaks": len(breaks),
            "timings_seconds": {k: round(v, 2) for k, v in timings.items()}, "transforms": summary,
        }
        (tmp / "build.json").write_text(json.dumps(report, indent=2, default=str))
        if out.exists():
            shutil.rmtree(out)
        tmp.rename(out)
        progress.finish("succeeded", out)
        return out
    except BaseException:
        progress.finish("failed")
        shutil.rmtree(tmp, ignore_errors=True)
        raise


SMALL_AREA_FILES = ("small_area_releases.parquet", "small_area_geographies.parquet", "small_area_members.parquet",
                    "small_area_relationships.parquet")


def _seed_small_area(data_dir: Path, key: str, dest: Path) -> dict | None:
    """Fill an empty small-area cache entry from an earlier build (transform version 8+, before the cache existed)
    whose snapshot has the same small-area inputs; None if there is none."""
    for bj in sorted(data_dir.glob("processed/snap-*/v*/build.json")):
        try:
            b = json.loads(bj.read_text())
            if int(b.get("transform_version", 0)) < 8 or not b.get("transforms", {}).get("small_area"):
                continue
            if stages.stage_key("small_area", snapshot_releases(b["snapshot_id"], data_dir)) != key:
                continue
        except (OSError, ValueError, KeyError):
            continue
        src = bj.parent
        if not (src / "small_area").is_dir() or not all((src / f).is_file() for f in SMALL_AREA_FILES):
            continue
        for f in sorted((src / "small_area").rglob("data.parquet")):
            target = dest / f.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(f, target)
        for f in SMALL_AREA_FILES:
            os.link(src / f, dest / f)
        return {**b["transforms"]["small_area"], "seeded_from": str(src.relative_to(data_dir))}
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    data = a.data_dir.resolve()
    snap = a.snapshot or current_snapshot(data)
    if not snap:
        print("no current snapshot; run scripts/ingest.py first", file=sys.stderr)
        return 2
    out = build(snap, data, a.force)
    print(json.dumps(json.loads((out / "build.json").read_text()), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
