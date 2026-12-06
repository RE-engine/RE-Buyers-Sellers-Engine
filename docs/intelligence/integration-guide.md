# Integration Guide: Merging `alex/agy-intelligence` into `alex/development`

Updated: 2026-12-05.
Base commit: `4234fb5`.

## 1. Design Principle: Minimal Shared Surface

To avoid merge conflicts with concurrent core-engine development on `alex/development`, all new functionality was isolated in dedicated module files:

### New dedicated files (conflict-free)
- **Configs & Registers:**
  - `configs/intelligence/corporate_expansion_events.json` (76 verified public corporate expansion events)
  - `configs/intelligence/event_county_metro_2023.json` (OMB 2023 county-to-CBSA reference)
  - `configs/intelligence/school_district_sources.yaml` (NCES CCD, EDGE GRF, Census SDRP, ACS B26001 provenance)
- **Pipelines:**
  - `pipelines/intelligence/__init__.py`
  - `pipelines/intelligence/expansion.py`
  - `pipelines/intelligence/school_districts.py`
- **Backend Schemas, Analytics & Routers:**
  - `backend/app/schemas/school_districts.py`
  - `backend/app/intelligence/school_districts.py`
  - `backend/app/api/expansion.py`
  - `backend/app/api/school_districts.py`
- **Frontend:**
  - `frontend/src/types/intelligence.ts`
  - `frontend/src/components/intelligence/EventStudyChart.tsx`
  - `frontend/src/components/intelligence/ExpansionDashboard.tsx`
  - `frontend/src/components/intelligence/PremiumChart.tsx`
  - `frontend/src/components/intelligence/SchoolDistrictDashboard.tsx`
  - `frontend/src/app/expansion/page.tsx`
  - `frontend/src/app/school-districts/page.tsx`
- **Tests, Benchmarks & Docs:**
  - `backend/tests/test_expansion_module.py`
  - `backend/tests/test_school_districts_module.py`
  - `frontend/tests/intelligence.test.tsx`
  - `scripts/benchmark_intelligence.py`
  - `docs/intelligence/corporate-expansion-progress.md`
  - `docs/intelligence/school-districts-progress.md`
  - `docs/intelligence/integration-guide.md`

### Modified module-owned files
- `backend/app/schemas/intelligence.py`: extended `EventStatus`, `TRANSITIONS`, and `ExpansionEvent` lifecycle date fields (backward compatible with all existing `test_expansion.py` tests).
- `backend/app/intelligence/expansion.py`: added `event_date_to_period`, `events_to_panel_inputs`, `advanced_event_study`, `summarize_events` while keeping `transition`, `map_geographies`, and `event_study` unchanged.

## 2. Required Shared File Changes (Total: 6 lines across 2 files)

Only two shared files have minimal edits:

1. **`backend/app/main.py` (+3 / -1 lines):**
   ```python
   from backend.app.api import admin, expansion, forecasts, reports, scenarios, school_districts, segments
   ...
   app.include_router(expansion.router)
   app.include_router(school_districts.router)
   ```
2. **`frontend/src/components/Shell.tsx` (+2 lines):**
   ```tsx
   ["/expansion/", "Expansion (Research)"],
   ["/school-districts/", "School districts"],
   ```
   *(If `alex/development` also edited `NAV` in `Shell.tsx` or router imports in `main.py`, resolve by keeping both sets of routes.)*

## 3. Optional Core Follow-Ups (Deferred to Post-Merge / Owner Approval)

These were intentionally **not** modified in shared core configs to prevent conflicts and respect open owner gates:

1. **ACS Group Quarters (`B26001`) in `configs/catalog.yaml` & `pipelines/census/acs.py`:**
   - Once P2 (D1/D2) is approved, add `B26001: [1]` under `acs.tables` in `configs/catalog.yaml` and emit `acs_group_quarters_share` (plus `acs_armed_forces_share` from already-ingested `B23025`) in `pipelines/census/acs.py` + `configs/metrics.yaml`.
   - `backend/app/api/school_districts.py` already inspects both `acs_armed_forces_share` / `acs_group_quarters_share` and raw component metrics seamlessly.
2. **Snapshot build hook in `pipelines/build.py`:**
   - Currently, `pipelines.intelligence.expansion` and `pipelines.intelligence.school_districts` write artifacts to `data/intelligence/` (or a snapshot's `v1/` directory) independently of `pipelines/build.py`.
   - After merging, optionally invoke them at the end of `pipelines/build.py` so every newly built snapshot embeds `expansion_events.parquet`, `school_district_crosswalk.parquet`, `school_district_comparability.parquet`, and `school_district_enrollment.parquet`.
3. **E2E Playwright coverage (`frontend/tests/e2e/`):**
   - Add Playwright navigation, axe accessibility, and 320px reflow checks for `/expansion/` and `/school-districts/` once a real snapshot is present under `data/` and D1–D5 / P2 approvals are granted.

## 4. Merge & Verification Checklist for `alex/development`

1. Merge `alex/agy-intelligence` into `alex/development` (resolve only `main.py` and `Shell.tsx` if concurrent route additions occurred).
2. Run backend tests: `uv run pytest`
3. Run frontend checks: `npm --prefix frontend run typecheck && npm --prefix frontend test -- --run && npm --prefix frontend run build`
4. Run module benchmarks: `uv run python scripts/benchmark_intelligence.py`
5. Against a built production snapshot (`data/processed/<snapshot_id>/v1/`):
   - Export corporate events: `uv run python -m pipelines.intelligence.expansion --metro-members data/processed/<snapshot_id>/v1/metro_members.parquet --out-dir data/processed/<snapshot_id>/v1`
   - Ingest & export NCES/EDGE/SDRP files (once D1 approved): `uv run python -m pipelines.intelligence.school_districts --grf-county <path> --ccd-membership <path> --out-dir data/processed/<snapshot_id>/v1`

## Integration status (2026-12-05)

Merged into `alex/development` by `d121174`, with follow-ups `8527d0a`, `d6fe86f` and `5c56288`. The core-engine side made these changes at integration; see `docs/progress.md`, "Integration of the intelligence modules":
- Expansion routes are behind a server-side research gate (403 `owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1`), because D5 is open.
- The register is labeled an unreviewed draft. 72 of 76 events cite only a news index, and `evidence_specific` marks them.
- `as_of` limits event-study outcomes as well as events. The `fhfa_county_annual` and `pep_metro_v2025` panels were fixed.
- `premium-analysis` is disabled as outside the school district spec. The institutional flag is `null` ("not assessed") without inputs. District detail honors `as_of` and one ACS product.
- An approval-gated NCES entry in `configs/catalog.yaml` and a build hook replace the manual CLI step for snapshots.
