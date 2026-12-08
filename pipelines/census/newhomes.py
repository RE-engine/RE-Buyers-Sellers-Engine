"""Census new-home and vacancy indicators from published workbooks (no API key needed).

- New Residential Sales (Survey of Construction, Census/HUD): new single-family houses sold, for sale, months' supply
  and sales prices. These describe NEW houses built for sale only; they are not existing-home or MLS sales, and every
  row carries the flag `new_construction_only`.
- New Residential Construction (Census/HUD): housing units started, completed and under construction.
- Housing Vacancies and Homeownership (CPS/HVS): state rental and homeowner vacancy rates and homeownership rates,
  with the published 90% margin of error. State samples are small: the margin is kept on every row.

Sales and construction are published for the nation and the four Census regions only (geo_type `region`, ids 1-4).
Months are Excel serial dates; "(NA)", "(S)" (withheld) and "(Z)" cells are left out, never read as zero.
Census open data (public domain): https://www.census.gov/about/policies/open-gov/open-data.html
"""
import re
from datetime import date, timedelta
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.common.xlsx import rows

EXCEL_EPOCH = date(1899, 12, 30)
GEOS = [("nation", "1"), ("region", "1"), ("region", "2"), ("region", "3"), ("region", "4")]  # US, NE, MW, S, W
REGION_NAMES = {"1": "Northeast", "2": "Midwest", "3": "South", "4": "West"}

# file kind -> (sheet, frequency, [(metric, unit, [(column, geo)...], flags)])
_US_REG = lambda first: [(first + i, g) for i, g in enumerate(GEOS)]  # noqa: E731 - five adjacent columns
_CONSTR = lambda c_total, c_single: [  # noqa: E731 - US total/1-unit at 1/2, regions' total/1-unit pairs from 5
    (c_total, [(1, GEOS[0]), (5, GEOS[1]), (7, GEOS[2]), (9, GEOS[3]), (11, GEOS[4])]),
    (c_single, [(2, GEOS[0]), (6, GEOS[1]), (8, GEOS[2]), (10, GEOS[3]), (12, GEOS[4])])]
LAYOUTS = {
    "nrs_sold": ("sheet2", "month", [("census_new_homes_sold", "thousand", _US_REG(1), ["not_seasonally_adjusted"]),
                                     ("census_new_homes_sold_saar", "thousand", _US_REG(6), ["seasonally_adjusted_annual_rate"])]),
    "nrs_for_sale": ("sheet2", "month", [("census_new_homes_for_sale", "thousand", _US_REG(1), ["not_seasonally_adjusted"]),
                                         ("census_new_homes_months_supply", "months", [(8, GEOS[0])], ["seasonally_adjusted"])]),
    "nrs_price_region": ("sheet2", "quarter", [("census_new_home_median_price", "USD", _US_REG(1), ["price_includes_land"]),
                                               ("census_new_home_average_price", "USD", _US_REG(6), ["price_includes_land"])]),
    "nrc_starts": ("sheet2", "month", [(m, "thousand", cols, ["not_seasonally_adjusted"]) for m, cols in
                                       _CONSTR("census_housing_starts", "census_housing_starts_single_family")]),
    "nrc_completions": ("sheet2", "month", [(m, "thousand", cols, ["not_seasonally_adjusted"]) for m, cols in
                                            _CONSTR("census_housing_completions", "census_housing_completions_single_family")]),
    "nrc_under_construction": ("sheet2", "month", [(m, "thousand", cols, ["not_seasonally_adjusted", "end_of_month_stock"])
                                                   for m, cols in _CONSTR("census_housing_under_construction",
                                                                          "census_housing_under_construction_single_family")]),
}
# Header checks: the title row and the column labels each layout depends on (schema drift quarantines the file).
TITLES = {"nrs_sold": "New Privately-Owned Houses Sold", "nrs_for_sale": "New Privately-Owned Houses For Sale",
          "nrs_price_region": "Median and Average Sales Price of New Houses Sold",
          "nrc_starts": "New Privately-Owned Housing Units Started", "nrc_completions": "New Privately-Owned Housing Units Completed",
          "nrc_under_construction": "New Privately-Owned Housing Units Under Construction"}
