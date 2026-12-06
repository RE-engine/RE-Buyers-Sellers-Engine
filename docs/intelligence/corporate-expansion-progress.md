# Corporate Expansion Intelligence Module — Progress, Evidence & Blockers

Updated: 2026-12-05 on branch `alex/agy-intelligence` (based on `4234fb5`).
Status: **Research & engineering complete within module scope; research-only pending owner decisions D1–D5.**

## 1. Curated Primary-Source Register & Pipeline

- **Register path:** `configs/intelligence/corporate_expansion_events.json`
- **County-to-OMB-2023 metro reference:** `configs/intelligence/event_county_metro_2023.json` (supplemented dynamically by snapshot `metro_members.parquet` when built)
- **Pipeline module:** `pipelines/intelligence/expansion.py`
- **Verified event count:** **76 distinct events** (exceeding the 40-event power target from `docs/decisions/0004-blocked-work-proposals.md`), comprising:
  - **66 international events** (non-`US` `headquarters_country` across `JP`, `KR`, `DE`, `TW`, `SE`, `CH`, `GB`, `FR`, `FI`, `NL`, `DK`, `NO`, `AU`, `IT`, `VN`, `IN`, `CN`)
  - **10 domestic comparison events** (`headquarters_country: "US"`, cleanly filterable via `international_only=true`)
  - **Event types:** `headquarters_relocation` (10), `new_facility` (43), `expansion` (20), `regional_office` (3)
  - **Geographic linkage:** 74 county+OMB-2023-metro linked events across 49 CBSAs; 2 non-metro rural county events (`13211` Morgan County GA; `39047` Fayette County OH)
  - **Lifecycle states covered:** `operational` (25), `under_construction` (28), `confirmed` (17), `delayed` (3), `cancelled` (3), `reported` (1)
  - **Milestone separation:** Distinct fields for `announced_on`, `expected_start`, `construction_started_on`, `opened_on`, `operational_on`, `delayed_on`, `revised_on`, and `cancelled_on`, with chronological date-order enforcement in `ExpansionEvent`.
  - **Revisions & cancellations tracked:** Canceled projects (FREYR Battery Coweta County GA, KORE Power Buckeye AZ, Meyer Burger Colorado Springs CO), delayed timelines (Samsung Taylor TX, Intel New Albany OH, VinFast Chatham County NC), and scope revisions (Foxconn Mount Pleasant WI, Ford Marshall MI, Samsung SDI New Carlisle IN, Eli Lilly Lebanon IN, Toyota Liberty NC).
- **Pipeline validation & deduplication:**
  - `normalize_organization`, `normalize_record`, `validate_records`, and `deduplicate_events` enforce schema validity, county-to-metro consistency, and deterministic merging of overlapping reports within 45 days.
  - All 76 curated events pass validation with `quarantined_count = 0`.
  - All `jobs_announced` and `investment_usd` figures carry `jobs_label: "company_announced_unverified"`.

## 2. Econometric Event-Study & Statistical Findings

Implemented in `backend/app/intelligence/expansion.py` (`event_date_to_period`, `events_to_panel_inputs`, `advanced_event_study`, `summarize_events`):

