# Owner decision matrix (27 decisions, 2026-12-06, final pass)

**Status: no decision below is approved.** This page restates [owner-decisions.md](owner-decisions.md) in one
matrix. The detailed evidence remains in the linked decision records and research notes. Nothing here changes a
gate.

## Who approves what (proposed split)

The repository records no allocation of authority, so this split is a proposal for you and the owner to confirm or
change.

- **You.** Engineering and method defaults. These change no scope, commercial exposure, licence, account or legal
  position, and a later owner decision can reverse each of them without data loss.
- **Owner / 101xvc.** Anything that does at least one of the following:
  - sets product scope;
  - publishes a forecast, index or research claim to users;
  - uses a source whose terms are unclear;
  - registers an account or credential;
  - carries legal or fair-housing risk.
- **You, owner informed.** A method choice whose output users will see under a label.

**Demo** means an internal, loopback-only demonstration with experimental labels, as built today. **Commercial**
means a deployment to paying or external users.

## Release and product scope

| # | Current restriction | Why a decision is needed | Options | Recommendation and why | Technical implication | Commercial implication | Licensing or legal | Approver | Blocks demo / commercial |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Release scope in 0001 §1–10 is "proposed". No release can claim approval | Sets markets, hardware, budget, MVP split, definitions and display policies | (a) approve as built; (b) narrow it to sample markets; (c) widen the scope | **(a).** It is built, tested and within $0, and national coverage costs nothing more | None for (a); (b) means a config filter | Defines what is sold | None (public data) | Owner / 101xvc | No / **Yes** |
| 2 | Property-value forecasts shown as "experimental, pending approval" | Publishing a price forecast is a product claim | (a) approve experimental; (b) keep internal only; (c) withdraw it | **(a)**, labelled experimental. Retrospective skill 0.40–0.47 against no change, DM p < 0.01, with interval coverage near nominal. Real-time evidence does not exist yet | None | Users may act on forecasts; this needs disclaimers | Not investment advice; review the disclaimer | Owner / 101xvc | No / **Yes** |
| 3 | Population forecast is research only (not in `/forecasts/*`) | Same as item 2 | (a) one year experimental; (b) keep it research-only | **(b) for now.** Only 3 test origins, and decision 20 keeps it out of `/forecasts` | None | Small | None | Owner / 101xvc | No / No |
| 4 | Decision record 0003 is "proposed" | Records the frontend stack | (a) approve Next.js static export + FastAPI + MapLibre; (b) choose another | **(a).** Works as built, with no external tiles | None | None | MapLibre is BSD; no tile licence is needed | You | No / No |
| 5 | Expansion hidden (403 without `RE_RESEARCH_PREVIEW=1`); school districts served without NCES | Keeps unverified research out of the MVP | (a) keep hidden; (b) expose behind a label | **(a).** The register is not analyst-verified, and the event study is not significant | None | Removes a selling point until it is verified | Reputational if unverified claims are shown | Owner / 101xvc | No / **Yes** (if either module is shown) |
| 6 | `configs/quality.yaml` display policy is "proposed" (CV over 30% left out) | Governs what users see by default | (a) approve with the toggle; (b) show everything; (c) a stricter cut-off | **(a).** It is the standard ACS reliability practice | None | Fewer values shown, more credible | None | You, owner informed | No / **Yes** |

## Data sources, credentials and scope

| # | Current restriction | Why a decision is needed | Options | Recommendation and why | Technical implication | Commercial implication | Licensing or legal | Approver | Blocks demo / commercial |
|---|---|---|---|---|---|---|---|---|---|
| 7 | No BLS key. LAUS covers states plus a keyless sample | A key is an account, tied to an email address | (a) register under a role address; (b) stay keyless | **(a).** It is free and gives county and metro coverage | Set `BLS_API_KEY`; [runbook](bls-api-key.md) | Better coverage | BLS terms; attribution line | Owner / 101xvc | No / No |
| 8 | HMDA is national for 2024 only | Data volume and scope | (a) confirm 2024 and add 2018–2023 one year at a time; (b) 2024 only | **(a).** It is public and the pipeline exists | About 1 GB of raw data per year (not measured for each year) | A longer loan history | Public | You | No / No |
| 18 | Realtor.com is `approved: false`; nothing is fetched | No licence is stated for redistribution or commercial use | (a) obtain written terms from Realtor.com; (b) local research use with attribution, not redistributed; (c) keep it off | **(a) before any commercial use.** (b) only for internal research, and only if the owner accepts that risk | Set `approved: true`; the parser is done | Inventory, days on market and price cuts: four index components | **Unclear licence**; legal review advised | Owner / 101xvc | No / **Yes** (for listing features) |
| 24 | HUD FMR not integrated | New source; area mapping | (a) yearly files, no account; (b) API with a token; (c) none | **(a).** No account is needed; present FMRs as a program standard, not a market rent | XLSX parser plus an FMR-area-to-county map (medium effort) | Adds a rent benchmark | U.S. government work | Owner / 101xvc (scope) | No / No |
| 25 | Only nation, state, county, metro and school district are served | The next geography widens scope and storage | Micropolitan; tract; ZCTA; county subdivision | **Micropolitan first, then tracts** (ACS 5-year only). ZCTAs only labelled as ZCTAs | Tracts are several times today's rows (not measured) | Finer-grained product | Public | Owner / 101xvc (scope) | No / No |

## Method and monitoring defaults

