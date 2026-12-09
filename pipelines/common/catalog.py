"""Expand configs/catalog.yaml (and verified M0 evidence in configs/sources.yaml) into SourceSpecs."""
from pathlib import Path

import yaml

from pipelines.common.manifest import SourceSpec

ROOT = Path(__file__).resolve().parents[2]


def acs_column(table: str, line: int, kind: str, style: str = "prefix") -> str:
    """B25003_E001 (table-based SF) or B25003_001E (2018 prototype, column_style: suffix)."""
    return f"{table}_{line:03d}{kind}" if style == "suffix" else f"{table}_{kind}{line:03d}"


def acs_columns(table: str, lines: list[int], style: str = "prefix") -> list[str]:
    geo = "#GEO_ID" if style == "suffix" else "GEO_ID"
    return [geo] + [acs_column(table, n, k, style) for n in lines for k in ("E", "M")]


def _acs(cfg: dict) -> list[SourceSpec]:
    specs = []
    base = cfg["base"]
    for rel, r in cfg["releases"].items():
        common = dict(
            source_id="acs",
            terms_url=cfg["terms_url"],
            published_at=r.get("published_at"),
            publication_evidence=r.get("publication_evidence"),
        )
        style = r.get("column_style", "prefix")
        attrs = {"release": rel, "product": r["product"], "end_year": r["end_year"],
                 "cbsa_vintage": r["cbsa_vintage"], "prototype": bool(r.get("prototype")), "column_style": style}
        tables = cfg["core_tables"] if r["tables"] == "core" else list(cfg["tables"])
        for t in tables:
            specs.append(SourceSpec(
                release_id=f"{rel}_{t.lower()}",
                url=f"{base}{r['dir']}{r['prefix']}-{t.lower()}.dat",
                required_columns=acs_columns(t, cfg["tables"][t], style),
                delimiter="|",
                attributes={**attrs, "kind": "acs_table", "table": t},
                **common,
            ))
        geo_cols = ["SUMLEVEL", "COMPONENT", "MEMI", "NAME", "GEO_ID" if r["geos"].endswith(".txt") else "GEOID"]
        specs.append(SourceSpec(release_id=f"{rel}_geos", url=base + r["geos"], required_columns=geo_cols,
                                delimiter="|" if r["geos"].endswith(".txt") else ",",
                                attributes={**attrs, "kind": "acs_geos"}, **common))
        if r.get("shells"):
            specs.append(SourceSpec(release_id=f"{rel}_shells", url=base + r["shells"],
                                    required_columns=["Table ID", "Indent", "Unique ID", "Label"], delimiter="|",
                                    attributes={**attrs, "kind": "acs_shells"}, **common))
    return specs


def _irs(cfg: dict) -> list[SourceSpec]:
    cols = {
        "countyinflow": ["y2_statefips", "y2_countyfips", "y1_statefips", "y1_countyfips", "n1", "n2", "agi"],
        "countyoutflow": ["y1_statefips", "y1_countyfips", "y2_statefips", "y2_countyfips", "n1", "n2", "agi"],
        "stateinflow": ["y2_statefips", "y1_statefips", "n1", "n2", "agi"],
        "stateoutflow": ["y1_statefips", "y2_statefips", "n1", "n2", "agi"],
    }
    return [
        SourceSpec(source_id="irs_soi_migration", release_id=f"{kind}{rel}", url=f"{cfg['base']}{kind}{rel}.csv",
                   terms_url=cfg["terms_url"], required_columns=c,
                   attributes={"kind": f"irs_{kind}", "release": rel, "year1": 2000 + int(rel[:2]), "year2": 2000 + int(rel[2:])})
        for rel in cfg["releases"] for kind, c in cols.items()
    ]


