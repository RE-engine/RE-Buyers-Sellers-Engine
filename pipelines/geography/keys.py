"""Geography identifiers. Keys always carry type and vintage: county 48453 and CBSA 12420 are both 5 digits."""
import re

from backend.app.schemas.data import GeographyKey

WIDTHS = {
    "nation": 1, "region": 1, "census_division": 1, "state": 2, "county": 5, "metro": 5, "metro_division": 5, "tract": 11, "place": 7, "zcta": 5, "block_group": 12,
    "school_district_unified": 7, "school_district_elementary": 7, "school_district_secondary": 7,
    "county_subdivision": 10, "micro": 5, "zip": 5, "zip3": 3, "permit_office": 8,
}
# ACS summary levels (component 00 only) -> geography type
ACS_SUMLEVELS = {
    "010": "nation", "040": "state", "050": "county", "310": "metro",
    "950": "school_district_elementary", "960": "school_district_secondary", "970": "school_district_unified",
}

# Small-area summary levels (served from the small-area store, pipelines/small_area.py). CBSA rows (310) are split by
# name into metro (core) and micro (small-area) areas. ZCTAs and places do not nest in counties; tracts, block groups
# and county subdivisions do, by GEOID prefix.
SMALL_AREA_SUMLEVELS = {"140": "tract", "150": "block_group", "860": "zcta", "060": "county_subdivision", "160": "place",
                        "310": "micro"}
# zip and zip3 are USPS ZIP codes (FHFA files), kept apart from Census ZCTAs (ACS): same digits, different areas.
# permit_office: a Building Permits Survey permit-issuing jurisdiction (state + 6-digit survey ID), not a Census area.
SMALL_AREA_TYPES = ("micro", "county_subdivision", "place", "zcta", "zip", "zip3", "tract", "block_group", "permit_office")
# 50 states and DC; Puerto Rico (72) is published by ACS and kept, but reported separately in coverage.
STATES_AND_DC = frozenset({"01", "02", "04", "05", "06", "08", "09", "10", "11", "12", "13", "15", "16", "17", "18", "19",
                           "20", "21", "22", "23", "24", "25", "26", "27", "28", "29", "30", "31", "32", "33", "34", "35",
                           "36", "37", "38", "39", "40", "41", "42", "44", "45", "46", "47", "48", "49", "50", "51", "53",
                           "54", "55", "56"})


def parents(geo_type: str, geo_id: str) -> dict[str, str | None]:
    """Containing state, county and tract implied by a GEOID. None where the type does not nest (ZCTA, micro area;
    a place nests in its state only)."""
    nested_county = geo_type in ("tract", "block_group", "county_subdivision")
    return {"state": geo_id[:2] if nested_county or geo_type in ("place", "permit_office") else None,
            "county": geo_id[:5] if nested_county else None,
            "tract": geo_id[:11] if geo_type == "block_group" else None}


STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10", "DC": "11", "FL": "12",
    "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21", "LA": "22", "ME": "23",
    "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33",
    "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53", "WV": "54", "WI": "55",
    "WY": "56", "PR": "72",
}


# Census regions (1 Northeast, 2 Midwest, 3 South, 4 West): the finest geography of Census new-home sales and
# construction. State FIPS -> region.
REGION_STATES = {
    "1": ("09", "23", "25", "33", "34", "36", "42", "44", "50"),
    "2": ("17", "18", "19", "20", "26", "27", "29", "31", "38", "39", "46", "55"),
    "3": ("01", "05", "10", "11", "12", "13", "21", "22", "24", "28", "37", "40", "45", "47", "48", "51", "54"),
    "4": ("02", "04", "06", "08", "15", "16", "30", "32", "35", "41", "49", "53", "56"),
}
STATE_REGION = {st: r for r, sts in REGION_STATES.items() for st in sts}
# Census divisions (1 New England ... 9 Pacific), nine subdivisions of the regions: FHFA HPI and NMDB publish them.
DIVISION_STATES = {
    "1": ("09", "23", "25", "33", "44", "50"), "2": ("34", "36", "42"), "3": ("17", "18", "26", "39", "55"),
    "4": ("19", "20", "27", "29", "31", "38", "46"), "5": ("10", "11", "12", "13", "24", "37", "45", "51", "54"),
    "6": ("01", "21", "28", "47"), "7": ("05", "22", "40", "48"), "8": ("04", "08", "16", "30", "32", "35", "49", "56"),
    "9": ("02", "06", "15", "41", "53"),
}
DIVISION_NAMES = {"1": "New England", "2": "Middle Atlantic", "3": "East North Central", "4": "West North Central",
                  "5": "South Atlantic", "6": "East South Central", "7": "West South Central", "8": "Mountain", "9": "Pacific"}