HVS = {"hvs_state_rental_vacancy": ("census_rental_vacancy_rate", "Rental Vacancy Rates by State"),
       "hvs_state_homeowner_vacancy": ("census_homeowner_vacancy_rate", "Homeowner Vacancy Rates by State"),
       "hvs_state_homeownership": ("census_homeownership_rate", "Homeownership Rates by State")}
STATE_NAMES = {
    "Alabama": "01", "Alaska": "02", "Arizona": "04", "Arkansas": "05", "California": "06", "Colorado": "08",
    "Connecticut": "09", "Delaware": "10", "District of Columbia": "11", "Florida": "12", "Georgia": "13", "Hawaii": "15",
    "Idaho": "16", "Illinois": "17", "Indiana": "18", "Iowa": "19", "Kansas": "20", "Kentucky": "21", "Louisiana": "22",
    "Maine": "23", "Maryland": "24", "Massachusetts": "25", "Michigan": "26", "Minnesota": "27", "Mississippi": "28",
    "Missouri": "29", "Montana": "30", "Nebraska": "31", "Nevada": "32", "New Hampshire": "33", "New Jersey": "34",
    "New Mexico": "35", "New York": "36", "North Carolina": "37", "North Dakota": "38", "Ohio": "39", "Oklahoma": "40",
    "Oregon": "41", "Pennsylvania": "42", "Rhode Island": "44", "South Carolina": "45", "South Dakota": "46",
    "Tennessee": "47", "Texas": "48", "Utah": "49", "Vermont": "50", "Virginia": "51", "Washington": "53",
    "West Virginia": "54", "Wisconsin": "55", "Wyoming": "56"}
_QUARTER = re.compile(r"^(\d{4})Q([1-4])$")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")


def _num(s) -> float | None:
    s = (s or "").strip()
    try:
        v = float(s)
    except ValueError:
        return None  # (NA), (S), (Z), blanks
    return round(v, 6)


def _period(cell: str, freq: str) -> tuple[date, date] | None:
    cell = (cell or "").strip()
    if freq == "month" and cell.isdigit() and 20000 < int(cell) < 80000:
        d = EXCEL_EPOCH + timedelta(days=int(cell))
        start = d.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return start, end
    m = _QUARTER.match(cell) if freq == "quarter" else None
    if m:
        y, q = int(m.group(1)), int(m.group(2))
        start = date(y, 3 * q - 2, 1)
        end = (date(y + (q == 4), 1 if q == 4 else 3 * q + 1, 1)) - timedelta(days=1)
        return start, end
    return None


def parse_series(path: Path, kind: str) -> list[tuple[str, str, str, date, date, float, str, list[str]]]:
    """(metric, geo_type, geo_id, start, end, value, unit, flags) for one NRS/NRC workbook."""
    sheet, freq, series = LAYOUTS[kind]
    out = []
    for r in rows(path, f"xl/worksheets/{sheet}.xml"):
        p = _period(r[0] if r else None, freq)
        if not p:
            continue
        for metric, unit, cols, flags in series:
            for c, (gt, gid) in cols:
                v = _num(r[c]) if c < len(r) else None
                if v is not None:
                    out.append((metric, gt, gid, p[0], p[1], v, unit, flags))
    return out


