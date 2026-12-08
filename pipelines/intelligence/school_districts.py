"""NCES CCD enrollment, NCES EDGE Geographic Relationship Files (GRF) and Census SDRP boundary pipeline.

Supports parsing official federal CSV/ZIP downloads (NCES CCD ccd_lea_029 / ccd_lea_052, NCES EDGE GRF
county/CBSA tables, Census SDRP boundary inventory/relationship tables, and Urban Institute CCD JSON API)
into normalized Parquet tables compatible with the snapshot architecture.

Usage:
  uv run python -m pipelines.intelligence.school_districts --help
"""
import argparse
import csv
import hashlib
import io
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from backend.app.schemas.school_districts import (
    DistrictBoundaryRelation,
    DistrictEnrollmentRecord,
    DistrictGeoType,
    DistrictMarketLink,
)
from pipelines.common.sql import path_literal

ROOT = Path(__file__).resolve().parents[2]

NCES_SUPPRESSION = {
    "-1": "suppressed_by_source",
    "-2": "not_applicable",
    "-9": "not_computable",
    "": "not_published",
}

_PK5_GRADES = {"PK", "KG", "01", "02", "03", "04", "05", "-1", "1", "2", "3", "4", "5"}
_G68_GRADES = {"06", "07", "08", "6", "7", "8"}
_G912_GRADES = {"09", "10", "11", "12", "9"}
_EXCLUDE_TOTAL_GRADES = {"AE", "UG", "NO", "TOTAL", "TOT"}


def normalize_leaid(raw: str | int | None) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s.isdigit() or len(s) > 7:
        return None
    return s.zfill(7)


def infer_district_geo_type(lea_type: str | int | None, name: str | None = None) -> DistrictGeoType:
    """Infer unified/elementary/secondary from NCES/Census district level or name."""
    s = (name or "").lower()
    lt = str(lea_type or "").strip().lower()
    if lt in ("950", "elementary", "elem") or "elementary school district" in s:
        return "school_district_elementary"
    if lt in ("960", "secondary", "high") or "high school district" in s or "secondary school district" in s:
        return "school_district_secondary"
    return "school_district_unified"


def _xlsx_col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _read_xlsx_bytes(data: bytes) -> list[dict[str, str]]:
    """Zero-dependency stdlib parser for XLSX workbooks (first worksheet -> list of string dicts)."""
    with zipfile.ZipFile(io.BytesIO(data)) as xf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in xf.namelist():
            root = ET.fromstring(xf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    txt = "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t")
                    shared_strings.append(txt)
        sheet_names = sorted(n for n in xf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n, re.I))
        if not sheet_names:
            raise ValueError("xlsx archive contains no worksheet")
        s_root = ET.fromstring(xf.read(sheet_names[0]))
        grid: list[dict[int, str]] = []
        for row_el in s_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_map: dict[int, str] = {}
            next_col = 0
            for c_el in row_el:
                if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                    continue
                ref = c_el.attrib.get("r")
                col_i = _xlsx_col_index(ref) if ref else next_col
                next_col = col_i + 1
                ctype = c_el.attrib.get("t", "")
                val = ""
                if ctype == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                else:
                    v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        if ctype == "s" and v_el.text.isdigit():
                            sidx = int(v_el.text)
                            val = shared_strings[sidx] if 0 <= sidx < len(shared_strings) else ""
                        else:
                            val = v_el.text
                row_map[col_i] = val
            if row_map:
                grid.append(row_map)
        if not grid:
            return []
        max_col = max(max(r.keys()) for r in grid)
        headers = [grid[0].get(i, f"COL_{i}").strip() for i in range(max_col + 1)]
        out: list[dict[str, str]] = []
        for rmap in grid[1:]:
            if not any(v.strip() for v in rmap.values()):
                continue
            out.append({headers[i]: rmap.get(i, "") for i in range(len(headers)) if headers[i]})
        return out


