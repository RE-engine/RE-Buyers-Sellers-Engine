"""FRED (Federal Reserve Bank of St. Louis) series through the FRED API: national monthly macro context.

The FRED API needs a free key (FRED_API_KEY, docs/fred-api-key.md). Without it nothing is fetched: the catalog
yields no FRED releases, so a keyless install is unchanged. The key is added at request time only (SourceSpec
key_param), never written to a URL, manifest or log.

Terms (https://fred.stlouisfed.org/docs/api/terms_of_use.html, read 2026-12-07): series "may be owned by third parties
and subject to copyright restrictions"; "Copyrighted series contain the word 'Copyright' in their notes"; and the
notice "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
must be shown. So only series published by U.S. government agencies are listed, and each series' own metadata is
downloaded with it: a series whose notes mention a copyright fails validation and is never promoted.

Each series is two releases: `fred_meta_<id>` (fred/series) and `fred_obs_<id>` (fred/series/observations from
OBSERVATION_START). Values "." are FRED's missing marker and become null with missing_reason not_published.
"""
import calendar
import json
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance

API = "https://api.stlouisfed.org/fred"
OBSERVATION_START = "2000-01-01"
NOTICE = "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
# FRED id -> (metric code, unit, originating agency). Monthly series of U.S. government agencies only.
SERIES = {
    "CPIAUCSL": ("fred_cpi_all_items", "index_1982_84", "BLS"),
    "CUSR0000SEHA": ("fred_cpi_rent_primary_residence", "index_1982_84", "BLS"),
    "CUSR0000SEHC": ("fred_cpi_owners_equivalent_rent", "index_1982_84", "BLS"),
    "FEDFUNDS": ("fred_fed_funds_rate", "percent", "Federal Reserve Board"),
    "GS10": ("fred_treasury_10y_rate", "percent", "Federal Reserve Board"),
}


def specs(terms_url: str):
    from pipelines.common.manifest import SourceSpec
    out = []
    for sid in SERIES:
        common = dict(source_id="fred", terms_url=terms_url, key_env="FRED_API_KEY", key_param="api_key")
        out.append(SourceSpec(release_id=f"fred_meta_{sid.lower()}", url=f"{API}/series?series_id={sid}&file_type=json",
                              attributes={"kind": "fred_series_meta", "series": sid}, **common))
        out.append(SourceSpec(release_id=f"fred_obs_{sid.lower()}",
                              url=f"{API}/series/observations?series_id={sid}&file_type=json&observation_start={OBSERVATION_START}",
                              attributes={"kind": "fred_observations", "series": sid}, **common))
    return out


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return None, f"unreadable json: {type(e).__name__}"


def payload_errors(path: Path, kind: str, series: str) -> list[str]:
    body, err = _load(path)
    if err:
        return [err]
    if not isinstance(body, dict):
        return ["not a FRED json object"]
    if kind == "fred_series_meta":
        rows = body.get("seriess") or []
        if len(rows) != 1 or rows[0].get("id") != series:
            return [f"series metadata for {series} not found"]
        meta = rows[0]
        if "copyright" in str(meta.get("notes") or "").lower():
            return [f"{series} is a copyrighted series (FRED terms): not ingested"]
        if meta.get("frequency_short") != "M":
            return [f"{series}: expected monthly, got {meta.get('frequency_short')}"]
        return []
    obs = body.get("observations")
    if not isinstance(obs, list) or not obs:
        return ["no observations"]
    bad = [o for o in obs if not isinstance(o, dict) or "date" not in o or "value" not in o]
    if bad:
        return [f"schema drift: {len(bad)} observations without date/value"]
    return []


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    meta = {m.attributes.get("series"): m for m in manifests
            if m.source_id == "fred" and m.attributes.get("kind") == "fred_series_meta"}
    summary = {"series": 0, "rows": 0, "missing": 0}
    for m in manifests:
        if m.source_id != "fred" or m.attributes.get("kind") != "fred_observations":
            continue
        sid = str(m.attributes.get("series"))
        if sid not in SERIES or sid not in meta:  # never without the metadata that cleared the copyright check
            continue
        metric, unit, agency = SERIES[sid]
        info = json.loads((data_dir / meta[sid].artifact_path).read_text())["seriess"][0]
        flags = ["seasonally_adjusted"] if info.get("seasonal_adjustment_short") == "SA" else []
        prov = Provenance.of([meta[sid], m], f"fred_{sid.lower()}_{m.sha256[:12]}", f"fred_{sid.lower()}", flags)
        for o in json.loads((data_dir / m.artifact_path).read_text())["observations"]:
            start = date.fromisoformat(o["date"])
            end = date(start.year, start.month, calendar.monthrange(start.year, start.month)[1])
            try:
                value = float(o["value"])
            except (TypeError, ValueError):
                value = None
            w.add(prov, geo_type="nation", geo_id="1", geo_vintage="census", metric_code=metric, period_start=start,
                  period_end=end, period_label=start.strftime("%Y-%m"), value=value, unit=unit, observation_type="observed",
                  missing_reason=None if value is not None else "not_published")
            summary["rows"] += 1
            summary["missing"] += value is None
        summary["series"] += 1
    return summary
