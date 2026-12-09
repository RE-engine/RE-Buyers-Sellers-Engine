"""LEHD LODES8 WAC: validation, catalog coverage gaps, block-to-tract/county/state sums, tract parquet layout."""
import gzip
import json

import duckdb

from backend.tests.conftest import make_manifest
from pipelines.census import lodes

HEAD = ",".join(lodes.HEADER + ["CR01", "createdate"])


def _block(geo: str, ce: tuple[int, int, int], sector: int = 1) -> str:
    total = sum(ce)
    cns = [0] * 20
    cns[sector - 1] = total
    return ",".join([geo, str(total), str(total), "0", "0", *map(str, ce), *map(str, cns), "0", "20251201"])


def _gz(blocks: list[str]) -> bytes:
    return gzip.compress(("\n".join([HEAD, *blocks]) + "\n").encode())


def test_payload_errors(tmp_path):
    ok = tmp_path / "ok.csv.gz"
    ok.write_bytes(_gz([_block("482015100001001", (1, 2, 3))]))
    assert lodes.payload_errors(ok, "48") == []
    assert "not a 2020 block of state 06" in lodes.payload_errors(ok, "06")[0]
    bad = tmp_path / "bad.csv.gz"
    bad.write_bytes(_gz([_block("482015100001001", (1, 2, 3)).replace(",6,6,", ",7,6,", 1)]))
    assert "do not add up" in lodes.payload_errors(bad, "48")[0]
    empty = tmp_path / "e.csv.gz"
    empty.write_bytes(_gz([]))
    assert lodes.payload_errors(empty, "48") == ["no blocks (header only)"]
    (tmp_path / "junk.csv.gz").write_bytes(b"junk")
    assert "unreadable" in lodes.payload_errors(tmp_path / "junk.csv.gz", "48")[0]


def test_catalog_skips_unpublished_state_years():
    cfg = {"years": [2014, 2019, 2024], "unavailable": {"ak": [2019, 2024], "mi": [2024]}, "latest_available": {"ak": 2016, "mi": 2021}}
    got = {(st, y) for _, st, y in lodes.specs_for(cfg)}
    assert ("ak", 2016) in got and ("ak", 2019) not in got and ("mi", 2021) in got and ("mi", 2024) not in got
    assert ("tx", 2024) in got and ("dc", 2014) in got and not any(st == "pr" for st, _ in got)
    assert len(got) == 51 * 3 - 3 + 2


def test_build_sums_blocks_to_tracts_counties_and_states(tmp_path):
    data = tmp_path / "data"
    tx = make_manifest(data, "lehd_lodes", "lodes_wac_tx_2024", _gz([
        _block("482015100001001", (1, 2, 3), sector=4), _block("482015100001002", (10, 0, 0), sector=4),
        _block("482015200001001", (0, 5, 0), sector=16), _block("481130100001001", (0, 0, 7), sector=10)]),
        attributes={"kind": "lodes_wac", "state": "tx", "year": "2024"}, suffix=".csv.gz")
    dc = make_manifest(data, "lehd_lodes", "lodes_wac_dc_2014", _gz([_block("110010001001000", (4, 0, 0))]),
                       attributes={"kind": "lodes_wac", "state": "dc", "year": "2014"}, suffix=".csv.gz")
    out = tmp_path / "out"
    s = lodes.build([tx, dc], data, out, tmp_path / "scratch")
    assert s["blocks"] == 5 and s["years"] == [2014, 2024] and s["areas"]["tract_2024"] == 3
    t = duckdb.sql(f"SELECT * FROM read_parquet('{out}/small_area/geo_type=tract/lodes.parquet')")
    rows = {(r[0], r[4], r[5]): r for r in t.fetchall()}
    cols = t.columns
    harris = dict(zip(cols, rows[("48201510000", "lodes_jobs", "")]))
    assert harris["value"] == 16.0 and harris["geo_vintage"] == "census2020" and harris["county_fips"] == "48201"
    assert harris["period_label"] == "2024" and str(harris["period_end"]) == "2024-12-31" and harris["moe"] is None
    assert "lodes8_all_jobs" in harris["quality_flags"] and harris["release_id"].startswith("lodes_wac_2024_")
    assert dict(zip(cols, rows[("48201510000", "lodes_jobs_by_earnings", "earnings_le_1250")]))["value"] == 11.0
    assert not any(k[1] == "lodes_jobs_by_industry" for k in rows)  # sectors stop at the county
    core = [line.split("\t") for line in gzip.decompress((out / "core_rows.tsv.gz").read_bytes()).decode().splitlines()]
    hdr = core[0]
    recs = [dict(zip(hdr, r)) for r in core[1:]]
    val = {(r["geo_type"], r["geo_id"], r["metric_code"], r["category"]): float(r["value"]) for r in recs}
    assert val[("county", "48201", "lodes_jobs", "")] == 21.0 and val[("state", "48", "lodes_jobs", "")] == 28.0
    assert val[("county", "48201", "lodes_jobs_by_industry", "naics_23")] == 16.0
    assert val[("county", "48113", "lodes_jobs_by_industry", "naics_52")] == 7.0
    assert val[("state", "11", "lodes_jobs", "")] == 4.0
    rel = duckdb.sql(f"SELECT release_id, source_id, lineage FROM read_parquet('{out}/lodes_releases.parquet') ORDER BY 1").fetchall()
    assert [r[0][:15] for r in rel] == ["lodes_wac_2014_", "lodes_wac_2024_"] and {r[1] for r in rel} == {"lehd_lodes"}
    assert rel[1][2].startswith("lodes_wac_tx_2024@")
    assert json.dumps(s)  # summary is plain JSON for build.json


