# Licensing audit (2026-12-06)

This audit is a record for the owner, not legal advice. Items that need a decision are linked to
[owner-decisions.md](owner-decisions.md).

## Data sources

| Source | Terms | Use in the engine | Status |
|---|---|---|---|
| Census ACS, PEP, BPS, TIGER/delineations, decennial | U.S. government work. The [API terms](https://www.census.gov/data/developers/about/terms-of-service.html) require the non-endorsement notice | Aggregates with attribution (served in every response's `attribution`) | In use |
| BLS LAUS, QCEW | U.S. government work. [BLS terms](https://www.bls.gov/developers/termsOfService.htm); QCEW open data | Aggregates with attribution | In use |
| IRS SOI migration | U.S. government work | Aggregates; small-cell suppression kept as published | In use |
| HMDA (CFPB/FFIEC) | U.S. government work; public LAR is privacy-modified by the publisher | Aggregated to metros and counties only; no loan-level data is served | In use |
| FHFA HPI | U.S. government work | Index levels and changes | In use |
| Freddie Mac PMMS | "Information from this document may be used with proper attribution. Alteration … is strictly prohibited." | Values stored unaltered, attributed | In use (attribution required) |
| Realtor.com Economic Research | Asks for attribution; states no license for redistribution or commercial use | Not fetched. Parser built and tested behind `approved: false` | **Blocked: owner decision 18** |
| NCES school district data | U.S. government work | Resident profiles only; no outcomes or ratings (decision D3) | In use, research-preview gated |
| Corporate expansion register | Facts from public releases, with citations; no page text is copied | URLs, dates and figures only | In use; announcements are unverified company figures |
| School attendance boundaries (SABS 2015–16) | U.S. government work | Not ingested (see [school-premium-evaluation.md](research/school-premium-evaluation.md)) | Not used |

No source under NDA, paid license or login is used. Anything gated stays disabled until the owner records approval.

## Software dependencies (runtime)

- **Python** (`uv.lock`, 27 packages including dev tools): MIT, BSD-2/3-Clause, Apache-2.0, PSF-2.0; certifi is MPL-2.0 (used
  unmodified, so file-level copyleft adds no obligation). No GPL.
- **Frontend runtime** (`package-lock.json`, non-dev): MIT, ISC, BSD, Apache-2.0, 0BSD; caniuse-lite is CC-BY-4.0
  (data, attribution in the package).
  - `@img/sharp-libvips-*` (LGPL-3.0-or-later) are optional platform binaries of Next.js image optimization. The
    static export (`frontend/out`) contains none of them, and the API server does not load them. Redistributing a
    Node server that loads sharp would need the LGPL notices; the current deployment does not.

Check commands:

- `uv export --frozen --no-hashes --no-emit-project > req.txt && uvx --python 3.12 pip-audit -r req.txt --disable-pip --no-deps`
  (2026-12-06: no known vulnerabilities);
- `npm --prefix frontend audit` (2026-12-06: 0 vulnerabilities).
