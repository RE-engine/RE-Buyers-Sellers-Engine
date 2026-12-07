# International corporate expansion intelligence: specification

Status, 2026-12-05: **proposed; owner decisions open.** Contracts and the analysis harness are implemented and tested on synthetic fixtures. No event source is approved, so the product ingests and serves no events.

## Purpose

Help users see where internationally headquartered organizations are announcing or opening U.S. operations, and how aggregate housing and demographic indicators in those places moved before and after.

The unit of analysis is an organization's announced activity in a county or metro. **No individual is profiled.** The module does not predict where a firm will expand, and it does not claim that an expansion caused a housing outcome.

## What exists now

| Component | Location | State |
|---|---|---|
| Event contract (`ExpansionEvent`, `EventEvidence`) | `backend/app/schemas/intelligence.py` | Implemented, tested |
| Status lifecycle (`TRANSITIONS`, `transition`) | `backend/app/intelligence/expansion.py` | Implemented, tested |
| Geography mapping to county and 2023 metro keys | same | Implemented, tested |
| Event-study harness (matched controls, placebo p-value) | same | Implemented, tested on labeled synthetic effects |
| Power analysis on real outcome panels (synthetic effects only) | `backend/app/intelligence/power.py` | Implemented, tested; results in [0004](../decisions/0004-blocked-work-proposals.md#p1-corporate-expansion-spec-d1d5) |
| Aggregate international-arrival context | `/geographies/{t}/{id}/signals`, `/migration` | Live on real data (see below) |
| Event ingestion, storage, API routes, UI | — | **Not built.** Blocked on source approval (D1) |

**Aggregate international context already served from real data:**
- PEP net international migration per 1,000 residents, with a peer percentile.
- IRS foreign inflows and outflows of filers.
- ACS share of residents who moved from abroad.

These describe population movement. They are not company activity and must not be labeled as such.

## Event contract

- **Identity.** `event_id`, `organization` (a legal or trade name; never a person), `headquarters_country` (ISO 3166-1 alpha-2; international when present and not `US`) and `event_type`. The event types are new_facility, expansion, headquarters_relocation, regional_office, acquisition and closure.
- **Timing and size.** `announced_on`, `expected_start`, `jobs_announced` and `investment_usd`. These are the amounts announced, not verified.
- **Location.** A county and/or metro. A county maps to its OMB 2023 metro, and a county–metro mismatch is rejected.
- **Evidence.** At least one item, each with a source type, URL, published date and retrieved date.

**Lifecycle.**

```
reported -> corroborated -> confirmed -> operational
reported/corroborated -> cancelled | withdrawn
confirmed -> cancelled
```

- **Terminal states.** operational, cancelled and withdrawn have no exits. A correction is a new event with `supersedes`.
- **Date order.** Status dates cannot precede the previous status date.
- **Corroborated** requires evidence from at least two independent hosts.
- **Confirmed and operational** require a primary source: a regulatory filing, government release or company release.

## Event-study method

`event_study(panel, events, pre, post)` works on any log outcome panel indexed by period, such as quarterly FHFA HPI or annual PEP population.

1. **Event period.** t0 is the first period after the announcement became public. That is the point-in-time anchor, so an event is never placed before anyone could know of it.
2. **Controls.** Controls are geographies with no event within the window. They are matched on pre-period change only, so post-period outcomes cannot influence selection; a test verifies this.
3. **Abnormal change.** For each event: the treated post change minus the mean post change of its controls.
4. **Inference.** A two-sided randomization p-value comes from placebo events drawn among the controls.
5. **Diagnostics.** Pre-period gap, exclusions with reasons, an underpowered warning (fewer than 20 events), and a standing "association only" warning.

**Validation.** Synthetic fixtures recover an injected +5 log-point effect (estimate within ±1.5 points, p < 0.01). They show no effect when none is injected (p > 0.05). A real-data evaluation needs an approved event source.

**Known limits.**
- Firms select places that are already growing. Matching on one pre-trend reduces this but does not remove it.
- Announcement dates may be revised.
- Announced jobs often differ from realized jobs.
- Metro outcomes overlap county outcomes.

## Data requirements and candidate free sources (not yet probed)

| Need | Candidate free source | Notes |
|---|---|---|
| Firm-level announcements with dates | SEC EDGAR filings (8-K, 10-K, 20-F, 6-K) | Covers SEC registrants only. Automated access requires a declared contact in the User-Agent, which needs owner consent (D2). |
| | State economic development press releases | No common format. Terms of use vary by state. |
| Foreign-owned activity by state (aggregate) | BEA statistics on new foreign direct investment and on U.S. affiliates of foreign multinationals | State-level and annual, with release lags. Context, not events. |
| Hiring of foreign-born professionals by employer and worksite | USCIS H-1B Employer Data Hub; DOL OFLC LCA disclosure data | Employer-level. Must be aggregated to county or metro, and any field that could identify a worker must be dropped. |
| Establishment and employment change by industry | BLS QCEW; Census County Business Patterns | Ownership is not identified. Useful as outcomes. |
| Closures and layoffs | State WARN notices | Varies by state. |

Paid databases (for example greenfield FDI trackers) are excluded by the $0 budget.

## Owner decisions (open)

- **D1.** Which event source or sources to approve, and whether manual curation by a named analyst is acceptable.
- **D2.** Whether automated EDGAR access may declare a contact address. None will be sent without consent.
- **D3.** Whether domestic expansions are in scope, or only international headquarters.
- **D4.** Display policy for announced jobs and investment, which are unverified company claims.
- **D5.** Whether event-study outputs may be shown in the UI or remain research-only.

## Compliance

- Organizations only. No employee, applicant or worker data.
- No protected-class attributes.
- Outputs are aggregate, with attribution to each evidence URL.
- Results are labeled as associations.