def _open_csv_rows(path: Path, member_hint: str | None = None) -> list[dict[str, str]]:
    """Read tabular rows from .csv, .xlsx, or multi-table .zip archive (.csv/.txt/.xlsx).

    When `member_hint` is given for a multi-table zip (such as NCES EDGE GRFxx.zip containing 11 files),
    selects the matching member instead of blindly taking the first entry (which is typically _lea_aiannh).
    """
    suf = path.suffix.lower()
    if suf == ".xlsx":
        return _read_xlsx_bytes(path.read_bytes())
    if suf == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/") and n.lower().endswith((".csv", ".txt", ".xlsx"))]
            if member_hint:
                hint_low = member_hint.lower()
                matched = [n for n in names if hint_low in Path(n).name.lower()]
                if matched:
                    names = matched
                elif len(names) > 1:
                    raise ValueError(f"{path}: no zip member matches {member_hint!r}")
            # Prefer CSV/TXT first when available alongside XLSX
            chosen = next((n for n in names if n.lower().endswith((".csv", ".txt"))), None)
            if chosen is None:
                chosen = next((n for n in names if n.lower().endswith(".xlsx")), None)
            if not chosen:
                raise ValueError(f"{path}: zip archive contains no supported CSV/TXT/XLSX table")
            if chosen.lower().endswith(".xlsx"):
                return _read_xlsx_bytes(zf.read(chosen))
            with zf.open(chosen) as fb:
                text = io.TextIOWrapper(fb, encoding="utf-8-sig", errors="replace", newline="")
                return list(csv.DictReader(text))
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        return list(csv.DictReader(f))


def _iter_csv_rows(path: Path, member_hint: str | None = None):
    """Stream rows of a CSV, or of the CSV member of a zip, without holding the table in memory (the CCD membership
    CSV is about 650 MB uncompressed). Workbooks are read whole (they are small); other formats via _open_csv_rows."""
    if path.suffix.lower() != ".zip":
        if path.suffix.lower() == ".xlsx":
            yield from _read_xlsx_bytes(path.read_bytes())
            return
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            yield from csv.DictReader(f)
        return
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".csv", ".txt")) and not n.startswith("__MACOSX/")]
        if member_hint:
            names = [n for n in names if member_hint.lower() in Path(n).name.lower()] or names
        if not names:
            yield from _open_csv_rows(path, member_hint)
            return
        with zf.open(names[0]) as fb:
            yield from csv.DictReader(io.TextIOWrapper(fb, encoding="utf-8-sig", errors="replace", newline=""))


def _resolver(keys) -> Any:
    """_col semantics with the lookup resolved once per header instead of once per cell."""
    upper = {k.upper(): k for k in keys}
    cache: dict[tuple[str, ...], str | None] = {}

    def get(row: dict[str, Any], *prefixes: str) -> str | None:
        if prefixes not in cache:
            found = None
            for p in prefixes:
                pu = p.upper()
                found = upper.get(pu) or next((orig for k, orig in upper.items() if k.startswith(pu)), None)
                if found:
                    break
            cache[prefixes] = found
        k = cache[prefixes]
        return row.get(k) if k else None
    return get


def _col(row: dict[str, Any], *prefixes: str) -> str | None:
    """Case-insensitive / vintage-suffix-tolerant column lookup (e.g. NAME_LEA23 matches NAME_LEA)."""
    upper = {k.upper(): v for k, v in row.items()}
    for p in prefixes:
        pu = p.upper()
        if pu in upper:
            return upper[pu]
        for k, v in upper.items():
            if k.startswith(pu):
                return v
    return None