def _pep(cfg: dict) -> list[SourceSpec]:
    specs = []
    for v in cfg["county_vintages"]:
        start = 2010 if v <= 2020 else 2020
        cols = ["SUMLEV", "STATE", "COUNTY", "STNAME", "CTYNAME", f"POPESTIMATE{v}", f"INTERNATIONALMIG{v}", f"DOMESTICMIG{v}"]
        specs.append(SourceSpec(
            source_id="population_estimates", release_id=f"co_est{v}",
            url=f"{cfg['base']}{start}-{v}/counties/totals/co-est{v}-alldata.csv", terms_url=cfg["terms_url"],
            required_columns=cols, attributes={"kind": "pep_county", "vintage": v}))
    for v in cfg["cbsa_vintages"]:
        specs.append(SourceSpec(
            source_id="population_estimates", release_id=f"cbsa_est{v}",
            url=f"{cfg['base']}2020-{v}/metro/totals/cbsa-est{v}-alldata.csv", terms_url=cfg["terms_url"],
            required_columns=["CBSA", "MDIV", "STCOU", "NAME", "LSAD", f"POPESTIMATE{v}"],
            attributes={"kind": "pep_cbsa", "vintage": v}))
    return specs


def _fhfa(cfg: dict) -> list[SourceSpec]:
    return [SourceSpec(
        source_id="fhfa_hpi", release_id="hpi_master", url=cfg["url"], terms_url=cfg["terms_url"],
        required_columns=["hpi_type", "hpi_flavor", "frequency", "level", "place_name", "place_id", "yr", "period", "index_nsa", "index_sa"],
        attributes={"kind": "fhfa_master", "release_lag_days": cfg["release_lag_days"], "release_lag_evidence": cfg["release_lag_evidence"]})] + (
        [SourceSpec(source_id="fhfa_hpi", release_id="hpi_county_annual", url=cfg["county_annual_url"], terms_url=cfg["terms_url"],
                    required_members=["xl/worksheets/sheet1.xml", "xl/sharedStrings.xml"],
                    attributes={"kind": "fhfa_county_annual"})] if cfg.get("county_annual_url") else []) + [
        SourceSpec(source_id="fhfa_hpi", release_id=k, url=a["url"], terms_url=cfg["terms_url"],
                   required_members=["xl/worksheets/sheet1.xml"] if a["format"] == "xlsx" else None,
                   required_columns=a.get("columns"), attributes={"kind": a["kind"]})
        for k, a in (cfg.get("small_area") or {}).items()]


def _geography(cfg: dict) -> list[SourceSpec]:
    """Zip archives are checked by member; plain text files (relationship files) by header columns."""
    return [SourceSpec(source_id="geography", release_id=k, url=a["url"], terms_url=cfg["terms_url"],
                       required_members=a.get("members"), required_columns=a.get("columns"),
                       delimiter=a.get("delimiter", ","), attributes={"kind": a["kind"]})
            for k, a in cfg["artifacts"].items()]


def _hmda(cfg: dict) -> list[SourceSpec]:
    return [SourceSpec(source_id="hmda", release_id=f"lar_{y}_{c}", url=cfg["base"].format(year=y, county=c),
                       terms_url=cfg["terms_url"], required_columns=cfg["required_columns"],
                       attributes={"kind": "hmda_lar_county", "year": y, "county": c})
            for y in cfg["years"] for c in cfg["counties"]] + \
        [SourceSpec(source_id="hmda", release_id=f"lar_{y}_national_{n['dataset']}", url=n["url"], terms_url=cfg["terms_url"],
                    required_members=[n["member"]],
                    attributes={"kind": "hmda_lar_national", "year": int(y), "dataset": n["dataset"], "member": n["member"]})
         for y, n in sorted((cfg.get("national") or {}).items())
         if n.get("approved", True) is True]  # approved: false = pinned and checked, not fetched until the owner decides


def _bls(cfg: dict) -> list[SourceSpec]:
    import json
    import os
    from datetime import date

    from pipelines.bls import laus
    areas = json.loads((ROOT / cfg["areas_file"]).read_text())
    keyed = bool(os.environ.get("BLS_API_KEY"))
    if keyed:
        chosen = [("state", s, None) for s in areas["states"]] + [("county", c, None) for c in areas["counties"]] + \
                 [("metro", m, st) for m, st in areas["metros"].items()]
    else:
        chosen = [("state", s, None) for s in areas["states"]] + [("county", c, None) for c in cfg["sample_counties"]] + \
                 [("metro", m, areas["metros"][m]) for m in cfg["sample_metros"]]
    bulk = cfg.get("bulk") or {}
    bulk_specs = [] if bulk.get("approved") is not True else [  # owner decision: contact for BLS's User-Agent rule
        SourceSpec(source_id="bls_laus", release_id=f"laus_bulk_{area_type}", url=bulk["base"] + name, terms_url=laus.TERMS_URL,
                   contact_env=bulk["contact_env"], attributes={"kind": "bls_laus_bulk", "area_type": area_type})
        for area_type, name in sorted(bulk["files"].items())]
    return laus.build_specs(chosen, "national" if keyed else "sample", keyed, date.today()) + bulk_specs


