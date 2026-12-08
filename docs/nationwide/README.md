# Nationwide expansion: status (branch `alex/nationwide-backend`, 2026-12-07)

Baseline preserved: release candidate v3 at `644f194` and validated snapshot `snap-5fee0f4b1d90352f` are untouched.
Every change here is additive; nothing is merged into `main`.

| Area | State | Where |
|---|---|---|
| Source discovery, 20 targets, categories A–E | Done; register served at `/api/v1/coverage/sources` | [data-sources.md](data-sources.md), `configs/source_registry.yaml` |
| Geography: 50 states + DC (+ PR) at state, county, metro, micro, county subdivision, place, ZCTA, USPS ZIP/ZIP3, tract, block group, permit office | Built; vintages kept apart; ZIP ≠ ZCTA | [geography.md](geography.md) |
| ACS housing and demographics (10 more tables) | Integrated at every level above | `pipelines/census/acs.py` |
| FHFA developmental HPIs (ZIP5, ZIP3, tract) and UAD appraisal aggregates | Integrated, labelled as index / appraised value | `pipelines/fhfa/` |
| Construction: BPS by county and by permit-issuing jurisdiction | Integrated | `pipelines/census/bps*.py` |
| Coverage registry (availability, reliability, usability per source × metric × type × vintage) | Measured at build time | `/api/v1/coverage/registry`, `pipelines/coverage.py` |
| Small-area API (profiles, search, nearest, series, rankings, export) | Done; contract for the frontend | [api-contract.md](api-contract.md) |
| Parcels and transactions | Contracts, cleaning rules and area statistics built and tested; **no source authorized** | [parcels-transactions.md](parcels-transactions.md), `pipelines/property/` |
| Listings, inventory, days on market, rents from listings | Gated (decisions 18, N1; Zillow terms to verify) | data-sources.md |
| HUD FMR/SAFMR | Gated (decision 24, preserved) | data-sources.md |
| Schools: premium and outcome modules | Gated (D3, decisions 16, 23); no change | `docs/intelligence/` |
| Corporate expansion | Existing 87-event research register unchanged and research-only; collection architecture in the spec | `docs/specs/international-corporate-expansion.md` |
| Unrevised history | Own archive accrues: every raw release is content-addressed and kept; ALFRED needs a free key (N4) | `docs/operations.md` |
| Forecasting | Unchanged: horizons under 12 months, no re-tuning on exhausted holdouts; small-area forecasts not started (below) | `docs/research/model-evaluation.md` |
| Storage and performance | Within budget; build temp capped | [storage.md](storage.md) |

## Small-area forecasting: not started, and why

Tract and ZCTA ACS values are 5-year averages (overlapping windows, one release a year), FHFA ZIP/tract indexes are
annual and developmental, and UAD tract values are appraisal aggregates with suppression. None gives a sub-annual
series with a clean holdout, so a small-area forecast now would be either an annual forecast beyond the 12-month
limit or a model tuned on too few points. Prerequisites: a monthly or quarterly small-area price or listing series
(a gated source, N1–N3), at least 8 years of it, and an untouched holdout set aside before any model is fitted.

## Owner decisions that unblock the next work

| Decision | Unblocks |
|---|---|
| 18 (existing) | Realtor.com inventory, days on market, price cuts |
| 24 (existing) | HUD FMR and SAFMR rent benchmarks |
| 7 (existing) | BLS LAUS for every county and metro (free key) |
| N1 | Redfin aggregates: confirm non-commercial use or obtain permission |
| N2 | Nationwide parcels or deeds: a paid licence (outside the $0 budget) |
| N3 | County open-data transactions, approved one jurisdiction at a time after a terms review |
| N4 | Free keys or a contact User-Agent: FRED/ALFRED vintages, HUD-USPS crosswalk, SEC EDGAR |
