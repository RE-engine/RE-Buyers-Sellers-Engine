"""Jurisdiction property sources: payload checks and parsers from the paged gzip CSVs into provider-independent rows.

Each parser yields dicts with the columns of PROPERTY_SALE (sales) or PROPERTY_PARCEL (parcels); owner names and
mailing addresses are never requested (configs/catalog.yaml `property_records`), and a header that carries one is
refused. Arms-length typing comes only from the source's own documented code:
- DC: QUALIFIED = Q (the Office of Tax and Revenue's qualified sale) -> arms_length, U -> non_market.
- Florida (DOR Sale Data File): QUAL_CD per the DOR user's guide: 01-06 qualified as arm's length -> arms_length
  (05 is a multi-parcel sale and 06 crosses a county line: both are excluded from price statistics as multi-parcel),
  11-43 disqualified -> non_market, 98/99 (pending or unprocessable) -> unknown. The file holds the roll year's
  sales (month precision), not a parcel's history: flagged `roll_year_sales_file`, latest complete year only.
- Cook County: the Assessor's own sale filters (non-arm's-length deed type, under $10,000, same sale within 365
  days) -> non_market; otherwise unknown. Multi-parcel from is_multisale / num_parcels_sale.
- Allegheny County: SALECODE 0 (VALID SALE) -> arms_length; H (MULTI-PARCEL SALE) -> multi-parcel; codes whose own
  description marks the sale invalid (love and affection, quit claim, sheriff, government, ...) -> non_market.
- Connecticut (OPM): a non-use code that describes the transfer (family, foreclosure, part interest, ...) ->
  non_market; codes that describe only the assessment (CT_ASSESSMENT_ONLY) and a blank code -> unknown; 17 (two
  towns) -> multi-parcel.
- NYC, Maryland, New Jersey, Massachusetts, King County, Twin Cities: no documented arms-length code in the fields
  read -> unknown; the price rules (pipelines/property/transactions.py) then exclude missing, nominal and multi-parcel
  prices. The raw code is kept.
Maryland, New Jersey, Massachusetts and Twin Cities rolls carry each parcel's most recent sale only, so their history
is survivorship-biased: those sources are flagged `last_sale_per_parcel` and only recent years are published from
them. King County's layer is a rolling three-year window (`rolling_window`): only its complete years are published.
Assessed values are kept in parcel rows and never fill a sale price.
"""
import csv
import gzip
import io
import re
import zipfile
from datetime import date
from pathlib import Path

from pipelines.common.paged import PERSONAL_EXEMPT, personal

NYC_BOROUGH_COUNTY = {"1": "36061", "2": "36005", "3": "36047", "4": "36081", "5": "36085"}
# SDAT jurisdiction codes (JURSCODE) to county FIPS; Baltimore City is 24510.
MD_COUNTY = {"ALLE": "24001", "ANNE": "24003", "BACI": "24510", "BACO": "24005", "CALV": "24009", "CARO": "24011",
             "CARR": "24013", "CECI": "24015", "CHAR": "24017", "DORC": "24019", "FRED": "24021", "GARR": "24023",
             "HARF": "24025", "HOWA": "24027", "KENT": "24029", "MONT": "24031", "PRIN": "24033", "QUEE": "24035",
             "STMA": "24037", "SOME": "24039", "TALB": "24041", "WASH": "24043", "WICO": "24045", "WORC": "24047"}
NJ_COUNTY = {"ATLANTIC": "34001", "BERGEN": "34003", "BURLINGTON": "34005", "CAMDEN": "34007", "CAPE MAY": "34009",
             "CUMBERLAND": "34011", "ESSEX": "34013", "GLOUCESTER": "34015", "HUDSON": "34017", "HUNTERDON": "34019",
             "MERCER": "34021", "MIDDLESEX": "34023", "MONMOUTH": "34025", "MORRIS": "34027", "OCEAN": "34029",
             "PASSAIC": "34031", "SALEM": "34033", "SOMERSET": "34035", "SUSSEX": "34037", "UNION": "34039", "WARREN": "34041"}
# Florida DOR county numbers (11-77, alphabetical) -> county FIPS, matched by name to the Census 2024 Gazetteer.
FL_COUNTY = {'11': '12001', '12': '12003', '13': '12005', '14': '12007', '15': '12009', '16': '12011', '17': '12013', '18': '12015',
             '19': '12017', '20': '12019', '21': '12021', '22': '12023', '23': '12086', '24': '12027', '25': '12029', '26': '12031',
             '27': '12033', '28': '12035', '29': '12037', '30': '12039', '31': '12041', '32': '12043', '33': '12045', '34': '12047',
             '35': '12049', '36': '12051', '37': '12053', '38': '12055', '39': '12057', '40': '12059', '41': '12061', '42': '12063',
             '43': '12065', '44': '12067', '45': '12069', '46': '12071', '47': '12073', '48': '12075', '49': '12077', '50': '12079',
             '51': '12081', '52': '12083', '53': '12085', '54': '12087', '55': '12089', '56': '12091', '57': '12093', '58': '12095',
             '59': '12097', '60': '12099', '61': '12101', '62': '12103', '63': '12105', '64': '12107', '65': '12109', '66': '12111',
             '67': '12113', '68': '12115', '69': '12117', '70': '12119', '71': '12121', '72': '12123', '73': '12125', '74': '12127',
             '75': '12129', '76': '12131', '77': '12133'}
