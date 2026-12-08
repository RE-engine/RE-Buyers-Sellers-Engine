# HUD USER API token: registration and configuration

Status: **prepared, not registered.** Owner decision 24 (HUD rental data) was approved on 2026-12-07. Without a
token the catalog lists no HUD releases and nothing changes.

## Why a token

huduser.gov web pages and file downloads (for example `FY26_FMRs.xlsx`) answer automated clients with an empty
HTTP 202 challenge. The engine does not work around that. HUD's supported machine channel is the HUD USER API at
`https://www.huduser.gov/hudapi/public`. It needs a free access token and returns HTTP 401 without one (checked 2026-12-07).

HUD's ArcGIS layers (`HUD.Official.Content`) are not used: the Fair Market Rent layer carries no fiscal-year field,
and the Small Area FMR layer holds ZIP code shapes without rents.

## What it adds (`pipelines/hud/fmr_il.py`)

| Metric | Years | Geography |
|---|---|---|
| `hud_fair_market_rent` (categories `br0`-`br4`) | FY2024-FY2027 | county |
| `hud_median_family_income` | FY2024-FY2026 | county |
| `hud_income_limit_4person` (`extremely_low_30`, `very_low_50`, `low_80`) | FY2024-FY2026 | county |

One request per state, product and fiscal year: 364 requests per full refresh, spaced at least 0.25 s apart.
New England FMRs and income limits are set by town, so those states have no county value. HUD Metro FMR Areas
are HUD's own delineations and are not mapped to CBSA metros. Periods are HUD fiscal years: FY Y runs from
October Y-1 to September Y.

The response layout comes from HUD's API documentation as archived on 2020-12-18. The live documentation page
was not readable by an automated client. Validation is strict: if the live layout differs, the first keyed
ingest fails validation and promotes nothing. Check `scripts/ingest.py --source hud_fmr_il` output after
registering.

## Register (owner)

1. Create a HUD USER account at https://www.huduser.gov/hudapi/public/register and confirm the email.
2. Log in and choose **Create New Token**. Creating the token accepts HUD's API terms; read them there.

## Configure

The token is read only from `HUD_API_TOKEN`. It is sent as `Authorization: Bearer <token>` at request time only,
never written to a URL, manifest, snapshot or log, and redacted from download errors.

```sh
read -rs HUD_API_TOKEN && export HUD_API_TOKEN
[ -n "$HUD_API_TOKEN" ] && echo "HUD_API_TOKEN is set (${#HUD_API_TOKEN} characters)"
uv run python scripts/ingest.py --source hud_fmr_il
```
