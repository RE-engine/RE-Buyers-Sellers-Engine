# Outstanding owner decisions

Updated 2026-12-06 at the end of the core audit on `alex/development`. **No owner approval is recorded.** Every item below is open. The detailed options and evidence are in [0001](decisions/0001-release-scope.md), [0003](decisions/0003-frontend-stack.md) and [0004](decisions/0004-blocked-work-proposals.md). Every option stays within the $0 budget, aggregate research scope, sub-12-month property-value horizon and experimental labeling of forecasts.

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
| 9 | **FHFA availability date.** FHFA's server sends no Last-Modified and the file has no publication date, so under the strict as-of rule FHFA values are hidden for every as-of date | Accept the retrieval date as availability evidence (as BLS does when it lacks a date), flagged `available_from_retrieval`. It is a conservative date: the bytes certainly existed then | FHFA would appear for as-of dates on or after retrieval. Today it never does |
| 10 | **Real-time FHFA evaluation.** Daily refreshes now keep each distinct FHFA release, so a vintage archive accrues from 2026-12 | Evaluate on it once a year of vintages exists; until then the ledger is the real-time record | Status stays "retrospective" |
| 11 | **PEP splice** across the 2010- and 2020-based estimates | Do not splice; wait for later vintages | Population 2–5 years stays unjudged until about 2028 |
| 12 | **Crosswalks** (0001 §10): no metric-specific crosswalk is approved | Approve only if a user need appears (for example Connecticut planning regions) | Boundary changes break series, as shown in the UI |
| 13 | **Indices** (P5): PRD buyer demand index | No composite score; keep descriptive signals, peers and segments | Task 10 indices stay closed without a score |

## Research modules

| # | Decision | Recommendation | Effect |
|---|---|---|---|
| 14 | **Corporate expansion D1–D5** (P1) | D1 curated register from primary sources; D3 international only; D4 show announced jobs as "company-announced, unverified"; D5 research-only until at least 40 verified events; D2 not needed | The 76-event register is an unreviewed draft: 4 events cite the specific release. It needs analyst verification before any result is used |
| 15 | **School districts D1–D3** (P2) | D1 approve NCES CCD and Census relationship files; D2 flag at 10% armed-forces or group-quarters share (add B26001); D3 keep school outcomes out | Without D1, no crosswalk or enrollment; without D2 the flag shows "Not assessed" |
| 16 | **School "premium" study** (merged, disabled) | Keep disabled: home-value premiums by school district are outside the spec and carry steering risk | The route answers 403 `out_of_approved_scope`; enabling it needs an owner and legal decision |

## Not decisions, but owner actions

- Register the BLS key (item 7), if approved. The application never registers credentials itself.
- Name the analyst who verifies the expansion register (item 14).
- Approve merging `alex/development` into `main`. Nothing has been pushed or merged.
