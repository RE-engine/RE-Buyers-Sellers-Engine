# Screening (`/api/v1/screen`, `/api/v1/screen.csv`)

**Status:** implemented 2026-12-06 (third pass); proposed under decision 0001 like every metric. **Code:**
`backend/app/api/screening.py`. **Tests:** `backend/tests/test_screening.py`.

## What it answers

"Which counties (or metros, or states) meet every one of these thresholds on published values?" It filters and sorts.
It does not score, weight, rank merit, forecast or recommend, and it adds no derived "investment" measure.

## Request

| Parameter | Form | Limits |
|---|---|---|
| `geo_type` | `county` (default), `metro`, `state` | Metros use the 2023 delineation; counties and states the Census vintage |
| `filter` | `metric[@category]:op:number`, `op` one of `lt`, `lte`, `gt`, `gte` | 1–6; every filter must pass |
| `column` | `metric[@category]` | Shown, not filtered; at most 8 distinct metrics in all |
| `sort` | `metric[@category]:asc\|desc` | Up to 3 keys applied in order; missing values last; `geo_id` breaks ties |
| `state` | 2-digit FIPS | Counties only |
| `acs_product` | `acs1` or `acs5` | ACS metrics only; default `acs5` for counties, `acs1` for metros and states |
| `reliability` | `exclude_unreliable` (default) or `include_all` | A filter value graded unreliable (CV over 30%) fails |
| `as_of` | date | Only releases available by then (strict `available_from`) |
| `limit`, `offset` | | `limit` ≤ 500; the CSV returns every match up to 10,000 |

`@category` selects a non-annual series, for example `fhfa_hpi_po_sa@quarterly` or `bls_unemployment_rate@monthly`.

## Rules

- **One release per metric.** Each metric uses the release `/rankings` would use: the latest period, then the latest
  availability, then product precedence, then release id. The release, period and product are returned in
  `data.releases`, so values are never mixed across releases or periods.
- **Missing is not zero.** An area without a published value for a filter metric is excluded and counted under
  `excluded["no_value:<metric>"]`. Other reasons: `unreliable:<metric>` and `outside_threshold:<metric>`.
- **Same gates as rankings.** Uncatalogued metrics (404 `unknown_metric`) and metrics blocked pending an owner
  decision (422 `metric_blocked`) are refused. Restricted sources (Realtor.com) are not in the snapshot.
- **Bounded.** At most 6 filters, 8 metrics and 3 sort keys; each metric is one indexed read of one release. A screen
  over all counties takes tens of milliseconds (see `scripts/benchmark.py`).

## Reproducibility

`data.config` echoes the normalised request together with `snapshot_id`. Replaying the same `config` against the
same snapshot returns the same rows in the same order. The CSV repeats `snapshot_id`, `as_of` and the screen text on
every row, and escapes text cells that a spreadsheet would run as formulas.

## Response

`Envelope.data = {config, releases: {token: {metric, category, release_id, period_end, period_label, product,
source_id, geographies_with_value}}, universe, matched, excluded: {reason: count}, rows: [{geo_id, name, values:
{token: {value, moe, reliability, flags} | null}}]}` with `page.total = matched`.