# DOR land use codes that are homes: single family, mobile homes, condominiums, cooperatives, multi-family < 10 units.
FL_RESIDENTIAL = ("001", "002", "004", "005", "008")
FL_SDF_COLUMNS = ["CO_NO", "PARCEL_ID", "ASMNT_YR", "DOR_UC", "SALE_ID_CD", "VI_CD", "OR_BOOK", "OR_PAGE", "CLERK_NO",
                  "QUAL_CD", "SALE_YR", "SALE_MO", "SALE_PRC", "MULTI_PAR_SAL"]  # the columns read (the file has more)

# NYC Department of Finance building class categories that are homes or home units (1-3 family, condos, co-ops).
NYC_RESIDENTIAL = ("01", "02", "03", "04", "09", "10", "12", "13", "15", "17")

PROPERTY_SALE = ["source_id", "release_id", "county_fips", "jurisdiction", "parcel_id", "transaction_id", "sale_date",
                 "sale_price", "transfer_type", "source_code", "residential", "property_type", "building_area_sqft",
                 "tract", "zip", "history", "instrument", "multi_parcel"]
PROPERTY_PARCEL = ["source_id", "release_id", "county_fips", "jurisdiction", "parcel_id", "residential", "property_type",
                   "year_built", "building_area_sqft", "land_area_sqft", "assessed_land", "assessed_improvements",
                   "assessed_total", "assessment_year", "tract", "zip"]


def _rows(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def _zip_csv(path: Path):
    """The single CSV member of a county zip (Florida SDF), as text."""
    z = zipfile.ZipFile(path)
    members = [n for n in z.namelist() if n.lower().endswith(".csv")]
    if len(members) != 1:
        z.close()
        raise ValueError(f"expected one csv member, found {len(members)}")
    return z, io.TextIOWrapper(z.open(members[0]), encoding="utf-8", errors="replace", newline="")


def payload_errors(path: Path, fields: list[str]) -> list[str]:
    if path.suffix == ".zip" or zipfile.is_zipfile(path):
        try:
            z, f = _zip_csv(path)
            with z, f:
                r = csv.reader(f)
                header, first = next(r, []), next(r, None)
        except (OSError, ValueError, zipfile.BadZipFile, UnicodeDecodeError) as e:
            return [f"unreadable zip csv: {type(e).__name__}: {e}"]
        errors = [f"schema drift: missing columns {sorted(set(fields) - set(header))}"] if set(fields) - set(header) else []
        if [h for h in header if personal(h)]:
            errors.append("personal fields present")
        return errors + (["no rows"] if first is None else [])
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            header = next(r, [])
            first = next(r, None)
    except (OSError, EOFError, UnicodeDecodeError) as e:
        return [f"unreadable gzip csv: {type(e).__name__}"]
    errors = []
    if header != fields:
        errors.append(f"schema drift: header {header} != requested {fields}")
    if [h for h in header if personal(h)]:
        errors.append("personal fields present")
    if first is None:
        errors.append("no rows")
    exempt = [i for i, h in enumerate(header) if h in PERSONAL_EXEMPT]
    if exempt and first is not None:  # an exempted name must still hold only check-box values
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            rows = csv.reader(f)
            next(rows, None)
            for row in rows:
                if any(row[i].strip().lower() not in ("true", "false", "") for i in exempt if i < len(row)):
                    errors.append(f"non-boolean value in {[header[i] for i in exempt]}")
                    break
    return errors


def _num(s: str | None) -> float | None:
    try:
        v = float(str(s).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _iso(s: str | None) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _ymd(s: str | None) -> date | None:
    """YYYYMMDD (Maryland TRADATE)."""
    s = (s or "").strip()
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8])) if len(s) == 8 and s.isdigit() and s != "00000000" else None
    except ValueError:
        return None


def _nj_deed_date(s: str | None, today: date) -> date | None:
    """MOD-IV deed dates are YYMMDD; the century is the latest that is not in the future."""
    s = (s or "").strip()
    if len(s) != 6 or not s.isdigit():
        return None
    yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:6])
    year = 2000 + yy if 2000 + yy <= today.year else 1900 + yy
    try:
        d = date(year, mm, dd)
    except ValueError:
        return None
    return d if d <= today else None


def dc_sales(path: Path, release_id: str, residential: dict[str, float | None]):
    """`residential` maps SSL -> gross building area for parcels in the residential CAMA file."""
    for r in _rows(path):
        ssl = " ".join((r["SSL"] or "").split())
        if not ssl:
            continue
        q = (r["QUALIFIED"] or "").strip()
        res = ssl in residential
        yield {"county_fips": "11001", "jurisdiction": "dc_otr", "parcel_id": ssl,
               "transaction_id": f"{ssl}|{r['SALE_DATE']}|{r['ROW_NUMBER']}", "sale_date": _iso(r["SALE_DATE"]),
               "sale_price": _num(r["SALE_PRICE"]), "transfer_type": {"Q": "arms_length", "U": "non_market"}.get(q, "unknown"),
               "source_code": f"{q}/{(r['SALE_CODE'] or '').strip()}", "residential": res,
               "property_type": "residential_cama" if res else None,
               "building_area_sqft": residential.get(ssl) if res else None, "tract": None, "zip": None, "history": "full"}