STATE_DIVISION = {st: d for d, sts in DIVISION_STATES.items() for st in sts}


class GeographyError(ValueError):
    pass


def normalize_geoid(geo_type: str, raw: str | int) -> str:
    """Zero-pad numeric codes to their fixed width and reject anything else (never truncate)."""
    if geo_type not in WIDTHS:
        raise GeographyError(f"unknown geography type {geo_type!r}")
    s = str(raw).strip()
    if geo_type == "nation":
        if s not in ("1", "US", "0100000US"):
            raise GeographyError(f"invalid nation id {raw!r}")
        return "1"
    if geo_type == "region" and s not in REGION_STATES:
        raise GeographyError(f"invalid region id {raw!r}")
    if geo_type == "census_division" and s not in DIVISION_STATES:
        raise GeographyError(f"invalid census division id {raw!r}")
    width = WIDTHS[geo_type]
    if not s.isdigit() or len(s) > width:
        raise GeographyError(f"invalid {geo_type} id {raw!r}")
    return s.zfill(width)


def county_geoid(state: str | int, county: str | int) -> str:
    st, co = str(state).strip(), str(county).strip()
    if not (st.isdigit() and co.isdigit()) or len(st) > 2 or len(co) > 3:
        raise GeographyError(f"invalid state/county code {state!r}/{county!r}")
    return st.zfill(2) + co.zfill(3)


# GEO_ID = summary level (3) + geographic variant (2, e.g. 00 or M7) + component (2) + "US" + code.
_ACS_GEO = re.compile(r"^(\d{3})([0-9A-Z]{2})([0-9A-Z]{2})US(\d*)$")


def parse_acs_geo_id(geo_id: str, sumlevels: dict[str, str] = ACS_SUMLEVELS) -> tuple[str, str] | None:
    """Map an ACS GEO_ID such as 0500000US48453 or 310M700US12420 to (type, GEOID); None if not tracked."""
    m = _ACS_GEO.match(geo_id.strip())
    if not m or m.group(3) != "00":  # components (urban/rural, in-metro, ...) are not whole geographies
        return None
    geo_type = sumlevels.get(m.group(1))
    if geo_type is None:
        return None
    code = m.group(4) or "1"
    return geo_type, normalize_geoid(geo_type, code)


_OLD_GEO = re.compile(r"^(\d{3})(\d{2})US(\d*)$")  # pre-2019 prototype geography lists: 05000US48453
TRACKED_SUMLEVELS = frozenset(ACS_SUMLEVELS)


def canonical_acs_geo(geo_id: str) -> str | None:
    """Summary level + component + code, ignoring the geographic variant (M4, M5, M7 ...), so geography lists
    and data files that encode the variant differently still join. None for untracked or malformed ids."""
    g = geo_id.strip()
    m = _ACS_GEO.match(g)
    if m:
        return f"{m.group(1)}{m.group(3)}US{m.group(4)}"
    m = _OLD_GEO.match(g)
    return f"{m.group(1)}{m.group(2)}US{m.group(3)}" if m else None


def key(geo_type: str, geo_id: str | int, vintage: str) -> GeographyKey:
    return GeographyKey(type=geo_type, id=normalize_geoid(geo_type, geo_id), vintage=vintage)
