# Market reports (Task 10)

Status: implemented 2026-12-05 (`backend/app/reporting/render.py`, `backend/app/api/reports.py`). Experimental forecasts inside a report carry the same labels as everywhere else.

## Purpose

A report is one geography's evidence on a single page that a researcher can save, print to PDF or cite. It adds no new analysis. Every value comes from the same queries the API already serves.

## Route

`GET /api/v1/reports/market/{geo_type}/{geo_id}?format=json|html&snapshot_id=&as_of=`

- **`geo_type`:** nation, state, county, metro or school district.
- **`format=html`:** returns a self-contained page, with a `Content-Disposition` filename and the CSP `default-src 'none'; style-src 'unsafe-inline'`, so nothing in it can load or run. Save it as PDF from the browser's print dialog. The profile page links to it.
- **`format=json`:** returns the same content in the API envelope.

## Contents

1. **Key measures:**
   - population (PEP);
   - households, homeownership, median home value, median household income, price to income, vacancy, owner and renter cost burden, and mobility (ACS);
   - IRS net migration rate, HMDA purchase originations and median loan amount, the FHFA quarterly index, and the BLS unemployment rate (latest month and annual average), where the geography has them.
   
   ACS values use one product for the whole report: 1-year where it is published, otherwise 5-year. Each value carries its release, period, MOE (90%), CV, reliability grade and quality flags.
2. **Summary.** Deterministic template sentences built from the key measures and the significant ACS changes. Units come from the observations. There is no generated prose.
3. **Changes** between the latest comparable ACS releases, with significance at 90%.
4. **Forecasts.** Experimental, and labeled as such. They are withheld when `as_of` predates the newest data they use.
5. **Segment and nearest peers.** Taken from the segmentation run (see [segmentation](segmentation.md)), and only when the geography has a fitted segment.
6. **Sources** (the attribution text each source requires) and **limitations**.

## Guarantees

- **Reproducible.** The same snapshot, geography and `as_of` render identical bytes. No timestamp is embedded, and the snapshot id is printed.
- **Point in time.** `as_of` applies to every section.
- **Escaped.** All values are HTML-escaped (tested with a hostile name).
- **Aggregate only.** No individual-level data, no scores and no rankings of people.

## Not done

- CSV and PDF rendering on the server. Browser print covers PDF; the data CSV export already exists at `/api/v1/export.csv`.
- Multi-geography comparison reports. The compare page serves that need.
