"""CFPB Mortgage Performance Trends: share of mortgages 30-89 and 90 or more days delinquent, monthly from 2008.

https://www.consumerfinance.gov/data-research/mortgage-performance-trends/download-the-data/ (read 2026-12-07; the
page and files answered HTTP 200 to the pipeline's HTTP client, the earlier HTTP 403 in the Antigravity registry was
not reproduced). Terms: "Information created by the CFPB is in the public domain and you may reproduce, publish, or
otherwise use it without the Bureau's permission" (consumerfinance.gov website policy, legal notices).

The data come from the National Mortgage Database (a 5% sample of closed-end first-lien mortgages). The "most recent"
files carry the full series with revisions, so only they are read: a newer file replaces the older vintage. Areas
appear only with at least 1,000 sampled mortgages (509 counties, 310 metros). Metro codes are 2023 CBSAs (names
such as "Indianapolis-Carmel-Greenwood"); codes outside the metro geography and the non-metro parts of states are
counted and skipped. Layouts differ by file: the county file has a State column, the metro file a CBSACode column,
and codes are quoted with apostrophes ('56').
"""
import calendar
import csv
import io
import re
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

METRICS = {"30-89": "cfpb_mortgages_30_89_days_delinquent_pct", "90-plus": "cfpb_mortgages_90_plus_days_delinquent_pct"}
FILES = {"state": "StateMortgagesPercent", "metro": "MetroAreaMortgagesPercent", "county": "CountyMortgagesPercent"}
CODE_COLUMN = {"state": "FIPSCode", "metro": "CBSACode", "county": "FIPSCode"}
MONTH = re.compile(r"^\d{4}-\d{2}$")
MIN_ROWS = {"state": 52, "metro": 250, "county": 400}


def specs(cfg: dict):
    from pipelines.common.manifest import SourceSpec
    return [SourceSpec(source_id="cfpb_mpt", release_id=f"cfpb_mpt_{level}_{metric}_thru_{cfg['through']}",
                       url=f"{cfg['base']}{FILES[level]}-{'30-89DaysLate' if metric == '30-89' else '90-plusDaysLate'}-thru-{cfg['through']}.csv",
                       terms_url=cfg["terms_url"], attributes={"kind": "cfpb_mpt", "level": level, "metric": metric,
                                                                "through": cfg["through"]})
            for level in FILES for metric in METRICS]


def _read(path: Path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def payload_errors(path: Path, level: str, through: str) -> list[str]:
    try:
        rows = _read(path)
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        return [f"unreadable csv: {type(e).__name__}"]
    if not rows:
        return ["no rows"]
    header = list(rows[0])
    months = [h for h in header if MONTH.match(h)]
    errors = []
    if CODE_COLUMN[level] not in header or "RegionType" not in header:
        errors.append(f"schema drift: header {header[:5]}")
    if not months or months[0] != "2008-01" or months[-1] != through:
        errors.append(f"months {months[:1]}..{months[-1:]} do not run 2008-01..{through}")
    if len(rows) < MIN_ROWS[level]:
        errors.append(f"only {len(rows)} rows")
    bad = sum(1 for r in rows for m in months if r[m].strip() not in ("", "NA") and _pct(r[m]) is None)
    if bad:
        errors.append(f"{bad} values are not percentages")
    return errors


def _pct(s: str) -> float | None:
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if 0 <= v <= 100 else None


def transform(manifests: list[ReleaseManifest], data_dir: Path, w, metros) -> dict:
    """One release per through-month over the six files."""
    import hashlib
    ms = sorted((m for m in manifests if m.source_id == "cfpb_mpt"), key=lambda m: m.release_id)
    summary = {"rows": 0, "skipped_areas": 0, "through": None}
    if not ms:
        return summary
    through = max(str(m.attributes["through"]) for m in ms)
    ms = [m for m in ms if m.attributes["through"] == through]  # the newest vintage carries every revision
    tag = hashlib.sha256("".join(m.sha256 for m in ms).encode()).hexdigest()[:12]
    prov = Provenance.of(ms, f"cfpb_mpt_{through}_{tag}", "cfpb_mortgage_performance_trends", ["nmdb_5pct_sample"])
    summary["through"] = through
    seen = set()
    for m in ms:
        level, metric = str(m.attributes["level"]), METRICS[str(m.attributes["metric"])]
        for r in _read(data_dir / m.artifact_path):
            kind, code = r["RegionType"].strip(), r[CODE_COLUMN[level]].strip().strip("'")
            if kind == "National":
                if (metric, "nation") in seen:
                    continue  # the national row repeats in every file
                seen.add((metric, "nation"))
                geo = ("nation", "1")
            elif kind == "State" and len(code) == 2 and code.isdigit():
                geo = ("state", code)
            elif kind == "County" and len(code) == 5 and code.isdigit():
                geo = ("county", code)
            elif kind == "MetroArea" and code in metros:
                geo = ("metro", code)
            else:
                summary["skipped_areas"] += 1
                continue
            for col, v in r.items():
                if not MONTH.match(col or ""):
                    continue
                y, mo = int(col[:4]), int(col[5:])
                value = _pct(v)
                w.add(prov, geo_type=geo[0], geo_id=geo[1], geo_vintage="cbsa2023" if geo[0] == "metro" else "census",
                      metric_code=metric, period_start=date(y, mo, 1), period_end=date(y, mo, calendar.monthrange(y, mo)[1]),
                      period_label=col, value=value, unit="percent", observation_type="observed",
                      missing_reason=None if value is not None else "suppressed_by_source")
                summary["rows"] += 1
    return summary
