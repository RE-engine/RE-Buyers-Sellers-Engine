"""Market reports (Task 10): one geography's evidence as JSON or a self-contained, printable HTML page.

Everything in a report comes from the same queries the API serves, with each value's release, period, margin of error
and source. The narrative is deterministic template text: the same snapshot, geography and as_of always render the
same bytes. No generation timestamp is embedded, so a report is reproducible from its snapshot id.
"""
from html import escape

from backend.app.analytics.signals import market_signals
from backend.app.api.forecasts import geography_forecasts
from backend.app.api.segments import geography_segment
from backend.app.api.v1 import ApiError, geography, profile
from backend.app.services.store import ATTRIBUTION

REPORT_VERSION = "1"
# (metric, category). ACS values use one product for the whole report: 1-year where published, else 5-year.
KEY = [("pep_population", ""), ("acs_households", ""), ("acs_homeownership_rate", ""), ("acs_median_home_value", ""),
       ("acs_median_household_income", ""), ("acs_price_to_income", ""), ("acs_vacancy_rate", ""),
       ("acs_owner_cost_burden_share", ""), ("acs_renter_cost_burden_share", ""), ("acs_moved_past_year_rate", ""),
       ("acs_moved_from_different_state_rate", ""), ("irs_net_migration_rate_filer", ""), ("hmda_purchase_originations", ""),
       ("hmda_median_loan_amount", ""), ("fhfa_hpi_po_sa", "quarterly"), ("bls_unemployment_rate", "monthly"),
       ("bls_unemployment_rate", "")]
LIMITATIONS = [
    "Aggregate public statistics for research. Not for targeting individuals, lending eligibility, underwriting or appraisal.",
    "Survey estimates (ACS) carry 90% margins of error; differences inside them may be sampling noise.",
    "Missing values are shown as unavailable with a reason, never as zero.",
    "Forecasts are experimental statistical extrapolations without owner approval, not predictions of any property's value.",
    "Segments and peers are descriptive similarity on housing measures, not ratings.",
]


def fmt(v, unit: str | None) -> str:
    if v is None:
        return "Unavailable"
    if unit == "percent":
        return f"{v:,.1f}%"
    if unit == "proportion":
        return f"{v * 100:,.1f}%"
    if unit in ("USD", "dollars"):
        return f"${v:,.0f}"
    if unit == "thousand USD":
        return f"${v * 1000:,.0f}"
    if unit in ("ratio", "index"):
        return f"{v:,.2f}" if unit == "ratio" else f"{v:,.1f}"
    return f"{v:,.0f}" if float(v).is_integer() or abs(v) >= 100 else f"{v:,.2f}"


def _cv(o: dict) -> float | None:
    return o["moe"] / 1.645 / abs(o["value"]) * 100 if o.get("moe") is not None and o.get("value") else None


def _grade(cv: float | None) -> str | None:
    return None if cv is None else "reliable" if cv <= 15 else "use caution" if cv <= 30 else "unreliable"


