"""BLS Quarterly Census of Employment and Wages (QCEW), annual averages, all industries, total covered.

Source: the QCEW open data slice https://data.bls.gov/cew/data/api/{year}/a/industry/10.csv (no key). One file per
year holds every area; the rows used are total covered employment over all ownerships (own_code 0) for counties
(agglvl 70), states (50) and the nation (10). County codes ending in 999 ("unknown or undefined") are skipped.
QCEW counts jobs at establishments covered by unemployment insurance, by place of work, not residents: it is never
mixed with LAUS (residents) or ACS. Metros (2023 delineation) are the sum of member counties when every member is
present and disclosed; average pay is total wages over employment.
"""
import csv
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance

REQUIRED = ["area_fips", "own_code", "industry_code", "agglvl_code", "year", "qtr", "disclosure_code",
            "annual_avg_estabs", "annual_avg_emplvl", "total_annual_wages", "avg_annual_pay"]
LEVELS = {"70": "county", "50": "state", "10": "nation"}


def payload_errors(path: Path, year: int, min_counties: int = 3000) -> list[str]:
    try:
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        return [f"unreadable: {type(e).__name__}"]
    if not rows or not set(REQUIRED) <= set(rows[0]):
        return ["schema drift: required columns missing"]
    totals = [r for r in rows if r["own_code"] == "0" and r["agglvl_code"] in LEVELS]
    errors = []
    if {r["year"] for r in rows} != {str(year)}:
        errors.append(f"years {sorted({r['year'] for r in rows})} != {year}")
    if {r["industry_code"] for r in rows} != {"10"} or {r["qtr"] for r in rows} != {"A"}:
        errors.append("not the annual all-industry slice")
    if sum(r["agglvl_code"] == "70" for r in totals) < min_counties:
        errors.append(f"fewer than {min_counties} county totals")
    return errors


def _num(s: str) -> float | None:
    s = (s or "").strip()
    return float(s) if s else None


def parse(path: Path) -> dict[tuple[str, str], dict]:
    """(geo_type, geo_id) -> {employment, wages, estabs, pay, suppressed}."""
    out = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            gt = LEVELS.get(r["agglvl_code"])
            if r["own_code"] != "0" or gt is None:
                continue
            a = r["area_fips"].strip()
            if gt == "county" and (len(a) != 5 or not a.isdigit() or a.endswith("999")):
                continue
            gid = {"county": a, "state": a[:2], "nation": "1"}[gt]
            if (gt, gid) in out:
                raise ValueError(f"duplicate QCEW area {a}")
            out[(gt, gid)] = {"suppressed": r["disclosure_code"].strip() == "N",
                              "employment": _num(r["annual_avg_emplvl"]), "wages": _num(r["total_annual_wages"]),
                              "estabs": _num(r["annual_avg_estabs"]), "pay": _num(r["avg_annual_pay"])}
    return out


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    ms = [m for m in manifests if m.attributes.get("kind") == "bls_qcew_annual"]
    summary = {"years": [], "rows": 0, "suppressed": 0, "metro_incomplete": 0}
    for m in sorted(ms, key=lambda m: int(m.attributes["year"])):
        y = int(m.attributes["year"])
        prov = Provenance.of([m], f"qcew_{y}_annual", "qcew_annual_total_covered", ["place_of_work", "revised_annually"])
        period = dict(period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y))
        data = parse(data_dir / m.artifact_path)

        def emit(gt, gid, vintage, v, otype, flags=None, prov=prov, period=period):
            for code, key, unit in (("qcew_employment", "employment", "jobs"), ("qcew_avg_annual_pay", "pay", "usd_nominal"),
                                    ("qcew_establishments", "estabs", "establishments")):
                val = None if v is None or v["suppressed"] else v[key]
                reason = None if val is not None else ("suppressed_by_source" if v and v["suppressed"] else
                                                      "incomplete_members" if v is None else "not_published")
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=vintage, metric_code=code, value=val, unit=unit,
                      missing_reason=reason, observation_type=otype, flags=flags, **period)
                summary["rows"] += 1

        for (gt, gid), v in sorted(data.items()):
            emit(gt, gid, "census", v, "observed")
            summary["suppressed"] += v["suppressed"]
        for cbsa, members in sorted(metros.items()):
            vs = [data.get(("county", c)) for c in members]
            if all(v is not None and not v["suppressed"] and v["employment"] and v["wages"] is not None for v in vs):
                emp = sum(v["employment"] for v in vs)
                agg = {"suppressed": False, "employment": emp, "wages": sum(v["wages"] for v in vs),
                       "estabs": sum(v["estabs"] or 0 for v in vs)}
                agg["pay"] = round(agg["wages"] / emp, 2)
            else:
                agg = None
                summary["metro_incomplete"] += 1
            emit("metro", cbsa, "cbsa2023", agg, "derived", ["derived_from_member_counties"])
        summary["years"].append(y)
    return summary


