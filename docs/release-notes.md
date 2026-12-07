# Release notes: internal MVP, release candidate v3 (2026-12-06)

**Branch:** `alex/integration-2026-12-06-v3`. Local only; not pushed or merged.

**Composition:**
- `alex/development` at `9fded20`, merged with `alex/backend-intelligence` at `4e598f0`;
- the release documentation;
- `alex/development` re-merged at `cd0f370` (Antigravity's accessibility fixes, `80b2f4b`).

**Data:** snapshot `snap-5fee0f4b1d90352f`, transform version 5, forecast version 6.

**Status:** an internal research MVP on free public data. No owner decision is approved
([matrix](owner-decision-matrix.md)). Forecasts, indices and segments are experimental.

## What is in it

- **Data.**
  - Census ACS (1- and 5-year) and PEP; IRS SOI migration; FHFA HPI (including derived indexes for divided metros
    and county annual indexes); HMDA 2024 nationwide.
  - BLS LAUS (states plus a keyless sample) and QCEW; Census building permits; Freddie Mac PMMS; OMB 2023 metros
    and Census boundaries.
  - About 6.5 million observations, each with its MOE, flags, missing reason, lineage and availability basis.
- **Exploration.** Profiles, comparison with overlap-aware significance tests, map, rankings, historical as-of
  replay, screening with CSV export, distribution and relationship analytics, data quality and freshness, reports.
- **Analysis.** Experimental property-value forecasts under 12 months (at most 6.9 months on this snapshot), with
  walk-forward evaluation and an immutable ledger. Also:
  - seven experimental descriptive indices;
  - segments and peers;
  - price-decline history;
  - rent-against-buy, seller-proceeds and mortgage arithmetic on user-stated assumptions only.
- **Research modules behind gates.** Corporate expansion answers 403 without `RE_RESEARCH_PREVIEW=1`. School
  districts are ACS resident profiles only; the premium study stays disabled.

## New in this candidate

- **Median gross rent and median real estate taxes** (ACS B25064, B25103), 2021–2025.
  - Census cap codes are verified against every held file, and their rows are flagged. Any future
    open-interval code the engine does not know is flagged `unrecognized_censoring_code`.
- **Fix.** Distribution and relationship statistics no longer treat capped medians ("$250,000+", "$3,500+") as
  exact values. They are left out and counted (`excluded_censored`).
- **Fix.** Backups were refused forever once any refresh had run, because the check tested whether the lock file
  existed. It now tests the lock itself.
- **Frontend (Antigravity).**
  - The 13 browser failures of candidate v2 are fixed (Watch button label, 320 px reflow).
  - Screen, analytics, quality, risk, calculator and availability-metadata views are wired to the v5 API.
  - Accessibility and reflow tests now cover the screener, workspace, reports and historical replay.
- **Docs.** [Owner decision matrix](owner-decision-matrix.md);
  [acquisition plans](research/acquisition-plans.md) for the seven remaining data gaps.

## Validation (`validate.sh --audit` on this candidate, isolated v5 data build)

| Check | Result |
|---|---|
| Lockfile, Python environment | Pass |
| Backend tests | 308 passed |
| Typecheck; frontend unit tests; production build | Pass; 47 passed; pass |
| Real-data route sweep (no 5xx, no look-ahead, horizons under 12 months, every metric catalogued) | No failures |
| Browser journeys, accessibility (axe, WCAG 2.1 A/AA) and 320 px reflow | 68 passed, 0 failed, 1 skipped (the performance test, run by the benchmark instead) |
| `pip-audit`, `npm audit` | No known vulnerabilities |
| Benchmarks | All standard API queries under 0.75 s; map 0.89 s warm (target 3 s); pages 0.10–0.25 s warm; peak RSS 224 MB |
| Rebuild reproducibility | The isolated build matches the working build: 6,476,627 rows, identical content hash |
| Backup | Create, restore and verify on the real record: 2,033 files, no problems |
| Data quality | 426 series: 374 ok, 28 unreliable, 17 incomplete, 7 undated, 7 unavailable (by design) |

`validate.sh --audit` ends "all checks passed".

**Resolved during integration.** The first run of this candidate, at `797516b`, had 3 accessibility failures. They
were fixed by Antigravity in `80b2f4b`:

| Page | axe rule | Element |
|---|---|---|
| `/data/` | `scrollable-region-focusable` (serious) | A `max-h-80 overflow-auto` region without keyboard focus |
| `/screener/` | `select-name` (critical) | A select without an accessible name |
| `/history/` | `label` (critical) | The date input with value `2026-04-01` has no label |

No test was weakened or skipped to reach these results.
