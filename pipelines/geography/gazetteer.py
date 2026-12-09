"""Census Gazetteer files (land and water area, internal point) and 2020 relationship files.

Gazetteer 2024 files describe the geographies ACS 2020-2024 tabulates: 2020 tracts and ZCTAs, 2024 county
subdivisions and places, and the 2023 CBSA delineation. Relationship files record area overlaps: a ZCTA can span
several counties (and states), and a 2020 tract can draw on several 2010 tracts. Overlap shares are land-area shares,
not population or housing weights, so they document geography and are never used to move values between areas.
"""
import csv
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

# Gazetteer kind -> (small-area geo type, geography vintage of the 2024 files)
GAZETTEER = {"gazetteer_tract": ("tract", "census2020"), "gazetteer_zcta": ("zcta", "census2020"),
             "gazetteer_county_subdivision": ("county_subdivision", "acs2024"), "gazetteer_place": ("place", "acs2024"),
             "gazetteer_cbsa": ("micro", "cbsa2023")}
SQM_PER_SQMI = 2_589_988.110336


def _float(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def iter_gazetteer(path: Path) -> Iterator[tuple[str, float | None, float | None, float | None, float | None]]:
    """(GEOID, land m2, water m2, internal-point latitude, longitude) for each row of a Gazetteer zip."""
    with zipfile.ZipFile(path) as z:
        member = next(n for n in z.namelist() if n.endswith(".txt"))
        raw = z.read(member)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    header = [h.strip() for h in next(reader)]
    ix = {h: i for i, h in enumerate(header)}
    for need in ("GEOID", "ALAND", "AWATER", "INTPTLAT", "INTPTLONG"):
        if need not in ix:
            raise ValueError(f"{path.name}: Gazetteer column {need} missing")
    for r in reader:
        if not r or len(r) < len(header):
            continue
        r = [c.strip() for c in r]
        yield r[ix["GEOID"]], _float(r[ix["ALAND"]]), _float(r[ix["AWATER"]]), _float(r[ix["INTPTLAT"]]), _float(r[ix["INTPTLONG"]])


# Relationship kind -> (from type, from vintage, to type, to vintage, from column, to column, from-area col, to-area col)
RELATIONSHIPS = {
    "rel_zcta_county": ("zcta", "census2020", "county", "census", "GEOID_ZCTA5_20", "GEOID_COUNTY_20",
                        "AREALAND_ZCTA5_20", "AREALAND_COUNTY_20"),
    "rel_tract20_tract10": ("tract", "census2020", "tract", "census2010", "GEOID_TRACT_20", "GEOID_TRACT_10",
                            "AREALAND_TRACT_20", "AREALAND_TRACT_10"),
}


def iter_relationships(path: Path, kind: str) -> Iterator[tuple]:
    """(from_type, from_id, from_vintage, to_type, to_id, to_vintage, land_part_m2, share_of_from, share_of_to)."""
    ft, fv, tt, tv, fc, tc, fa, ta = RELATIONSHIPS[kind]
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        for r in csv.DictReader(f, delimiter="|"):
            a, b = (r.get(fc) or "").strip(), (r.get(tc) or "").strip()
            if not a or not b:
                continue  # a county or 2010 tract with no counterpart (water-only or new area)
            part, fa_v, ta_v = _float(r.get("AREALAND_PART")), _float(r.get(fa)), _float(r.get(ta))
            yield (ft, a, fv, tt, b, tv, part,
                   None if not part or not fa_v else part / fa_v, None if not part or not ta_v else part / ta_v)
