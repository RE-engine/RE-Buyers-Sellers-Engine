"""Nationwide coverage registry (additive): GET /api/v1/coverage/registry, /coverage/sources and /coverage/transactions.

The registry is measured at build time (pipelines/coverage.py); the source register (configs/source_registry.yaml)
says what each source is, how it may be used and what blocks it. Four things are kept apart on purpose:
geographic support (a type the engine can key), data availability (areas with a value), statistical reliability
(CV grades) and usability (category, credentials, terms). No series is reported as complete unless its latest
release has a value for every area in its universe.
"""
from datetime import date
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import APIRouter, Query

from backend.app.api.v1 import ApiError, Snap, rows
from backend.app.schemas.api import Envelope

router = APIRouter(prefix="/api/v1/coverage", tags=["metadata"])
REGISTER = Path(__file__).resolve().parents[3] / "configs" / "source_registry.yaml"
Code = Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,64}$")]


def _sources() -> dict:
    return yaml.safe_load(REGISTER.read_text())["sources"]


@router.get("/sources")
def sources(category: Annotated[str | None, Query(pattern=r"^[A-E]$")] = None, status: Code = None):
    """Every source considered, with category A-E, status, credentials and terms as read (to_verify where not read)."""
    out = [{"source_id": k, **v} for k, v in _sources().items()
           if (category is None or str(v.get("category", "")).startswith(category)) and (status is None or v.get("status") == status)]
    return {"data": out, "notes": ["Category A-E: A no credentials, B free credential, C authorization, D commercial licence, E unsuitable.",
                                   "Public availability is not commercial authorization."]}


@router.get("/registry")
def registry(snap: Snap, source: Code = None, metric: Code = None, geo_type: Code = None, product: Code = None,
             evidence_level: Annotated[str | None, Query(pattern=r"^(transaction_records|latest_sale_records|parcel_roll|loan_records|modeled_estimate|published_aggregate)$")] = None):
    """Measured coverage per source, metric, geography type and vintage, with the source's usage terms."""
    if not snap.has("coverage_registry"):
        raise ApiError(409, "registry_not_built", "this snapshot was built before the coverage registry (transform version 6+)")
    where, params = ["1=1"], []
    for col, v in (("source_id", source), ("metric_code", metric), ("geo_type", geo_type), ("product", product),
                   ("evidence_level", evidence_level)):
        if v:
            where.append(f"{col} = ?")
            params.append(v)
    data = rows(snap.cursor(), f"SELECT * FROM coverage_registry WHERE {' AND '.join(where)} ORDER BY source_id, metric_code, geo_type, geo_vintage, product", params)
    reg = _sources()
    for r in data:
        s = reg.get(r["source_id"], {})
        r["complete"] = bool(r["universe"]) and r["latest_with_value"] == r["universe"]
        r["usage"] = {k: s.get(k) for k in ("category", "credentials", "commercial_use", "redistribution", "status")}
    return Envelope(snapshot_id=snap.snapshot_id, data=data, notes=[
        "universe = areas of the type and vintage in the build's geography lists; coverage_share = latest_with_value / universe.",
        "latest_unreliable counts latest values with CV over 30%; availability is not reliability.",
        "states_50_dc counts the 50 states and DC with at least one value; Puerto Rico is reported separately.",
        "evidence_level: transaction_records (every recorded sale), latest_sale_records (each parcel's latest sale only), "
        "parcel_roll (assessment rolls, never prices), loan_records (HMDA loans), modeled_estimate (publisher model "
        "outputs: population estimates, risk index), published_aggregate (publisher statistics and indexes)."])


def _shares(data: list[dict], den: dict) -> dict:
    """Covered share of each national denominator, overall and by evidence level. `unmatched` counts covered counties
    without a denominator value (a misaligned county code would show here instead of silently lowering the share)."""
    out = {}
    for m, d in den.items():
        def share(rs, m=m, d=d):
            v = sum(r[m] for r in rs if r.get(m) is not None)
            return {"covered": v, "share": round(v / d["total"], 4) if d["total"] else None,
                    "unmatched": sum(r.get(m) is None for r in rs)}
        out[m] = {"all": share(data), **{lvl: share([r for r in data if r["evidence_level"] == lvl])
                                         for lvl in sorted({r["evidence_level"] for r in data})}}
    return out


