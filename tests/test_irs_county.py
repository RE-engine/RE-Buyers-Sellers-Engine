import hashlib
import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

from pipelines.census.acs import source_url as acs_source_url
from pipelines.irs.county import (
    CountyMigrationTotal,
    ingest_county_csv,
    parse_county_migration_csv,
    parse_county_migration_text,
)
from scripts.ingest import main as ingest_main

Y2_FIRST = 'y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,n1,n2,agi\n'
Y1_FIRST = 'y1_statefips,y1_countyfips,y2_statefips,y2_countyfips,n1,n2,agi\n'


class CountyMigrationTests(unittest.TestCase):
    def test_local_inflow_uses_only_the_published_total(self):
        fixture = Y2_FIRST + (
            '01,001,01,001,40,80,500\n'  # Non-migrants before the total.
            '01,001,96,000,12,25,700\n'
            '01,001,97,000,10,20,600\n'  # Overlapping summary.
            '01,001,13,121,3,7,150\n'    # County detail.
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'inflow.csv'
            path.write_text(fixture, encoding='utf-8')
            records = parse_county_migration_csv(path, 'inflow')

        self.assertEqual(records, {
            '01001': CountyMigrationTotal('01001', 'inflow', 12, 25, 700),
        })

    def test_outflow_uses_y1_in_either_header_order(self):
        expected = {'02013': CountyMigrationTotal('02013', 'outflow', 3, 8, 90)}
        for header, row in (
            (Y1_FIRST, '02,013,96,000,3,8,90\n'),
            (Y2_FIRST, '96,000,02,013,3,8,90\n'),
        ):
            with self.subTest(header=header):
                self.assertEqual(parse_county_migration_text(header + row, 'outflow'), expected)

    def test_county_with_only_detail_is_retained(self):
        fixture = Y2_FIRST + '04,001,06,037,10,21,450\n'
        self.assertEqual(parse_county_migration_text(fixture, 'inflow'), {
            '04001': CountyMigrationTotal('04001', 'inflow', None, None, None, 'not_published'),
        })

    def test_suppression_requires_all_three_measures_to_be_minus_one(self):
        fixture = Y1_FIRST + (
            '08,001,96,000,-1,-1,-1\n'
            '08,003,96,000,0,0,0\n'
            '08,005,96,000,4,7,-1\n'
        )
        self.assertEqual(parse_county_migration_text(fixture, 'outflow'), {
            '08001': CountyMigrationTotal('08001', 'outflow', None, None, None, 'suppressed_by_source'),
            '08003': CountyMigrationTotal('08003', 'outflow', 0, 0, 0),
            '08005': CountyMigrationTotal('08005', 'outflow', 4, 7, -1),
        })


class CountyMigrationSnapshotAndCliTests(unittest.TestCase):
    def test_snapshot_publishes_n2_zeros_missing_reasons_and_manifest_metadata(self):
        fixture = Y2_FIRST.rstrip() + ',y1_countyname\n' + (
            '01,001,96,000,12,25,700,Total\n'
            '01,003,96,000,0,0,0,Total\n'
            '01,005,96,000,-1,-1,-1,Total\n'
            '01,007,35,013,3,7,150,Doña Ana County\n'
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / 'inflow.csv'
            csv_path.write_bytes(fixture.encode('cp1252'))
            irs_dir = root / 'irs_out'

            snapshot_id = ingest_county_csv(csv_path, direction='inflow', root=irs_dir)

            current = json.loads((irs_dir / 'current.json').read_text(encoding='utf-8'))
            self.assertEqual(current['snapshot_id'], snapshot_id)

            manifest = json.loads(
                (irs_dir / 'snapshots' / snapshot_id / 'manifest.json').read_text(encoding='utf-8')
            )
            self.assertEqual(manifest['source_url'], 'https://www.irs.gov/pub/irs-soi/countyinflow2122.csv')
            self.assertEqual(manifest['sha256'], hashlib.sha256(csv_path.read_bytes()).hexdigest())
            self.assertEqual(manifest['release_id'], 'irs-soi-2021-2022-inflow')
            self.assertEqual(manifest['direction'], 'inflow')
            self.assertFalse(manifest['synthetic'])

            frame = pl.read_parquet(irs_dir / 'snapshots' / snapshot_id / 'observations.parquet')
            rows = {row['geography']['id']: row for row in frame.to_dicts()}
            self.assertEqual(set(rows), {'01001', '01003', '01005', '01007'})
            self.assertEqual(rows['01001']['value'], 25.0)
            self.assertIsNone(rows['01001']['missing_reason'])
            self.assertEqual(rows['01003']['value'], 0.0)
            self.assertIsNone(rows['01003']['missing_reason'])
            self.assertIsNone(rows['01005']['value'])
            self.assertEqual(rows['01005']['missing_reason'], 'suppressed_by_source')
            self.assertIsNone(rows['01007']['value'])
            self.assertEqual(rows['01007']['missing_reason'], 'not_published')

    def test_repeat_import_is_idempotent(self):
        fixture = Y1_FIRST + '02,013,96,000,3,8,90\n'
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / 'outflow.csv'
            csv_path.write_text(fixture, encoding='utf-8')
            irs_dir = root / 'irs_out'

            first = ingest_county_csv(csv_path, direction='outflow', root=irs_dir)
            second = ingest_county_csv(csv_path, direction='outflow', root=irs_dir)
            self.assertEqual(first, second)

            manifest = json.loads(
                (irs_dir / 'snapshots' / first / 'manifest.json').read_text(encoding='utf-8')
            )
            self.assertEqual(manifest['source_url'], 'https://www.irs.gov/pub/irs-soi/countyoutflow2122.csv')
            self.assertEqual(manifest['direction'], 'outflow')

            with sqlite3.connect(irs_dir / 'jobs.sqlite') as db:
                statuses = db.execute('SELECT status FROM runs ORDER BY id').fetchall()
            self.assertEqual(statuses, [('succeeded',), ('succeeded',)])

    def test_failed_import_leaves_current_pointer_intact(self):
        good_csv = Y2_FIRST + '01,001,96,000,12,25,700\n'
        bad_csv = 'y2_statefips,y2_countyfips,n1\n01,001,12\n'
        with TemporaryDirectory() as directory:
            root = Path(directory)
            good_path = root / 'good.csv'
            bad_path = root / 'bad.csv'
            good_path.write_text(good_csv, encoding='utf-8')
            bad_path.write_text(bad_csv, encoding='utf-8')
            irs_dir = root / 'irs_out'

            good_snapshot = ingest_county_csv(good_path, direction='inflow', root=irs_dir)
            with self.assertRaises(ValueError):
                ingest_county_csv(bad_path, direction='inflow', root=irs_dir)

            current = json.loads((irs_dir / 'current.json').read_text(encoding='utf-8'))
            self.assertEqual(current['snapshot_id'], good_snapshot)
            with sqlite3.connect(irs_dir / 'jobs.sqlite') as db:
                statuses = db.execute('SELECT status FROM runs ORDER BY id').fetchall()
            self.assertEqual(statuses, [('succeeded',), ('failed',)])

    def test_cli_requires_csv_direction_and_dedicated_irs_dir(self):
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / 'inflow.csv'
            csv_path.write_text(Y2_FIRST + '01,001,96,000,12,25,700\n', encoding='utf-8')
            irs_dir = Path(directory) / 'irs_out'

            for bad_argv in (
                ['--source', 'irs', '--direction', 'inflow', '--irs-dir', str(irs_dir)],
                ['--source', 'irs', '--irs-csv', str(csv_path), '--irs-dir', str(irs_dir)],
                ['--source', 'irs', '--irs-csv', str(csv_path), '--direction', 'inflow'],
                ['--source', 'irs', '--demo', '--irs-csv', str(csv_path), '--direction', 'inflow', '--irs-dir', str(irs_dir)],
            ):
                with self.subTest(argv=bad_argv), self.assertRaises(SystemExit):
                    ingest_main(bad_argv)

    def test_cli_irs_ingest_and_acs_demo_preserve_defaults_and_variables(self):
        self.assertIn(
            'get=NAME%2CB01003_001E%2CB01003_001M%2CB11001_001E%2CB11001_001M%2CB25001_001E%2CB25001_001M',
            acs_source_url(2023, '06'),
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / 'outflow.csv'
            csv_path.write_text(Y1_FIRST + '02,013,96,000,3,8,90\n', encoding='utf-8')
            irs_dir = root / 'irs_out'
            acs_dir = root / 'acs_out'

            irs_snapshot = ingest_main([
                '--source', 'irs',
                '--irs-csv', str(csv_path),
                '--direction', 'outflow',
                '--irs-dir', str(irs_dir),
            ])
            acs_snapshot = ingest_main(['--demo', '--data-dir', str(acs_dir)])

            self.assertEqual(
                json.loads((irs_dir / 'current.json').read_text(encoding='utf-8'))['snapshot_id'],
                irs_snapshot,
            )
            self.assertEqual(
                json.loads((acs_dir / 'current.json').read_text(encoding='utf-8'))['snapshot_id'],
                acs_snapshot,
            )