# ---------- quarterly slices: https://data.bls.gov/cew/data/api/{year}/{quarter}/industry/10.csv ----------
REQUIRED_Q = ["area_fips", "own_code", "industry_code", "agglvl_code", "year", "qtr", "disclosure_code", "qtrly_estabs",
              "month1_emplvl", "month2_emplvl", "month3_emplvl", "total_qtrly_wages"]
# BLS posts a quarter about 4.5-5.5 months after it ends (Last-Modified: 2026Q2 on 2026-11-18, 2025Q4 on 2026-08-21)
# and re-posts earlier quarters of the year with revisions. The held bytes are the latest revision: available_from
# is their Last-Modified (strict); first_available_from = quarter end + 170 days, flagged revised_vintage_values.
QUARTERLY_LAG_DAYS = 170


def payload_errors_quarterly(path: Path, year: int, quarter: int, min_counties: int = 3000) -> list[str]:
    try:
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        return [f"unreadable: {type(e).__name__}"]
    if not rows or not set(REQUIRED_Q) <= set(rows[0]):
        return ["schema drift: required columns missing"]
    errors = []
    if {(r["year"], r["qtr"]) for r in rows} != {(str(year), str(quarter))}:
        errors.append(f"periods {sorted({(r['year'], r['qtr']) for r in rows})} != {year} Q{quarter}")
    if sum(r["own_code"] == "0" and r["agglvl_code"] == "70" for r in rows) < min_counties:
        errors.append(f"fewer than {min_counties} county totals")
    return errors


def parse_quarterly(path: Path) -> dict[tuple[str, str], dict]:
    out = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            gt = LEVELS.get(r["agglvl_code"])
            if r["own_code"] != "0" or gt is None:
                continue
            a = r["area_fips"].strip()
            if gt == "county" and (len(a) != 5 or not a.isdigit() or a.endswith("999")):
                continue
            gid = {"county": a, "state": a[:2], "nation": "1"}[gt]
            if (gt, gid) in out:
                raise ValueError(f"duplicate QCEW area {a}")
            months = [_num(r[f"month{i}_emplvl"]) for i in (1, 2, 3)]
            emp = sum(months) / 3 if all(v is not None for v in months) else None
            out[(gt, gid)] = {"suppressed": r["disclosure_code"].strip() == "N", "employment": emp,
                              "wages": _num(r["total_qtrly_wages"])}
    return out


def transform_quarterly(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    """Quarterly average covered employment (mean of the three months), category 'quarterly'. Not seasonally adjusted:
    compare a quarter with the same quarter a year earlier."""
    from datetime import timedelta
    ms = [m for m in manifests if m.attributes.get("kind") == "bls_qcew_quarterly"]
    summary = {"quarters": [], "rows": 0, "suppressed": 0, "metro_incomplete": 0}
    for m in sorted(ms, key=lambda m: (int(m.attributes["year"]), int(m.attributes["quarter"]))):
        y, q = int(m.attributes["year"]), int(m.attributes["quarter"])
        start = date(y, 3 * q - 2, 1)
        end = date(y + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
        first = end + timedelta(days=QUARTERLY_LAG_DAYS)
        prov = Provenance.of([m], f"qcew_{y}_q{q}", "qcew_quarterly_total_covered",
                             ["place_of_work", "not_seasonally_adjusted", "revised_vintage_values"])
        period = dict(period_start=start, period_end=end, period_label=f"{y}Q{q}", category="quarterly", first_available_from=first)
        data = parse_quarterly(data_dir / m.artifact_path)

        def emit(gt, gid, vintage, v, otype, flags=None, prov=prov, period=period):
            val = None if v is None or v["suppressed"] else v["employment"]
            reason = None if val is not None else ("suppressed_by_source" if v and v["suppressed"] else
                                                  "incomplete_members" if v is None else "not_published")
            w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=vintage, metric_code="qcew_employment", value=val, unit="jobs",
                  missing_reason=reason, observation_type=otype, flags=flags, **period)
            summary["rows"] += 1

        for (gt, gid), v in sorted(data.items()):
            emit(gt, gid, "census", v, "observed")
            summary["suppressed"] += v["suppressed"]
        for cbsa, members in sorted(metros.items()):
            vs = [data.get(("county", c)) for c in members]
            ok = all(v is not None and not v["suppressed"] and v["employment"] is not None for v in vs)
            summary["metro_incomplete"] += not ok
            emit("metro", cbsa, "cbsa2023", {"suppressed": False, "employment": sum(v["employment"] for v in vs)} if ok else None,
                 "derived", ["derived_from_member_counties"])
        summary["quarters"].append(f"{y}Q{q}")
    return summary