def parse_hvs_state(path: Path) -> list[tuple[str, date, date, float, float | None]]:
    """(state fips, quarter start, quarter end, rate, moe) from one HVS state table (one block of rows per year)."""
    out, year = [], None
    for r in rows(path):
        cells = [(c or "").strip() for c in r]
        if not cells or not any(cells):
            continue
        if cells[0].startswith("Table "):
            year = None
            continue
        name = cells[0].rstrip(".").strip()
        if name in STATE_NAMES and year:
            for q in range(1, 5):
                v = _num(cells[2 * q - 1]) if 2 * q - 1 < len(cells) else None
                if v is None:
                    continue
                moe = _num(cells[2 * q]) if 2 * q < len(cells) else None
                start = date(year, 3 * q - 2, 1)
                end = date(year + (q == 4), 1 if q == 4 else 3 * q + 1, 1) - timedelta(days=1)
                out.append((STATE_NAMES[name], start, end, v, moe))
        elif name not in STATE_NAMES:
            for c in cells[1:]:  # the year appears in the header cells ("First Quarter 2026" or a row of "2005")
                m = _YEAR.search(c)
                if m and (c.isdigit() or "Quarter" in c):
                    year = int(m.group(0))
                    break
    return out


def payload_errors(path: Path, kind: str) -> list[str]:
    try:
        if kind in HVS:
            title = HVS[kind][1]
            head = " ".join((c or "") for r in list(rows(path))[:3] for c in r)
            data = parse_hvs_state(path)
            if title not in head:
                return [f"schema drift: title {title!r} not found"]
            if len({d[0] for d in data}) < 51 or len(data) < 51 * 4 * 10:
                return [f"schema drift: {len(data)} state-quarter rows"]
            if any(not 0 <= d[3] <= 100 for d in data):
                return ["rate outside 0-100"]
            return []
        head = " ".join((c or "") for r in list(rows(path, f"xl/worksheets/{LAYOUTS[kind][0]}.xml"))[:6] for c in r)
        if TITLES[kind] not in head:
            return [f"schema drift: title {TITLES[kind]!r} not found"]
        data = parse_series(path, kind)
        if len({(d[0], d[3]) for d in data}) < 100:
            return [f"schema drift: {len(data)} values"]
        if any(d[5] < 0 for d in data):
            return ["negative value"]
    except Exception as e:  # noqa: BLE001 - any parse failure quarantines the artifact
        return [f"unreadable workbook: {type(e).__name__}"]
    return []


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, names: dict) -> dict:
    summary = {}
    latest: dict[str, ReleaseManifest] = {}
    for m in manifests:
        k = m.attributes.get("kind")
        if m.source_id in ("census_new_residential_sales", "census_new_residential_construction", "census_hvs") and k:
            if k not in latest or m.retrieved_at > latest[k].retrieved_at:
                latest[k] = m
    for gid, n in REGION_NAMES.items():
        names[("region", gid, "census")] = n
    for kind, m in sorted(latest.items()):
        path = data_dir / m.artifact_path
        if kind in LAYOUTS:
            base = ["new_construction_only"] if kind.startswith("nrs_") else ["new_construction"]
            prov = Provenance.of([m], f"{kind}_{m.sha256[:12]}", kind, base)
            n = 0
            for metric, gt, gid, start, end, v, unit, flags in parse_series(path, kind):
                label = f"{start.year}-Q{(start.month + 2) // 3}" if LAYOUTS[kind][1] == "quarter" else start.strftime("%Y-%m")
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage="census", metric_code=metric, period_start=start,
                      period_end=end, period_label=label, value=v, unit=unit, observation_type="observed", flags=flags)
                n += 1
            summary[kind] = n
        elif kind in HVS:
            metric = HVS[kind][0]
            prov = Provenance.of([m], f"{kind}_{m.sha256[:12]}", kind, ["survey_estimate", "moe_90"])
            n = 0
            for st, start, end, v, moe in parse_hvs_state(path):
                w.add(prov, geo_type="state", geo_id=st, geo_vintage="census", metric_code=metric, period_start=start,
                      period_end=end, period_label=f"{start.year}-Q{(start.month + 2) // 3}", value=v, moe=moe,
                      unit="percent", observation_type="observed")
                n += 1
            summary[kind] = n
    return summary