def dc_cama(path: Path):
    for r in _rows(path):
        ssl = " ".join((r["SSL"] or "").split())
        if ssl:
            yield {"county_fips": "11001", "jurisdiction": "dc_otr", "parcel_id": ssl, "residential": True,
                   "property_type": (r["STRUCT_D"] or "").strip() or None, "year_built": _num(r["AYB"]),
                   "building_area_sqft": _num(r["GBA"]), "land_area_sqft": _num(r["LANDAREA"]), "assessed_land": None,
                   "assessed_improvements": None, "assessed_total": None, "assessment_year": None, "tract": None, "zip": None}


def nyc_sales(path: Path):
    for r in _rows(path):
        county = NYC_BOROUGH_COUNTY.get((r["borough"] or "").strip()[:1])
        if not county:
            continue
        block, lot = (r["block"] or "").strip(), (r["lot"] or "").strip()
        cat = (r["building_class_category"] or "").strip()[:2]
        tract = (r.get("census_tract_2020") or "").strip()
        tract11 = county + tract.zfill(6) if tract.isdigit() and len(tract) <= 6 else None
        units = _num(r["total_units"])
        parcel = f"{r['borough'].strip()[:1]}-{block}-{lot}"
        sale = _iso(r["sale_date"])
        yield {"county_fips": county, "jurisdiction": "nyc_dof", "parcel_id": parcel,
               "transaction_id": f"{parcel}|{sale}|{r['sale_price']}", "sale_date": sale, "sale_price": _num(r["sale_price"]),
               "transfer_type": "unknown", "source_code": cat, "residential": cat in NYC_RESIDENTIAL,
               "property_type": (r["building_class_category"] or "").strip() or None,
               # gross square feet describes the whole building: used per square foot only for single-unit homes
               "building_area_sqft": _num(r["gross_square_feet"]) if units == 1 and cat in ("01",) else None,
               "tract": tract11, "zip": (r["zip_code"] or "").strip()[:5] or None, "history": "full"}


def md_parcels(path: Path):
    """Yields ('parcel', row) and ('sale', row) for each SDAT account."""
    for r in _rows(path):
        county = MD_COUNTY.get((r["JURSCODE"] or "").strip())
        acct = (r["ACCTID"] or "").strip()
        if not county or not acct:
            continue
        res = bool((r["RESITYP"] or "").strip())
        tract = (r["CT2020"] or "").strip()
        tract = tract if len(tract) == 11 and tract.isdigit() else None
        zip5 = (r["PREMZIP"] or "").strip()[:5] or None
        area = _num(r["SQFTSTRC"])
        land = _num(r["LANDAREA"])
        land_sqft = land * 43560 if land is not None and (r["LUOM"] or "").strip().upper() == "A" else \
            land if (r["LUOM"] or "").strip().upper() == "S" else None
        last = (r["LASTASSD"] or "").strip()
        yield "parcel", {"county_fips": county, "jurisdiction": "md_sdat", "parcel_id": acct, "residential": res,
                         "property_type": (r["RESITYP"] or "").strip() or None, "year_built": _num(r["YEARBLT"]) or None,
                         "building_area_sqft": area or None, "land_area_sqft": land_sqft, "assessed_land": _num(r["NFMLNDVL"]),
                         "assessed_improvements": _num(r["NFMIMPVL"]), "assessed_total": _num(r["NFMTTLVL"]),
                         "assessment_year": int(last[:4]) if last[:4].isdigit() else None, "tract": tract, "zip": zip5}
        sale = _ymd(r["TRADATE"])
        if sale:
            yield "sale", {"county_fips": county, "jurisdiction": "md_sdat", "parcel_id": acct,
                           "transaction_id": f"{acct}|{sale}", "sale_date": sale, "sale_price": _num(r["CONSIDR1"]),
                           "transfer_type": "unknown", "source_code": (r["CONVEY1"] or "").strip(), "residential": res,
                           "property_type": (r["RESITYP"] or "").strip() or None, "building_area_sqft": area or None,
                           "tract": tract, "zip": zip5, "history": "last_sale_per_parcel"}


def nj_parcels(path: Path, today: date):
    for r in _rows(path):
        county = NJ_COUNTY.get((r["COUNTY"] or "").strip().upper())
        pin = (r["PAMS_PIN"] or "").strip()
        if not county or not pin:
            continue
        cls = (r["PROP_CLASS"] or "").strip().upper()
        res = cls == "2"  # MOD-IV class 2: residential, four families or fewer
        acres = _num(r["CALC_ACRE"])
        tax_year = (r["LAST_YR_TX"] or "").strip()
        yield "parcel", {"county_fips": county, "jurisdiction": f"nj_mun_{(r['PCL_MUN'] or '').strip()}", "parcel_id": pin,
                         "residential": res, "property_type": cls or None, "year_built": _num(r["YR_CONSTR"]) or None,
                         "building_area_sqft": None, "land_area_sqft": acres * 43560 if acres else None,
                         "assessed_land": _num(r["LAND_VAL"]), "assessed_improvements": _num(r["IMPRVT_VAL"]),
                         "assessed_total": _num(r["NET_VALUE"]),
                         "assessment_year": int(tax_year[:4]) if tax_year[:4].isdigit() else None, "tract": None, "zip": None}
        sale = _nj_deed_date(r["DEED_DATE"], today)
        if sale:
            yield "sale", {"county_fips": county, "jurisdiction": f"nj_mun_{(r['PCL_MUN'] or '').strip()}", "parcel_id": pin,
                           "transaction_id": f"{pin}|{sale}", "sale_date": sale, "sale_price": _num(r["SALE_PRICE"]),
                           "transfer_type": "unknown", "source_code": (r["SALES_CODE"] or "").strip(), "residential": res,
                           "property_type": cls or None, "building_area_sqft": None, "tract": None, "zip": None,
                           "history": "last_sale_per_parcel"}


