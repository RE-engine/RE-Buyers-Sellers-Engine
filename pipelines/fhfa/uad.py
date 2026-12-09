"""FHFA Uniform Appraisal Dataset (UAD) aggregate statistics, Enterprise single-family appraisals.

Appraised values are appraisers' opinions of market value for loans Fannie Mae and Freddie Mac acquired: not sale
prices, not assessments, and not a sample of all homes (no cash sales, no jumbo or government loans). The contract
price comparison series exist for purchase appraisals only.

Read selectively, streaming the zipped CSV (the tract file is 4.9 GB uncompressed; nothing is extracted):
- CHARACTERISTIC1 = 'No Characteristic' only. Property-characteristic breakdowns are not ingested, and neither are the
  file's tract race/ethnicity and minority-share breakdowns (fair-housing safeguard: no outputs keyed to protected
  characteristics).
- Purposes: Purchase and Both (all appraisals). Refinance alone is not kept.
- QUARTER 5 is the annual total (checked 2026-12-07: the national purchase counts of quarters 1-4 sum to it exactly).
  Tracts keep annual values only; the nation, states and counties keep quarterly and annual values.
- SUPPRESSED = 1 rows are kept as nulls with `suppressed_by_source` (FHFA withholds small cells).

Tract vintage: the 2013-2023 tract IDs match the 2020 tract list far better than the 2010 one (about 21,000 IDs per
year exist only in the 2020 list, about 750 only in the 2010 list), so tracts are keyed to census2020;
docs/nationwide/geography.md records the residual mismatch.
"""
import csv
import io
import zipfile
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

SERIES = {  # SERIESID -> (metric, unit, scale, purposes kept)
    "COUNT": ("uad_appraisal_count", "appraisals", 1.0, ("Purchase", "Both")),
    "MEDIAN": ("uad_median_appraised_value", "USD", 1.0, ("Purchase", "Both")),
    "P25": ("uad_p25_appraised_value", "USD", 1.0, ("Purchase", "Both")),
    "P75": ("uad_p75_appraised_value", "USD", 1.0, ("Purchase", "Both")),
    "RATIO": ("uad_contract_to_appraised_ratio", "ratio", 1.0, ("Purchase",)),
    "PERBEL": ("uad_appraised_below_contract_share", "percent", 100.0, ("Purchase",)),
}
PURPOSE = {"Purchase": "purchase", "Both": "all_purposes"}
LEVEL = {"National": "nation", "State": "state", "County": "county", "Tract": "tract"}
FLAGS = ["appraised_value_not_sale_price", "enterprise_loans_only"]


def _period(year: int, quarter: int) -> tuple[date, date, str]:
    if quarter == 5:
        return date(year, 1, 1), date(year, 12, 31), str(year)
    end_month = 3 * quarter
    end_day = 31 if end_month in (3, 12) else 30
    return date(year, end_month - 2, 1), date(year, end_month, end_day), f"{year}Q{quarter}"


def _geo(level: str, row: dict) -> str | None:
    if level == "nation":
        return "1"
    if level == "state":
        s = row["STATEFIPS"].strip()
        return s.zfill(2) if s.isdigit() and len(s) <= 2 else None
    if level == "county":
        s = row["FIPS"].strip()
        return s.zfill(5) if s.isdigit() and len(s) <= 5 else None
    s = row["TRACT"].strip()
    return s if s.isdigit() and len(s) == 11 else None


def transform(manifests: list[ReleaseManifest], data_dir: Path, core=None, small=None) -> dict:
    """Write national/state/county rows to `core` and tract rows to `small` (either may be None to skip)."""
    summary: dict[str, dict] = {}
    for m in sorted((m for m in manifests if m.attributes.get("kind") == "fhfa_uad"), key=lambda m: m.release_id):
        level = m.attributes["level"]
        w = small if level == "tract" else core
        if w is None:
            continue
        prov = Provenance.of([m], m.release_id, "fhfa_uad", list(FLAGS))
        s = summary[m.release_id] = {"rows": 0, "suppressed": 0, "skipped": 0, "areas": set()}
        with zipfile.ZipFile(data_dir / m.artifact_path) as z:
            member = next(i for i in z.infolist() if i.filename.endswith(".csv"))
            with z.open(member) as raw:
                reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline=""))
                for r in reader:
                    if r["CHARACTERISTIC1"] != "No Characteristic":
                        continue
                    spec = SERIES.get(r["SERIESID"])
                    if spec is None or r["PURPOSE"] not in spec[3]:
                        continue
                    geo_type = LEVEL.get(r["GEOLEVEL"])
                    if geo_type is None:
                        s["skipped"] += 1
                        continue
                    if not (r["YEAR"].isdigit() and r["QUARTER"] in ("1", "2", "3", "4", "5")):
                        s["skipped"] += 1
                        continue
                    q = int(r["QUARTER"])
                    if geo_type == "tract" and q != 5:
                        continue
                    gid = _geo(geo_type, r)
                    if gid is None:
                        s["skipped"] += 1
                        continue
                    metric, unit, scale, _ = spec
                    value, reason = None, None
                    if r["SUPPRESSED"].strip() == "1" or r["VALUE"].strip() == "":
                        reason = "suppressed_by_source"
                        s["suppressed"] += 1
                    else:
                        try:
                            value = float(r["VALUE"]) * scale
                        except ValueError:
                            reason = "schema_drift"
                    start, end, label = _period(int(r["YEAR"]), q)
                    vintage = "census2020" if geo_type == "tract" else "census"
                    w.add(prov, geo_type=geo_type, geo_id=gid, geo_vintage=vintage, metric_code=metric,
                          category=PURPOSE[r["PURPOSE"]], period_start=start, period_end=end, period_label=label,
                          value=value, unit=unit, observation_type="observed", missing_reason=reason)
                    s["rows"] += 1
                    s["areas"].add(gid)
        s["areas"] = len(s["areas"])
    return summary
