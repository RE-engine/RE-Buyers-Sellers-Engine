"""IRS SOI county and state migration transform (quality.yaml irs_soi_migration rules).

Summary rows used (code pair in the non-focal endpoint columns):
  96/000 total US and foreign, 97/000 total US (domestic), 98/000 total foreign; focal = focal is non-migrants.
-1 in all three measures marks suppression. An absent summary row is null (not_published), never zero.

Metro aggregation (2023 OMB delineation, complete members only):
  net = sum of member county nets is exact: an intra-metro move adds the same individuals to one member's inflow
  and another member's outflow, so it cancels in the sum whatever the disclosure of the pair.
  year-two matched base = sum of member bases (metrics.yaml geography_rule). Foreign flows are external by
  definition, so foreign gross flows also sum exactly. Gross domestic and total flows are null (unaggregatable)
  because intra-metro pairs can be suppressed or pooled.
"""
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from backend.app.analytics import stats
from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.geography.keys import county_geoid, normalize_geoid

MEASURES = ("n1", "n2", "agi")


@dataclass
class Flow:
    n1: float | None
    n2: float | None
    agi: float | None
    suppressed: bool = False


def _num(s: str) -> float | None:
    s = s.strip()
    return float(s) if s not in ("", "d", "NA") else None


def _row_flow(r: dict) -> Flow:
    vals = [_num(r[k]) for k in MEASURES]
    if all(v == -1 for v in vals):
        return Flow(None, None, None, True)
    # An isolated AGI of -1 is a legitimate signed value only in context; counts of -1 are suppression markers.
    n1, n2, agi = vals
    return Flow(None if n1 == -1 else n1, None if n2 == -1 else n2, agi, n1 == -1 or n2 == -1)


def read_summary(path: Path, direction: str, level: str) -> dict[str, dict[str, Flow]]:
    """focal GEOID -> {'total'|'domestic'|'foreign'|'nonmigrant': Flow}."""
    focal_side, other_side = ("y2", "y1") if direction == "inflow" else ("y1", "y2")
    out: dict[str, dict[str, Flow]] = {}
    with open(path, encoding="cp1252", newline="") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
        for r in reader:
            if level == "county":
                focal = county_geoid(r[f"{focal_side}_statefips"], r[f"{focal_side}_countyfips"])
                other_st, other_co = r[f"{other_side}_statefips"].strip(), r[f"{other_side}_countyfips"].strip()
                other = county_geoid(other_st, other_co) if other_st.isdigit() and other_co.isdigit() else None
                code = (int(other_st), int(other_co)) if other_st.isdigit() and other_co.isdigit() else None
                kind = {(96, 0): "total", (97, 0): "domestic", (98, 0): "foreign"}.get(code)
                if kind is None and other == focal:
                    kind = "nonmigrant"
            else:
                focal = normalize_geoid("state", r[f"{focal_side}_statefips"])
                other = r[f"{other_side}_statefips"].strip().zfill(2)
                label = r.get(f"{other_side}_state_name", "")
                # State files reuse code 97 for "Total Migration-Same State" (intra-state county moves); skip it.
                kind = None if "Same State" in label else {"96": "total", "97": "domestic", "98": "foreign"}.get(other)
                if kind is None and other == focal:
                    kind = "nonmigrant"
            if kind is None or int(focal[:2]) > 56:  # skip summary focal rows (e.g. state 96-98 lines) and PR
                continue
            bucket = out.setdefault(focal, {})
            if kind in bucket:
                raise ValueError(f"{path.name}: duplicate {kind} row for {focal}")
            bucket[kind] = _row_flow(r)
    return out


def county_metrics(inflow: dict[str, Flow], outflow: dict[str, Flow]) -> dict[str, tuple[float | None, str | None, list[str]]]:
    """metric -> (value, missing_reason, flags) for one focal geography."""
    res: dict[str, tuple[float | None, str | None, list[str]]] = {}

    def put(metric, flow: Flow | None, field):
        if flow is None:
            res[metric] = (None, "not_published", [])
        elif getattr(flow, field) is None:
            res[metric] = (None, "suppressed_by_source" if flow.suppressed else "not_published", [])
        else:
            res[metric] = (getattr(flow, field), None, [])

    for d, src in (("inflow", inflow), ("outflow", outflow)):
        put(f"irs_{d}_returns", src.get("total"), "n1")
        put(f"irs_{d}_individuals", src.get("total"), "n2")
        put(f"irs_{d}_agi", src.get("total"), "agi")
        put(f"irs_domestic_{d}_individuals", src.get("domestic"), "n2")
        put(f"irs_foreign_{d}_individuals", src.get("foreign"), "n2")
    put("irs_nonmigrant_individuals", inflow.get("nonmigrant"), "n2")

    def diff(metric, a, b, flags=()):
        va, vb = res[a], res[b]
        if va[0] is None or vb[0] is None:
            res[metric] = (None, va[1] or vb[1], [])
        else:
            res[metric] = (va[0] - vb[0], None, list(flags))

    diff("irs_net_migration_individuals", "irs_inflow_individuals", "irs_outflow_individuals")
    diff("irs_net_domestic_migration_individuals", "irs_domestic_inflow_individuals", "irs_domestic_outflow_individuals")
    diff("irs_net_international_migration_individuals", "irs_foreign_inflow_individuals", "irs_foreign_outflow_individuals")
    tin, nm = res["irs_inflow_individuals"], res["irs_nonmigrant_individuals"]
    res["irs_year2_matched_individuals"] = (None, tin[1] or nm[1], []) if tin[0] is None or nm[0] is None else (tin[0] + nm[0], None, [])
    net, base = res["irs_net_migration_individuals"], res["irs_year2_matched_individuals"]
    if net[0] is None or base[0] is None:
        res["irs_net_migration_rate_filer"] = (None, net[1] or base[1], [])
    elif base[0] == 0:
        res["irs_net_migration_rate_filer"] = (None, "zero_denominator", [])
    else:
        res["irs_net_migration_rate_filer"] = (stats.share(net[0], base[0]), None, ["filer_universe"])
    return res


