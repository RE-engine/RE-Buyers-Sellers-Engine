"""Jurisdiction property sources: payload checks and parsers from the paged gzip CSVs into provider-independent rows.

Each parser yields dicts with the columns of PROPERTY_SALE (sales) or PROPERTY_PARCEL (parcels); owner names and
mailing addresses are never requested (configs/catalog.yaml `property_records`), and a header that carries one is
refused. Arms-length typing comes only from the source's own documented code:
- DC: QUALIFIED = Q (the Office of Tax and Revenue's qualified sale) -> arms_length, U -> non_market.
- Florida (DOR Sale Data File): QUAL_CD per the DOR user's guide: 01-06 qualified as arm's length -> arms_length
  (05 is a multi-parcel sale and 06 crosses a county line: both are excluded from price statistics as multi-parcel),
  11-43 disqualified -> non_market, 98/99 (pending or unprocessable) -> unknown. The file holds the roll year's
  sales (month precision), not a parcel's history: flagged `roll_year_sales_file`, latest complete year only.
- NYC, Maryland, New Jersey: no documented arms-length code in the fields read -> unknown; the price rules
  (pipelines/property/transactions.py) then exclude missing, nominal and multi-parcel prices. The raw code is kept.
Maryland and New Jersey rolls carry each parcel's most recent sale only, so their history is survivorship-biased:
those sources are flagged `last_sale_per_parcel` and only recent years are published from them.
Assessed values are kept in parcel rows and never fill a sale price.
"""
import csv
import gzip
import io
import zipfile
from datetime import date
from pathlib import Path

from pipelines.common.paged import PERSONAL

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
        if [h for h in header if PERSONAL.search(h)]:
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
    if [h for h in header if PERSONAL.search(h)]:
        errors.append("personal fields present")
    if first is None:
        errors.append("no rows")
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