def parse_edge_grf_county(
    path: Path,
    geo_vintage: str,
    metro_members: dict[str, set[str]] | None = None,
    metro_titles: dict[str, str] | None = None,
    district_types: dict[str, DistrictGeoType] | None = None,
) -> list[DistrictMarketLink]:
    """Parse NCES EDGE GRF School District-to-County relationship table into DistrictMarketLinks.

    Computes district_land_share (fraction of district land in county) and market_land_share
    (fraction of county land in district), plus rolls up counties to OMB 2023 metros without
    double-counting multi-county districts.
    """
    rows = _open_csv_rows(path, member_hint="_lea_county")
    raw_links: list[dict[str, Any]] = []
    dist_total_land: dict[str, float] = defaultdict(float)
    county_total_land: dict[str, float] = defaultdict(float)

    for r in rows:
        leaid = normalize_leaid(_col(r, "LEAID"))
        st = (_col(r, "STATEFP", "STFIPS") or "").strip().zfill(2)
        co = (_col(r, "COUNTYFP") or "").strip().zfill(3)
        stco = (_col(r, "STCOUNTY", "COUNTY_GEOID", "CNTY") or "").strip()
        county_geoid = stco.zfill(5) if stco.isdigit() and len(stco) <= 5 else (st + co if st.isdigit() and co.isdigit() else None)
        if not leaid or not county_geoid or len(county_geoid) != 5:
            continue
        land_raw = _col(r, "LANDAREA", "AREALAND")
        try:
            land = max(0.0, float(land_raw)) if land_raw not in (None, "") else 0.0
        except ValueError:
            land = 0.0
        pop_w_raw = _col(r, "POP_WEIGHT", "POP_SHARE")
        pop_w = float(pop_w_raw) if pop_w_raw not in (None, "") else None
        name = (_col(r, "NAME_LEA", "LEA_NAME") or f"District {leaid}").strip()
        cname = (_col(r, "NAME_COUNTY", "COUNTY_NAME") or "").strip() or None
        dtype = (district_types or {}).get(leaid) or infer_district_geo_type(_col(r, "LEA_TYPE", "SUMLEVEL"), name)
        raw_links.append({
            "geo_id": leaid,
            "geo_type": dtype,
            "district_name": name,
            "county": county_geoid,
            "county_name": cname,
            "land": land,
            "pop_weight": pop_w,
        })
        dist_total_land[leaid] += land
        county_total_land[county_geoid] += land

    # Skip optional EDGE CT/block-group tables later; handle NAME_COUNTYXX alias in TECHDOC.
    links: list[DistrictMarketLink] = []
    # Deduplicate same (leaid, county) rows if source has sub-splits by summing land.
    by_dc: dict[tuple[str, str], dict[str, Any]] = {}
    for x in raw_links:
        k = (x["geo_id"], x["county"])
        if k not in by_dc:
            by_dc[k] = dict(x)
        else:
            by_dc[k]["land"] += x["land"]

    for x in sorted(by_dc.values(), key=lambda d: (d["county"], d["geo_id"])):
        dtot = dist_total_land[x["geo_id"]]
        ctot = county_total_land[x["county"]]
        links.append(DistrictMarketLink(
            geo_id=x["geo_id"],
            geo_type=x["geo_type"],
            district_name=x["district_name"],
            market_type="county",
            market_id=x["county"],
            market_name=x["county_name"],
            overlap_land_sqmi=round(x["land"], 6),
            district_land_share=round(x["land"] / dtot, 6) if dtot > 0 else 0.0,
            market_land_share=round(x["land"] / ctot, 6) if ctot > 0 else 0.0,
            population_weight=round(x["pop_weight"], 6) if x["pop_weight"] is not None else None,
            weight_basis="population" if x["pop_weight"] is not None else "land_area",
            geo_vintage=geo_vintage,
        ))

    if metro_members:
        county_to_metro = {c: m for m, cs in metro_members.items() for c in cs}
        metro_total_land = {m: sum(county_total_land.get(c, 0.0) for c in cs) for m, cs in metro_members.items()}
        by_dm: dict[tuple[str, str], dict[str, Any]] = {}
        for x in by_dc.values():
            m = county_to_metro.get(x["county"])
            if not m:
                continue
            k = (x["geo_id"], m)
            if k not in by_dm:
                by_dm[k] = {
                    "geo_id": x["geo_id"],
                    "geo_type": x["geo_type"],
                    "district_name": x["district_name"],
                    "metro": m,
                    "land": x["land"],
                    "pop_weight": x["pop_weight"],
                }
            else:
                by_dm[k]["land"] += x["land"]
                if x["pop_weight"] is not None:
                    by_dm[k]["pop_weight"] = (by_dm[k]["pop_weight"] or 0.0) + x["pop_weight"]

        for x in sorted(by_dm.values(), key=lambda d: (d["metro"], d["geo_id"])):
            dtot = dist_total_land[x["geo_id"]]
            mtot = metro_total_land.get(x["metro"], 0.0)
            links.append(DistrictMarketLink(
                geo_id=x["geo_id"],
                geo_type=x["geo_type"],
                district_name=x["district_name"],
                market_type="metro",
                market_id=x["metro"],
                market_name=(metro_titles or {}).get(x["metro"]),
                overlap_land_sqmi=round(x["land"], 6),
                district_land_share=round(x["land"] / dtot, 6) if dtot > 0 else 0.0,
                market_land_share=round(x["land"] / mtot, 6) if mtot > 0 else 0.0,
                population_weight=round(min(1.0, x["pop_weight"]), 6) if x["pop_weight"] is not None else None,
                weight_basis="population" if x["pop_weight"] is not None else "land_area",
                geo_vintage=geo_vintage,
            ))

    return links


