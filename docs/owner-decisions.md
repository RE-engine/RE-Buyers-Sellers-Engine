# Outstanding owner decisions

Updated 2026-12-06 after the core audit, the merge of Antigravity's final audit and the fixes to the defects it reported, on `alex/development`; items 13, 18 and 19 updated on `alex/backend-intelligence` (new data sources, market indices, freshness monitor). **No owner approval is recorded.** Every item below is open. The detailed options and evidence are in [0001](decisions/0001-release-scope.md), [0003](decisions/0003-frontend-stack.md) and [0004](decisions/0004-blocked-work-proposals.md). Every option stays within the $0 budget, aggregate research scope, sub-12-month property-value horizon and experimental labeling of forecasts.

## Needed for an MVP release

| # | Decision | Recommendation | If it stays open |
|---|---|---|---|
| 1 | **Release scope** (0001 gates): sample markets, hardware and first-download budget, descriptive-versus-forecast MVP split, metric definitions, display policies, workflow benchmark owner | Approve the scope resolutions in 0001 §1–10 as built: national coverage, July 2023 OMB metros, $0, Apple M2 8 GB as reference hardware | No release can claim approval. The engineering is ready ([progress](progress.md#mvp-release-readiness)) |
| 2 | **Property-value forecast target** (FHFA HPI change, 1–3 quarters, at most about 7 months after the data date) | Approve as *experimental, retrospective evidence only*. Purchase-only index: test skill 0.40–0.47 against no change, DM p < 0.01; 80% interval coverage 0.75–0.80, each within about one clustered standard error (0.02–0.08) of nominal ([evaluation](research/model-evaluation.md)) | Shown, labeled experimental and "pending approval" |
| 3 | **Population forecast target** (PEP, 1 year) | Approve one year only, as experimental; it passes on 3 test origins, which is thin. Leave 2–5 years unjudged | As above; 2–5 years stay "insufficient" |
| 4 | **Frontend stack** (0003, P6) | Approve Next.js static export + FastAPI + MapLibre, no external tiles | Works as built; the decision record stays "proposed" |
| 5 | **Research modules**: keep corporate expansion hidden (P1 D5) and school districts without NCES data (P2 D1) for the MVP | Keep both as they are for the MVP | Already enforced: expansion answers 403 without `RE_RESEARCH_PREVIEW=1` |
| 6 | **Reliability display policy** (`configs/quality.yaml`, proposed): rankings exclude ACS values with CV > 30% unless asked | Approve as the default, with the include toggle | Applied, labeled proposed |

## Data and method decisions

| # | Decision | Recommendation | Effect |
|---|---|---|---|
| 7 | **BLS API key** (P4): free registration with an email address | Register under a project or role address; set `BLS_API_KEY` locally ([runbook](bls-api-key.md)) | LAUS for every county and metro instead of states plus samples |
| 8 | **National HMDA scope** (P3): 2024 is built nationally as proposed | Confirm 2024; add 2018–2023 one year at a time | Earlier years are county extracts for the sample only |
| 9 | **FHFA availability date.** FHFA's server sends no Last-Modified and the file has no publication date, so under the strict as-of rule FHFA values are hidden for every as-of date | Accept the retrieval date as availability evidence (as BLS does when it lacks a date), flagged `available_from_retrieval`. It is a conservative date: the bytes certainly existed then | FHFA would appear for as-of dates on or after retrieval. Today it never does: as-of views show no FHFA signal, and an as-of expansion event study on FHFA panels answers 404 |
| 10 | **Real-time FHFA evaluation.** Daily refreshes now keep each distinct FHFA release, so a vintage archive accrues from 2026-12 | Evaluate on it once a year of vintages exists; until then the ledger is the real-time record | Status stays "retrospective" |
| 11 | **PEP splice** across the 2010- and 2020-based estimates | Do not splice; wait for later vintages | Population 2–5 years stays unjudged until about 2028 |
| 12 | **Crosswalks** (0001 §10): no metric-specific crosswalk is approved | Approve only if a user need appears (for example Connecticut planning regions) | Boundary changes break series, as shown in the UI |
| 13 | **Indices** (P5): PRD buyer demand index | Updated 2026-12-06: at the owner's request, seven transparent indices and an opportunity ranking were built as **experimental** (equal-weighted percentile ranks of named public-data components, [spec](specs/market-indices.md)). Approve them as experimental, descriptive research only: in the [validation](research/index-validation.md) none beats a price-momentum baseline at ranking later 9-month price change | Served at `/api/v1/indices*` with experimental labels; no UI yet |
| 17 | **Derived FHFA metro indexes.** FHFA publishes no index for 13 large metros split into divisions (New York, Los Angeles, Chicago, Dallas and others), only one per division | Accept the derived index as built: all divisions, fixed ACS owner-occupied-unit weights, on FHFA's base, labeled `derived` ([methodology](methodology.md#comparability)) | Without it these metros drop out of rankings, momentum signals, forecasts and the event study. Rejecting it leaves them out, as before; showing the division series instead would need division geographies, which the application does not have |
| 18 | **Realtor.com listing data** (active, new and pending listings; days on market; price cuts) | The publisher asks for attribution but states no license for redistribution or commercial use. Confirm the terms with Realtor.com, or approve local, non-redistributed research use with attribution, then set `approved: true` under `realtor_inventory` in `configs/catalog.yaml` | Built and tested, not fetched. Liquidity and seller pressure use slower proxies; four index components stay unavailable |
| 19 | **Freshness thresholds** (`configs/freshness.yaml`) | Approve as the monitoring default | `/api/v1/data/freshness` applies them, labeled proposed |
| 20 | **Forecast horizon policy** | Approve: every published forecast ends less than 12 months after its origin period and its data date. Population forecasts (1–5 years) are research-only; a national monthly target (1, 3, 6, 9 months) is added | Forecast version 6. Population no longer appears in `/forecasts/*` ([methodology](methodology.md#forecasts)) |
| 21 | **Migration momentum definition.** International migration ranks are negatively associated with later price change (−0.10, CI −0.16 to −0.05); domestic migration alone does better (0.25) | Keep the descriptive definition (it answers "where are people moving?") and show the limitation, which the API now does. Change it only if the index is meant to anticipate prices | Unchanged ([validation](research/index-validation.md)) |
| 22 | **Covariate forecasts.** Permits, rates, jobs, migration and expansion did not beat momentum in the pre-registered tests; a covariate ensemble beat it in the 2024+ holdout (post hoc) | Do not publish. Optionally record the ensemble as an unpublished shadow model in the ledger, to build a prospective record | No change ([research](research/forecast-covariates.md)) |
| 23 | **School attendance boundaries.** The only public national zones are the experimental 2015–16 survey | Do not ingest while D3 and item 16 stand | None ([investigation](research/school-attendance-boundaries.md)) |
| 24 | **HUD Fair Market Rents.** Free; the API needs a token, the yearly files do not. FMR areas are HUD-defined, not CBSAs | Approve the yearly files (no account needed) and a documented FMR-area-to-county mapping; present FMRs as a program standard, not market rent | Not integrated ([assessment](research/data-source-assessment.md)) |
| 25 | **Next geography level.** Tracts, ZCTAs, micropolitan areas or county subdivisions | Micropolitan areas first (same rules as metros), then tracts (ACS 5-year only). ZCTAs only labelled as ZCTAs, never ZIPs | Nothing added ([options](research/geography-expansion.md)) |
| 26 | **Quality monitor thresholds** (`configs/quality.yaml` `monitoring`): "unreliable" when over 20% of graded values have CV over 30%; "incomplete" when over 10% of published rows are null | Approve as proposed | `/data/quality` uses them |
| 27 | **Product precedence.** When ACS 1- and 5-year releases tie on period and availability and no product is requested, which wins | The 5-year estimate (every geography, larger sample). An explicit `product` always wins | Implemented (`store.PRODUCT_PRECEDENCE`) |

## Research modules

| # | Decision | Recommendation | Effect |
|---|---|---|---|
| 14 | **Corporate expansion D1–D5** (P1) | D1 curated register from primary sources; D3 international only; D4 show announced jobs as "company-announced, unverified"; D5 research-only until at least 40 verified events; D2 not needed | The 87-event register now cites a specific release for every event (Antigravity's audit) but no analyst has verified it. On the corrected panel (386 metros, 57 international events) the event study finds no significant association (+0.64%, p = 0.087, pre-trend test failed) and no out-of-sample gain; its minimum detectable effect is about 1%. D5 should stay research-only |
| 15 | **School districts D1–D3** (P2) | D1 approve NCES CCD and Census relationship files; D2 flag at 10% armed-forces or group-quarters share (add B26001); D3 keep school outcomes out | Without D1, no crosswalk or enrollment; without D2 the flag shows "Not assessed" |
| 16 | **School "premium" study** (merged, disabled) | Keep disabled: home-value premiums by school district are outside the spec and carry steering risk | The route answers 403 `out_of_approved_scope`; enabling it needs an owner and legal decision |

## Not decisions, but owner actions

- Register the BLS key (item 7), if approved. The application never registers credentials itself.
- Name the analyst who verifies the expansion register (item 14).
- Approve merging `alex/backend-intelligence` into `alex/development` (candidate: `alex/integration-2026-12-06`), then `alex/development` into `main`. Nothing has been pushed or merged.
