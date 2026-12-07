"""BLS Local Area Unemployment Statistics (LAUS) through the BLS Public Data API v2.

BLS refuses automated downloads of its flat files without a contact User-Agent, so LAUS comes from the API, which
accepts anonymous POST requests. Without a registration key BLS allows 25 series and 10 years per request and 25
requests a day, which covers every state plus the sample markets. With `BLS_API_KEY` (free registration: an owner
decision under 0001) the limits are 50 series, 20 years and 500 requests a day, enough for every county and metro.

Each API response is one raw artifact. The API answers 200 even when it truncates a request or refuses it for the
daily limit, so validation reads the body: anything other than a complete answer is quarantined, never promoted.
"""
import calendar
import json
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import SourceSpec
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.geography.keys import STATE_FIPS

API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
TERMS_URL = "https://www.bls.gov/developers/termsOfService.htm"
MEASURES = {  # LAUS measure code -> (metric, unit)
    "03": ("bls_unemployment_rate", "percent"),
    "04": ("bls_unemployed", "persons"),
    "05": ("bls_employed", "persons"),
    "06": ("bls_labor_force", "persons"),
}
LIMITS = {False: {"series": 25, "years": 10}, True: {"series": 50, "years": 20}}  # keyless / registered
REFUSALS = ("reduced to the system-allowed limit", "threshold", "exceeded", "not processed", "invalid")


def area_code(geo_type: str, geo_id: str, metro_state: str | None = None) -> str:
    """15-character LAUS area code: ST + state + 11 zeros, CN + county + 8 zeros, MT + principal state + CBSA + 6 zeros."""
    if geo_type == "state":
        return f"ST{geo_id}{'0' * 11}"
    if geo_type == "county":
        return f"CN{geo_id}{'0' * 8}"
    if geo_type == "metro":
        if not metro_state:
            raise ValueError(f"metro {geo_id} needs its principal state FIPS")
        return f"MT{metro_state}{geo_id}{'0' * 6}"
    raise ValueError(f"LAUS has no {geo_type} areas here")


def series_id(area: str, measure: str) -> str:
    return f"LAU{area}{measure}"  # LA survey, U = not seasonally adjusted (the only basis for substate areas)


def parse_series_id(sid: str) -> tuple[str, str, str]:
    """-> (geo_type, geo_id, measure)."""
    if len(sid) != 20 or not sid.startswith("LAU"):
        raise ValueError(f"not a LAUS series id: {sid!r}")
    area, measure = sid[3:18], sid[18:]
    kind = area[:2]
    if kind == "ST":
        return "state", area[2:4], measure
    if kind == "CN":
        return "county", area[2:7], measure
    if kind == "MT":
        return "metro", area[4:9], measure
    raise ValueError(f"unsupported LAUS area type {kind!r} in {sid}")


def metro_principal_state(title: str) -> str | None:
    """First state of a CBSA title ("New York-Newark-Jersey City, NY-NJ" -> "36")."""
    if "," not in title:
        return None
    return STATE_FIPS.get(title.rsplit(",", 1)[1].strip().split("-")[0].strip())


def build_specs(areas: list[tuple[str, str, str | None]], scope: str, keyed: bool, today: date) -> list[SourceSpec]:
    """Batch every (area, measure) series into API requests within the keyless or registered limits."""
    lim = LIMITS[keyed]
    sids = [series_id(area_code(t, g, ms), m) for t, g, ms in areas for m in MEASURES]
    end = today.year
    out = []
    for i in range(0, len(sids), lim["series"]):
        batch = sids[i:i + lim["series"]]
        out.append(SourceSpec(
            source_id="bls_laus", release_id=f"laus_{scope}_{i // lim['series'] + 1:03d}", url=API_URL, terms_url=TERMS_URL,
            method="POST", key_env="BLS_API_KEY", key_field="registrationkey",
            body={"seriesid": batch, "startyear": str(end - lim["years"] + 1), "endyear": str(end), "annualaverage": True},
            attributes={"kind": "bls_laus_api", "series": ",".join(batch), "scope": scope}))
    return out


