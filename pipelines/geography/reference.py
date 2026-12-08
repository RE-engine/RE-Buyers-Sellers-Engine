"""Official geography reference files: OMB delineation (xlsx), ACS geography lists and series-break detection."""
import csv
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from pipelines.geography.keys import ACS_SUMLEVELS, canonical_acs_geo, county_geoid, normalize_geoid, parse_acs_geo_id

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xlsx_rows(path: Path, sheet: int = 0) -> list[list[str]]:
    """Cell text of one worksheet (stdlib only). Empty cells become ''."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rid = wb.findall("m:sheets/m:sheet", _NS)[sheet].get(_REL)
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == rid)
        root = ET.fromstring(z.read("xl/" + target.lstrip("/").removeprefix("xl/")))
    rows = []
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", _NS):
            col = 0
            for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", _NS)
            if c.get("t") == "s" and v is not None:
                text = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t"))
            else:
                text = v.text if v is not None else ""
            cells[col - 1] = text or ""
        rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
    return rows


@dataclass
class Cbsa:
    code: str
    title: str
    kind: str  # metro | micro
    counties: dict[str, str] = field(default_factory=dict)  # county GEOID -> Central | Outlying
    divisions: dict[str, tuple[str, set[str]]] = field(default_factory=dict)  # metropolitan division code -> (title, counties)


def parse_delineation(path: Path) -> dict[str, Cbsa]:
    rows = read_xlsx_rows(path)
    hdr_i = next(i for i, r in enumerate(rows) if r and r[0].strip() == "CBSA Code")
    hdr = [h.strip() for h in rows[hdr_i]]
    ix = {h: hdr.index(h) for h in hdr}
    out: dict[str, Cbsa] = {}
    for r in rows[hdr_i + 1:]:
        if len(r) < len(hdr) or not r[0].strip().isdigit():
            continue  # footnotes
        code = normalize_geoid("metro", r[ix["CBSA Code"]])
        kind = "metro" if "Metropolitan" in r[ix["Metropolitan/Micropolitan Statistical Area"]] else "micro"
        c = out.setdefault(code, Cbsa(code, r[ix["CBSA Title"]].strip(), kind))
        geoid = county_geoid(r[ix["FIPS State Code"]], r[ix["FIPS County Code"]])
        if geoid in c.counties:
            raise ValueError(f"duplicate county {geoid} in CBSA {code}")
        c.counties[geoid] = r[ix["Central/Outlying County"]].strip()
        div = r[ix["Metropolitan Division Code"]].strip() if "Metropolitan Division Code" in ix else ""
        if div:
            c.divisions.setdefault(normalize_geoid("metro", div), (r[ix["Metropolitan Division Title"]].strip(), set()))[1].add(geoid)
    seen: dict[str, str] = {}
    for c in out.values():
        for g in c.counties:
            if g in seen:
                raise ValueError(f"county {g} in two CBSAs ({seen[g]}, {c.code})")
            seen[g] = c.code
    return out


def iter_text_table(path: Path, delimiter: str | None = None):
    """Stream rows of a delimited text file (utf-8, falling back to latin-1 for older Census files)."""
    with open(path, "rb") as fb:
        head = fb.read(1 << 20)
    try:
        head.decode("utf-8-sig")
        enc = "utf-8-sig"
    except UnicodeDecodeError:
        enc = "latin-1"
    with open(path, encoding=enc, errors="replace", newline="") as f:
        first = f.readline()
        delim = delimiter or ("|" if "|" in first else ",")
        f.seek(0)
        yield from csv.DictReader(f, delimiter=delim)


def read_text_table(path: Path, delimiter: str | None = None) -> list[dict[str, str]]:
    return list(iter_text_table(path, delimiter))


@dataclass(frozen=True)
class AcsGeo:
    geo_type: str
    geo_id: str
    name: str
    memi: str  # 1 metro, 2 micro, '' otherwise


def load_acs_geos(path: Path, sumlevels: dict[str, str] = ACS_SUMLEVELS, cbsa_kind: str = "metro") -> dict[str, AcsGeo]:
    """Canonical ACS id (see canonical_acs_geo) -> tracked geography. CBSA rows (310) are kept only for `cbsa_kind`:
    metro for the core build, micro for the small-area store."""
    out = {}
    for r in iter_text_table(path):
        if (r.get("SUMLEVEL") or "").strip() not in sumlevels:
            continue
        gid = (r.get("DADSID") or r.get("GEO_ID") or r.get("GEOID") or "").strip()
        canon = canonical_acs_geo(gid)
        if canon is None:
            continue
        sumlevel, comp, code = canon[:3], canon[3:5], canon[7:]
        parsed = parse_acs_geo_id(f"{sumlevel}00{comp}US{code}", sumlevels)
        if not parsed:
            continue
        gid = canon
        memi = (r.get("MEMI") or "").strip()
        name = (r.get("NAME") or "").strip()
        # MEMI is blank on CBSA rows of the table-based lists; the official name suffix identifies the type.
        if sumlevel == "310":
            is_kind = (memi == "1" or name.endswith("Metro Area")) if cbsa_kind == "metro" else (memi == "2" or name.endswith("Micro Area"))
            if not is_kind:
                continue
        out[gid] = AcsGeo(parsed[0], parsed[1], name, memi)
    return out


def series_breaks(ids_by_period: dict[str, set[str]]) -> list[dict]:
    """GEOIDs that appear or disappear between consecutive periods (sorted keys): code-level boundary changes.

    Boundary changes that keep a GEOID cannot be detected from codes and need the Census change list.
    """
    periods = sorted(ids_by_period)
    out = []
    for a, b in zip(periods, periods[1:]):
        for g in sorted(ids_by_period[a] - ids_by_period[b]):
            out.append({"geo_id": g, "event": "retired", "after": a, "before": b})
        for g in sorted(ids_by_period[b] - ids_by_period[a]):
            out.append({"geo_id": g, "event": "created", "after": a, "before": b})
    return out