@router.get("/transactions")
def transactions(snap: Snap, state: Annotated[str | None, Query(pattern=r"^[0-9]{2}$")] = None):
    """Counties with published recorded-sales statistics (transaction-level coverage), by jurisdiction group."""
    if not snap.has("transaction_coverage"):
        raise ApiError(409, "registry_not_built", "this snapshot was built before transaction coverage (transform version 11+)")
    where, params = ("WHERE state_fips = ?", [state]) if state else ("", [])
    data = rows(snap.cursor(), f"SELECT * FROM transaction_coverage {where} ORDER BY county_fips, jurisdiction_group", params)
    cur = snap.cursor()
    counties = len({r["county_fips"] for r in data})
    summary = {"counties": counties, "states": len({r["state_fips"] for r in data}),
               "by_history": {h: sum(r["history"] == h for r in data) for h in sorted({r["history"] for r in data})}}
    if snap.has("coverage_denominators"):
        den = {r["measure"]: r for r in rows(cur, "SELECT * FROM coverage_denominators", [])}
        summary["county_universe"] = (den.get("population") or {}).get("counties")
        summary["county_share"] = round(counties / summary["county_universe"], 4) if summary["county_universe"] and not state else None
        summary["denominators"] = {m: {"period_end": d["period_end"], "counties": d["counties"], "total": d["total"]} for m, d in den.items()}
        summary["coverage"] = None if state else _shares(data, den)
    else:  # built before v12: the geography list (all vintages) is the only universe
        total = cur.execute("SELECT count(*) FROM geographies WHERE geo_type = 'county'").fetchone()[0]
        summary["county_universe"] = total
        summary["county_share"] = round(counties / total, 4) if total and not state else None
    return Envelope(snapshot_id=snap.snapshot_id, data={"summary": summary, "counties": data}, notes=[
        "Transaction-level: statistics computed here from individual recorded sales of approved jurisdictions; records are not served.",
        "history: full (every recorded sale), last_sale_per_parcel (each parcel's latest sale; only the latest covered year "
        "is published), roll_year_sales_file (one roll year's sales), rolling_window (complete years of a moving window).",
        "Every other county figure (HMDA loans, FHFA indexes, ACS, NMDB, CFPB, HUD) is aggregate, not transaction coverage.",
        "coverage: shares of national denominators for the 50 states and DC at current county-equivalents: population (Census "
        "PEP), housing units (ACS 5-year) and home-purchase loan originations (HMDA; a proxy for transaction volume that "
        "leaves out cash sales). latest_sale_records counties cover only each parcel's latest sale."])


JURISDICTIONS = REGISTER.parent / "jurisdiction_registry.yaml"
PROPERTY_SOURCES = REGISTER.parent / "property_sources.yaml"