def payload_errors(path: Path, requested: list[str]) -> list[str]:
    """Reasons to quarantine an API response; empty when it is a complete answer to the request."""
    try:
        doc = json.loads(path.read_text())
    except (ValueError, UnicodeDecodeError) as e:
        return [f"not JSON: {type(e).__name__}"]
    errors = []
    if doc.get("status") != "REQUEST_SUCCEEDED":
        errors.append(f"BLS status {doc.get('status')!r}: {'; '.join(doc.get('message') or [])[:300]}")
    for msg in doc.get("message") or []:
        if any(r in msg.lower() for r in REFUSALS):
            errors.append(f"BLS limited the request: {msg[:200]}")
    got = {s.get("seriesID") for s in (doc.get("Results") or {}).get("series") or []}
    missing = [s for s in requested if s not in got]
    if missing:
        errors.append(f"response lacks {len(missing)} requested series, e.g. {missing[:3]}")
    return errors


def _period(year: int, period: str) -> tuple[date, date, str, str] | None:
    """-> (start, end, label, category). M13 is the annual average (the headline value, category ''); M01-M12 monthly."""
    if period == "M13":
        return date(year, 1, 1), date(year, 12, 31), str(year), ""
    if period.startswith("M") and period[1:].isdigit() and 1 <= int(period[1:]) <= 12:
        m = int(period[1:])
        return date(year, m, 1), date(year, m, calendar.monthrange(year, m)[1]), f"{year}-{m:02d}", "monthly"
    return None


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, cbsa_titles: dict[str, str]) -> dict:
    ms = sorted((m for m in manifests if m.attributes.get("kind") == "bls_laus_api"), key=lambda m: m.retrieved_at, reverse=True)
    if not ms:
        return {}
    seen: set[str] = set()
    summary = {"series": 0, "empty_series": 0, "rows": 0, "skipped_unknown_metro": 0}
    for m in ms:  # newest artifact first: a series held by two artifacts (sample and national scope) is used once
        doc = json.loads((data_dir / m.artifact_path).read_text())
        series = [s for s in doc["Results"]["series"] if s["seriesID"] not in seen]
        # The label describes the whole artifact (every series in it, the annual average counting as December).
        months = [(int(d["year"]), min(int(d["period"][1:]), 12)) for s in doc["Results"]["series"] for d in s["data"]
                  if _period(int(d["year"]), d["period"])]
        latest = max(months) if months else None
        # One release label per artifact: the latest month it contains. LAUS revises past months, so like FHFA every
        # value carries this vintage, flagged revised_each_release.
        prov = Provenance.of([m], f"laus_{latest[0]}m{latest[1]:02d}" if latest else "laus_empty", "bls_laus", ["revised_each_release"])
        if prov.available_from is None:
            # The API sends no publication or Last-Modified date. The retrieval date is a safe upper bound: the values
            # were certainly public then, so point-in-time queries never see them earlier than that.
            prov.available_from = m.retrieved_at.date()
            prov.flags.append("available_from_retrieval")
            prov.availability_basis = "retrieval_date"
        for s in series:
            seen.add(s["seriesID"])
            geo_type, geo_id, measure = parse_series_id(s["seriesID"])
            if measure not in MEASURES:
                continue
            metric, unit = MEASURES[measure]
            if geo_type == "metro" and geo_id not in cbsa_titles:
                summary["skipped_unknown_metro"] += 1  # not a 2023 OMB metro: no compatible geography key
                continue
            gv = "cbsa2023" if geo_type == "metro" else "census"
            summary["series"] += 1
            if not s["data"]:
                summary["empty_series"] += 1  # BLS: "Series does not exist" (e.g. legacy Connecticut counties)
            for d in s["data"]:
                p = _period(int(d["year"]), d["period"])
                if p is None:
                    continue
                start, end, label, category = p
                codes = {f.get("code") for f in d.get("footnotes") or [] if f}
                flags = ["not_seasonally_adjusted"] + (["preliminary"] if "P" in codes else []) + \
                        (["bls_metro_delineation"] if geo_type == "metro" else [])
                try:
                    value, reason = float(d["value"]), None
                except (TypeError, ValueError):  # "-" and similar: BLS publishes no value for this period
                    value, reason = None, "not_published"
                w.add(prov, geo_type=geo_type, geo_id=geo_id, geo_vintage=gv, metric_code=metric, category=category,
                      period_start=start, period_end=end, period_label=label, value=value, unit=unit, observation_type="observed",
                      flags=flags, missing_reason=reason)
                summary["rows"] += 1
    return summary