FL_ARMS_LENGTH = {"01", "02", "03", "04", "05", "06"}
FL_MULTI = {"05", "06"}  # multi-parcel sale; single parcel crossing a county line (price covers more than this county)


def fl_sdf(path: Path):
    """Florida DOR Sale Data File (one county per zip). Dates are month precision (first of the sale month)."""
    z, f = _zip_csv(path)
    with z, f:
        for r in csv.DictReader(f):
            county = FL_COUNTY.get((r.get("CO_NO") or "").strip().zfill(2))
            parcel = (r.get("PARCEL_ID") or "").strip()
            if not county or not parcel:
                continue
            yr, mo = (r.get("SALE_YR") or "").strip(), (r.get("SALE_MO") or "").strip()
            try:
                sale = date(int(yr), int(mo), 1)
            except ValueError:
                sale = None
            q = (r.get("QUAL_CD") or "").strip().zfill(2)
            book, page, clerk = ((r.get(k) or "").strip() for k in ("OR_BOOK", "OR_PAGE", "CLERK_NO"))
            instrument = f"clerk:{clerk}" if clerk else f"or:{book}/{page}" if book and page else None
            uc = (r.get("DOR_UC") or "").strip().zfill(3)
            sid = (r.get("SALE_ID_CD") or "").strip()
            yield {"county_fips": county, "jurisdiction": "fl_dor", "parcel_id": parcel,
                   "transaction_id": f"{parcel}|{sid or instrument}|{yr}{mo}|{(r.get('SALE_PRC') or '').strip()}",
                   "sale_date": sale, "sale_price": _num(r.get("SALE_PRC")),
                   "transfer_type": "arms_length" if q in FL_ARMS_LENGTH else "non_market" if "11" <= q <= "43" else "unknown",
                   "source_code": q, "residential": uc in FL_RESIDENTIAL, "property_type": uc, "building_area_sqft": None,
                   "tract": None, "zip": None, "history": "roll_year_sales_file", "instrument": instrument,
                   "multi_parcel": bool((r.get("MULTI_PAR_SAL") or "").strip()) or q in FL_MULTI}


NYC_PLUTO_RESIDENTIAL = ("1", "2", "3", "4")  # land use: one/two family, walk-up, elevator, mixed residential/commercial


def nyc_pluto(path: Path):
    """PLUTO tax lots (parcel roll). A condominium is one billing lot here but many unit lots in sales, so NYC parcel
    counts are not a turnover denominator. Assessed values are NYC's fractional assessments, never prices."""
    for r in _rows(path):
        boro = (r["borocode"] or "").strip()[:1]
        county = NYC_BOROUGH_COUNTY.get(boro)
        block, lot = (r["block"] or "").strip(), (r["lot"] or "").strip()
        if not county or not block or not lot:
            continue
        bct = (r["bct2020"] or "").strip()
        tract = county + bct[1:] if len(bct) == 7 and bct.isdigit() and bct[0] == boro else None
        land, total = _num(r["assessland"]), _num(r["assesstot"])
        yb = _num(r["yearbuilt"])
        yield {"county_fips": county, "jurisdiction": "nyc_dof", "parcel_id": f"{boro}-{block}-{lot}",
               "residential": (r["landuse"] or "").strip() in NYC_PLUTO_RESIDENTIAL,
               "property_type": (r["bldgclass"] or "").strip() or None, "year_built": yb if yb else None,
               "building_area_sqft": _num(r["bldgarea"]) or None, "land_area_sqft": _num(r["lotarea"]) or None,
               "assessed_land": land, "assessed_improvements": total - land if total is not None and land is not None else None,
               "assessed_total": total, "assessment_year": None, "tract": tract,
               "zip": (r["zipcode"] or "").strip()[:5] or None}


def _true(s) -> bool:
    return str(s or "").strip().lower() in ("true", "1", "t", "y", "yes")


def _zip5(s) -> str | None:
    s = str(s or "").strip()[:5]
    return s.zfill(5) if s.isdigit() else None


# Cook County Assessor classes that are homes: 202-210 single-family by size and age, 211 apartments of 2-6 units,
# 234 split level, 278 two-story, 295 townhome, 299 condominium unit (CCAO "Property Class Codes").
COOK_RESIDENTIAL = {"202", "203", "204", "205", "206", "207", "208", "209", "210", "211", "234", "278", "295", "299"}


