"""FEMA National Risk Index (NRI) by county, from FEMA's own ArcGIS Online layer (FEMA_NationalRiskIndex,
item 39485e8035d446a5bff03259508ae355, "National Risk Index Counties"; read 2026-12-07, data version December 2025,
1.20.0). The NRI download page answered HTTP 403 to automated requests (Antigravity registry); this layer is FEMA's
published service for the same data, not a workaround.

Terms (the item's licence text): "Data accessed through the National Risk Index dataset API or downloadable datasets
do not include controls over its end use. The National Risk Index data are meant for planning purposes only ...
not a substitute for localized risk assessment analysis."

Scores are FEMA's national percentile-based scores (0-100) and ratings; expected annual loss is in dollars per year.
The NRI is a cross-section for its data version: the period is the version month. A new FEMA version fails validation
(`version` in configs/catalog.yaml) until the catalog names it, so the period always states which version is served.
"""
import calendar
import csv
import gzip
from datetime import date, datetime
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

HAZARDS = {"CFLD": "coastal_flooding", "IFLD": "inland_flooding", "HRCN": "hurricane", "WFIR": "wildfire",
           "ERQK": "earthquake", "TRND": "tornado", "HWAV": "heat_wave", "SWND": "strong_wind", "WNTW": "winter_weather"}
SCALARS = {"RISK_SCORE": ("fema_nri_risk_score", "score_0_100"), "EAL_VALT": ("fema_nri_expected_annual_loss", "USD_per_year"),
           "EAL_SCORE": ("fema_nri_expected_annual_loss_score", "score_0_100"),
           "SOVI_SCORE": ("fema_nri_social_vulnerability_score", "score_0_100"),
           "RESL_SCORE": ("fema_nri_community_resilience_score", "score_0_100")}
FIELDS = ["STCOFIPS", "NRI_VER", "RISK_RATNG", *SCALARS, *(f"{h}_RISKS" for h in HAZARDS)]
MIN_COUNTIES = 3100


def specs(cfg: dict):
    from pipelines.common.manifest import SourceSpec
    return [SourceSpec(source_id="fema_nri", release_id=f"fema_nri_counties_{cfg['vintage']}", url=cfg["endpoint"],
                       terms_url=cfg["terms_url"],
                       attributes={"kind": "fema_nri_counties", "fetcher": "arcgis", "fields": ",".join(FIELDS),
                                   "version": cfg["version"], "vintage": cfg["vintage"]})]


def _rows(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def payload_errors(path: Path, version: str) -> list[str]:
    try:
        rows = list(_rows(path))
    except (OSError, EOFError, UnicodeDecodeError, csv.Error) as e:
        return [f"unreadable gzip csv: {type(e).__name__}"]
    if not rows or list(rows[0]) != FIELDS:
        return [f"schema drift: header {list(rows[0]) if rows else []}"]
    errors = []
    versions = {r["NRI_VER"] for r in rows}
    if versions != {version}:
        errors.append(f"NRI version {sorted(versions)} is not the catalog's {version!r}: update configs/catalog.yaml")
    fips = [r["STCOFIPS"] for r in rows]
    if len(fips) < MIN_COUNTIES or len(set(fips)) != len(fips) or not all(len(c) == 5 and c.isdigit() for c in fips):
        errors.append(f"{len(fips)} rows, {len(set(fips))} distinct 5-digit county codes expected >= {MIN_COUNTIES}")
    return errors


def _num(s) -> float | None:
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    summary = {"counties": 0, "rows": 0, "version": None}
    for m in manifests:
        if m.source_id != "fema_nri":
            continue
        ver = datetime.strptime(str(m.attributes["version"]), "%B %Y")
        per = dict(period_start=date(ver.year, ver.month, 1), period_end=date(ver.year, ver.month, calendar.monthrange(ver.year, ver.month)[1]),
                   period_label=f"{ver.year}-{ver.month:02d}")
        prov = Provenance.of([m], f"fema_nri_{ver.year}_{ver.month:02d}_{m.sha256[:12]}", "fema_nri_counties",
                             ["planning_index_not_local_assessment"]).with_retrieval_fallback()  # ArcGIS query: no file dates
        summary["version"] = m.attributes["version"]

        def add(county, metric, v, unit, category="", prov=prov, per=per):
            w.add(prov, geo_type="county", geo_id=county, geo_vintage="census", metric_code=metric, value=v, unit=unit,
                  observation_type="observed", category=category, missing_reason=None if v is not None else "not_applicable", **per)
            summary["rows"] += 1
        for r in _rows(data_dir / m.artifact_path):
            county = r["STCOFIPS"]
            for field, (metric, unit) in SCALARS.items():
                add(county, metric, _num(r[field]), unit)
            for code, name in HAZARDS.items():
                add(county, "fema_nri_hazard_risk_score", _num(r[f"{code}_RISKS"]), "score_0_100", name)
            summary["counties"] += 1
    return summary