def _school_districts(cfg: dict) -> list[SourceSpec]:
    """NCES EDGE relationship files and CCD membership. Nothing is fetched until the owner approves the sources
    (0004 P2 D1) by setting approved: true; each release must then pin its file URL."""
    if cfg.get("approved") is not True:
        return []
    kinds = {"edge_grf_county": "nces_edge_grf_county", "ccd_membership": "nces_ccd_membership",
             "ccd_directory": "nces_ccd_directory"}
    out = []
    for r in cfg.get("releases") or []:
        out.append(SourceSpec(source_id="school_districts", release_id=r["release_id"], url=r["url"],
                              terms_url=cfg.get("terms_url"), expected_sha256=r.get("sha256"),
                              required_members=[r["member"]] if r.get("member") else None,
                              attributes={"kind": kinds[r["kind"]], "vintage": r.get("vintage"),
                                          "school_year": r.get("school_year"), "member": r.get("member")}))
    return out


def _bps(cfg: dict) -> list[SourceSpec]:
    cols = ["Survey", "FIPS", "County", "1-unit", "5+ units"]
    pl = cfg.get("place") or {}
    place_specs = [SourceSpec(source_id="building_permits", release_id=f"{r}{y}a",
                              url=f"{pl['base']}{name.replace(' ', '%20')}/{r}{y}a.txt", terms_url=cfg["terms_url"],
                              required_columns=["Survey", "State", "6-Digit", "County", "FIPS Place", "FIPS MCD"],
                              attributes={"kind": "bps_place_annual", "year": y, "region": r})
                   for y in pl.get("annual_years", []) for r, name in pl.get("regions", {}).items()]
    specs = place_specs + [SourceSpec(source_id="building_permits", release_id=f"co{y}a", url=f"{cfg['base']}co{y}a.txt",
                        terms_url=cfg["terms_url"], required_columns=cols, attributes={"kind": "bps_county_annual", "year": y})
             for y in cfg["annual_years"]]
    mo = cfg.get("monthly")
    if mo:
        specs += [SourceSpec(source_id="building_permits", release_id=f"co{y % 100:02d}{m:02d}c",
                             url=f"{cfg['base']}co{y % 100:02d}{m:02d}c.txt", terms_url=cfg["terms_url"], required_columns=cols,
                             attributes={"kind": "bps_county_monthly", "year": y, "month": m})
                  for y, m in _months(mo["from"], mo["through"]) if f"{y}-{m:02d}" not in mo.get("exclude", [])]
    return specs


def _months(first: str, last: str) -> list[tuple[int, int]]:
    y, m = map(int, first.split("-"))
    ly, lm = map(int, last.split("-"))
    out = []
    while (y, m) <= (ly, lm):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _qcew(cfg: dict) -> list[SourceSpec]:
    from pipelines.bls.qcew import REQUIRED, REQUIRED_Q
    specs = [SourceSpec(source_id="bls_qcew", release_id=f"qcew_{y}_annual", url=cfg["base"].format(year=y),
                        terms_url=cfg["terms_url"], required_columns=REQUIRED,
                        attributes={"kind": "bls_qcew_annual", "year": y})
             for y in cfg["annual_years"]]
    q = cfg.get("quarterly")
    if q:
        fy, fq = map(int, q["from"].split("Q"))
        ly, lq = map(int, q["through"].split("Q"))
        y, qq = fy, fq
        while (y, qq) <= (ly, lq):
            specs.append(SourceSpec(source_id="bls_qcew", release_id=f"qcew_{y}_q{qq}", url=q["base"].format(year=y, quarter=qq),
                                    terms_url=cfg["terms_url"], required_columns=REQUIRED_Q,
                                    attributes={"kind": "bls_qcew_quarterly", "year": y, "quarter": qq}))
            y, qq = (y + 1, 1) if qq == 4 else (y, qq + 1)
    return specs