def cook_parcels(path: Path):
    """Parcel universe of the current assessment year: class, 2020 tract and ZIP per PIN."""
    for r in _rows(path):
        pin = (r["pin"] or "").strip()
        if not pin:
            continue
        cls = (r["class"] or "").strip()
        tract = (r["census_tract_geoid"] or "").strip()
        yield {"county_fips": "17031", "jurisdiction": "cook_ccao", "parcel_id": pin, "residential": cls in COOK_RESIDENTIAL,
               "property_type": cls or None, "year_built": None, "building_area_sqft": None, "land_area_sqft": None,
               "assessed_land": None, "assessed_improvements": None, "assessed_total": None,
               "assessment_year": int(r["year"]) if (r["year"] or "").strip().isdigit() else None,
               "tract": tract if len(tract) == 11 and tract.startswith("17031") else None, "zip": _zip5(r["zip_code"])}


def cook_sales(path: Path, parcels: dict[str, tuple]):
    """`parcels` maps PIN -> (tract, zip). The class is the one recorded with the sale. The Assessor's own sale
    filters (non-arm's-length deed type, under $10,000, the same sale within 365 days) type a sale non_market."""
    for r in _rows(path):
        pin, doc = (r["pin"] or "").strip(), (r["doc_no"] or "").strip()
        if not pin:
            continue
        cls = (r["class"] or "").strip()
        filters = [k for k in ("sale_filter_deed_type", "sale_filter_less_than_10k", "sale_filter_same_sale_within_365") if _true(r[k])]
        n = _num(r["num_parcels_sale"])
        tract, zip5 = parcels.get(pin, (None, None))
        yield {"county_fips": "17031", "jurisdiction": "cook_ccao", "parcel_id": pin,
               "transaction_id": f"{doc or r['row_id']}|{pin}", "sale_date": _iso(r["sale_date"]), "sale_price": _num(r["sale_price"]),
               "transfer_type": "non_market" if filters else "unknown",
               "source_code": "/".join([(r["deed_type"] or "").strip()] + filters), "residential": cls in COOK_RESIDENTIAL,
               "property_type": cls or None, "building_area_sqft": None, "tract": tract, "zip": zip5, "history": "full",
               "instrument": f"doc:{doc}" if doc else None, "multi_parcel": _true(r["is_multisale"]) or (n is not None and n > 1)}


# Allegheny County use codes that are homes: single, two, three and four family, condominium, townhouse, rowhouse.
ALLEGHENY_HOMES = {"010", "020", "030", "040", "050", "060", "070"}
# SALECODE values whose own description (SALEDESC) marks the sale invalid for market analysis.
ALLEGHENY_NON_MARKET = {"1", "2", "3", "9", "13", "32", "33", "34", "35", "36", "37", "99", "BK", "GV"}


def allegheny_assessments(path: Path):
    for r in _rows(path):
        parid = (r["PARID"] or "").strip()
        if not parid:
            continue
        use = (r["USECODE"] or "").strip().zfill(3)
        res = (r["CLASS"] or "").strip() == "R" and use in ALLEGHENY_HOMES
        tax_year = (r["TAXYEAR"] or "").strip()
        land, bldg = _num(r["FAIRMARKETLAND"]), _num(r["FAIRMARKETBUILDING"])
        yield {"county_fips": "42003", "jurisdiction": "allegheny_opa", "parcel_id": parid, "residential": res,
               "property_type": use, "year_built": _num(r["YEARBLT"]) or None,
               "building_area_sqft": _num(r["FINISHEDLIVINGAREA"]) or None, "land_area_sqft": _num(r["LOTAREA"]) or None,
               "assessed_land": land, "assessed_improvements": bldg, "assessed_total": _num(r["FAIRMARKETTOTAL"]),
               "assessment_year": int(float(tax_year)) if tax_year.replace(".", "").isdigit() else None,
               "tract": None, "zip": _zip5(r["PROPERTYZIP"])}


def allegheny_sales(path: Path, parcels: dict[str, tuple]):
    """`parcels` maps PARID -> (residential, finished living area). SALECODE 0 (VALID SALE) is arm's length, H
    (MULTI-PARCEL SALE) is multi-parcel, codes described as invalid are non_market; others are unknown."""
    for r in _rows(path):
        parid = (r["PARID"] or "").strip()
        if not parid:
            continue
        code = (r["SALECODE"] or "").strip().upper()
        book, page = (r["DEEDBOOK"] or "").strip(), (r["DEEDPAGE"] or "").strip()
        inst = f"deed:{book}/{page}" if book and page else None
        res, area = parcels.get(parid, (False, None))
        sale = _iso(r["SALEDATE"])
        yield {"county_fips": "42003", "jurisdiction": "allegheny_opa", "parcel_id": parid,
               "transaction_id": f"{inst or sale}|{parid}", "sale_date": sale, "sale_price": _num(r["PRICE"]),
               "transfer_type": "arms_length" if code == "0" else "non_market" if code in ALLEGHENY_NON_MARKET else "unknown",
               "source_code": f"{code}:{(r['SALEDESC'] or '').strip()}", "residential": res, "property_type": None,
               "building_area_sqft": area if res else None, "tract": None, "zip": _zip5(r["PROPERTYZIP"]), "history": "full",
               "instrument": inst, "multi_parcel": code == "H"}


# Massachusetts DOR property type classification (first three digits; towns may append a local digit): 101 single
# family, 102 condominium, 103 mobile home, 104 two-family, 105 three-family.
MA_HOMES = {"101", "102", "103", "104", "105"}