def parse_edge_grf_cbsa(
    path: Path,
    geo_vintage: str,
    district_types: dict[str, DistrictGeoType] | None = None,
) -> list[DistrictMarketLink]:
    """Parse NCES EDGE GRF School District-to-CBSA table (`grfxx_lea_cbsa`) directly into metro links."""
    rows = _open_csv_rows(path, member_hint="_lea_cbsa")
    by_dm: dict[tuple[str, str], dict[str, Any]] = {}
    dist_total: dict[str, float] = defaultdict(float)
    metro_total: dict[str, float] = defaultdict(float)
    for r in rows:
        leaid = normalize_leaid(_col(r, "LEAID"))
        cbsa = (_col(r, "CBSA") or "").strip()
        if not leaid or not cbsa.isdigit() or len(cbsa) != 5:
            continue
        try:
            land = max(0.0, float(_col(r, "LANDAREA", "AREALAND") or 0.0))
        except ValueError:
            land = 0.0
        name = (_col(r, "NAME_LEA", "LEA_NAME") or f"District {leaid}").strip()
        mname = (_col(r, "NAME_CBSA", "CBSA_NAME") or "").strip() or None
        dtype = (district_types or {}).get(leaid) or infer_district_geo_type(_col(r, "LEA_TYPE", "SUMLEVEL"), name)
        k = (leaid, cbsa)
        if k not in by_dm:
            by_dm[k] = {"geo_id": leaid, "geo_type": dtype, "district_name": name, "metro": cbsa, "metro_name": mname, "land": land}
        else:
            by_dm[k]["land"] += land
        dist_total[leaid] += land
        metro_total[cbsa] += land

    out: list[DistrictMarketLink] = []
    for x in sorted(by_dm.values(), key=lambda d: (d["metro"], d["geo_id"])):
        dtot = dist_total[x["geo_id"]]
        mtot = metro_total[x["metro"]]
        out.append(DistrictMarketLink(
            geo_id=x["geo_id"], geo_type=x["geo_type"], district_name=x["district_name"],
            market_type="metro", market_id=x["metro"], market_name=x["metro_name"],
            overlap_land_sqmi=round(x["land"], 6),
            district_land_share=round(x["land"] / dtot, 6) if dtot > 0 else 0.0,
            market_land_share=round(x["land"] / mtot, 6) if mtot > 0 else 0.0,
            population_weight=None, weight_basis="land_area", geo_vintage=geo_vintage,
        ))
    return out


def parse_ccd_directory_csv(path: Path) -> dict[str, DistrictGeoType]:
    """Parse NCES CCD LEA Universe Directory (`ccd_lea_029`) to classify unified vs elementary/secondary districts."""
    rows = _open_csv_rows(path, member_hint="029")
    out: dict[str, DistrictGeoType] = {}
    for r in rows:
        leaid = normalize_leaid(_col(r, "LEAID"))
        if not leaid:
            continue
        name = _col(r, "LEA_NAME", "NAME_LEA")
        gslo = (_col(r, "GSLO", "LOWEST_GRADE_OFFERED") or "").strip().upper()
        gshi = (_col(r, "GSHI", "HIGHEST_GRADE_OFFERED") or "").strip().upper()
        if gslo and gshi:
            hi = int(gshi) if gshi.isdigit() else (-1 if gshi in ("PK", "KG") else None)
            lo = int(gslo) if gslo.isdigit() else (-1 if gslo in ("PK", "KG") else None)
            if lo is not None and hi is not None:
                if hi <= 8 and lo < 7:
                    out[leaid] = "school_district_elementary"
                    continue
                if lo >= 7 and hi >= 9:
                    out[leaid] = "school_district_secondary"
                    continue
        out[leaid] = infer_district_geo_type(_col(r, "LEA_TYPE"), name)
    return out


