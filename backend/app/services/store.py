"""Read access to processed snapshots (DuckDB views over Parquet). One read-only connection per snapshot."""
import json
import os
import re
import threading
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import duckdb
import yaml

from pipelines.build import output_dir
from pipelines.common.snapshot import current_snapshot, list_snapshots, snapshot_releases
from pipelines.common.sql import path_literal

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT_RE = re.compile(r"snap-[0-9a-f]{16}")

ATTRIBUTION = {
    "property_records": "Recorded sales and assessor rolls: District of Columbia Office of Tax and Revenue via Open Data DC (CC BY 4.0); "
                        "NYC Department of Finance via NYC Open Data; State of Maryland (SDAT, Department of Planning, MD iMAP); "
                        "NJ Office of Information Technology, Office of GIS (NJOGIS), Parcels and MOD-IV Composite; "
                        "Florida Department of Revenue, Property Tax Oversight, Sale Data Files (public records, ch. 119, F.S.).",
    "acs": "U.S. Census Bureau, American Community Survey. This product uses Census Bureau data but is not endorsed or certified by the Census Bureau.",
    "population_estimates": "U.S. Census Bureau, Population Estimates Program.",
    "irs_soi_migration": "Internal Revenue Service, Statistics of Income, SOI Tax Stats - Migration Data.",
    "hmda": "FFIEC Home Mortgage Disclosure Act data (CFPB Data Browser).",
    "fhfa_hpi": "Federal Housing Finance Agency, FHFA House Price Index (FHFA HPI).",
    "bls_laus": "U.S. Bureau of Labor Statistics, Local Area Unemployment Statistics (not seasonally adjusted). "
                "BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.",
    "geography": "U.S. Census Bureau cartographic boundaries; OMB metropolitan delineation (July 2023).",
    "building_permits": "U.S. Census Bureau, Building Permits Survey.",
    "bls_qcew": "U.S. Bureau of Labor Statistics, Quarterly Census of Employment and Wages. "
                "BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.",
    "census_new_residential_sales": "U.S. Census Bureau and HUD, New Residential Sales (Survey of Construction). New houses only.",
    "census_new_residential_construction": "U.S. Census Bureau and HUD, New Residential Construction.",
    "census_hvs": "U.S. Census Bureau, Current Population Survey/Housing Vacancy Survey.",
    "freddie_pmms": "Freddie Mac, Primary Mortgage Market Survey (PMMS). Used with attribution; values unaltered.",
    "realtor_inventory": "Realtor.com Economic Research.",
    "fhfa_uad": "Federal Housing Finance Agency, Uniform Appraisal Dataset (UAD) Aggregate Statistics.",
    "fhfa_nmdb": "Federal Housing Finance Agency, National Mortgage Database (NMDB®) Aggregate Statistics.",
    "fhfa_loan_limits": "Federal Housing Finance Agency, Conforming Loan Limits (full county list).",
    "fema_nri": "FEMA, National Risk Index (county layer, data version as stated in each release); for planning purposes only.",
    "cfpb_mpt": "Consumer Financial Protection Bureau, Mortgage Performance Trends (National Mortgage Database sample).",
    "hud_fmr_il": "U.S. Department of Housing and Urban Development, Office of Policy Development and Research: Fair Market "
                  "Rents and Income Limits (HUD USER API).",
    "fred": "Federal Reserve Bank of St. Louis, FRED (series of BLS and the Federal Reserve Board). This product uses the "
            "FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.",
    "lehd_lodes": "U.S. Census Bureau, LEHD Origin-Destination Employment Statistics (LODES), version 8.",
}

# Explicit product precedence, applied after period and availability and before release_id, wherever one query can
# see two products of one metric (only ACS 1- and 5-year overlap): the 5-year estimate wins a tie because every
# geography has it and its sample is larger. Lower rank wins. Without it the tie fell to how release ids sort.
PRODUCT_PRECEDENCE = ("acs5", "acs1")