def _pmms(cfg: dict) -> list[SourceSpec]:
    return [SourceSpec(source_id="freddie_pmms", release_id="pmms_weekly", url=cfg["url"], terms_url=cfg["terms_url"],
                       required_members=["xl/worksheets/sheet1.xml"], attributes={"kind": "freddie_pmms_weekly"})]


def _realtor(cfg: dict) -> list[SourceSpec]:
    """Approval-gated (owner decision 18): nothing is fetched unless approved: true."""
    if cfg.get("approved") is not True:
        return []
    return [SourceSpec(source_id="realtor_inventory", release_id=kind, url=url, terms_url=cfg["terms_url"],
                       required_columns=["month_date_yyyymm", "quality_flag"], attributes={"kind": kind})
            for kind, url in cfg["files"].items()]


def _uad(cfg: dict) -> list[SourceSpec]:
    return [SourceSpec(source_id="fhfa_uad", release_id=k, url=f"{cfg['base']}{f['file']}.zip", terms_url=cfg["terms_url"],
                       published_at=cfg.get("published_at"), publication_evidence=cfg.get("publication_evidence"),
                       required_members=[f"{f['file']}.csv"], attributes={"kind": "fhfa_uad", "level": f["level"]})
            for k, f in cfg["files"].items()]


def _nmdb(cfg: dict) -> list[SourceSpec]:
    """FHFA NMDB zipped CSVs, revised in place each quarter: the release id is the file kind, each revision a manifest."""
    return [SourceSpec(source_id="fhfa_nmdb", release_id=kind, url=f"{cfg['base']}{f}.zip", terms_url=cfg["terms_url"],
                       publication_evidence=cfg.get("publication_evidence"), required_members=[f"{f}.csv"],
                       attributes={"kind": kind}) for kind, f in cfg["files"].items()]

def _loan_limits(cfg: dict) -> list[SourceSpec]:
    return [SourceSpec(source_id="fhfa_loan_limits", release_id=f"cll_{y}",
                       url=f"{cfg['base']}{y}_hera-based_final_flat.{ext}", terms_url=cfg["terms_url"],
                       attributes={"kind": "fhfa_loan_limits", "year": str(y)}) for y, ext in cfg["files"].items()]

def _fema_nri(cfg: dict) -> list[SourceSpec]:
    from pipelines.fema import nri
    return nri.specs(cfg)


def _cfpb_mpt(cfg: dict) -> list[SourceSpec]:
    from pipelines.cfpb import mpt
    return mpt.specs(cfg)


def _hud_fmr_il(cfg: dict) -> list[SourceSpec]:
    import os

    from pipelines.geography.keys import STATE_FIPS
    from pipelines.hud import fmr_il
    return fmr_il.specs(cfg, STATE_FIPS) if os.environ.get("HUD_API_TOKEN") else []  # tokenless: nothing to fetch


def _fred(cfg: dict) -> list[SourceSpec]:
    import os

    from pipelines.fred import series
    return series.specs(cfg["terms_url"]) if os.environ.get("FRED_API_KEY") else []  # keyless: nothing to fetch


def _lodes(cfg: dict) -> list[SourceSpec]:
    from pipelines.census.lodes import od_specs_for, specs_for
    return [SourceSpec(source_id="lehd_lodes", release_id=rid, url=f"{cfg['base']}{st}/wac/{st}_wac_S000_JT00_{y}.csv.gz",
                       terms_url=cfg["terms_url"], attributes={"kind": "lodes_wac", "state": st, "year": str(y)})
            for rid, st, y in specs_for(cfg)] + \
        [SourceSpec(source_id="lehd_lodes", release_id=rid, url=f"{cfg['base']}{st}/od/{st}_od_{part}_JT00_{y}.csv.gz",
                    terms_url=cfg["terms_url"], attributes={"kind": "lodes_od", "state": st, "part": part, "year": str(y)})
         for rid, st, part, y in od_specs_for(cfg)]

def _census_housing(cfg: dict) -> list[SourceSpec]:
    from pipelines.census.newhomes import HVS, LAYOUTS
    out = []
    for source_id, files in cfg["files"].items():
        for kind, url in files.items():
            sheet = LAYOUTS[kind][0] if kind in LAYOUTS else "sheet1"
            assert kind in LAYOUTS or kind in HVS, kind
            out.append(SourceSpec(source_id=source_id, release_id=kind, url=url, terms_url=cfg["terms_url"],
                                  required_members=[f"xl/worksheets/{sheet}.xml"], attributes={"kind": kind}))
    return out


