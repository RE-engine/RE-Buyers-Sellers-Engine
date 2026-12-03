"""Run from repository root: python -m scripts.ingest --demo or --year 2023 --state 06."""

import argparse
import os
from pathlib import Path

from pipelines.census.acs import fetch_counties, ingest_bytes
from pipelines.irs.county import ingest_county_csv


def main(argv: list[str] | None = None) -> str:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        choices=["acs", "irs"],
        default="acs",
        help="Data source to ingest (default: acs)",
    )
    parser.add_argument(
        "--demo", action="store_true", help="Explicitly load synthetic fixture data"
    )
    parser.add_argument("--year", type=int, default=2023)
    parser.add_argument("--state", default="06", help="Two-digit state FIPS for live ACS download")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--irs-csv", type=Path, default=None, help="Path to local IRS county CSV")
    parser.add_argument(
        "--direction",
        choices=["inflow", "outflow"],
        default=None,
        help="Explicit IRS migration direction",
    )
    parser.add_argument(
        "--irs-dir",
        type=Path,
        default=None,
        help="Dedicated output directory for IRS snapshots",
    )
    args = parser.parse_args(argv)
    if args.source == "irs":
        if args.demo:
            parser.error("--demo is only supported for ACS ingestion")
        if args.irs_csv is None:
            parser.error("--irs-csv is required for IRS ingestion")
        if args.direction is None:
            parser.error("--direction is required for IRS ingestion (inflow or outflow)")
        if args.irs_dir is None:
            parser.error("--irs-dir is required for IRS ingestion")
        acs_dir = Path(os.getenv("RE_DATA_DIR", "data"))
        if args.data_dir is not None or args.irs_dir.resolve() == acs_dir.resolve():
            parser.error("Use a dedicated --irs-dir separate from the ACS data directory")
        snapshot = ingest_county_csv(args.irs_csv, direction=args.direction, root=args.irs_dir)
        print(f"Published IRS {args.direction} snapshot: {snapshot}")
        return snapshot

    if args.irs_csv is not None or args.direction is not None or args.irs_dir is not None:
        parser.error("--irs-csv, --direction, and --irs-dir require --source irs")
    data_dir = args.data_dir if args.data_dir is not None else Path(os.getenv("RE_DATA_DIR", "data"))
    if args.demo:
        fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/acs_counties_synthetic.json"
        snapshot = ingest_bytes(
            fixture.read_bytes(), year=args.year, root=data_dir, synthetic=True
        )
    else:
        snapshot = fetch_counties(year=args.year, state=args.state, root=data_dir)
    print(f"Published {'SYNTHETIC' if args.demo else 'ACS'} snapshot: {snapshot}")
    return snapshot


if __name__ == "__main__":
    main()