def build(snap, geo_type: str, geo_id: str, as_of, names: dict[str, str]) -> dict:
    """Collect the report's evidence. Raises ApiError (404) when the geography has no observations."""
    detail = geography(snap, geo_type, geo_id).data
    prof = profile(snap, geo_type, geo_id, as_of, None)
    obs = [o for group in prof.data.values() for o in group]
    acs = "acs1" if any(o["product"] == "acs1" for o in obs) else "acs5"
    key = []
    for code, cat in KEY:
        o = next((o for o in obs if o["metric_code"] == code and o["category"] == cat and (o["source_id"] != "acs" or o["product"] == acs)), None)
        if o:
            cv = _cv(o)
            key.append({"metric_code": code, "name": names.get(code, code) + (" (latest month)" if cat == "monthly" else
                                                                             " (annual average)" if code.startswith("bls_") else ""),
                        "category": cat, "value": o["value"], "moe": o["moe"], "unit": o["unit"], "period_label": o["period_label"],
                        "release_id": o["release_id"], "product": o["product"], "source_id": o["source_id"],
                        "available_from": o["available_from"], "missing_reason": o["missing_reason"], "cv": cv,
                        "reliability": _grade(cv), "quality_flags": o["quality_flags"]})
    sig = market_signals(snap.cursor(), geo_type, geo_id, as_of)
    units = {o["metric_code"]: o["unit"] for o in obs}
    changes = [{"metric_code": s["metric_code"], "name": names.get(s["metric_code"], s["metric_code"]), "product": s["product"],
                "unit": units.get(s["metric_code"]),
                "from": s["previous"]["period_label"], "to": s["latest"]["period_label"], "previous": s["previous"]["value"],
                "latest": s["latest"]["value"], "change": s["change"], "significant_90": s["significant_90"],
                "direction": s["direction"]} for s in sig.get("acs_changes") or [] if s.get("latest") and s.get("previous")]
    forecasts, forecast_note = [], None
    try:
        forecasts = [{k: f[k] for k in ("target", "metric_code", "horizon", "horizon_unit", "months_ahead", "target_period", "model",
                                        "point", "lower", "upper", "interval_level", "validation_status", "status_meaning")}
                     for f in geography_forecasts(snap, geo_type, geo_id, None, "published", as_of).data]
    except ApiError as e:
        forecast_note = ("Omitted: " + e.message + ".") if e.code == "forecasts_postdate_as_of" else "No forecasts for this geography in this snapshot."
    segment = None
    if geo_type in ("county", "metro"):
        try:
            s = geography_segment(snap, geo_type, geo_id, as_of, 5, False).data
            segment = {"segment": s["segment"], "description": s["segment_summary"]["description"], "fitted": s["fitted"],
                       "release_id": s["release_id"], "peers": [{"name": p["name"] or p["geo_id"], "geo_id": p["geo_id"],
                                                                "distance": p["distance"], "robustness": p.get("robustness")}
                                                               for p in s["peers"]],
                       "peer_robustness": s.get("peer_robustness")}
        except ApiError:
            segment = None
    sources = sorted({k["source_id"] for k in key} | ({"acs"} if changes or segment else set()))
    return {"report_version": REPORT_VERSION, "snapshot_id": snap.snapshot_id, "as_of": str(as_of) if as_of else None,
            "geography": {"geo_type": geo_type, "geo_id": geo_id, "name": detail["vintages"][0]["name"] if detail.get("vintages") else geo_id},
            "acs_product": acs, "key_measures": key, "narrative": narrative(key, changes), "acs_changes": changes,
            "forecasts": forecasts, "forecast_note": forecast_note, "segment": segment,
            "attribution": [ATTRIBUTION[s] for s in sources if s in ATTRIBUTION], "limitations": LIMITATIONS}


def narrative(key: list[dict], changes: list[dict]) -> list[str]:
    """Deterministic sentences from the key measures; only values that exist are mentioned."""
    k = {(m["metric_code"], m["category"]): m for m in key}
    out = []

    def val(code, cat=""):
        m = k.get((code, cat))
        if not m or m["value"] is None:
            return None
        moe = f" (±{fmt(m['moe'], m['unit'])})" if m["moe"] is not None else ""
        return f"{fmt(m['value'], m['unit'])}{moe}"

    if (p := val("pep_population")):
        out.append(f"The Census Bureau estimated the population at {p} for {k[('pep_population', '')]['period_label']} "
                   f"({k[('pep_population', '')]['release_id']}).")
    if (h := val("acs_homeownership_rate")):
        out.append(f"{h} of occupied homes were owner-occupied (ACS {k[('acs_homeownership_rate', '')]['period_label']}).")
    if (v := val("acs_median_home_value")) and (i := val("acs_median_household_income")):
        ratio = k.get(("acs_price_to_income", ""))
        tail = f", a value-to-income ratio of {fmt(ratio['value'], 'ratio')}" if ratio and ratio["value"] is not None else ""
        out.append(f"Owners estimated the median home value at {v}; the median household income was {i}{tail}.")
    if (u := val("bls_unemployment_rate", "monthly")):
        out.append(f"The unemployment rate was {u} in {k[('bls_unemployment_rate', 'monthly')]['period_label']} "
                   f"(BLS, not seasonally adjusted{', preliminary' if 'preliminary' in (k[('bls_unemployment_rate', 'monthly')]['quality_flags'] or []) else ''}).")
    sig = [c for c in changes if c["significant_90"]]
    if sig:
        out.append("Statistically significant changes at 90% confidence: " + "; ".join(
            f"{c['name']} {'rose' if c['change'] > 0 else 'fell'} from {fmt(c['previous'], c['unit'])} ({c['from']}) "
            f"to {fmt(c['latest'], c['unit'])} ({c['to']})" for c in sig) + ".")
    elif changes:
        out.append("No tested ACS measure changed by more than its margins of error between the two latest comparable releases.")
    return out


CSS = """body{font:14px/1.45 system-ui,sans-serif;color:#1a1a1a;max-width:960px;margin:24px auto;padding:0 16px}
h1{font-size:22px;margin:0}h2{font-size:16px;margin:24px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}
.meta{color:#555;font-size:12px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #e5e5e5;padding:4px 6px;text-align:left;vertical-align:top}td.n{text-align:right;font-variant-numeric:tabular-nums}
.warn{background:#fff7e0;border:1px solid #e8c770;padding:8px;border-radius:4px}small{color:#555}
@media print{body{margin:0}a{color:inherit;text-decoration:none}}"""