DERIVED = {"irs_net_migration_individuals", "irs_net_domestic_migration_individuals", "irs_net_international_migration_individuals",
           "irs_year2_matched_individuals", "irs_net_migration_rate_filer"}

def _unit(metric: str) -> str:
    if metric.endswith("_returns"):
        return "returns"
    if metric.endswith("_agi"):
        return "thousand USD"
    if metric.endswith("_rate_filer"):
        return "percent"
    return "individuals"


def metro_metrics(county_res: dict[str, dict], members: set[str]) -> dict[str, tuple[float | None, str | None, list[str]]]:
    out: dict[str, tuple[float | None, str | None, list[str]]] = {}
    missing = [c for c in members if c not in county_res]
    for metric in ("irs_net_migration_individuals", "irs_year2_matched_individuals", "irs_foreign_inflow_individuals",
                   "irs_foreign_outflow_individuals", "irs_net_international_migration_individuals"):
        if missing:
            out[metric] = (None, "incomplete_members", [f"missing_members:{len(missing)}"])
            continue
        vals = [county_res[c][metric] for c in members]
        bad = [v for v in vals if v[0] is None]
        out[metric] = (None, bad[0][1] or "incomplete_members", [f"null_members:{len(bad)}"]) if bad else \
            (sum(v[0] for v in vals), None, ["derived_from_members"] + (["intra_metro_flows_cancel"] if metric == "irs_net_migration_individuals" else []))
    net, base = out["irs_net_migration_individuals"], out["irs_year2_matched_individuals"]
    if net[0] is None or base[0] is None:
        out["irs_net_migration_rate_filer"] = (None, net[1] or base[1], [])
    else:
        out["irs_net_migration_rate_filer"] = (stats.share(net[0], base[0]), None, ["filer_universe", "derived_from_members"]) if base[0] else (None, "zero_denominator", [])
    for metric in ("irs_inflow_individuals", "irs_outflow_individuals", "irs_inflow_returns", "irs_outflow_returns",
                   "irs_domestic_inflow_individuals", "irs_domestic_outflow_individuals", "irs_net_domestic_migration_individuals"):
        out.setdefault(metric, (None, "unaggregatable", ["intra_metro_pairs_unresolved"]))
    return out


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    by_rel: dict[str, dict[str, ReleaseManifest]] = {}
    for m in manifests:
        k = m.attributes.get("kind", "")
        if m.source_id == "irs_soi_migration" and k.startswith("irs_"):
            by_rel.setdefault(m.attributes["release"], {})[k] = m
    summary = {}
    for rel, files in sorted(by_rel.items()):
        y1, y2 = 2000 + int(rel[:2]), 2000 + int(rel[2:])
        start, end, label = date(y1, 1, 1), date(y2, 12, 31), f"{y1}-{y2}"
        n0 = w.rows
        results: dict[tuple[str, str], dict] = {}
        for level in ("county", "state"):
            fin, fout = files.get(f"irs_{level}inflow"), files.get(f"irs_{level}outflow")
            if not fin or not fout:
                continue
            inflow = read_summary(data_dir / fin.artifact_path, "inflow", level)
            outflow = read_summary(data_dir / fout.artifact_path, "outflow", level)
            prov = Provenance.of([fin, fout], f"irs_{rel}_{level}", "irs_soi", ["filing_year_pair"])
            res = {g: county_metrics(inflow.get(g, {}), outflow.get(g, {})) for g in sorted(set(inflow) | set(outflow))}
            for g, metrics in res.items():
                for metric, (v, reason, flags) in metrics.items():
                    w.add(prov, geo_type=level, geo_id=g, geo_vintage="census", metric_code=metric, period_start=start,
                          period_end=end, period_label=label, value=v, unit=_unit(metric), observation_type="derived" if metric in DERIVED else "observed",
                          missing_reason=reason, flags=flags)
            results[(level, "prov")] = prov
            results[level] = res
        if "county" in results and metros:
            prov = results[("county", "prov")]
            for cbsa, members in sorted(metros.items()):
                for metric, (v, reason, flags) in metro_metrics(results["county"], members).items():
                    w.add(prov, geo_type="metro", geo_id=cbsa, geo_vintage="cbsa2023", metric_code=metric, period_start=start,
                          period_end=end, period_label=label, value=v, unit=_unit(metric), observation_type="derived",
                          missing_reason=reason, flags=flags + ["delineation_2023_applied"])
        if "state" in results:
            prov = results[("state", "prov")]
            states = results["state"]
            for metric in ("irs_foreign_inflow_individuals", "irs_foreign_outflow_individuals", "irs_net_international_migration_individuals"):
                vals = [states[s][metric] for s in states]
                bad = [v for v in vals if v[0] is None]
                w.add(prov, geo_type="nation", geo_id="1", geo_vintage="census", metric_code=metric, period_start=start,
                      period_end=end, period_label=label, value=None if bad or len(states) < 51 else sum(v[0] for v in vals),
                      unit="individuals", observation_type="derived",
                      missing_reason=("incomplete_members" if bad or len(states) < 51 else None),
                      flags=["derived_from_members", "foreign_flows_only"])
        summary[rel] = {"rows": w.rows - n0, "counties": len(results.get("county", {})), "states": len(results.get("state", {}))}
    return summary
