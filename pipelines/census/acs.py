"""Bounded ACS county ingestion. Live access remains subject to source verification."""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from backend.app.schemas.data import GeographyKey, Observation, ReleaseManifest
from backend.app.schemas.metrics import METRICS as CATALOG
from pipelines.common.snapshot import publish

METRICS = {
    m.source_variable: (m.code, m.unit)
    for m in CATALOG.values()
    if m.source_id == "census_acs5"
}


def source_url(year: int, state: str) -> str:
    if not 2009 <= year <= date.today().year or not re.fullmatch(r"\d{2}", state):
        raise ValueError("Invalid ACS year or two-digit state FIPS")
    variables = ",".join(["NAME"] + [code + suffix for code in METRICS for suffix in ["E", "M"]])
    return str(
        httpx.URL(
            f"https://api.census.gov/data/{year}/acs/acs5",
            params={
                "get": variables,
                "for": "county:*",
                "in": f"state:{state}",
            },
        )
    )


def number(value: str | None) -> float | None:
    if value is None or value == "null":
        return None
    # Counts and MOEs cannot be negative. Census negative sentinel codes are unavailable.
    if not isinstance(value, str) or not re.fullmatch(r"-?\d+", value):
        raise ValueError(f"Unexpected numeric value: {value!r}")
    result = int(value)
    if result < 0 and result not in {
        -222222222,
        -333333333,
        -555555555,
        -666666666,
        -888888888,
        -999999999,
    }:
        raise ValueError("Unrecognized negative count or MOE")
    return float(result) if result >= 0 else None


def transform(raw: bytes, year: int, synthetic: bool, retrieved_at: datetime) -> list[Observation]:
    if not 2009 <= year <= date.today().year:
        raise ValueError("Unsupported ACS five-year release year")
    rows = json.loads(raw)
    required = {"NAME", "state", "county"} | {c + s for c in METRICS for s in ["E", "M"]}
    if not isinstance(rows, list) or len(rows) < 2 or not isinstance(rows[0], list):
        raise ValueError("Expected nonempty Census header and records")
    header = rows[0]
    if len(set(header)) != len(header) or not required.issubset(header):
        raise ValueError("ACS schema drift: missing or duplicate columns")
    observations, seen = [], set()
    for values in rows[1:]:
        if not isinstance(values, list) or len(values) != len(header):
            raise ValueError("Malformed ACS row")
        row = dict(zip(header, values, strict=True))
        if not re.fullmatch(r"\d{2}", row["state"]) or not re.fullmatch(r"\d{3}", row["county"]):
            raise ValueError("Invalid county FIPS")
        geo = row["state"] + row["county"]
        if geo in seen:
            raise ValueError("Duplicate geography in release")
        seen.add(geo)
        for variable, (metric, unit) in METRICS.items():
            value, moe = number(row[variable + "E"]), number(row[variable + "M"])
            flags = [
                "publication_date_unverified",
                "acs5_multiyear_estimate",
                "geography_vintage_unverified",
            ]
            if synthetic:
                flags.append("synthetic_fixture")
            if value is None:
                flags.append("source_special_value")
                flags.append(f"source_code:{row[variable + 'E']}")
            if moe is None:
                flags.append("moe_unavailable")
            observations.append(
                Observation(
                    geography=GeographyKey(id=geo, vintage="unverified"),
                    name=row["NAME"],
                    metric_code=metric,
                    value=value,
                    unit=unit,
                    margin_of_error=moe,
                    period_start=date(year - 4, 1, 1),
                    period_end=date(year, 12, 31),
                    release_id=f"acs5-{year}",
                    retrieved_at=retrieved_at,
                    quality_flags=flags,
                    missing_reason=(
                        "source_null"
                        if row[variable + "E"] in (None, "null")
                        else "source_special_value"
                    )
                    if value is None
                    else None,
                    synthetic=synthetic,
                )
            )
    return observations


def ingest_bytes(
    raw: bytes,
    *,
    year: int,
    root: Path,
    synthetic: bool,
    url: str = "local:synthetic-fixture",
    expected_state: str | None = None,
) -> str:
    retrieved = datetime.now(UTC)
    digest = hashlib.sha256(raw).hexdigest()
    manifest = ReleaseManifest(
        release_id=f"acs5-{year}",
        source_url=url,
        sha256=digest,
        retrieved_at=retrieved,
        artifact_path=f"raw/{digest}.json",
        synthetic=synthetic,
    )

    def validated():
        observations = transform(raw, year, synthetic, retrieved)
        if expected_state and any(
            not row.geography.id.startswith(expected_state) for row in observations
        ):
            raise ValueError("Response state does not match requested state")
        return observations

    return publish(root, raw, manifest, validated)


def fetch_counties(*, year: int, state: str, root: Path, client: httpx.Client | None = None) -> str:
    url = source_url(year, state)
    if client is None:
        with httpx.Client(timeout=30, follow_redirects=False) as owned:
            return fetch_counties(year=year, state=state, root=root, client=owned)
    # Bound network memory and reject redirects instead of following arbitrary locations.
    with client.stream("GET", url, timeout=30) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > 20_000_000:
                raise ValueError("Release exceeds 20 MB limit; use a smaller scope")
    return ingest_bytes(
        bytes(body), year=year, root=root, synthetic=False, url=url, expected_state=state
    )
