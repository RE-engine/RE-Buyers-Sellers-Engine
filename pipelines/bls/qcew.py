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

        def emit(gt, gid, vintage, v, otype, flags=None):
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