def ma_towns(path: Path) -> dict[str, str]:
    """MassGIS TOWN_ID -> county FIPS."""
    out = {}
    for r in _rows(path):
        tid, fips = (r["TOWN_ID"] or "").strip(), (r["FIPS_STCO"] or "").strip()
        if tid.isdigit() and len(fips) == 5 and fips.startswith("25"):
            out[str(int(tid))] = fips
    return out


def ma_parcels(path: Path, towns: dict[str, str], today: date):
    """Yields ('parcel', row) and ('sale', row) per assessor record (condominium units are separate records)."""
    for r in _rows(path):
        tid = (r["TOWN_ID"] or "").strip()
        county = towns.get(str(int(tid))) if tid.isdigit() else None
        prop = (r["PROP_ID"] or r["LOC_ID"] or "").strip()
        if not county or not prop:
            continue
        pid = f"{int(tid)}|{prop}"
        use = (r["USE_CODE"] or "").strip()[:3]
        res = use in MA_HOMES
        area = _num(r["RES_AREA"])
        area = area if area and area > 0 else None  # 0 means not recorded (often new construction)
        lot, units = _num(r["LOT_SIZE"]), (r["LOT_UNITS"] or "").strip().lower()
        land = lot * 43560 if lot and units.startswith("acre") else lot if lot and units.startswith("sq") else None
        fy = (r["FY"] or "").strip()
        zip5 = _zip5(r["ZIP"])
        yield "parcel", {"county_fips": county, "jurisdiction": f"ma_town_{int(tid)}", "parcel_id": pid, "residential": res,
                         "property_type": use or None, "year_built": _num(r["YEAR_BUILT"]) or None, "building_area_sqft": area,
                         "land_area_sqft": land, "assessed_land": _num(r["LAND_VAL"]), "assessed_improvements": _num(r["BLDG_VAL"]),
                         "assessed_total": _num(r["TOTAL_VAL"]), "assessment_year": int(fy) if fy.isdigit() else None,
                         "tract": None, "zip": zip5}
        sale = _ymd(r["LS_DATE"])
        if sale and sale <= today:
            book, page = (r["LS_BOOK"] or "").strip(), (r["LS_PAGE"] or "").strip()
            inst = f"deed:{county}:{book}/{page}" if book and page else None
            yield "sale", {"county_fips": county, "jurisdiction": f"ma_town_{int(tid)}", "parcel_id": pid,
                           "transaction_id": f"{pid}|{sale}", "sale_date": sale, "sale_price": _num(r["LS_PRICE"]),
                           "transfer_type": "unknown", "source_code": use, "residential": res, "property_type": use or None,
                           "building_area_sqft": area, "tract": None, "zip": zip5, "history": "last_sale_per_parcel",
                           "instrument": inst}


def king_sales(path: Path):
    """King County sales of the last three years (a rolling window). Several parcels on one excise tax affidavit are
    one transaction: the shared affidavit is the instrument, so one price on several parcels is excluded as multi-parcel."""
    for r in _rows(path):
        pin, excise = (r["PIN"] or "").strip(), (r["ExciseTaxNum"] or "").strip()
        if not pin:
            continue
        use, cls = (r["Principal_Use"] or "").strip().upper(), (r["Property_Class"] or "").strip()
        yield {"county_fips": "53033", "jurisdiction": "king_assessor", "parcel_id": pin,
               "transaction_id": f"{excise}|{pin}", "sale_date": _iso(r["SaleDate"]), "sale_price": _num(r["SalePrice"]),
               "transfer_type": "unknown", "source_code": f"{use}/{cls}",
               "residential": use == "RESIDENTIAL" and cls.startswith("Res-Improved"),
               "property_type": (r["Property_Type"] or "").strip() or None, "building_area_sqft": None, "tract": None,
               "zip": None, "history": "rolling_window", "instrument": f"excise:{excise}" if excise else None}


MN_COUNTIES = {"27003", "27019", "27037", "27053", "27123", "27139", "27163"}
# USECLASS1 is free text chosen by each county ("Residential", "1a RESIDENTIAL SINGLE UNIT", "Res 1 unit",
# "Condominium ...", "Townhouse", "Double Bungalow"): homes by keyword, minus land, garages, commercial, apartments
# and limited-equity cooperatives (their prices are restricted).
MN_HOME = re.compile(r"res|condo|town|bungalow|co-?op|twin", re.I)
MN_NOT_HOME = re.compile(r"vacant|land\b|garage|misc|commercial|apart|exempt|common|limited|seasonal|agri", re.I)


def mn_residential(use: str) -> bool:
    use = " ".join((use or "").split())
    return bool(MN_HOME.search(use)) and not MN_NOT_HOME.search(use)


