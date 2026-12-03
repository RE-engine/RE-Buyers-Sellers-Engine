"""Read published county totals from the 2021–2022 IRS migration CSVs."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal, TextIO

from backend.app.schemas.data import GeographyKey, Observation, ReleaseManifest
from backend.app.schemas.metrics import MetricCode
from pipelines.common.snapshot import publish

RELEASE_ID = "irs-soi-2021-2022"
SOURCE_URLS: dict["Direction", str] = {
    "inflow": "https://www.irs.gov/pub/irs-soi/countyinflow2122.csv",
    "outflow": "https://www.irs.gov/pub/irs-soi/countyoutflow2122.csv",
}

Direction = Literal['inflow', 'outflow']
SuppressionReason = Literal['not_published', 'suppressed_by_source']


@dataclass(frozen=True)
class CountyMigrationTotal:
    county_fips: str
    direction: Direction
    n1: int | None
    n2: int | None
    agi: int | None
    reason: SuppressionReason | None = None


def _fips_part(raw: str | None, width: int, column: str, line: int) -> str:
    value = (raw or '').strip()
    if not (value.isascii() and value.isdigit() and len(value) <= width):
        raise ValueError(f'Invalid {column} on CSV line {line}')
    return value.zfill(width)


def parse_county_migration_stream(
    stream: TextIO, direction: Direction
) -> dict[str, CountyMigrationTotal]:
    """Return one record per focal county, including those without a total."""
    if direction == 'inflow':
        focal, counterpart = 'y2', 'y1'
    elif direction == 'outflow':
        focal, counterpart = 'y1', 'y2'
    else:
        raise ValueError("direction must be 'inflow' or 'outflow'")

    reader = csv.DictReader(stream)
    columns = [name.lstrip('\ufeff').strip().lower() for name in reader.fieldnames or ()]
    required = {'y1_statefips', 'y1_countyfips', 'y2_statefips', 'y2_countyfips', 'n1', 'n2', 'agi'}
    missing = required.difference(columns)
    if missing:
        raise ValueError('Missing CSV columns: ' + ', '.join(sorted(missing)))
    if len(set(columns)) != len(columns):
        raise ValueError('Duplicate CSV column names')
    reader.fieldnames = columns

    state_column = f'{focal}_statefips'
    county_column = f'{focal}_countyfips'
    counterpart_column = f'{counterpart}_statefips'
    records: dict[str, CountyMigrationTotal] = {}
    for row in reader:
        line = reader.line_num
        state = _fips_part(row[state_column], 2, state_column, line)
        county = _fips_part(row[county_column], 3, county_column, line)
        fips = state + county
        if _fips_part(row[counterpart_column], 2, counterpart_column, line) != '96':
            if fips not in records:
                records[fips] = CountyMigrationTotal(fips, direction, None, None, None, 'not_published')
            continue

        if fips in records and records[fips].reason != 'not_published':
            raise ValueError(f'Duplicate state 96 total for {fips} on CSV line {line}')
        try:
            n1, n2, agi = (int(row[field]) for field in ('n1', 'n2', 'agi'))
        except (TypeError, ValueError) as exc:
            raise ValueError(f'Invalid total measures for {fips} on CSV line {line}') from exc
        if (n1, n2, agi) == (-1, -1, -1):
            records[fips] = CountyMigrationTotal(fips, direction, None, None, None, 'suppressed_by_source')
        else:
            records[fips] = CountyMigrationTotal(fips, direction, n1, n2, agi)
    return records


def parse_county_migration_text(content: str, direction: Direction) -> dict[str, CountyMigrationTotal]:
    """Parse an in-memory CSV fixture using the same reader as a local file."""
    return parse_county_migration_stream(io.StringIO(content, newline=''), direction)


def parse_county_migration_csv(path: str | Path, direction: Direction) -> dict[str, CountyMigrationTotal]:
    """Read a local IRS county migration CSV for the explicitly supplied direction."""
    return parse_county_migration_text(_decode_csv(Path(path).read_bytes()), direction)


def _decode_csv(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # The published files use single-byte Latin characters in county names.
        return raw.decode("cp1252")


def irs_source_url(direction: Direction) -> str:
    """Return the published IRS SOI source URL for the given migration direction."""
    if direction not in SOURCE_URLS:
        raise ValueError("direction must be 'inflow' or 'outflow'")
    return SOURCE_URLS[direction]


def transform_county_migration(
    records: dict[str, CountyMigrationTotal], direction: Direction, retrieved_at: datetime
) -> list[Observation]:
    """Convert parsed IRS county totals into validated Observation records for n2 individuals."""
    if not records:
        raise ValueError("IRS county migration CSV contained no county records")
    metric_code: MetricCode = "migration_inflow" if direction == "inflow" else "migration_outflow"
    release_id = f"{RELEASE_ID}-{direction}"
    observations: list[Observation] = []
    for fips in sorted(records):
        record = records[fips]
        flags = ["irs_soi_county_migration", f"direction:{direction}"]
        if record.reason is not None:
            flags.append(record.reason)
        observations.append(
            Observation(
                geography=GeographyKey(id=record.county_fips, vintage="2021-2022"),
                name=record.county_fips,
                metric_code=metric_code,
                value=float(record.n2) if record.n2 is not None else None,
                unit="persons",
                margin_of_error=None,
                period_start=date(2021, 1, 1),
                period_end=date(2022, 12, 31),
                source_id="irs_soi",
                release_id=release_id,
                retrieved_at=retrieved_at,
                observation_type="administrative",
                quality_flags=flags,
                missing_reason=record.reason,
                synthetic=False,
            )
        )
    return observations


def ingest_county_csv(csv_path: str | Path, *, direction: Direction, root: Path) -> str:
    """Validate and publish a local 2021-2022 IRS county migration CSV snapshot."""
    url = irs_source_url(direction)
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Local IRS CSV not found: {path}")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    retrieved = datetime.now(UTC)
    manifest = ReleaseManifest(
        source_id="irs_soi",
        release_id=f"{RELEASE_ID}-{direction}",
        source_url=url,
        sha256=digest,
        retrieved_at=retrieved,
        availability_status="published",
        schema_version="irs-county-v1",
        artifact_path=f"raw/{digest}.csv",
        direction=direction,
        synthetic=False,
    )

    def validated() -> list[Observation]:
        records = parse_county_migration_text(_decode_csv(raw), direction)
        return transform_county_migration(records, direction, retrieved)

    return publish(root, raw, manifest, validated)
