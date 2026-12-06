"""A tiny processed snapshot for API tests, written with the production writer and parquet layout. Invented values."""
import json
from datetime import date
from pathlib import Path

import duckdb

from backend.tests.conftest import make_manifest
from pipelines.build import output_dir
from pipelines.common.observations import ObservationWriter, Provenance, load_observations
from pipelines.common.snapshot import promote_snapshot
from pipelines.common.sql import path_literal


def build_fixture(data_dir: Path, extra=None) -> str:
    acs = make_manifest(data_dir, "acs", "acs1_2023_B25003", "x", published_at=date(2024, 9, 12))
    acs24 = make_manifest(data_dir, "acs", "acs1_2024_B25003", "y", published_at=date(2025, 9, 11))
    irs = make_manifest(data_dir, "irs_soi_migration", "countyinflow2122", "z")  # no dates: unknown availability
    sid = promote_snapshot([acs, acs24, irs], data_dir)
    out = output_dir(data_dir, sid)
    out.mkdir(parents=True)
    w = ObservationWriter(out / "obs.tsv")
    for m, year, vals in ((acs, 2023, {"48453": (0.50, 0.01), "48491": (0.60, 0.012), "12420": (0.58, 0.005)}),
                          (acs24, 2024, {"48453": (0.52, 0.01), "48491": (0.61, 0.012)})):
        prov = Provenance.of([m], f"acs1_{year}", "acs1")
        for gid, (v, moe) in vals.items():
            w.add(prov, geo_type="metro" if gid == "12420" else "county", geo_id=gid, geo_vintage="cbsa2023" if gid == "12420" else "census",
                  metric_code="acs_homeownership_rate", period_start=date(year, 1, 1), period_end=date(year, 12, 31),
                  period_label=str(year), value=v, moe=moe, unit="proportion", observation_type="estimate")
    prov = Provenance.of([irs], "irs_2122", "irs_soi_migration")
    w.add(prov, geo_type="county", geo_id="48453", geo_vintage="census", metric_code="irs_net_migration_individuals",
          period_start=date(2021, 1, 1), period_end=date(2022, 12, 31), period_label="2021-2022", value=-9351, unit="persons",
          observation_type="count")
    w.add(prov, geo_type="county", geo_id="48301", geo_vintage="census", metric_code="irs_net_migration_individuals",
          period_start=date(2021, 1, 1), period_end=date(2022, 12, 31), period_label="2021-2022", value=None, unit="persons",
          observation_type="count", missing_reason="not_published")
    if extra:
        extra(w)
    w.close()
    con = duckdb.connect()
    load_observations(con, out / "obs.tsv")
    con.execute("CREATE TABLE geographies AS SELECT * FROM (VALUES ('county', '48453', 'census', 'Travis County, Texas'),"
                "('county', '48491', 'census', '=HYPERLINK(\"x\") County, Texas'), ('county', '48301', 'census', 'Loving County, Texas'),"
                "('metro', '12420', 'unverified_2018', 'Austin-Round Rock, TX Metro Area'), ('metro', '12420', 'cbsa2020', 'Austin-Round Rock-Georgetown, TX'),"
                "('metro', '12420', 'cbsa2023', 'Austin-Round Rock-San Marcos, TX')) t(geo_type, geo_id, geo_vintage, name)")
    con.execute("CREATE TABLE metro_members AS SELECT * FROM (VALUES ('12420', '48453', 'cbsa2023', 'Central', 'Austin-Round Rock-San Marcos, TX'),"
                "('12420', '48491', 'cbsa2023', 'Central', 'Austin-Round Rock-San Marcos, TX')) t(cbsa, county, geo_vintage, central_outlying, cbsa_title)")
    con.execute("CREATE TABLE series_breaks (geo_id VARCHAR, event VARCHAR, after VARCHAR, before VARCHAR, family VARCHAR)")
    for t in ("observations", "geographies", "metro_members", "series_breaks"):
        con.execute(f"COPY {t} TO {path_literal(out / (t + '.parquet'))} (FORMAT parquet)")
    con.close()
    (out / "obs.tsv").unlink()
    (out / "build.json").write_text(json.dumps({"snapshot_id": sid, "transform_version": "1"}))
    return sid
