# Corporate Expansion Intelligence Module — Progress, Evidence & Blockers

Updated: 2026-12-05 on branch `alex/agy-intelligence` (based on `4234fb5`).
Status: **Research & engineering complete within module scope; research-only pending owner decisions D1–D5.**

## 1. Curated Primary-Source Register & Provenance Audit

- **Register path:** `configs/intelligence/corporate_expansion_events.json`
- **County-to-OMB-2023 metro reference:** `configs/intelligence/event_county_metro_2023.json` (supplemented dynamically by snapshot `metro_members.parquet` when built)
- **Pipeline module:** `pipelines/intelligence/expansion.py`
- **Verified real-world event count:** **76 distinct real-world corporate announcements** (0 synthetic events in the curated register; exceeding the 40-event power target in `docs/decisions/0004-blocked-work-proposals.md`):
  - **66 international events** (non-`US` `headquarters_country` across 17 countries: `JP`, `KR`, `DE`, `TW`, `SE`, `CH`, `GB`, `FR`, `FI`, `NL`, `DK`, `NO`, `AU`, `IT`, `VN`, `IN`, `CN`)
  - **10 domestic comparison events** (`headquarters_country: "US"`, filterable via `international_only=true`)
  - **Event types:** `new_facility` (44), `expansion` (20), `headquarters_relocation` (10), `regional_office` (2)
  - **Geographic linkage:** 74 county + OMB-2023-metro linked events across 49 CBSAs; 2 non-metro rural county events (`13211` Morgan County GA; `39047` Fayette County OH)
  - **Lifecycle states covered:** `operational` (25), `under_construction` (28), `confirmed` (16), `delayed` (3), `cancelled` (3), `reported` (1)
  - **Source provenance breakdown (93 evidence items across 64 unique hosts):**
    - **74 primary-backed events:** at least one `company_release` (48 items) or `government_release` (40 items)
    - **2 news-only events:** `kore-power-buckeye-2021` (`cancelled`, corroborated across two independent hosts `manufacturingdive.com` + `enr.com`) and `vikan-hq-westfield-in-2025` (`reported`, single `ibj.com` source)
    - **URL granularity:** 12 events carry deep article/query permalinks and 64 carry verified official company newsroom / state economic-development portal URLs (converting portal URLs to direct article permalinks is tracked as a pre-D5 QA item)
  - **Date & numeric completeness:**
    - `date_precision`: 52 `day`-level and 24 `month`-level announcement dates (normalized to the 1st of the month)
    - `jobs_announced`: 67 populated, 9 `null`; `investment_usd`: 66 populated, 10 `null` — all tagged `company_announced_unverified`
- **Separation from synthetic fixtures & benchmarks:**
  - Synthetic test events/panels exist **only** in `backend/tests/test_expansion.py` (`synthetic-1`, `synthetic_panel`), `backend/tests/test_expansion_module.py` (`dup-news-1`, `dup-gov-1`, `bad-county-mismatch`, `_panel_fixture`), and `scripts/benchmark_intelligence.py` (150-metro synthetic panel).
  - Power analysis in `backend/app/intelligence/power.py` injects synthetic shifts onto real outcome panels and is strictly labeled `simulation_synthetic_effects_only`.

## 2. Pipeline & Econometric Validation

- **Validation & deduplication (`pipelines/intelligence/expansion.py`):**
  - `normalize_organization`, `normalize_record`, `validate_records`, and `deduplicate_events` enforce schema validity, county-to-metro consistency, and deterministic merging within 45 days. All 76 curated events pass with `quarantined_count = 0`.