| # | Current restriction | Why a decision is needed | Options | Recommendation and why | Technical implication | Commercial implication | Licensing or legal | Approver | Blocks demo / commercial |
|---|---|---|---|---|---|---|---|---|---|
| 9 | FHFA has no availability date, so it is hidden in every as-of view | A strict as-of rule needs dated evidence | (a) accept the retrieval date, flagged; (b) keep it hidden | **(a).** Conservative: the bytes existed then | A one-line policy; the flag exists | FHFA appears in historical views after retrieval | None | You | No / No |
| 10 | FHFA evaluation is retrospective only | Real-time evidence needs a year of archived vintages | (a) evaluate once a year of vintages exists; (b) never | **(a)**: the archive accrues from 2026-12 | None until 2027-12 | A stronger forecast claim later | None | You | No / No |
| 11 | No splice between the 2010- and 2020-based PEP estimates | Splicing invents continuity | (a) do not splice; (b) splice | **(a).** Wait for later vintages (about 2028) | None | 2–5-year population stays unjudged | None | You | No / No |
| 12 | No metric-specific crosswalk | Boundary changes break series | (a) only when a user needs one; (b) build general crosswalks | **(a).** Each crosswalk is a labelled, derived series | Medium per crosswalk | Connecticut planning regions are the likely first | Public relationship files | You | No / No |
| 17 | Derived FHFA index for 13 divided metros | FHFA publishes divisions only | (a) accept the derived index, labelled; (b) drop these metros | **(a).** Otherwise New York, Los Angeles, Chicago, Dallas and others drop out | Built and labelled `derived` | Major metros stay in the product | Derived work from public data | You, owner informed | No / No |
| 19 | Freshness thresholds are "proposed" | A monitoring default | (a) approve; (b) tune | **(a)** | None | None | None | You | No / No |
| 20 | Every published forecast ends within 12 months of origin; population is research-only | A firm horizon policy | (a) approve; (b) allow longer horizons | **(a).** Matches the brief; enforced by the sweep (maximum 6.9 months) | None | Limits forecast claims | None | Owner / 101xvc | No / **Yes** (with item 2) |
| 26 | Quality monitor thresholds are "proposed" | A monitoring default | (a) approve; (b) tune | **(a)** | None | None | None | You | No / No |
| 27 | ACS product precedence: 5-year wins a tie | Determinism | (a) 5-year; (b) 1-year | **(a).** Every geography and the larger sample; an explicit product always wins | Implemented | None | None | You | No / No |

## Indices, research and fair-housing exposure

| # | Current restriction | Why a decision is needed | Options | Recommendation and why | Technical implication | Commercial implication | Licensing or legal | Approver | Blocks demo / commercial |
|---|---|---|---|---|---|---|---|---|---|
| 13 | Seven indices and an opportunity ranking are served as experimental | Publishing composite scores is a product claim | (a) experimental, descriptive only; (b) internal only; (c) withdraw | **(a) or (b).** None beats a price-momentum baseline at ranking 9-month price change; that negative finding must stay visible | None | A ranking may be read as advice | Disclaimer review | Owner / 101xvc | No / **Yes** (if shown) |
| 14 | Expansion register D1–D5 open; no analyst named | Unverified announcements | D1 curated register, D3 international only, D4 "company-announced, unverified", D5 research-only to 40 verified events | **As listed.** Automated corroboration: 82 confirmed announcements, 5 reported only. The event study is not significant (p = 0.087, pre-trend failed) | None | No predictive claim is supportable | Quote company claims as claims | Owner / 101xvc, plus a named analyst | No / **Yes** (module) |
| 15 | School districts D1–D3 open | NCES data, flags, outcomes | D1 NCES CCD and relationship files; D2 a flag at 10% armed-forces or group-quarters share; D3 school outcomes stay out | **As listed** | Medium (D1); small (D2) | Better district context | Public, but outcomes carry steering risk | Owner / 101xvc | No / **Yes** (school features) |
| 16 | School "premium" study merged but disabled (403) | Home-value premiums by district | (a) keep disabled; (b) enable | **(a).** Outside the spec, carries steering risk, and the brief forbids fabricated premiums | None | None | **Fair-housing / steering risk**: needs legal review before any change | Owner / 101xvc, plus legal | No / No (while disabled) |
| 21 | Migration momentum is defined descriptively | International migration is negatively associated with later prices (−0.10) | (a) keep the descriptive definition with the limitation shown; (b) redefine it for prediction | **(a).** Do not tune it against the exhausted holdout | None | Honest labelling | None | Owner / 101xvc | No / No |
| 22 | Covariate forecasts are not published | Pre-registered tests failed; a post-hoc holdout win does not count | (a) do not publish; (b) a shadow model in the ledger only | **(a), optionally (b).** It builds a prospective record without reusing the holdout | A small ledger entry for (b) | None | None | Owner / 101xvc | No / No |
| 23 | School attendance boundaries are not ingested | The only national set is the experimental 2015–16 survey | (a) do not ingest; (b) ingest, labelled | **(a)** while D3 and item 16 stand | — | None | Steering risk | Owner / 101xvc | No / No |

## Summary

| | Count | Items |
|---|---|---|
| Blocks an internal demo | 0 | Everything is built behind labels or gates |
| Blocks a commercial deployment | 9 (for the features concerned) | 1, 2, 5, 6, 13, 14, 15, 18, 20; and 16 if it were ever enabled |
| Proposed for your approval | 11 | 4, 6\*, 8, 9, 10, 11, 12, 17\*, 19, 26, 27 (and the integration merge) |
| Proposed for owner / 101xvc approval | 16 | 1, 2, 3, 5, 7, 13, 14, 15, 16, 18, 20, 21, 22, 23, 24, 25 |

\* You, owner informed.

**Merges.** Promoting the integration candidate to `alex/development` needs your approval. Merging to `main` needs
your approval under the repository rules, and the owner's too if `main` is what is released.
