"""Census Population Estimates Program (PEP) county totals, one release per vintage.

Each vintage revises earlier years, so every value keeps its vintage (release_id co_est<V>) and the vintage's
availability; forecasts select the vintage available at their origin. Components cover July 1 (Y-1) to June 30 Y;
the first year of a decade's vintages starts at the April 1 estimates base and is flagged partial_period.
"""
import csv
from datetime import date
from pathlib import Path

from backend.app.analytics import stats
from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.geography.keys import county_geoid, normalize_geoid

COMPONENTS = {"INTERNATIONALMIG": "pep_international_migration", "DOMESTICMIG": "pep_domestic_migration",
              "NETMIG": "pep_net_migration", "NATURALCHG": "pep_natural_change", "NATURALINC": "pep_natural_change"}


def read_vintage(path: Path, vintage: int) -> dict[tuple[str, str], dict]:
    """(geo_type, GEOID) -> {'name', 'pop': {year: v}, components: {metric: {year: v}}}."""
    out = {}
    with open(path, encoding="latin-1", newline="") as f:
        r = csv.DictReader(f)
        r.fieldnames = [h.strip().upper() for h in r.fieldnames]
        years = sorted(int(h[-4:]) for h in r.fieldnames if h.startswith("POPESTIMATE") and h[-4:].isdigit())
        if not years or years[-1] != vintage:
            raise ValueError(f"{path.name}: POPESTIMATE years {years} do not end at vintage {vintage}")
        for row in r:
            lvl = row["SUMLEV"].strip()
            if lvl == "040":
                key = ("state", normalize_geoid("state", row["STATE"]))
            elif lvl == "050":
                key = ("county", county_geoid(row["STATE"], row["COUNTY"]))
            else:
                continue
            if key in out:
                raise ValueError(f"{path.name}: duplicate {key}")
            rec = {"name": (row["CTYNAME"] if lvl == "050" else row["STNAME"]).strip(), "pop": {}, "comp": {}}
            for y in years:
                v = row.get(f"POPESTIMATE{y}", "").strip()
                rec["pop"][y] = float(v) if v else None
                for col, metric in COMPONENTS.items():
                    if f"{col}{y}" in row:
                        cv = row[f"{col}{y}"].strip()
                        rec["comp"].setdefault(metric, {})[y] = float(cv) if cv else None
            out[key] = rec
    return out


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, names: dict,
              metros: dict[str, set[str]]) -> dict:
    summary: dict = {}
    published_cbsa: dict[str, dict[int, float]] = {}
    for m in manifests:
        if m.attributes.get("kind") == "pep_cbsa":
            with open(data_dir / m.artifact_path, encoding="latin-1", newline="") as f:
                for row in csv.DictReader(f):
                    if row["LSAD"].strip() == "Metropolitan Statistical Area":
                        published_cbsa[row["CBSA"].strip()] = {int(k[-4:]): float(v) for k, v in row.items() if k.startswith("POPESTIMATE") and v}
    for m in sorted((m for m in manifests if m.attributes.get("kind") == "pep_county"), key=lambda m: m.attributes["vintage"]):
        v = int(m.attributes["vintage"])
        data = read_vintage(data_dir / m.artifact_path, v)
        prov = Provenance.of([m], f"pep_v{v}", "pep", [f"vintage_{v}"])
        n0 = w.rows
        first_year = min(next(iter(data.values()))["pop"])
        states = {k: d for k, d in data.items() if k[0] == "state"}
        nation = {"name": "United States", "pop": {}, "comp": {}}
        if len(states) == 51:
            for y in next(iter(states.values()))["pop"]:
                vals = [d["pop"][y] for d in states.values()]
                nation["pop"][y] = None if None in vals else sum(vals)
            for metric in {mm for d in states.values() for mm in d["comp"]}:
                for y in next(iter(states.values()))["comp"].get(metric, {}):
                    vals = [d["comp"].get(metric, {}).get(y) for d in states.values()]
                    nation["comp"].setdefault(metric, {})[y] = None if None in vals else sum(vals)
            data[("nation", "1")] = nation
        counties = {k[1]: d for k, d in data.items() if k[0] == "county"}
        recon = {"checked": 0, "matched": 0}
        for cbsa, members in metros.items():
            if all(c in counties for c in members):
                rec = {"name": None, "pop": {}, "comp": {}}
                for y in counties[next(iter(members))]["pop"]:
                    vals = [counties[c]["pop"][y] for c in members]
                    rec["pop"][y] = None if None in vals else sum(vals)
                for metric in counties[next(iter(members))]["comp"]:
                    for y in counties[next(iter(members))]["comp"][metric]:
                        vals = [counties[c]["comp"].get(metric, {}).get(y) for c in members]
                        rec["comp"].setdefault(metric, {})[y] = None if None in vals else sum(vals)
                data[("metro", cbsa)] = rec
                if v == 2025 and cbsa in published_cbsa:
                    recon["checked"] += 1
                    recon["matched"] += all(published_cbsa[cbsa].get(y) == rec["pop"][y] for y in rec["pop"])
        for (gt, gid), d in data.items():
            gv = "cbsa2023" if gt == "metro" else "census"
            if d["name"]:
                names.setdefault((gt, gid, gv), d["name"])
            derived = ["derived_from_members"] if gt in ("nation", "metro") else []
            years = sorted(d["pop"])
            for y in years:
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code="pep_population", period_start=date(y, 7, 1),
                      period_end=date(y, 7, 1), period_label=f"{y}-07-01", value=d["pop"][y], unit="persons",
                      observation_type="observed" if not derived else "derived", flags=derived,
                      missing_reason=None if d["pop"][y] is not None else "not_published")
                if y - 1 in d["pop"]:
                    g = stats.growth_rate(d["pop"][y], d["pop"][y - 1])
                    w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code="pep_population_growth_rate",
                          period_start=date(y - 1, 7, 1), period_end=date(y, 7, 1), period_label=f"{y - 1}->{y}", value=g,
                          unit="percent", observation_type="derived", flags=derived,
                          missing_reason=None if g is not None else "not_computable")
            for metric, series in d["comp"].items():
                for y, val in series.items():
                    partial = y == first_year
                    w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code=metric,
                          period_start=date(y, 4, 1) if partial else date(y - 1, 7, 1), period_end=date(y, 6, 30),
                          period_label=f"{y - 1}-07-01..{y}-06-30" if not partial else f"{y}-04-01..{y}-06-30",
                          value=val, unit="persons", observation_type="observed" if not derived else "derived",
                          flags=derived + (["partial_period"] if partial else []),
                          missing_reason=None if val is not None else "not_published")
        summary[f"v{v}"] = {"rows": w.rows - n0, "counties": len(counties), "states": len(states),
                            "metros_derived": sum(1 for k in data if k[0] == "metro"), "cbsa_reconciliation": recon if v == 2025 else None}
    return summary
