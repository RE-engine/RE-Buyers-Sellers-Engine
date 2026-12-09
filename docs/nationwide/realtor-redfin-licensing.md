# Realtor.com and Redfin: licensing assessment (2026-12-07)

Result: **neither is integrated.** For both, permitted use for this engine is not established, and both sets of
terms forbid automated retrieval without written permission. `realtor_inventory` (owner decision 18) and
`redfin_data_center` (decision N1) stay gated in `configs/property_sources.yaml`. Nothing was downloaded.

## Realtor.com Real Estate Data Library (Move, Inc.)

- The data library page (https://www.realtor.com/research/data/, read 2026-12-07; monthly files, data through
  October 2026) asks for attribution only: "Please attribute to Realtor.com® Economic Research ... when ... using
  our housing data, research, and insights". It grants no licence.
- The terms of service (https://www.realtor.com/terms-of-service/) govern unless "specified otherwise":
  - "Move offers you access to the Move Network solely for your personal and non-commercial uses."
  - "Except with the express written permission of Move, you shall not ... copy, distribute, ... publish, license,
    create derivative works from ... any ... files, lists, databases".
  - Without that permission, no one may "access, view, retrieve, ... store, harvest, or otherwise ingest the Move
    Network or any Content ... by any automated means (e.g., ... script, ... API client, AI agent ...)".
- The attribution request does not "specify otherwise" with any grant of reuse. Scripted downloads would
  breach the automated-access clause.

**Path forward (owner):** written permission from Move, Inc. (Realtor.com Economic Research), covering automated
retrieval and display of derived statistics. Until then, the frontend label for `realtor_inventory` should keep
showing it as gated.

## Redfin Data Center

- Downloads page (https://www.redfin.com/news/data-center/downloads/), read first-hand earlier on 2026-12-07 and
  recorded in `configs/source_registry.yaml`: "Data may be used for non-commercial purposes only, with attribution
  to Redfin." Terms of Use s.2.3.3 bars reproduction and redistribution except as the Services permit. s.2.3.5 bars
  automated crawling without written permission.
- A second check on 2026-12-07 got HTTP 429 (rate limited) from www.redfin.com. It was not retried.

**Path forward (owner):** written permission from Redfin for commercial use and scripted downloads, or a confirmed
non-commercial-only deployment. In the second case, the owner must decide that this engine's use is
non-commercial; it is not assumed here.

## What covers the gap meanwhile

Listing-based measures (active inventory, days on market, list prices) have no public-domain substitute. The
integrated alternatives are recorded-sale statistics from approved jurisdictions (`property_records`), FHFA price
indexes, Census new-home sales and vacancy (HVS), and HUD Fair Market Rents (needs `HUD_API_TOKEN`).
