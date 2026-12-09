"""HUD Fair Market Rents and Income Limits by county through the HUD USER API (owner decision 24, approved 2026-12-07).

The API needs a free access token (HUD_API_TOKEN, docs/hud-api-token.md), sent as `Authorization: Bearer` at request
time only (SourceSpec key_header). Without it no HUD release is listed. huduser.gov web pages and file downloads
answer automated clients with an empty HTTP 202 challenge; they are not worked around.

Endpoints and response layout follow HUD's FMR & IL API documentation (huduser.gov/portal/dataset/fmr-api.html, as
archived 2020-12-18; the live page was not readable by an automated client): `fmr/statedata/{ST}?year=Y` and
`il/statedata/{ST}?year=Y` return `data.counties[]` with a 10-digit `fips_code` (state, county, then 99999 for a whole
county or a county subdivision code for New England towns). Only whole-county rows are kept: New England FMRs and
income limits are set by town, so those states have no county value here (counted as `subcounty_rows`). HUD Metro
FMR Areas are HUD's own delineations, not CBSAs, and are not mapped to metros.

The schema is checked strictly (`payload_errors`): if HUD changes the layout, validation fails and nothing is promoted.
Periods are HUD fiscal years (FY Y = October Y-1 to September Y), labelled FY{Y}.
FMRs are gross rent estimates (rent plus essential utilities) at HUD's percentile (usually the 40th) of recent movers'
two-bedroom rents, used for voucher payment standards: a program benchmark, not a market median rent.
"""
import json
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

API = "https://www.huduser.gov/hudapi/public"
BEDROOMS = {"Efficiency": "br0", "One-Bedroom": "br1", "Two-Bedroom": "br2", "Three-Bedroom": "br3", "Four-Bedroom": "br4"}
IL_GROUPS = {"extremely_low": ("il30", "extremely_low_30"), "very_low": ("il50", "very_low_50"), "low": ("il80", "low_80")}
COUNTY_SUFFIX = "99999"
MIN_PARSED_SHARE = 0.9  # a payload where fewer whole-county rows parse is schema drift


def specs(cfg: dict, states: dict[str, str]):
    from pipelines.common.manifest import SourceSpec
    out = []
    for kind, years in (("fmr", cfg["fmr_years"]), ("il", cfg["il_years"])):
        for y in years:
            for st in sorted(states):
                if st in cfg.get("skip_states", []):
                    continue
                out.append(SourceSpec(source_id="hud_fmr_il", release_id=f"hud_{kind}_{y}_{st.lower()}",
                                      url=f"{API}/{kind}/statedata/{st}?year={y}", terms_url=cfg["terms_url"],
                                      key_env="HUD_API_TOKEN", key_header="Authorization",
                                      attributes={"kind": f"hud_{kind}_statedata", "state": st, "year": str(y)}))
    return out


def _num(v) -> float | None:
    try:
        f = float(str(v).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None
    return f if f == f and f >= 0 else None


def _il_value(row: dict, group: str, prefix: str, persons: int = 4):
    nested = row.get(group)
    v = nested.get(f"{prefix}_p{persons}") if isinstance(nested, dict) else row.get(f"{prefix}_p{persons}")
    return _num(v)


def _county_rows(body: dict, state_fips: str):
    """(county FIPS, row) for whole-county rows; the count of New England town rows."""
    counties = (body.get("data") or {}).get("counties")
    kept, towns = [], 0
    for r in counties if isinstance(counties, list) else []:
        code = str(r.get("fips_code") or "").strip()
        if len(code) != 10 or not code.isdigit() or code[:2] != state_fips:
            continue
        if code[5:] == COUNTY_SUFFIX:
            kept.append((code[:5], r))
        else:
            towns += 1
    return kept, towns


def payload_errors(path: Path, kind: str, state_fips: str) -> list[str]:
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return [f"unreadable json: {type(e).__name__}"]
    if not isinstance(body, dict) or not isinstance((body.get("data") or {}).get("counties"), list):
        return ["schema drift: no data.counties array"]
    rows, towns = _county_rows(body, state_fips)
    if not rows and not towns:
        return [f"no county rows for state {state_fips}"]
    if not rows:
        return []  # New England: town rows only
    if kind == "hud_fmr_statedata":
        ok = sum(all(_num(r.get(k)) is not None for k in BEDROOMS) for _, r in rows)
    else:
        ok = sum(_num(r.get("median_income")) is not None and _il_value(r, "very_low", "il50") is not None for _, r in rows)
    if ok < MIN_PARSED_SHARE * len(rows):
        return [f"schema drift: {ok} of {len(rows)} county rows have the expected fields"]
    return []


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    """One release per (kind, fiscal year) over all states, so a year is one common release for rankings."""
    import hashlib

    from pipelines.geography.keys import STATE_FIPS
    summary = {"releases": 0, "rows": 0, "counties": 0, "subcounty_rows": 0}
    groups: dict[tuple[str, int], list[ReleaseManifest]] = {}
    for m in manifests:
        if m.source_id == "hud_fmr_il":
            groups.setdefault((str(m.attributes["kind"]), int(m.attributes["year"])), []).append(m)
    for (kind, y), ms in sorted(groups.items()):
        ms = sorted(ms, key=lambda m: m.release_id)
        tag = hashlib.sha256("".join(m.sha256 for m in ms).encode()).hexdigest()[:12]
        fmr = kind == "hud_fmr_statedata"
        prov = Provenance.of(ms, f"hud_{'fmr' if fmr else 'il'}_{y}_{tag}", "hud_fmr" if fmr else "hud_income_limits",
                             ["hud_fiscal_year"] + (["program_benchmark_not_market_rent"] if fmr else []))
        per = dict(period_start=date(y - 1, 10, 1), period_end=date(y, 9, 30), period_label=f"FY{y}")
        summary["releases"] += 1

        def add(county, metric, v, unit, category="", prov=prov, per=per):
            w.add(prov, geo_type="county", geo_id=county, geo_vintage="census", metric_code=metric, value=v, unit=unit,
                  observation_type="observed", category=category, missing_reason=None if v is not None else "not_published", **per)
            summary["rows"] += 1
        for m in ms:
            rows, towns = _county_rows(json.loads((data_dir / m.artifact_path).read_text()), STATE_FIPS[str(m.attributes["state"])])
            summary["subcounty_rows"] += towns
            summary["counties"] += len(rows)
            for county, r in rows:
                if fmr:
                    for field, cat in BEDROOMS.items():
                        add(county, "hud_fair_market_rent", _num(r.get(field)), "USD_per_month", cat)
                else:
                    add(county, "hud_median_family_income", _num(r.get("median_income")), "USD")
                    for group, (prefix, cat) in IL_GROUPS.items():
                        add(county, "hud_income_limit_4person", _il_value(r, group, prefix), "USD", cat)
    return summary