def _property(cfg: dict) -> list[SourceSpec]:
    """Jurisdiction property records, each fetched only when approved in configs/property_sources.yaml."""
    from pipelines.property import adapters
    out = []
    for sid, s in cfg["sources"].items():
        if not adapters.enabled(sid):
            continue
        entry = adapters.require(sid)
        if "files" in s:  # plain downloads, one per county file (no paged fetcher)
            out += [SourceSpec(source_id=sid, release_id=f"{sid}_{part}_{cfg['vintage']}", url=url, terms_url=entry["terms_url"],
                               attributes={"kind": s["kind"], "fields": ",".join(s["columns"]), "part": str(part),
                                           "vintage": cfg["vintage"]})
                    for part, url in sorted(s["files"].items())]
            continue
        out.append(SourceSpec(source_id=sid, release_id=f"{sid}_{cfg['vintage']}", url=s["endpoint"],
                              terms_url=entry["terms_url"],
                              attributes={"kind": s["kind"], "fetcher": s["fetcher"], "fields": ",".join(s["fields"]),
                                          "where": s.get("where"), "page": s.get("page"), "vintage": cfg["vintage"]}))
    return out


BUILDERS = {"property_records": _property, "acs": _acs, "fhfa_uad": _uad, "fhfa_nmdb": _nmdb, "fhfa_loan_limits": _loan_limits, "lehd_lodes": _lodes, "fred": _fred, "hud_fmr_il": _hud_fmr_il, "fema_nri": _fema_nri, "cfpb_mpt": _cfpb_mpt, "irs_soi_migration": _irs, "population_estimates": _pep, "fhfa_hpi": _fhfa,
            "geography": _geography, "hmda": _hmda, "bls_laus": _bls,
            "school_districts": _school_districts, "building_permits": _bps, "bls_qcew": _qcew,
            "freddie_pmms": _pmms, "realtor_inventory": _realtor, "census_housing": _census_housing}


def catalog_specs(path: Path = ROOT / "configs" / "catalog.yaml") -> list[SourceSpec]:
    doc = yaml.safe_load(path.read_text())
    specs = [s for source, build in BUILDERS.items() if source in doc for s in build(doc[source])]
    ids = [(s.source_id, s.release_id) for s in specs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate release ids in catalog")
    return specs


def evidence_specs(path: Path = ROOT / "configs" / "sources.yaml") -> list[SourceSpec]:
    """Pinned M0 artifacts (status verified, sha256 recorded)."""
    doc = yaml.safe_load(path.read_text())
    specs = []
    for source_id, src in doc["sources"].items():
        ev = src.get("evidence") or {}
        for a in ev.get("artifacts", []) if isinstance(ev, dict) else ev:
            if a.get("status") != "verified" or not a.get("url") or not a.get("sha256"):
                continue
            schema = a.get("schema_observed")
            header = schema.split(",") if isinstance(schema, str) and all(p.replace("_", "").isalnum() for p in schema.split(",")) and "," in schema else None
            specs.append(SourceSpec(source_id=source_id, release_id=a["artifact"], url=a["url"],
                                    terms_url=src.get("terms_url"), expected_columns=header, expected_sha256=a["sha256"]))
    return specs


def all_specs() -> list[SourceSpec]:
    """Catalog specs, with M0 sha256 pins applied to matching releases; unmatched M0 artifacts kept as is."""
    pins = {(s.source_id, s.release_id): s for s in evidence_specs()}
    specs = []
    for s in catalog_specs():
        pin = pins.pop((s.source_id, s.release_id), None)
        specs.append(s.model_copy(update={"expected_sha256": pin.expected_sha256}) if pin else s)
    return specs + list(pins.values())


def select(specs: list[SourceSpec], sources: set[str], releases: set[str], prefixes: tuple[str, ...] = ()) -> list[SourceSpec]:
    return [s for s in specs
            if (not sources or s.source_id in sources)
            and (not releases or s.release_id in releases)
            and (not prefixes or s.release_id.startswith(prefixes))]