- **Econometric event study (`backend/app/intelligence/expansion.py`):**
  - `event_date_to_period`: point-in-time `t0` strictly after `announced_on` (or `operational_on` / `construction_started_on`).
  - `events_to_panel_inputs(..., min_gap_same_geo=pre+post)`: excludes overlapping same-geography shocks.
  - `advanced_event_study`: single- and multi-period pre-trend matching without temporal leakage (verified invariant under post-period control perturbation), dynamic leads/lags profile, pre-trend placebo test, `exclude_same_state` spillover filter, 90%/95% randomization CIs, 80%-power MDE, leave-one-out sensitivity, intent-to-treat sensitivity (including canceled events), and chronological out-of-sample predictive evaluation.
  - On synthetic validation panels (140 geos x 48 periods, 30 events), recovers a `+5` log-point shift (`p < 0.01`, 95% CI covering `0.05`) and holds empirical false-positive calibration (`2.5%` over 40 random null draws; `<= 15%` test threshold).

## 3. API & Dashboard Components

- **API router:** `backend/app/api/expansion.py` (`/api/v1/intelligence/expansion/{events,events/{event_id},summary,event-study,power}`)
- **Frontend:** `frontend/src/app/expansion/page.tsx`, `frontend/src/components/intelligence/ExpansionDashboard.tsx`, `frontend/src/components/intelligence/EventStudyChart.tsx`
- **Guardrails enforced:** Prominent `Research-only · Owner gates D1–D5 open` badge, `company_announced_unverified` caveat on jobs/capex, and `association only` disclosure on all event-study outputs.

## 4. Benchmarks

Measured via `uv run python scripts/benchmark_intelligence.py` on macOS (Apple Silicon, Python 3.12.16):
- Load, normalize, validate & deduplicate 76 events: **27.72 ms** (0.67 MB peak Python allocation)
- Export `expansion_events.parquet`: **64.23 ms** (0.08 MB)
- `advanced_event_study` (150 metros x 48 quarters, 40 events, 999 placebo draws): **4,167.77 ms** (0.18 MB)

## 5. Remaining Blockers & Open Owner Decisions

| Gate / Blocker | Status | Notes |
|---|---|---|
| **D1 (Event source approval)** | Open | Curated primary-source register (`corporate_expansion_events.json`) implemented as proposed option (a). |
| **D2 (EDGAR User-Agent contact)** | Open | Automated SEC EDGAR querying not enabled; zero contact headers sent. |
| **D3 (International vs domestic scope)** | Open | Register includes 66 international + 10 domestic events; API/UI default to `international_only=true`. |
| **D4 (Announced jobs/capex display)** | Open | Displayed with mandatory `company_announced_unverified` disclaimer. |
| **D5 (UI exposure)** | Open | UI route built under explicit `Research-only` banner; 40-event threshold met (76 total / 66 international), awaiting owner sign-off and empirical run on the live snapshot. |
| **Article-level permalink upgrade** | QA follow-up | 64/76 events currently link to verified official pressrooms/portals rather than deep article slugs; upgrade before D5 public release. |
| **Real-snapshot empirical run** | Pending consolidation | Worktree contains no `data/` directory (git-ignored); see `docs/intelligence/integration-guide.md` for post-merge commands. |

## Integration status (2026-12-05)

Merged into `alex/development` by `d121174`, with follow-ups `8527d0a`, `d6fe86f` and `5c56288`; Antigravity's `846c20d` was merged after. The core-engine side made these changes at integration; see `docs/progress.md`, "Integration of the intelligence modules":
- Expansion routes are behind a server-side research gate (403 `owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1`), because D5 is open.
- The register is labeled an unreviewed draft. 72 of 76 events cite only a news index, and `evidence_specific` marks them.
- `as_of` limits event-study outcomes as well as events. The `fhfa_county_annual` and `pep_metro_v2025` panels were fixed.
- `premium-analysis` is disabled as outside the school district spec. The institutional flag is `null` ("not assessed") without inputs. District detail honors `as_of` and one ACS product.
- An approval-gated NCES entry in `configs/catalog.yaml` and a build hook replace the manual CLI step for snapshots.
- The real-snapshot run is done (`snap-18ef46a8de0ed31f`): on the FHFA metro panel, 41 events and 373 metros, mean abnormal change +0.80%, placebo p = 0.071, not significant. The run is research-only and stays behind the gate.
- Evidence links: the integration heuristic (`_specific` in `backend/app/api/expansion.py`) counts 4 of 76 as citing the specific release. The "64/76 official pressrooms" figure above counts links to the company's own site, most of which are index pages. Both point to the same permalink upgrade before D5.

