"""Geography identifiers. Keys always carry type and vintage: county 48453 and CBSA 12420 are both 5 digits."""
import re

from backend.app.schemas.data import GeographyKey

WIDTHS = {
    "nation": 1, "state": 2, "county": 5, "metro": 5, "tract": 11, "place": 7, "zcta": 5, "block_group": 12,
    "school_district_unified": 7, "school_district_elementary": 7, "school_district_secondary": 7,
}
# ACS summary levels (component 00 only) -> geography type
ACS_SUMLEVELS = {
    "010": "nation", "040": "state", "050": "county", "310": "metro",
    "950": "school_district_elementary", "960": "school_district_secondary", "970": "school_district_unified",
}


STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10", "DC": "11", "FL": "12",
    "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21", "LA": "22", "ME": "23",
    "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33",
    "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53", "WV": "54", "WI": "55",
    "WY": "56", "PR": "72",
}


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


def parse_acs_geo_id(geo_id: str) -> tuple[str, str] | None:
    """Map an ACS GEO_ID such as 0500000US48453 or 310M700US12420 to (type, GEOID); None if not tracked."""
    m = _ACS_GEO.match(geo_id.strip())
    if not m or m.group(3) != "00":  # components (urban/rural, in-metro, ...) are not whole geographies
        return None
    geo_type = ACS_SUMLEVELS.get(m.group(1))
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