def build_multi_vintage_comparability(
    vintage_records: list[tuple[str, list[dict[str, Any]]]],
    area_change_threshold_pct: float = 1.0,
) -> list[DistrictBoundaryRelation]:
    """Chain consecutive boundary vintages (e.g., GRF22 -> GRF23 -> GRF24 -> GRF25) into comparability records."""
    out: list[DistrictBoundaryRelation] = []
    for (va, ra), (vb, rb) in zip(vintage_records, vintage_records[1:]):
        out.extend(build_boundary_comparability(va, ra, vb, rb, area_change_threshold_pct=area_change_threshold_pct))
    return out


def build_boundary_comparability(
    vintage_a: str,
    records_a: list[dict[str, Any]],
    vintage_b: str,
    records_b: list[dict[str, Any]],
    area_change_threshold_pct: float = 1.0,
) -> list[DistrictBoundaryRelation]:
    """Compare two school district boundary vintages (from SDRP / GRF / TIGER) to certify comparability.

    Records must provide `geo_id` (or `LEAID`), optional `geo_type`, optional `land_area` (`LANDAREA`),
    and optional explicit SDRP change tag (`sdrp_status` / `CHANGE_TYPE`: e.g. split, merged, boundary_changed).
    Only `unchanged` or `minor_adjustment` (<= threshold) are marked `comparable=True`.
    """
    def _index(recs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in recs:
            gid = normalize_leaid(_col(r, "geo_id", "LEAID"))
            if not gid:
                continue
            land_raw = _col(r, "land_area", "LANDAREA", "AREALAND")
            try:
                land = float(land_raw) if land_raw not in (None, "") else None
            except ValueError:
                land = None
            prev = out.get(gid)
            if prev is None:
                out[gid] = {
                    "geo_type": r.get("geo_type") or infer_district_geo_type(_col(r, "LEA_TYPE"), _col(r, "NAME_LEA", "district_name")),
                    "land": land,
                    "sdrp": (_col(r, "sdrp_status", "CHANGE_TYPE") or "").strip().lower(),
                }
            elif land is not None:
                out[gid]["land"] = (prev["land"] or 0.0) + land
        return out

    idx_a = _index(records_a)
    idx_b = _index(records_b)
    all_ids = sorted(set(idx_a) | set(idx_b))
    relations: list[DistrictBoundaryRelation] = []
    for gid in all_ids:
        a, b = idx_a.get(gid), idx_b.get(gid)
        if a and not b:
            relations.append(DistrictBoundaryRelation(
                geo_id=gid, geo_type=a["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                status="retired", comparable=False, reason="district_retired_or_consolidated",
            ))
            continue
        if b and not a:
            relations.append(DistrictBoundaryRelation(
                geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                status="created", comparable=False, reason="district_created_or_split",
            ))
            continue
        assert a is not None and b is not None
        sdrp = b["sdrp"] or a["sdrp"]
        if sdrp in ("split", "merged", "boundary_changed"):
            relations.append(DistrictBoundaryRelation(
                geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                status=sdrp, comparable=False, reason=f"sdrp_{sdrp}",
            ))
            continue
        la, lb = a["land"], b["land"]
        if la and lb and la > 0:
            pct = abs(lb - la) / la * 100.0
            if pct > area_change_threshold_pct:
                relations.append(DistrictBoundaryRelation(
                    geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                    status="boundary_changed", comparable=False, area_change_pct=round(pct, 3),
                    reason=f"land_area_changed_{pct:.2f}pct_exceeds_{area_change_threshold_pct}pct",
                ))
            elif pct > 0.01:
                relations.append(DistrictBoundaryRelation(
                    geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                    status="minor_adjustment", comparable=True, area_change_pct=round(pct, 3),
                    reason="within_minor_boundary_tolerance",
                ))
            else:
                relations.append(DistrictBoundaryRelation(
                    geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                    status="unchanged", comparable=True, area_change_pct=round(pct, 4),
                ))
        else:
            relations.append(DistrictBoundaryRelation(
                geo_id=gid, geo_type=b["geo_type"], from_vintage=vintage_a, to_vintage=vintage_b,
                status="unchanged", comparable=True, reason="same_geoid_no_area_metadata",
            ))
    return relations


def _parse_school_year(raw: str | None) -> tuple[str, int]:
    s = str(raw or "").strip()
    m = re.match(r"^(\d{4})[-/](\d{2,4})$", s)
    if m:
        y1 = int(m.group(1))
        y2 = int(m.group(2)) if len(m.group(2)) == 4 else (y1 // 100) * 100 + int(m.group(2))
        return f"{y1}-{y2}", y1
    if s.isdigit() and len(s) == 4:
        y = int(s)
        return f"{y}-{y + 1}", y
    raise ValueError(f"unrecognized school year {raw!r}")


def parse_ccd_membership_csv(
    path: Path,
    source_release: str | None = None,
    available_from: date | None = None,
) -> list[DistrictEnrollmentRecord]:
    """Parse NCES CCD LEA Membership CSV/ZIP (ccd_lea_052) into DistrictEnrollmentRecords.

    Aggregates only total and grade-band student counts; demographic race/ethnicity/sex breakdowns are
    deliberately ignored. NCES suppression markers (-1, -2, -9) become null with missing_reason.
    """
    rows = _iter_csv_rows(path, member_hint="052")  # ccd_lea_052_*: the membership table, streamed
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    col = None  # resolved from the first row's header: same lookup rules, once per column
    for r in rows:
        if col is None:
            col = _resolver(r.keys())
        leaid = normalize_leaid(col(r, "LEAID"))
        if not leaid:
            continue
        sy_raw = col(r, "SCHOOL_YEAR", "SURVYEAR")
        if not sy_raw:
            continue
        sy, fall_yr = _parse_school_year(sy_raw)
        key = (leaid, sy)
        bucket = grouped.setdefault(key, {
            "fall_year": fall_yr,
            "explicit_total": None,
            "pk_5": 0,
            "g6_8": 0,
            "g9_12": 0,
            "has_grade_rows": False,
            "sum_grades": 0,
            "suppressed": False,
            "missing_reason": None,
        })
        cnt_raw = (col(r, "STUDENT_COUNT", "TOTAL", "ENROLLMENT") or "").strip()
        grade_raw = (col(r, "GRADE") or "").strip().upper()
        tot_ind = (col(r, "TOTAL_INDICATOR") or "").strip().lower()

        if cnt_raw in NCES_SUPPRESSION:
            if tot_ind.startswith("education unit total") or grade_raw in ("", "TOTAL", "NO"):
                bucket["suppressed"] = True
                bucket["missing_reason"] = NCES_SUPPRESSION[cnt_raw]
            continue
        try:
            cnt = int(float(cnt_raw))
        except ValueError:
            continue
        if cnt < 0:
            bucket["suppressed"] = True
            bucket["missing_reason"] = NCES_SUPPRESSION.get(str(cnt), "suppressed_by_source")
            continue

        # Prefer official district total row when present (`Education Unit Total`).
        if tot_ind.startswith("education unit total") or grade_raw in ("", "TOTAL"):
            bucket["explicit_total"] = cnt
            continue

        # Aggregate only non-overlapping total-across-race/sex rows (`Derived - Subtotal by Grade` or unstratified rows).
        race = (col(r, "RACE_ETHNICITY") or "").strip()
        sex = (col(r, "SEX") or "").strip()
        if (not race or race.lower() in ("not specified", "total", "all")) and (not sex or sex.lower() in ("not specified", "total", "all")):
            if grade_raw not in _EXCLUDE_TOTAL_GRADES:
                bucket["has_grade_rows"] = True
                bucket["sum_grades"] += cnt
                if grade_raw in _PK5_GRADES:
                    bucket["pk_5"] += cnt
                elif grade_raw in _G68_GRADES:
                    bucket["g6_8"] += cnt
                elif grade_raw in _G912_GRADES:
                    bucket["g9_12"] += cnt

    out: list[DistrictEnrollmentRecord] = []
    rel = source_release or path.stem
    for (leaid, sy), b in sorted(grouped.items()):
        total = b["explicit_total"] if b["explicit_total"] is not None else (b["sum_grades"] if b["has_grade_rows"] else None)
        flags = ["nces_ccd_fall_membership"]
        if b["suppressed"] and total is None:
            flags.append("source_suppressed")
        out.append(DistrictEnrollmentRecord(
            geo_id=leaid,
            school_year=sy,
            fall_year=b["fall_year"],
            total_enrollment=total,
            pk_5_enrollment=b["pk_5"] if b["has_grade_rows"] else None,
            grades_6_8_enrollment=b["g6_8"] if b["has_grade_rows"] else None,
            grades_9_12_enrollment=b["g9_12"] if b["has_grade_rows"] else None,
            missing_reason=b["missing_reason"] if total is None else None,
            quality_flags=flags,
            source_release=rel,
            available_from=available_from,
        ))
    return out


def parse_urban_enrollment_json(
    payload: dict[str, Any] | list[dict[str, Any]],
    source_release: str = "urban_ccd_api",
    available_from: date | None = None,
) -> list[DistrictEnrollmentRecord]:
    """Parse Urban Institute Education Data Portal CCD district enrollment JSON (aggregate total only)."""
    rows = payload.get("results", []) if isinstance(payload, dict) else payload
    grouped: dict[tuple[str, int], int | None] = {}
    reasons: dict[tuple[str, int], str | None] = {}
    for r in rows:
        leaid = normalize_leaid(r.get("leaid"))
        yr = r.get("year")
        if not leaid or yr is None:
            continue
        # Only aggregate total grade=99 (CCD total) or grade-level rows without demographic splits.
        grade = r.get("grade")
        race = r.get("race")
        sex = r.get("sex")
        if race not in (None, 99) or sex not in (None, 99):
            continue
        if grade not in (None, 99):
            continue
        enr = r.get("enrollment")
        key = (leaid, int(yr))
        if enr is None or (isinstance(enr, (int, float)) and enr < 0):
            grouped[key] = None
            reasons[key] = NCES_SUPPRESSION.get(str(int(enr)) if isinstance(enr, (int, float)) else "", "suppressed_by_source")
        else:
            grouped[key] = int(enr)
            reasons[key] = None

    return [
        DistrictEnrollmentRecord(
            geo_id=leaid,
            school_year=f"{yr}-{yr + 1}",
            fall_year=yr,
            total_enrollment=val,
            missing_reason=reasons[(leaid, yr)],
            quality_flags=["nces_ccd_via_urban_api"],
            source_release=source_release,
            available_from=available_from,
        )
        for (leaid, yr), val in sorted(grouped.items())
    ]


def _insert(con, table: str, rows: list[tuple]) -> None:
    """Columnar insert: one registered relation instead of one statement per row (13k rows: ~10 ms, not ~4 s)."""
    cols = list(zip(*rows))

    def column(values: tuple) -> np.ndarray:
        a = np.empty(len(values), dtype=object)  # 1-D even when every value is an equal-length list
        a[:] = list(values)
        return a
    con.register("_rows", {f"c{i}": column(c) for i, c in enumerate(cols)})
    con.execute(f"INSERT INTO {table} SELECT {', '.join(f'c{i}' for i in range(len(cols)))} FROM _rows")
    con.unregister("_rows")


def export_school_district_artifacts(
    out_dir: Path,
    crosswalk_links: list[DistrictMarketLink],
    comparability: list[DistrictBoundaryRelation],
    enrollment: list[DistrictEnrollmentRecord],
) -> dict[str, Any]:
    """Write normalized school district Parquet tables + build summary."""
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    con.execute("""
        CREATE TABLE school_district_crosswalk (
            geo_id VARCHAR, geo_type VARCHAR, district_name VARCHAR, market_type VARCHAR,
            market_id VARCHAR, market_name VARCHAR, overlap_land_sqmi DOUBLE,
            district_land_share DOUBLE, market_land_share DOUBLE, population_weight DOUBLE,
            weight_basis VARCHAR, geo_vintage VARCHAR
        )
    """)
    if crosswalk_links:
        _insert(con, "school_district_crosswalk", [
                (x.geo_id, x.geo_type, x.district_name, x.market_type, x.market_id, x.market_name,
                 x.overlap_land_sqmi, x.district_land_share, x.market_land_share, x.population_weight,
                 x.weight_basis, x.geo_vintage)
                for x in crosswalk_links
        ])

    con.execute("""
        CREATE TABLE school_district_comparability (
            geo_id VARCHAR, geo_type VARCHAR, from_vintage VARCHAR, to_vintage VARCHAR,
            status VARCHAR, comparable BOOLEAN, area_change_pct DOUBLE, reason VARCHAR
        )
    """)
    if comparability:
        _insert(con, "school_district_comparability", [
                (x.geo_id, x.geo_type, x.from_vintage, x.to_vintage, x.status, x.comparable, x.area_change_pct, x.reason)
                for x in comparability
        ])

    con.execute("""
        CREATE TABLE school_district_enrollment (
            geo_id VARCHAR, school_year VARCHAR, fall_year INTEGER,
            total_enrollment BIGINT, pk_5_enrollment BIGINT, grades_6_8_enrollment BIGINT, grades_9_12_enrollment BIGINT,
            missing_reason VARCHAR, quality_flags VARCHAR[], source_release VARCHAR, available_from DATE
        )
    """)
    if enrollment:
        _insert(con, "school_district_enrollment", [
                (x.geo_id, x.school_year, x.fall_year, x.total_enrollment, x.pk_5_enrollment,
                 x.grades_6_8_enrollment, x.grades_9_12_enrollment, x.missing_reason, x.quality_flags,
                 x.source_release, x.available_from)
                for x in enrollment
        ])

    for tbl in ("school_district_crosswalk", "school_district_comparability", "school_district_enrollment"):
        con.execute(f"COPY {tbl} TO {path_literal(out_dir / (tbl + '.parquet'))} (FORMAT parquet, COMPRESSION zstd)")
    con.close()

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "crosswalk_rows": len(crosswalk_links),
        "comparability_rows": len(comparability),
        "enrollment_rows": len(enrollment),
        "comparability_breakdown": {
            "comparable": sum(1 for c in comparability if c.comparable),
            "non_comparable": sum(1 for c in comparability if not c.comparable),
        },
        "elapsed_seconds": round(time.perf_counter() - t0, 4),
    }
    (out_dir / "school_district_pipeline_report.json").write_text(json.dumps(report, indent=2))
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build school district crosswalk, comparability and enrollment tables.")
    ap.add_argument("--grf-county", type=Path, help="NCES EDGE GRF county CSV/XLSX/ZIP")
    ap.add_argument("--grf-cbsa", type=Path, help="Optional direct NCES EDGE GRF CBSA CSV/XLSX/ZIP")
    ap.add_argument("--grf-vintage", default="sd2025")
    ap.add_argument("--prior-grf-county", type=Path, help="Prior EDGE GRF county file for boundary comparability diff")
    ap.add_argument("--prior-vintage", default="sd2024")
    ap.add_argument("--ccd-directory", type=Path, help="NCES CCD ccd_lea_029 CSV or ZIP for LEA grade-span types")
    ap.add_argument("--ccd-membership", type=Path, action="append", default=[], help="NCES CCD ccd_lea_052 CSV or ZIP")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data" / "intelligence")
    args = ap.parse_args(argv)

    district_types = parse_ccd_directory_csv(args.ccd_directory) if args.ccd_directory else None
    links: list[DistrictMarketLink] = []
    if args.grf_county:
        links.extend(parse_edge_grf_county(args.grf_county, args.grf_vintage, district_types=district_types))
    if args.grf_cbsa:
        links.extend(parse_edge_grf_cbsa(args.grf_cbsa, args.grf_vintage, district_types=district_types))

    comparability: list[DistrictBoundaryRelation] = []
    if args.prior_grf_county and args.grf_county:
        prev_rows = _open_csv_rows(args.prior_grf_county, member_hint="_lea_county")
        curr_rows = _open_csv_rows(args.grf_county, member_hint="_lea_county")
        comparability = build_boundary_comparability(args.prior_vintage, prev_rows, args.grf_vintage, curr_rows)

    enrollment = [rec for p in args.ccd_membership for rec in parse_ccd_membership_csv(p)]
    report = export_school_district_artifacts(args.out_dir, links, comparability, enrollment)
    inputs = [p for p in [args.ccd_directory, args.prior_grf_county, args.grf_county, args.grf_cbsa, *args.ccd_membership] if p]
    report["input_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs if p.is_file()}
    (args.out_dir / "school_district_pipeline_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