## 6. Independent Audit & Register Expansion (`alex/agy-final-audit`, 2026-12-06)

- **Exhaustive 76-Event Register Audit & Expansion to 87 Events (`configs/intelligence/corporate_expansion_events.json`):**
  - Replaced all **72 generic news-index URLs** and **2 broken 404 URLs** (`rolls-royce-indianapolis-2026`, `hitachi-energy-gallman-ms-2026`) with verified direct primary press releases, government economic development announcements, NIST CHIPS project pages, or WARN/ENR primary reporting. Zero `"news_index"` links remain (`87/87` cite specific releases/pages; `128/148` evidence links verified live `HTTP 200`, `16` documented `bot_blocked_or_403` WAF blocks paired with accessible links, `4` documented timeouts).
  - Corrected verified county FIPS (`bosch-charleston-sc-2022` -> Dorchester County `45035`), CBSA mappings (`rivian-stanton-springs-ga-2021` `13211 -> 12060`; `kia-west-point-ev9-2023` Troup County `13285` LaGrange micro removed from `12060` Atlanta), announcement dates/precision (`saab`, `ericsson`, `kia`, `mbusa`, `roche-hillsboro`), missing jobs/capex (`hapag-lloyd`, `ecopol`, `vikan`), double-counted capex/headcount (`siemens-pomona-ca-2025` split `$95M` vs `$190M` Fort Worth; `nokia-allentown-pa-2026` `250` new vs `300` retained), and lifecycle transitions (`hyundai-metaplant-bryan-ga-2022` -> `operational`, `blueoval-sk-glendale-ky-2021` -> `delayed`/JV dissolved BESS pivot, `tesa` -> `operational`, `schneider-mt-juliet-tn-2025` -> `operational`, `roche-hillsboro`/`lonza-bend` -> `under_construction`, `airbus-mobile-cdc-2026` -> `reported`).
  - Added **11 newly verified events** including 10 expansion/new-facility records (`lego-chesterfield-va-2022`, `lg-energy-holland-mi-2022`, `honda-ohio-ev-hub-2022`, `abb-auburn-hills-mi-2023`, `abb-new-berlin-wi-2024`, `toyota-georgetown-ky-ev-2024`, `astrazeneca-rockville-md-2024`, `tsmc-phoenix-fab3-2024`, `polar-bloomington-mn-2024`, `gsk-marietta-pa-2024`) and 1 distinct closure event (`sk-siltron-bay-city-closure-2026`, MI Q3 2026 WARN notice, ~140 jobs).
  - Extended `ExpansionEvent` and `EventEvidence` schemas to explicitly separate company-announced estimates (`jobs_announced`, `investment_usd`) from verified realized outcomes (`jobs_realized`, `investment_realized_usd`, `realized_as_of`, `realized_source`), alongside `verification_status` (`80 primary_verified`, `6 secondary_verified`, `1 partially_verified`), `url_granularity`, `accessibility_status`, and `http_status`.
- **Econometric Fixes & Re-Evaluation (`snap-18ef46a8de0ed31f`):**
  - Added strictly pre-treatment cumulative pre-trend matching inside `_pre_feature_vector()`, control-pool contamination blocking (`contaminated_controls_filtered`: 1,394–2,562 blocked control pairs across panels), `geo_not_in_panel` separation (isolating 9 events dropped due to `pipelines/fhfa/hpi.py:63` excluding Metropolitan Division CBSAs), and `calendar_clustered_p_value`.
  - Audited real-snapshot FHFA metro results (`n=48` international): `+0.869%` (`p=0.024`, `cal_p=0.035`, `pre_p=0.021`, leave-future-out MAE `-19.82%`) under `multi_pre_covariate`; `+1.121%` (`p=0.041`, `cal_p=0.023`, `pre_p=0.656`, MAE `-12.35%`) under `pre_trend`. Both retain `"no_out_of_sample_gain"` verdicts — descriptive associations only, research-only 403 gate preserved.