OD_HEAD = ",".join(lodes.OD_HEADER + ["createdate"])


def _pair(w: str, h: str, n: int) -> str:
    return ",".join([w, h, str(n), str(n), "0", "0", str(n), "0", "0", str(n), "0", "0", "20251201"])


def _od(pairs: list[str]) -> bytes:
    return gzip.compress(("\n".join([OD_HEAD, *pairs]) + "\n").encode())


def test_od_payload_checks(tmp_path):
    p = tmp_path / "m.csv.gz"
    p.write_bytes(_od([_pair("482015100001001", "481130100001001", 3)]))
    assert lodes.od_payload_errors(p, "48", "main") == []
    assert "does not fit a aux file" in lodes.od_payload_errors(p, "48", "aux")[0]  # main: home in state
    p.write_bytes(_od([_pair("482015100001001", "481130100001001", 3).replace(",3,3,", ",4,3,", 1)]))
    assert "age bands" in lodes.od_payload_errors(p, "48", "main")[0]


def test_commuting_flows_county_statistics(tmp_path):
    from pipelines.common.catalog import catalog_specs
    od_specs = [s for s in catalog_specs() if s.source_id == "lehd_lodes" and s.attributes["kind"] == "lodes_od"]
    assert len(od_specs) == 49 * 2 and not {s.attributes["state"] for s in od_specs} & {"ak", "mi"}
    data = tmp_path / "data"
    att = {"kind": "lodes_od", "year": "2024"}
    # Texas: Harris (201) workplaces hold 10 Harris residents and 5 from Dallas (113); 2 Dallas residents work in Dallas.
    main = make_manifest(data, "lehd_lodes", "lodes_od_main_tx_2024", _od([
        _pair("482015100001001", "482015100002001", 10), _pair("482015100001001", "481130100001001", 5),
        _pair("481130100001001", "481130100002002", 2)]), {**att, "state": "tx", "part": "main"}, suffix=".csv.gz")
    # aux: 4 Oklahoma (40109) residents work in Harris
    aux = make_manifest(data, "lehd_lodes", "lodes_od_aux_tx_2024", _od([_pair("482015100001001", "401090001001001", 4)]),
                        {**att, "state": "tx", "part": "aux"}, suffix=".csv.gz")
    out = tmp_path / "out"
    s = lodes.build([main, aux], data, out, tmp_path / "scratch")
    assert s["od"]["2024"]["jobs"] == 21 and "ak" not in s["od"]["2024"]["states_without_od"]
    core = [line.split("\t") for line in gzip.decompress((out / "core_rows.tsv.gz").read_bytes()).decode().splitlines()]
    recs = [dict(zip(core[0], r)) for r in core[1:]]
    val = {(r["geo_id"], r["metric_code"], r["category"]): float(r["value"]) for r in recs}
    assert val[("48201", "lodes_live_and_work_in_county", "")] == 10 and val[("48201", "lodes_commuters_inbound", "")] == 9
    assert val[("48201", "lodes_commuters_inbound_from", "48113")] == 5 and val[("48201", "lodes_commuters_inbound_from", "40109")] == 4
    assert val[("48113", "lodes_resident_workers", "")] == 7 and val[("48113", "lodes_commuters_outbound", "")] == 5
    assert val[("48113", "lodes_commuters_outbound_to", "48201")] == 5
    assert ("40109", "lodes_resident_workers", "") not in val  # Oklahoma's own main file is not in this build
    flags = {r["quality_flags"] for r in recs}
    assert all("od_excludes_ak_mi" in f and "commuting_flows" in f for f in flags)
    assert {r["release_id"][:13] for r in recs} == {"lodes_od_2024"}