@router.get("/jurisdictions")
def jurisdictions(snap: Snap, status: Code = None, disclosure: Code = None):
    """Per state and DC: price disclosure, what was checked about its sale records and the result, the next action, and
    the transaction coverage this snapshot actually measures (counties and population covered, by evidence level)."""
    reg = yaml.safe_load(JURISDICTIONS.read_text())
    terms = yaml.safe_load(PROPERTY_SOURCES.read_text())["sources"]
    measured: dict[str, dict] = {}
    if snap.has("transaction_coverage"):
        cur = snap.cursor()
        tc = rows(cur, "SELECT * FROM transaction_coverage", [])
        pop = {}
        if snap.has("coverage_denominators"):
            per = cur.execute("SELECT period_end FROM coverage_denominators WHERE measure = 'population'").fetchone()
            if per:
                pop = dict(cur.execute("""SELECT geo_id, value FROM observations WHERE geo_type = 'state' AND source_id = 'population_estimates'
                                          AND metric_code = 'pep_population' AND period_end = ? AND value IS NOT NULL""", [per[0]]).fetchall())
        for r in tc:
            m = measured.setdefault(r["state_fips"], {"counties": 0, "population_covered": 0.0, "by_evidence": {}})
            m["counties"] += 1
            m["by_evidence"][r["evidence_level"]] = m["by_evidence"].get(r["evidence_level"], 0) + 1
            m["population_covered"] += r.get("population") or 0
        for st, m in measured.items():
            m["population_share"] = round(m["population_covered"] / pop[st], 4) if pop.get(st) else None
    out = []
    for fips, e in sorted(reg["states"].items()):
        if (status and e.get("status") != status) or (disclosure and e.get("disclosure") != disclosure):
            continue
        srcs = [{**s, **({k: terms[s["source_id"]].get(k) for k in ("category", "approved", "terms_url", "attribution")}
                         if s.get("source_id") in terms else {})} for s in e.get("sources") or []]
        out.append({"state_fips": fips, **{k: v for k, v in e.items() if k != "sources"}, "sources": srcs,
                    "measured": measured.get(fips)})
    summary = {k: {} for k in ("status", "disclosure")}
    for e in reg["states"].values():
        for k in summary:
            summary[k][e[k]] = summary[k].get(e[k], 0) + 1
    return Envelope(snapshot_id=snap.snapshot_id, data={"checked": reg["checked"], "summary": summary, "states": out,
                                                       "commercial": reg.get("commercial", []),
                                                       "nondisclosure_alternatives": reg.get("nondisclosure_alternatives", [])}, notes=[
        "status and sources are what was checked (configs/jurisdiction_registry.yaml); measured is computed from this snapshot.",
        "disclosure_basis 'secondary' means the state's disclosure status comes from common industry lists, not a statute read here.",
        "access no_license_stated, login_required, interactive_only or http_403 is not integrated: public availability is not permission.",
        "nondisclosure_alternatives are published indexes, appraisals, survey estimates and loan records: none is a recorded sale price."])


_DIAG_TOTALS = """
SELECT source_id, geo_type, count(*) AS observations, count(*) FILTER (WHERE value IS NULL) AS missing_observations,
       count(*) FILTER (WHERE missing_reason = 'suppressed_by_source') AS suppressed_observations,
       count(*) FILTER (WHERE value IS NOT NULL AND observation_type <> 'observed') AS derived_observations,
       count(*) FILTER (WHERE list_contains(quality_flags, 'cv:reliable')) AS cv_reliable,
       count(*) FILTER (WHERE list_contains(quality_flags, 'cv:use_caution')) AS cv_use_caution,
       count(*) FILTER (WHERE list_contains(quality_flags, 'cv:unreliable')) AS cv_unreliable,
       min(period_end) FILTER (WHERE value IS NOT NULL) AS earliest_period_end,
       max(period_end) FILTER (WHERE value IS NOT NULL) AS latest_period_end,
       min(published_at) AS first_published_at, max(published_at) AS latest_published_at,
       count(DISTINCT release_id) AS releases
FROM observations GROUP BY 1, 2 ORDER BY 1, 2"""
_DIAG_REASONS = """SELECT source_id, geo_type, missing_reason, count(*) FROM observations
WHERE value IS NULL AND missing_reason IS NOT NULL GROUP BY ALL ORDER BY ALL"""
# Coverage per boundary vintage: a geography counts once per vintage; "latest" is the vintage's newest period with a value.
_DIAG_VINTAGES = """
WITH g AS (SELECT source_id, geo_type, geo_vintage, geo_id, max(period_end) FILTER (WHERE value IS NOT NULL) AS last_value
           FROM observations GROUP BY ALL),
v AS (SELECT *, max(last_value) OVER (PARTITION BY source_id, geo_type, geo_vintage) AS vintage_latest FROM g)
SELECT v.source_id, v.geo_type, v.geo_vintage, any_value(u.n) AS expected_geographies,
       count(*) FILTER (WHERE last_value IS NOT NULL) AS geographies_with_value,
       count(*) FILTER (WHERE last_value = vintage_latest) AS geographies_with_value_latest, max(vintage_latest) AS latest_period_end
FROM v LEFT JOIN (SELECT geo_type, geo_vintage, count(DISTINCT geo_id) AS n FROM geographies GROUP BY 1, 2) u
     ON u.geo_type = v.geo_type AND u.geo_vintage = v.geo_vintage
GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""


def _share(n, d):
    return round(n / d, 4) if d else None


# Why a county code has no value from a source. The county list is a union over vintages, so it also holds codes that
# are not current county equivalents of the 50 states and DC. Only "unexplained" is a gap a reader should treat as one.
_COUNTY_CLASS = """
WITH breaks AS (SELECT geo_id, bool_or(event = 'retired') AS retired, bool_or(event = 'created') AS created
                FROM series_breaks GROUP BY 1),
