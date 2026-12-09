# API quickstart

The API serves aggregate public data from one immutable snapshot at a time, on loopback by default. Start it with
`bash scripts/dev.sh` (or `uv run python -m backend.app.main`) and open the OpenAPI reference at
`http://127.0.0.1:8000/api/v1/docs`. Route contracts for the frontend are in
[intelligence/backend-api-changes-2026-12-06.md](intelligence/backend-api-changes-2026-12-06.md).

## How a request is answered

```mermaid
flowchart LR
  R[GET /api/v1/...] --> M[middleware: request id, host check, rate limit, ETag]
  M --> S[snapshot: CURRENT or ?snapshot=]
  S --> Q[DuckDB over that snapshot's Parquet]
  Q --> P[one release per metric: latest period, then availability, then product precedence, then release id]
  P --> A{as_of?}
  A -- yes --> F[only rows with available_from <= as_of; undated releases listed in excluded_undated_releases]
  A -- no --> E[Envelope]
  F --> E
```

Every data response is an envelope: `{snapshot_id, available_as_of, attribution, data, page, notes}`. Missing values
are `null` with a `missing_reason`, never zero. Show `attribution` with the data.

## Examples

```bash
API=http://127.0.0.1:8000/api/v1

# One area, everything published, and its provenance
curl "$API/geographies/metro/12420/profile"

# What was known on a date (point in time)
curl "$API/geographies/county/48453/profile?as_of=2024-06-30"

# Counties with a median home value under $400k and at least 50,000 residents, cheapest first
curl "$API/screen?filter=acs_median_home_value:lt:400000&filter=pep_population:gte:50000&sort=acs_median_home_value:asc"

# The same screen as CSV, every match
curl -o screen.csv "$API/screen.csv?filter=acs_median_home_value:lt:400000&filter=pep_population:gte:50000"

# How a metric is distributed across counties, with robust outliers
curl "$API/analytics/distribution?metric=acs_median_home_value"

# How two metrics move together across counties (Pearson with interval, Spearman, scatter points)
curl "$API/analytics/relationship?x=acs_median_home_value&y=acs_median_household_income"

# Deepest past price decline in a metro, and where a 15% fall would sit among all markets
curl "$API/geographies/metro/12420/risk?shock_pct=-15"

# Rent against buy on your own assumptions (none is assumed for you)
curl "$API/calculators/rent-vs-buy?price=350000&monthly_rent=2100&rate_pct=6.5&appreciation_pct=3&rent_growth_pct=3&investment_return_pct=5&horizon_years=7"

# Counties where renters pay a median of at least $1,500 (ACS B25064; "$3,500+" caps are flagged top_coded)
curl "$API/screen?geo_type=county&filter=acs_median_gross_rent:gte:1500&column=acs_median_real_estate_taxes&sort=acs_median_gross_rent:desc"

# Which series are unreliable, incomplete, undated or stale, and what is held back by approval gates
curl "$API/data/quality?state=unreliable"
```

## PRD endpoints and where they are implemented

The PRD (section 16) sketches `/markets/{id}/...` routes. The API serves the same functions under
`/geographies/{geo_type}/{geo_id}/...`, because a bare ID is ambiguous: county 48453 and a school district can
share digits. No alias routes are provided. Interactive documentation is at `/api/v1/docs`.

| PRD | Implemented (prefix `/api/v1`) |
|---|---|
| `GET /geographies` | `GET /geographies?q=` (search) |
| `GET /markets/{id}/profile`, `/demographics`, `/buyers`, `/housing` | `GET /geographies/{type}/{id}/profile`: every latest value, grouped by source (ACS, HMDA, BLS, FHFA, IRS and others); the web app arranges them into buyer, homeowner, housing and migration tabs |
| `GET /markets/{id}/mobility`, `/migration` | `GET /geographies/{type}/{id}/migration`; ACS mobility rows are in `/profile` |
| `GET /markets/{id}/forecasts` | `GET /geographies/{type}/{id}/forecasts` |
| `GET /markets/{id}/indices` | `GET /geographies/{type}/{id}/indices`, `GET /indices/{index}` |
| `GET /markets/{id}/segments` | `GET /geographies/{type}/{id}/segment`, `GET /segments` |
| `GET /markets/compare` | `GET /compare?geo=a&geo=b` (CSV: `/compare/export.csv`) |
| `GET /markets/rankings` | `GET /rankings` |
| `GET /models`, `/models/{id}/evaluation` | `GET /forecasts/targets`, `GET /forecasts/evaluations` |
| `GET /sources` | `GET /coverage/sources`, `GET /snapshots/{id}/releases` |
| `POST /scenarios` | `GET /scenarios/mortgage` (stateless arithmetic, so GET) |
| `POST /reports` | `GET /reports/market/{type}/{id}?format=html\|json` |
| `POST /data/refresh` | `POST /data/refresh` (loopback and token restricted) |
| `GET /health` | `GET /health` |

In the web app, a comparison link is `/compare/?geos=a,b,c`. The API's repeated form `?geo=a&geo=b&geo=c` is
also accepted and is rewritten to `geos`.

## Rules a client should follow

- Treat forecasts, indices and segments as experimental; their notes say so and the UI must too.
- Do not join values from different releases or products; the API returns the release used.
- A `cv:unreliable` flag or `reliability: unreliable` means the margin of error is large relative to the value.
- `top_coded`, `bottom_coded` or `unrecognized_censoring_code` mean the value is a Census cap code (for example
  3,501 for "$3,500+"), not a measurement. Show it as "$3,500+"; analytics statistics leave it out (`excluded_censored`).
- Restricted sources (Realtor.com) and research-preview routes (corporate expansion) stay off until their owner
  decisions are made; the API answers 403 or holds no data for them.
