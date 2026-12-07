"""FHFA House Price Index master file.

FHFA re-estimates the full history with each release, so every value carries the vintage availability
(`available_from`, strict) and, separately, when the period was first published (`first_available_from` =
period end + release lag). Backtests that use first-publication timing still see revised values; they are
flagged `revised_vintage_values`.
"""
import calendar
import csv
from datetime import date, timedelta
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.geography.keys import STATE_FIPS

SERIES = {  # (hpi_type, hpi_flavor, frequency) -> (metric, column)
    ("traditional", "purchase-only", "quarterly"): ("fhfa_hpi_po_sa", "index_sa"),
    ("traditional", "purchase-only", "monthly"): ("fhfa_hpi_po_sa", "index_sa"),
    ("traditional", "all-transactions", "quarterly"): ("fhfa_hpi_at_nsa", "index_nsa"),
}
CENSUS_DIVISIONS = {"DV_NE": "1", "DV_MA": "2", "DV_ENC": "3", "DV_WNC": "4", "DV_SA": "5", "DV_ESC": "6", "DV_WSC": "7",
                    "DV_MT": "8", "DV_PAC": "9"}

def _period(freq: str, yr: int, p: int) -> tuple[date, date, str]:
    if freq == "quarterly":
        m0 = 3 * (p - 1) + 1
        end_m = m0 + 2
        return date(yr, m0, 1), date(yr, end_m, calendar.monthrange(yr, end_m)[1]), f"{yr}Q{p}"
    return date(yr, p, 1), date(yr, p, calendar.monthrange(yr, p)[1]), f"{yr}-{p:02d}"


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, names: dict,
              cbsa_titles: dict[str, str], divisions: dict[str, str] | None = None, collect: dict | None = None) -> dict:
    """divisions: 2023 metropolitan division code -> title. Series of those divisions (FHFA title "<title> (MSAD)")
    are written as geo type `metro_division` (transform version 10) and also go into `collect` for `divisions.derive`,
    which builds the parent metro after the load:
    collect["series"][(metric, frequency)][division][(year, period)] = index, collect["periods"][(year, period,
    frequency)] = (start, end, label) and collect["lag"]."""
    ms = [m for m in manifests if m.attributes.get("kind") == "fhfa_master"]
    if not ms:
        return {}
    m = ms[0]
    lag = timedelta(days=int(m.attributes["release_lag_days"]))
    prov = Provenance.of([m], "fhfa_hpi_master", "fhfa_hpi", ["revised_each_release"])
    excluded: dict[str, int] = {}
    divisions_written: dict[str, int] = {}
    seen = set()
    n0 = w.rows
    with open(data_dir / m.artifact_path, encoding="latin-1", newline="") as f:
        for r in csv.DictReader(f):
            key = (r["hpi_type"], r["hpi_flavor"], r["frequency"])
            if key not in SERIES:
                continue
            metric, col = SERIES[key]
            level, pid, name = r["level"], r["place_id"].strip(), r["place_name"].strip()
            if level == "USA or Census Division":
                if pid == "USA":
                    gt, gid, gv = "nation", "1", "census"
                elif pid in CENSUS_DIVISIONS:  # transform version 10: geo type census_division
                    gt, gid, gv = "census_division", CENSUS_DIVISIONS[pid], "census"
                else:
                    excluded["census_division_unmapped"] = excluded.get("census_division_unmapped", 0) + 1
                    continue
            elif level == "State":
                if pid not in STATE_FIPS:
                    excluded["state_unmapped"] = excluded.get("state_unmapped", 0) + 1
                    continue
                gt, gid, gv = "state", STATE_FIPS[pid], "census"
            elif level == "MSA":
                # Only codes whose FHFA title matches the 2023 OMB title are treated as 2023 CBSAs; metropolitan
                # divisions and renamed or redefined areas are excluded rather than mapped by code alone.
                if cbsa_titles.get(pid) != name:
                    if collect is not None and divisions and name == f"{divisions.get(pid)} (MSAD)":
                        yr, p = int(r["yr"]), int(r["period"])
                        raw = r[col].strip()
                        collect.setdefault("series", {}).setdefault((metric, r["frequency"]), {}).setdefault(pid, {})[(yr, p)] = \
                            float(raw) if raw else None
                        collect.setdefault("periods", {})[(yr, p, r["frequency"])] = _period(r["frequency"], yr, p)
                        divisions_written[pid] = divisions_written.get(pid, 0) + 1
                        gt, gid, gv = "metro_division", pid, "cbsa2023"
                    else:
                        excluded["msa_not_2023_cbsa"] = excluded.get("msa_not_2023_cbsa", 0) + 1
                        continue
                else:
                    gt, gid, gv = "metro", pid, "cbsa2023"
            else:
                continue
            yr, p = int(r["yr"]), int(r["period"])
            start, end, label = _period(r["frequency"], yr, p)
            raw = r[col].strip()
            k = (gt, gid, metric, r["frequency"], label)
            if k in seen:
                raise ValueError(f"duplicate FHFA row {k}")
            seen.add(k)
            names.setdefault((gt, gid, gv), name)
            if collect is not None and gt == "metro":
                collect.setdefault("published", set()).add((gid, metric, r["frequency"]))
            w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code=metric, category=r["frequency"],
                  period_start=start, period_end=end, period_label=label, value=float(raw) if raw else None,
                  unit="index", observation_type="observed", missing_reason=None if raw else "not_published",
                  first_available_from=end + lag, flags=["revised_vintage_values"])
    if collect is not None:
        collect["lag"], collect["provenance"] = lag, prov
    return {"rows": w.rows - n0, "excluded": excluded, "metropolitan_division_rows": sum(divisions_written.values()),
            "metropolitan_divisions": len(divisions_written)}