def product_rank_sql(column: str = "product") -> str:
    whens = " ".join(f"WHEN '{p}' THEN {i}" for i, p in enumerate(PRODUCT_PRECEDENCE))
    return f"CASE {column} {whens} ELSE {len(PRODUCT_PRECEDENCE)} END"


PRODUCT_RANK = product_rank_sql()
PRODUCT_RANK_O = product_rank_sql("o.product")

VIEWS = ("observations", "observations_by_metric", "geographies", "metro_members", "series_breaks", "forecasts",
         "forecast_evaluations", "segments", "feature_panel")
# Small-area store (pipelines/small_area.py, transform version 6+): one hive-partitioned observation set plus tables.
SMALL_AREA_TABLES = ("small_area_releases", "small_area_geographies", "small_area_members", "small_area_relationships",
                     "coverage_registry", "property_releases", "property_sales", "property_parcels", "lodes_releases", "transaction_coverage",
                     "coverage_denominators")
# Build stages that add tract rows to the small-area partitions also write their releases (version 9+ property, 10+ LODES).
STAGE_RELEASES = ("property_releases", "lodes_releases")


class SnapshotNotFound(KeyError):
    pass


class SnapshotNotBuilt(RuntimeError):
    pass


@dataclass
class Snapshot:
    snapshot_id: str
    path: Path
    con: duckdb.DuckDBPyConnection
    build: dict
    _undated: list[dict] | None = None

    def undated_releases(self) -> list[dict]:
        """Releases in this snapshot with no known availability date. Every as-of view excludes them, so as-of
        responses list them (`excluded_undated_releases`) instead of dropping them silently. Computed once."""
        if self._undated is None:
            q = ("SELECT source_id, release_id, any_value(availability_basis) AS basis, count(*) AS observations FROM observations"
                 " WHERE available_from IS NULL GROUP BY 1, 2 ORDER BY 1, 2") if self._has_column("availability_basis") else \
                ("SELECT source_id, release_id, 'unknown' AS basis, count(*) AS observations FROM observations"
                 " WHERE available_from IS NULL GROUP BY 1, 2 ORDER BY 1, 2")
            cur = self.cursor()
            self._undated = [dict(zip(("source_id", "release_id", "availability_basis", "observations"), r)) for r in cur.execute(q).fetchall()]
        return self._undated

    def _has_column(self, name: str) -> bool:
        return any(r[0] == name for r in self.cursor().execute("DESCRIBE observations").fetchall())

    def cursor(self) -> duckdb.DuckDBPyConnection:
        return self.con.cursor()  # one cursor per request; DuckDB cursors are safe to use from one thread each

    def has(self, name: str) -> bool:
        return (self.path / f"{name}.parquet").is_file()

    def has_small_area(self) -> bool:
        return (self.path / "small_area").is_dir() and self.has("small_area_geographies")


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._lock = threading.Lock()
        self._open: dict[str, Snapshot] = {}
        self._files: dict[str, tuple[str, ...]] = {}

    def current(self) -> str | None:
        return current_snapshot(self.data_dir)

    def snapshots(self) -> list[str]:
        return list_snapshots(self.data_dir)

    def resolve(self, snapshot_id: str | None) -> str:
        sid = snapshot_id or self.current()
        if sid is None:
            raise SnapshotNotFound("no snapshot has been promoted")
        if not SNAPSHOT_RE.fullmatch(sid) or sid not in self.snapshots():
            raise SnapshotNotFound(f"unknown snapshot {sid!r}")
        return sid

    def get(self, snapshot_id: str | None = None) -> Snapshot:
        sid = self.resolve(snapshot_id)
        path = output_dir(self.data_dir, sid)
        # Forecasts are written after the build; a snapshot opened in between is reopened once they appear. The old
        # connection is not closed here: a request may still hold it, and it closes when its last reference goes.
        files = tuple(n for n in VIEWS + SMALL_AREA_TABLES if (path / f"{n}.parquet").is_file())
        with self._lock:
            if sid in self._open and self._files.get(sid) == files:
                return self._open[sid]
            if not (path / "build.json").is_file():
                raise SnapshotNotBuilt(f"snapshot {sid} has not been built; run `uv run python -m pipelines.build --snapshot {sid}`")
            con = duckdb.connect(config={"memory_limit": "1GB", "threads": int(os.environ.get("RE_DUCKDB_THREADS", "2"))})
            for name in files:
                extra = [r for r in STAGE_RELEASES if r in files]
                if name == "small_area_releases" and extra:  # stage tract rows (property, LODES) join their releases
                    parts = ", ".join(path_literal(path / f"{n}.parquet") for n in (name, *extra))
                    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet([{parts}], union_by_name = true)")
                    continue
                con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet({path_literal(path / f'{name}.parquet')})")
            if (path / "small_area").is_dir():
                # every file of a type partition: data.parquet (small-area stage) and property.parquet (property stage)
                con.execute("CREATE VIEW small_area_observations AS SELECT * FROM read_parquet("
                            f"{path_literal(path / 'small_area' / '*' / '*.parquet')}, hive_partitioning = true, union_by_name = true)")
            if "observations" in files and "observations_by_metric" not in files:  # built before the metric-ordered copy
                con.execute("CREATE VIEW observations_by_metric AS SELECT * FROM observations")
            snap = Snapshot(sid, path, con, json.loads((path / "build.json").read_text()))
            self._open.pop(sid, None)
            self._open[sid] = snap
            self._files[sid] = files
            if len(self._open) > 4:  # bound memory: keep a few snapshots open
                old = next(k for k in self._open if k != sid)
                self._files.pop(old, None)
                self._open.pop(old).con.close()
            return snap

    def releases(self, snapshot_id: str):
        return snapshot_releases(snapshot_id, self.data_dir)

    @cached_property
    def metric_catalog(self) -> dict[str, dict]:
        doc = yaml.safe_load((ROOT / "configs" / "metrics.yaml").read_text())
        return doc["metrics"]

    @cached_property
    def evidence(self) -> dict:
        return yaml.safe_load((ROOT / "configs" / "metrics.yaml").read_text()).get("evidence", {})

    def metric_evidence(self, code: str) -> dict:
        """Evidence class and interpretation limits for one metric (configs/metrics.yaml `evidence`)."""
        ev, d = self.evidence, self.metric_catalog.get(code, {})
        o = ev.get("overrides", {}).get(code, {})
        cls = o.get("class") or ("derived" if d.get("observation_type") == "derived" else None) \
            or ev.get("source_defaults", {}).get(d.get("source"), "observed")
        meta = ev.get("classes", {}).get(cls, {})
        return {"evidence_class": cls, "evidence_label": meta.get("label", cls), "evidence_note": meta.get("note"),
                "proxy_for": o.get("proxy_for"), "not_a_measure_of": o.get("not_a_measure_of")}

    def snapshot_dates(self, sid: str) -> dict:
        """Snapshot build time and the newest release publication and retrieval dates, cached per snapshot."""
        cache = self.__dict__.setdefault("_snapshot_dates", {})
        if sid not in cache:
            from pipelines.common.snapshot import available_from
            rels = self.releases(sid)
            avail = [a for r in rels if (a := available_from(r)) is not None]
            retrieved = [r.retrieved_at for r in rels if getattr(r, "retrieved_at", None)]
            built = None
            bj = output_dir(self.data_dir, sid) / "build.json"
            if bj.is_file():
                built = json.loads(bj.read_text()).get("built_at")
            cache[sid] = {"snapshot_built_at": built, "latest_release_available": max(avail).isoformat() if avail else None,
                          "latest_retrieved_at": max(retrieved).isoformat() if retrieved else None, "releases": len(rels)}
        return cache[sid]

    @cached_property
    def display_names(self) -> dict[str, str]:
        return yaml.safe_load((ROOT / "configs" / "metrics.yaml").read_text()).get("display_names", {})

    @cached_property
    def forecast_targets(self) -> dict[str, dict]:
        return yaml.safe_load((ROOT / "configs" / "metrics.yaml").read_text())["forecast_targets"]