def to_html(r: dict) -> str:
    e = lambda x: escape("" if x is None else str(x))  # noqa: E731
    g = r["geography"]
    rows = "".join(
        f"<tr><th scope='row'>{e(m['name'])}</th><td class='n'>{e(fmt(m['value'], m['unit']))}</td>"
        f"<td class='n'>{e('±' + fmt(m['moe'], m['unit']) if m['moe'] is not None else '—')}</td><td>{e(m['reliability'] or '—')}</td>"
        f"<td>{e(m['period_label'])}</td><td><code>{e(m['release_id'])}</code></td>"
        f"<td>{e(m['missing_reason'] or '')}</td></tr>" for m in r["key_measures"])
    changes = "".join(
        f"<tr><th scope='row'>{e(c['name'])}</th><td>{e(c['from'])} → {e(c['to'])}</td><td class='n'>{e(fmt(c['previous'], c['unit']))} → {e(fmt(c['latest'], c['unit']))}</td>"
        f"<td>{'significant' if c['significant_90'] else 'not significant' if c['significant_90'] is False else 'not testable'}</td></tr>"
        for c in r["acs_changes"])
    fc = "".join(
        f"<tr><td>{e(f['target'])}</td><td class='n'>{e(f['horizon'])} {e(f['horizon_unit'])} ({e(f['months_ahead'])} mo)</td>"
        f"<td class='n'>{e(fmt(f['point'], 'proportion'))}</td><td class='n'>{e(fmt(f['lower'], 'proportion'))} to {e(fmt(f['upper'], 'proportion'))}</td>"
        f"<td>{e(f['validation_status'])}</td></tr>" for f in r["forecasts"])
    seg = r["segment"]
    seg_html = (f"<p>Segment {e(seg['segment'])}: {e(seg['description'])} (ACS <code>{e(seg['release_id'])}</code>"
                f"{'' if seg['fitted'] else '; assigned, less reliable estimates'}). Most similar: "
                + ", ".join(f"{e(p['name'])} ({p['distance']:.2f}" + (f"; stays similar in {p['robustness']:.0%} of redraws" if p.get("robustness") is not None else "") + ")"
                            for p in seg["peers"]) + ".</p>"
                + (f"<p>Robustness to survey error: a listed market stayed among the most similar {seg['peer_robustness']['mean']:.0%} of the time across "
                   f"{e(seg['peer_robustness']['draws'])} redraws within the ACS margins of error"
                   + (" &mdash; most of this list could change with survey noise alone." if seg["peer_robustness"]["mean"] < 0.5 else ".") + "</p>"
                   if seg.get("peer_robustness") else "")) if seg else "<p>No segment.</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market report: {e(g['name'])}</title><style>{CSS}</style></head><body>
<header><p class="meta">Market report · {e(g['geo_type'])} {e(g['geo_id'])} · snapshot <code>{e(r['snapshot_id'])}</code>
{' · data available as of ' + e(r['as_of']) if r['as_of'] else ''} · report v{e(r['report_version'])}</p><h1>{e(g['name'])}</h1></header>
<main>
<h2>Summary</h2>{''.join(f'<p>{e(s)}</p>' for s in r['narrative']) or '<p>No summary measures available.</p>'}
<h2>Key measures</h2><table><thead><tr><th scope="col">Measure</th><th scope="col">Value</th><th scope="col">MOE (90%)</th>
<th scope="col">Reliability</th><th scope="col">Period</th><th scope="col">Release</th><th scope="col">Missing reason</th></tr></thead><tbody>{rows}</tbody></table>
<p><small>ACS values use the {e(r['acs_product'])} product throughout. Reliability grades the coefficient of variation: 15% or less reliable, up to 30% use caution, above 30% unreliable.</small></p>
<h2>Change between the latest comparable ACS releases</h2>{'<table><thead><tr><th scope="col">Measure</th><th scope="col">Periods</th><th scope="col">Values</th><th scope="col">At 90%</th></tr></thead><tbody>' + changes + '</tbody></table>' if changes else '<p>No comparable releases.</p>'}
<h2>Forecasts (experimental)</h2><p class="warn">Experimental statistical extrapolations without owner approval; not appraisals or advice. Property-value horizons stay under 12 months.</p>
{'<table><thead><tr><th scope="col">Target</th><th scope="col">Horizon</th><th scope="col">Point</th><th scope="col">80% interval</th><th scope="col">Status</th></tr></thead><tbody>' + fc + '</tbody></table>' if fc else '<p>' + e(r['forecast_note']) + '</p>'}
<h2>Segment and peers</h2>{seg_html}
<h2>Sources</h2><ul>{''.join(f'<li>{e(a)}</li>' for a in r['attribution'])}</ul>
<h2>Limitations</h2><ul>{''.join(f'<li>{e(x)}</li>' for x in r['limitations'])}</ul>
</main></body></html>
"""