- **Point-in-time anchoring:** `event_date_to_period` maps `announced_on` (or `operational_on` / `construction_started_on`) strictly to the first period whose start date is strictly after the public date.
- **Temporal leakage prevention:** Control matching (`pre_trend` and `multi_pre_covariate`) uses only observations at or before `base = t0 - 1` (verified by invariance tests under post-period control perturbation).
- **Overlapping events & spillover controls:** `events_to_panel_inputs(..., min_gap_same_geo=pre+post)` excludes overlapping same-geography shocks; `exclude_same_state=True` restricts controls to out-of-state markets.
- **Diagnostics & uncertainty:** Dynamic event-time profile (`k = -pre .. post-1`), pre-trend placebo p-value, 90%/95% randomization CIs, 80%-power Minimum Detectable Effect (MDE), leave-one-out sensitivity range, intent-to-treat sensitivity (including canceled events), and chronological out-of-sample predictive usefulness evaluation (`_evaluate_predictive_usefulness`).
- **Statistical validation (synthetic/fixture verification):**
  - On a 140-geography x 48-period panel with 30 events and +5 log-point injected shift, `advanced_event_study` recovered the +5.0 log-point shift (`p < 0.01`, 95% CI covering 0.05, out-of-sample MAE improvement > 0).
  - Across 20 Monte Carlo null trials, empirical false-positive rate remained well-calibrated (`<= 0.15`; 2.5% observed over 40 trials).
  - Power simulations (`power.py`, synthetic effects only) remain clearly tagged `simulation_synthetic_effects_only` and are never presented as empirical evidence.

## 3. API & Dashboard Components

- **API router:** `backend/app/api/expansion.py` (`/api/v1/intelligence/expansion/{events,events/{event_id},summary,event-study,power}`)
- **Frontend:** `frontend/src/app/expansion/page.tsx`, `frontend/src/components/intelligence/ExpansionDashboard.tsx`, `frontend/src/components/intelligence/EventStudyChart.tsx`
- **Guardrails enforced:** Prominent `Research-only · Owner gates D1–D5 open` badge, "company-announced, unverified" caveat on jobs/capex, and "association only, not causal" disclosure on all event-study outputs.

## 4. Benchmarks

Measured via `uv run python scripts/benchmark_intelligence.py` on macOS (Apple Silicon, Python 3.12.16):
- Load, normalize, validate & deduplicate 76 events: **27.72 ms** (0.67 MB peak Python allocation)
- Export `expansion_events.parquet`: **64.23 ms** (0.08 MB)
- `advanced_event_study` (150 metros x 48 quarters, 40 events, 999 placebo draws): **4,167.77 ms** (0.18 MB)

## 5. Remaining Blockers & Open Owner Decisions

| Gate / Blocker | Status | Notes |
|---|---|---|
| **D1 (Event source approval)** | Open | Curated primary-source register (`corporate_expansion_events.json`) implemented and validated as proposed option (a). |
| **D2 (EDGAR User-Agent contact)** | Open | Automated SEC EDGAR querying not enabled; zero contact headers sent. |
| **D3 (International vs domestic scope)** | Open | Register includes 66 international + 10 domestic events; API/UI default to `international_only=true`. |
| **D4 (Announced jobs/capex display)** | Open | Displayed with mandatory `company_announced_unverified` disclaimer. |
| **D5 (UI exposure)** | Open | UI route built under explicit `Research-only` banner; 40-event threshold met (76 total / 66 international), awaiting owner sign-off and empirical run on production snapshot `snap-91d89872f4c90d81`. |
| **Real-snapshot empirical run** | Pending local `data/` | Worktree contains no `data/` raw/processed snapshot (`data/` is git-ignored); running `scripts/ingest.py` + `pipelines.build` + `/api/v1/intelligence/expansion/event-study` will produce empirical coefficients on real FHFA/PEP history. |

## Integration status (2026-12-05)

Merged into `alex/development` by `d121174`, with follow-ups `8527d0a`, `d6fe86f` and `5c56288`. The core-engine side made these changes at integration; see `docs/progress.md`, "Integration of the intelligence modules":
- Expansion routes are behind a server-side research gate (403 `owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1`), because D5 is open.
- The register is labeled an unreviewed draft. 72 of 76 events cite only a news index, and `evidence_specific` marks them.
- `as_of` limits event-study outcomes as well as events. The `fhfa_county_annual` and `pep_metro_v2025` panels were fixed.
- `premium-analysis` is disabled as outside the school district spec. The institutional flag is `null` ("not assessed") without inputs. District detail honors `as_of` and one ACS product.
- An approval-gated NCES entry in `configs/catalog.yaml` and a build hook replace the manual CLI step for snapshots.