g AS (SELECT DISTINCT geo_id, first(name) AS name FROM geographies WHERE geo_type = 'county' GROUP BY 1),
cls AS (SELECT g.geo_id, CASE WHEN g.geo_id LIKE '72%' THEN 'puerto_rico'
                              WHEN substr(g.geo_id, 1, 2) IN ('60', '66', '69', '78') THEN 'territory'
                              WHEN g.name IS NULL THEN 'non_standard_code'
                              WHEN b.retired THEN 'retired_code' ELSE 'current' END AS cls,
               coalesce(b.created, false) AS created
        FROM g LEFT JOIN breaks b USING (geo_id)),
have AS (SELECT source_id, geo_id, bool_or(value IS NOT NULL) AS has_value FROM observations WHERE geo_type = 'county'
         GROUP BY 1, 2),
src AS (SELECT DISTINCT source_id FROM observations WHERE geo_type = 'county')
SELECT s.source_id, c.cls, c.created, c.geo_id, coalesce(h.has_value, false), h.geo_id IS NOT NULL AS has_rows
FROM src s CROSS JOIN cls c LEFT JOIN have h ON h.source_id = s.source_id AND h.geo_id = c.geo_id
ORDER BY 1, 4"""
# Why a source's current counties are absent, where the reason is documented. Ingestion scope is ours to widen;
# publisher rules are not. Sources not listed: the county is simply absent from the publisher's file.
_ABSENCE_REASON = {
    "bls_laus": "ingestion scope: the keyless API covers sample counties; every county needs BLS_API_KEY or the "
                "approval-gated flat files (catalog bls_laus.bulk)",
    "property_records": "ingestion scope: approved jurisdictions only (configs/property_sources.yaml)",
    "cfpb_mpt": "publisher rule: areas appear only with at least 1,000 sampled mortgages",
}


def _county_classes(cur) -> dict[str, dict]:
    """Per source: coverage of current counties of the 50 states and DC, and every missing code by class."""
    names = {r[0] for r in cur.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "series_breaks" not in names:  # snapshots before the break table: no classification rather than a wrong one
        return {}
    out: dict[str, dict] = {}
    for src, cls, created, gid, has, rows_ in cur.execute(_COUNTY_CLASS).fetchall():
        d = out.setdefault(src, {"current_50_dc_expected": 0, "current_50_dc_with_value": 0, "missing_by_class": {},
                                 "absent_examples": [], "absence_reason": _ABSENCE_REASON.get(src)})
        if cls == "current":
            d["current_50_dc_expected"] += 1
            d["current_50_dc_with_value"] += has
        if has:
            continue
        if cls != "current":
            key = cls
        elif rows_:
            key = "published_without_value"  # rows with null values: the reasons are in missing_by_reason
        else:
            key = "newer_code_absent" if created else "absent_from_source"
        d["missing_by_class"][key] = d["missing_by_class"].get(key, 0) + 1
        if key == "absent_from_source" and len(d["absent_examples"]) < 15:
            d["absent_examples"].append(gid)
    for d in out.values():
        d["current_50_dc_share"] = _share(d["current_50_dc_with_value"], d["current_50_dc_expected"])
    return out


def _diagnostics(cur) -> list[dict]:
    totals = rows(cur, _DIAG_TOTALS, [])
    reasons: dict[tuple, dict] = {}
    for s, g, reason, n in cur.execute(_DIAG_REASONS).fetchall():
        reasons.setdefault((s, g), {})[reason] = n
    vint: dict[tuple, list] = {}
    for r in rows(cur, _DIAG_VINTAGES, []):
        r["coverage_share"] = _share(r["geographies_with_value"], r["expected_geographies"])
        r["coverage_share_latest"] = _share(r["geographies_with_value_latest"], r["expected_geographies"])
        vint.setdefault((r.pop("source_id"), r.pop("geo_type")), []).append(r)
    for t in totals:
        key = (t["source_id"], t["geo_type"])
        vs = vint.get(key, [])
        # headline vintage: the one carrying the newest period, then the most geographies with a value
        head = max(vs, key=lambda v: (v["latest_period_end"] or date.min, v["geographies_with_value"]), default={})
        t.update({"headline_vintage": head.get("geo_vintage"), "expected_geographies": head.get("expected_geographies"),
                  "geographies_with_value": head.get("geographies_with_value"),
                  "geographies_with_value_latest": head.get("geographies_with_value_latest"),
                  "coverage_share": head.get("coverage_share"), "coverage_share_latest": head.get("coverage_share_latest"),
                  "boundary_vintages": vs, "missing_by_reason": reasons.get(key, {})})
        graded = t["cv_reliable"] + t["cv_use_caution"] + t["cv_unreliable"]
        t["reliability"] = "not_graded" if not graded else "mostly_unreliable" if t["cv_unreliable"] * 2 > graded else "graded"
    classes = _county_classes(cur)
    for t in totals:
        t["county_gaps"] = classes.get(t["source_id"]) if t["geo_type"] == "county" else None
    return totals


_DIAG_CACHE: dict[str, list[dict]] = {}


@router.get("/diagnostics")
def diagnostics(snap: Snap):
    """Nationwide coverage diagnostics by source and geography type: expected and actual geographies, periods, missing
    and suppressed observations by reason, CV reliability grades, publication dates, boundary vintages, usage terms and
    whether each registered source is in the snapshot. Per-metric detail is in /coverage/registry."""
    data = _DIAG_CACHE.get(snap.snapshot_id)
    if data is None:  # snapshots are immutable: computed once per snapshot
        data = _DIAG_CACHE[snap.snapshot_id] = _diagnostics(snap.cursor())
    reg = _sources()
    present = {r["source_id"] for r in data}
    out = [{**r, "usage": {k: reg.get(r["source_id"], {}).get(k) for k in
                           ("category", "status", "credentials", "cost", "commercial_use", "redistribution", "access")}}
           for r in data]
    absent = [{"source_id": k, "status": v.get("status"), "category": v.get("category"), "credentials": v.get("credentials"),
               "geography": v.get("geography"), "history": v.get("history")}
              for k, v in sorted(reg.items()) if k not in present and k != "geography"]
    return Envelope(snapshot_id=snap.snapshot_id, data={"sources": out, "not_in_snapshot": absent}, notes=[
        "Coverage is measured per boundary vintage (boundary_vintages) against that vintage's geography list, which "
        "includes Puerto Rico and territories where the build lists them. The headline fields repeat the vintage that "
        "carries the newest period. coverage_share = geographies with any value / expected; coverage_share_latest counts "
        "only geographies with a value in that vintage's newest period (for ACS counties the newest period is 1-year, "
        "published only for areas of 65,000 or more).",
        "Missing values are null with a reason, never zero. suppressed_by_source is a publisher suppression; "
        "incomplete_members means a metro aggregate lacked a member county; not_published means the publisher has no "
        "value (for example ACS 1-year below 65,000 population).",
        "cv_* count observations graded by coefficient of variation (reliable under 15%, use_caution 15-30%, unreliable "
        "over 30%); reliability summarises those grades and is not_graded for sources without MOEs.",
        "county_gaps (counties only) separates missing codes that are not gaps (puerto_rico and territory where the "
        "source does not publish them, retired_code, non_standard_code: codes on no Census county list, such as "
        "statewide 000 codes and pre-2010 codes carried by some publishers, newer_code_absent: codes created 2013-2022 "
        "such as Connecticut's planning regions, absent when the source's vintage predates them or they are outside ingestion scope) from current counties that have "
        "rows without a value (published_without_value) or no rows at all (absent_from_source, with absence_reason "
        "where documented: ingestion scope or a publisher rule); "
        "current_50_dc_share is coverage of current counties of the 50 states and DC.",
        "not_in_snapshot lists registered sources without observations here, with the status that explains why "
        "(gated, documented, rejected, or waiting for a credential). Refresh status per source: /data/freshness."])