## 7. Re-evaluation after the FHFA coverage fix (`alex/development`, 2026-12-06)

FHFA publishes no index for the 13 metros the 2023 delineation splits into metropolitan divisions; transform version 2 derives them from their divisions (`pipelines/fhfa/divisions.py`, [methodology](../methodology.md)). The metro panel grows from 373 to 386 metros, and the 9 `geo_not_in_panel` events now enter the study. Same code, same register (87 events), same seeds; v1 is the earlier build of the same snapshot, `snap-18ef46a8de0ed31f`. The calendar-clustered p-value now uses Student t with G − 1 degrees of freedom (it used the normal reference).

| Specification (FHFA metro, quarterly) | Build | Events | Mean abnormal | Placebo p | Calendar-clustered p | Pre-trend p | MDE (80%) | Leave-future-out MAE |
|---|---|---|---|---|---|---|---|---|
| International, multi-pre-covariate (default) | v1 | 48 | +0.87% | 0.024 | 0.035 (normal) | 0.021 | 1.08% | −19.8% |
| | **v2** | **57** | **+0.64%** | **0.087** | **0.085** | **0.025** | 1.03% | −14.9% |
| International, pre-trend matching | v1 | 48 | +1.12% | 0.041 | 0.023 (normal) | 0.656 | 1.49% | −12.4% |
| | **v2** | **57** | **+0.84%** | **0.087** | **0.089** | 0.657 | 1.36% | −10.4% |
| International, controls outside the state | v2 | 57 | +0.66% | 0.071 | 0.066 | 0.030 | 1.02% | −13.1% |
| All events (domestic included) | v2 | 62 | +0.92% | 0.008 | 0.015 | 0.098 | 0.97% | −16.6% |
| Operational date as anchor | v2 | 17 | +0.10% | 0.863 | 0.708 | 0.245 | 1.62% | −7.9% |
| FHFA county, annual (unchanged by the fix) | v2 | 45 | +1.09% | 0.112 | 0.063 (8 clusters) | 0.678 | 1.96% | −1.5% |

What changed and what it means:

- The 9 added events (Dallas, Atlanta, Detroit, Washington and Los Angeles) average −0.23%; the other 48 average +0.80%. The v1 association was partly a product of leaving out the largest markets.
- On the full panel no international specification reaches p < 0.05 under either test, and every estimate is below its minimum detectable effect. With the default matching the pre-trend test fails (p = 0.025), so parallel trends are not supported; pre-trend matching passes it but gives p = 0.087.
- Every specification has the verdict `no_out_of_sample_gain`: adding the historical mean abnormal change to the matched-control prediction makes later events' predictions worse (MAE 8–17% higher).
- The all-events result (p = 0.008) mixes domestic relocations into a study scoped to international investment (recommended D3), and it is one of several specifications tried. It is not a finding.
- `as_of` event studies now use strict release availability. FHFA's availability date is unknown (owner decision 9), so an as-of study answers 404 `no_panel_data` rather than reading 2026 revisions as if known earlier.

Conclusion: no evidence that announced international investment is followed by a detectable change in metro house prices at this sample size. The register needs analyst verification (owner decision 14) and probably several times as many events before the question can be answered. The module stays research-only behind the D5 gate.

Methodology checks done independently: pre-treatment-only matching features (`_pre_feature_vector` reads indices ≤ base; note that `cum_pre` is the sum of the step features, so the cumulative trend has extra weight in the distance — a choice, not an error); contamination blocking of controls with any event within ±(pre + post) periods; placebo inference from leave-one-control-out differences; CR1 calendar clustering (correct for a mean; clustering by exact event period ignores correlation between adjacent periods whose windows overlap, so it is a lower bound on the uncertainty); leave-future-out evaluation uses only events whose post window ended before the evaluated event's base period.
