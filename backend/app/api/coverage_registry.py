"""Nationwide coverage registry (additive): GET /api/v1/coverage/registry, /coverage/sources and /coverage/transactions.

The registry is measured at build time (pipelines/coverage.py); the source register (configs/source_registry.yaml)
says what each source is, how it may be used and what blocks it. Four things are kept apart on purpose:
geographic support (a type the engine can key), data availability (areas with a value), statistical reliability
(CV grades) and usability (category, credentials, terms). No series is reported as complete unless its latest
release has a value for every area in its universe.
"""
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