def mn_parcels(path: Path, today: date):
    for r in _rows(path):
        county, pin = (r["CO_CODE"] or "").strip(), (r["PIN"] or "").strip()
        if county not in MN_COUNTIES or not pin:
            continue
        use = " ".join((r["USECLASS1"] or "").split())
        res = mn_residential(use)
        area = _num(r["FIN_SQ_FT"])
        area = area if area and area > 0 else None
        acres = _num(r["ACRES_POLY"])
        ty = (r["TAX_YEAR"] or "").strip()
        zip5 = _zip5(r["ZIP"])
        yield "parcel", {"county_fips": county, "jurisdiction": "mn_metc", "parcel_id": pin, "residential": res,
                         "property_type": use or None, "year_built": _num(r["YEAR_BUILT"]) or None, "building_area_sqft": area,
                         "land_area_sqft": acres * 43560 if acres else None, "assessed_land": _num(r["EMV_LAND"]),
                         "assessed_improvements": _num(r["EMV_BLDG"]), "assessed_total": _num(r["EMV_TOTAL"]),
                         "assessment_year": int(ty) if ty.isdigit() else None, "tract": None, "zip": zip5}
        sale = _iso(r["SALE_DATE"])
        if sale and sale <= today:
            yield "sale", {"county_fips": county, "jurisdiction": "mn_metc", "parcel_id": pin, "transaction_id": f"{pin}|{sale}",
                           "sale_date": sale, "sale_price": _num(r["SALE_VALUE"]), "transfer_type": "unknown",
                           "source_code": use, "residential": res, "property_type": use or None, "building_area_sqft": area,
                           "tract": None, "zip": zip5, "history": "last_sale_per_parcel"}


# Connecticut's 169 towns by planning region, the state's county-equivalents since 2022 (Census county subdivisions,
# ACS 2024). Every year is reported under the current regions, so a series does not break at the 2022 change.
CT_REGIONS = {
    "09110": "Andover|Avon|Berlin|Bloomfield|Bolton|Canton|Columbia|Coventry|East Granby|East Hartford|East Windsor|Ellington|Enfield|Farmington|Glastonbury|Granby|Hartford|Hebron|Manchester|Mansfield|Marlborough|New Britain|Newington|Plainville|Rocky Hill|Simsbury|Somers|South Windsor|Southington|Stafford|Suffield|Tolland|Vernon|West Hartford|Wethersfield|Willington|Windsor|Windsor Locks",
    "09120": "Bridgeport|Easton|Fairfield|Monroe|Stratford|Trumbull",
    "09130": "Chester|Clinton|Cromwell|Deep River|Durham|East Haddam|East Hampton|Essex|Haddam|Killingworth|Lyme|Middlefield|Middletown|Old Lyme|Old Saybrook|Portland|Westbrook",
    "09140": "Ansonia|Beacon Falls|Bethlehem|Bristol|Cheshire|Derby|Middlebury|Naugatuck|Oxford|Plymouth|Prospect|Seymour|Shelton|Southbury|Thomaston|Waterbury|Watertown|Wolcott|Woodbury",
    "09150": "Ashford|Brooklyn|Canterbury|Chaplin|Eastford|Hampton|Killingly|Plainfield|Pomfret|Putnam|Scotland|Sterling|Thompson|Union|Voluntown|Woodstock",
    "09160": "Barkhamsted|Burlington|Canaan|Colebrook|Cornwall|Goshen|Hartland|Harwinton|Kent|Litchfield|Morris|New Hartford|Norfolk|North Canaan|Roxbury|Salisbury|Sharon|Torrington|Warren|Washington|Winchester",
    "09170": "Bethany|Branford|East Haven|Guilford|Hamden|Madison|Meriden|Milford|New Haven|North Branford|North Haven|Orange|Wallingford|West Haven|Woodbridge",
    "09180": "Bozrah|Colchester|East Lyme|Franklin|Griswold|Groton|Lebanon|Ledyard|Lisbon|Montville|New London|North Stonington|Norwich|Preston|Salem|Sprague|Stonington|Waterford|Windham",
    "09190": "Bethel|Bridgewater|Brookfield|Danbury|Darien|Greenwich|New Canaan|New Fairfield|New Milford|Newtown|Norwalk|Redding|Ridgefield|Sherman|Stamford|Weston|Westport|Wilton",
}
CT_TOWN_REGION = {t: fips for fips, towns in CT_REGIONS.items() for t in towns.split("|")}
CT_HOMES = {"Single Family", "Condo", "Two Family", "Three Family", "Four Family"}
# OPM non-use codes (the assessor's reason a sale is left out of the sales-ratio study). Most describe the transfer
# (family, foreclosure, court order, part interest, ...): non_market. These four describe the assessment instead and
# leave the price a market price: 07 change in property after the assessment date, 26 rehabilitation deferred,
# 27 crumbling-foundation assessment reduction, 28 use (farm, forest) assessment. 17 is one sale across two towns.
CT_ASSESSMENT_ONLY = {7, 26, 27, 28}
CT_TWO_TOWNS = 17


def ct_nonuse(code: str | None) -> int | None:
    """'14 - Foreclosure' and '14' -> 14; blank -> None; an unreadable code -> -1 (typed non_market)."""
    head = (code or "").strip().split(" ")[0]
    if not head:
        return None
    return int(head) if head.isdigit() else -1


