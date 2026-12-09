# Data source assessment by category (2026-12-06, third pass)

Scope: the 14 categories in the third-pass brief. "Status" is what the engine does today. Terms are taken from the
publishers' pages already cited in [source-inventory.md](source-inventory.md), [licensing.md](../licensing.md) and
[market-data-sources.md](market-data-sources.md). Items marked *to verify* were not checked in this pass. No
source was added by guessing at its format or terms.

| Category | Best free source | Publisher and terms | Geography and history | Frequency and lag | Quality notes | Cost and complexity | Status |
|---|---|---|---|---|---|---|---|
| Fair Market Rents | HUD FMR | HUD; U.S. government work. The API needs a free token, but the yearly files do not | FMR areas (HUD-defined, not OMB CBSAs) and counties, FY1983– | Annual (fiscal year); published before the FY starts | A 40th-percentile rent standard for program use, not a market rent; FMR areas need a crosswalk to CBSAs | $0; the XLSX parser exists (FHFA county); area crosswalk medium | **Not integrated.** Owner decision on the token route, or approval to parse the yearly XLSX; HUD-area ≠ CBSA mapping to design |
| Inventory and listings | Realtor.com Economic Research | No stated license for redistribution or commercial use | County and metro, 2016– | Monthly; about 1 week | Listing data, not sales | $0; parser done | **Disabled**: owner decision 18 |
| Sales and prices | FHFA HPI (repeat sales) | FHFA, public | Nation to metro and county, 1975– (metros) | Quarterly and monthly; about 2 months | Revises history each release (flagged); conforming loans only | Integrated | **Integrated** |
| Sales counts | HMDA purchase originations | FFIEC/CFPB, public | Tract and up, 2018– here | Annual; about 6 months | Loans, not sales; cash sales absent | Integrated | **Integrated** |
| Property assessments | County assessor rolls | Each county; terms vary, often restricted resale | Parcel | Annual | No national free dataset | High: thousands of formats | **Not feasible** at $0 nationally; no parcel data by design (no individual records) |
| Property taxes | ACS B25103 (median real estate taxes paid) | Census, public | Same as ACS | Annual; 9–13 months | Self-reported; median capped at "$10,000+" (code 10,001) and "<$200" (199) | $0; about 18 MB across 6 releases | **Integrated (final pass)** as `acs_median_real_estate_taxes`; caps flagged `top_coded`/`bottom_coded` |
| Rents | ACS B25064 (median gross rent) | Census, public | Same as ACS | Annual; 9–13 months | Top-coded at $3,500+ since the 2011–2015 release ([Census](https://www.census.gov/programs-surveys/acs/technical-documentation/table-and-geography-changes/2015/5-year.html)); code 3,501, bottom code 99, unchanged through 2025 | $0; about 20 MB across 6 releases | **Integrated (final pass)** as `acs_median_gross_rent`: what current renters pay, not a market rent |
| Vacancy | ACS B25002 (integrated); Census HVS (national/regional/75 MSAs); HUD-USPS (token) | Census public; HUD-USPS needs a token | ACS: all; HVS: few areas | ACS annual; HVS quarterly | ACS vacancy includes seasonal and other vacant | Integrated (ACS) | **ACS integrated**; HVS adds little below the region; USPS needs a token |
| Construction | Census BPS (permits, integrated); Census New Residential Construction (starts, completions) | Census, public | BPS: county, monthly; starts/completions: national and regional only | Monthly | Permits are authorizations, not starts | Integrated (BPS) | **BPS integrated**; starts and completions have no local geography |
| Employment | BLS QCEW | BLS, public (BLS attribution line) | County and up, 1990– | Quarterly; about 5 months | Place of work; disclosure suppression | Integrated | **Integrated** |
| Unemployment | BLS LAUS | BLS, public | County and up | Monthly; about 1 month (county) | Model-based for small areas; the API sends no date (availability = retrieval date) | Integrated (keyless sample) | **Integrated**; full coverage with a key (owner decision P4) |
| Households | ACS B11001, PEP | Census, public | All | Annual | ACS MOE; PEP no MOE | Integrated | **Integrated** |
| Mobility | ACS B07001/B07013, IRS SOI, PEP components | Public | County and up | Annual; 1–2 years | Three universes, never summed | Integrated | **Integrated** |
| Mortgages | HMDA, Freddie Mac PMMS | Public; PMMS with attribution | HMDA local; PMMS national | Annual; weekly | PMMS is a national average rate | Integrated | **Integrated** |
| Boundaries | Census cartographic boundary files, OMB delineations | Public | State, county, CBSA | Annual / delineation | Generalised boundaries for display | Integrated | **Integrated** |

## Next integrations, by value and readiness

1. **ACS B25064 and B25103: done in the final pass.** The Census summary-file notes say an MOE of -333333333 means
   "the median falls in the lowest or upper interval of an open-ended distribution", with the estimate set to the
   cap. Every such row in the held 2021–2025 files carries one of two codes per table (rent 3,501/99, taxes
   10,001/199), and the same rule reproduces the known income and home-value codes exactly. Any future
   open-interval estimate that is not a known code is flagged `unrecognized_censoring_code`.
2. **HUD FMR.** Owner decision: the token-based API, or the yearly XLSX files. Then a documented FMR-area-to-county
   mapping. Present it as a program standard, never as a market rent.
3. **Realtor.com** stays disabled until owner decision 18 establishes commercial-use rights.

Nothing in this table costs money. Nothing restricted was fetched.