def ct_sales(path: Path):
    """Connecticut OPM real estate sales of $2,000 or more by grand-list year (October-September), every town.
    There is no parcel id or instrument number: a sale is its town, list year and serial number, and one price on one
    date in one town is excluded as multi-parcel (transactions.py). Addresses and remarks are not requested."""
    for r in _rows(path):
        town = (r["town"] or "").strip()
        county = CT_TOWN_REGION.get(town)
        if county is None:  # '***Unknown***'
            continue
        ly, serial = (r["listyear"] or "").strip(), (r["serialnumber"] or "").strip()
        sale = _iso(r["daterecorded"])
        if sale and sale.year < 1900:  # keyed years such as 0023
            sale = None
        code = ct_nonuse(r["nonusecode"])
        transfer = "unknown" if code is None or code in CT_ASSESSMENT_ONLY or code == CT_TWO_TOWNS else "non_market"
        rtype = (r["residentialtype"] or "").strip()
        ptype = (r["propertytype"] or "").strip()
        # OPM's file has no assessor parcel id: parcel_id stays null (a list-year serial number identifies the sale
        # record, not the property), so no repeat-sale link or parcel join can be made from it.
        yield {"county_fips": county, "jurisdiction": "ct_town_" + town.lower().replace(" ", "_"),
               "parcel_id": None, "transaction_id": f"{town}|{ly}|{serial}", "sale_date": sale,
               "sale_price": _num(r["saleamount"]), "transfer_type": transfer,
               "source_code": (r["nonusecode"] or "").strip() or None, "residential": rtype in CT_HOMES,
               "property_type": rtype or ptype or None, "building_area_sqft": None, "tract": None, "zip": None,
               "history": "full", "instrument": None, "multi_parcel": code == CT_TWO_TOWNS}


def _flag(v) -> bool:
    return str(v or "").strip().lower() in ("true", "t", "y", "yes", "1", "x")


def generic_lookup(path: Path, spec: dict) -> dict:
    """A `role: lookup` source: key -> {field: value} for spec['fields']. Repeated identical rows collapse; a key
    whose rows disagree on a field gets None for that field (its sales then fail any test on it)."""
    out: dict[str, dict] = {}
    for r in _rows(path):
        k = (r[spec["key"]] or "").strip()
        if not k:
            continue
        v = {f: (r[f] or "").strip() for f in spec["fields"]}
        prev = out.setdefault(k, v)
        if prev is not v:
            for f in spec["fields"]:
                if prev[f] != v[f]:
                    prev[f] = None
    return out


def generic_sales(path: Path, spec: dict, lookups: dict | None = None):
    """Sales from a declarative `parse:` spec in configs/property_sources.yaml, so a source whose columns map one to
    one onto PROPERTY_SALE needs configuration, not code. Keys (fields are column names of the fetched CSV):
    county {fixed} or {field, map}; skip_counties; jurisdiction; history; parcel_id; transaction_id; instrument;
    sale_date; sale_price; property_type; source_code; residential {field, in}; non_market_if_true [fields];
    non_market {field, in}; multi_parcel_if_true [fields]; multi_parcel_if_above {field: n};
    lookup {source, key}: add the fields of a `role: lookup` source by key (a sale without a match gets them empty);
    fee_check {field, per, tolerance, min_price}: a transfer tax or fee proportional to consideration (fee = price /
    per). A sale of min_price or more whose fee is off by more than `tolerance` has unverified consideration and is
    typed non_market.
    Typing comes only from the source's own flags, codes and fees: a flagged sale is non_market, anything else unknown."""
    county_spec, skip = spec["county"], set(spec.get("skip_counties") or [])
    res, nm = spec.get("residential") or {}, spec.get("non_market") or {}
    nm_flags, mp_flags = spec.get("non_market_if_true") or [], spec.get("multi_parcel_if_true") or []
    mp_above, fee = spec.get("multi_parcel_if_above") or {}, spec.get("fee_check")
    join = spec.get("lookup")
    table = (lookups or {}).get(join["source"]) if join else None
    if join and table is None:
        raise ValueError(f"lookup source {join['source']} has no release in this build")
    for r in _rows(path):
        if join:
            r = {**r, **table.get((r[join["key"]] or "").strip(), {})}
        county = county_spec.get("fixed") or county_spec["map"].get((r[county_spec["field"]] or "").strip())
        if not county or county in skip:
            continue
        sale = _iso(r[spec["sale_date"]])
        if sale and sale.year < 1900:
            sale = None
        pid = (r[spec["parcel_id"]] or "").strip()
        tid = (r[spec["transaction_id"]] or "").strip()
        inst = (r[spec["instrument"]] or "").strip() if spec.get("instrument") else ""
        non_market = any(_flag(r[f]) for f in nm_flags) or \
            bool(nm and (r[nm["field"]] or "").strip() in set(map(str, nm["in"])))
        price = _num(r[spec["sale_price"]])
        if fee and price is not None and price >= fee["min_price"]:
            paid = _num(r[fee["field"]])
            non_market = non_market or paid is None or abs(price / fee["per"] - paid) > fee["tolerance"]
        multi = any(_flag(r[f]) for f in mp_flags) or any((_num(r[f]) or 0) > n for f, n in mp_above.items())
        ptype = (r.get(spec["property_type"]) or "").strip() if spec.get("property_type") else ""
        yield {"county_fips": county, "jurisdiction": spec["jurisdiction"], "parcel_id": pid or tid,
               "transaction_id": tid or f"{pid}|{sale}", "sale_date": sale, "sale_price": price,
               "transfer_type": "non_market" if non_market else "unknown",
               "source_code": (r[spec["source_code"]] or "").strip() or None if spec.get("source_code") else None,
               "residential": bool(res) and (r.get(res["field"]) or "").strip() in set(map(str, res["in"])),
               "property_type": ptype or None, "building_area_sqft": None, "tract": None, "zip": None,
               "history": spec.get("history", "full"), "instrument": f"doc:{inst}" if inst else None, "multi_parcel": multi}
