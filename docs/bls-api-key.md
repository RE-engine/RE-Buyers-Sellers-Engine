# BLS API key: registration and configuration

Status: **prepared, not registered.** Registering sends an email address and an organization name to BLS, so it is an owner decision under decision 0001 (credential gate) and proposal P4 in [0004](decisions/0004-blocked-work-proposals.md). Nothing in this repository registers, stores or requests a key on anyone's behalf.

The engine works without a key. LAUS then covers the nation's 52 state-level areas and the sample markets. A key extends LAUS to every county (3,222) and every 2023 metro (393).

## What the key changes

Facts below are from the BLS developer pages (FAQ, terms of service and API signatures), read on 2026-12-05.

| | Without a key (API v1 limits) | With a free key (API v2) |
|---|---|---|
| Requests per day | 25 | 500 |
| Series per request | 25 | 50 |
| Years per request | 10 | 20 |
| Rate limit | 50 requests per 10 s | 50 requests per 10 s |
| LAUS areas fetched here | 52 states, 7 counties, 2 metros | 52 states, 3,222 counties, 393 metros |
| Requests per refresh (4 measures per area) | 10 | 294 |
| Years fetched | the last 10 (2017–2026) | the last 20 (2007–2026) |

One keyed refresh uses 294 of the 500 daily requests. `configs/refresh.yaml` keeps BLS at one download a day (`min_interval_hours: 24`). The fetcher spaces API requests at least 0.25 s apart, at most 40 per 10 s, so a refresh stays under the rate limit. It takes about 2–5 minutes, depending on BLS response times.

## Register (owner)

1. Choose the identity. The form asks for an **organization name** and an **email address**, plus a CAPTCHA and acceptance of the [terms of service](https://www.bls.gov/developers/termsOfService.htm). P4 recommends a project or role address rather than a personal one.
2. Open https://data.bls.gov/registrationEngine/ in a browser and submit the form yourself. The form has a CAPTCHA, so automated registration is neither possible nor intended.
3. BLS emails the key from `labstat@bls.gov`. It is a 32-character string.
4. **Renew it yearly.** BLS requires registered users to renew at least once a year. Put a reminder in the operator calendar. An expired key makes BLS refuse requests, and those releases are quarantined (see Troubleshooting).

## Alternative: flat files without a key

BLS also publishes every LAUS series as tab-delimited files at `https://download.bls.gov/pub/time.series/la/` (`la.data.64.County`, `la.data.60.Metro`), with no daily quota. The server refuses requests without a contact User-Agent. To use it:

1. Approve `bls_laus.bulk` in `configs/catalog.yaml` (`approved: true`).
2. Set `BLS_CONTACT` to a project or role contact, such as an email address, in the environment that runs ingest. It is sent only as the User-Agent and is never written to manifests or logs.

Without `BLS_CONTACT` the download fails, and nothing is fetched. When both are configured, a series held by both an API response and a flat file is taken once, from the newest retrieval.

## Configure

The key is read from the environment variable `BLS_API_KEY` and nowhere else. The scripts do not read `.env` files, so export the variable in the shell or job that runs them.

```sh
# In the shell that runs ingest or refresh. Do not put the key on the command line of a shared shell history.
read -rs BLS_API_KEY && export BLS_API_KEY   # paste the key, press Enter; nothing is echoed

# Check that it is set, without printing it
[ -n "$BLS_API_KEY" ] && echo "BLS_API_KEY is set (${#BLS_API_KEY} characters)"

# See what will be fetched: 294 bls_laus requests with the key, 10 without
uv run python scripts/ingest.py --list | grep -c laus_national
```

For the daily cron entry, keep the key in a file only the operator can read and load it in the job:

```sh
install -m 600 /dev/null ~/.config/re-engine/bls_api_key    # then write the key into this file
# crontab
15 6 * * * cd /path/to/repo && BLS_API_KEY="$(cat ~/.config/re-engine/bls_api_key)" uv run python scripts/refresh.py >> data/metadata/refresh.log 2>&1
```

To run a refresh through the API (`POST /api/v1/data/refresh`), set the variable in the environment of the server process before starting `scripts/dev.sh`.

## First keyed refresh

```sh
uv run python scripts/refresh.py --source bls_laus --force
```

- `--force` ignores the 24-hour interval. Use it only when no BLS download has happened that day: a keyless run earlier the same day has already used 10 of the requests.
- The refresh fetches 294 requests and validates every response. It then promotes a new snapshot, builds it and runs the forecasts. If any response is refused or incomplete, it is quarantined and `CURRENT` stays as it was.
- Expect about 3,667 areas × 4 measures × about 236 months of observations, roughly 3.4 million new rows. Build time grows accordingly. Check `data/processed/<snapshot>/v2/build.json` for the BLS row count.

Without the key, later refreshes return to the sample scope, with release ids `laus_sample_*`. The keyed releases (`laus_national_*`) stay in the snapshots that already contain them.

## Security

- The key is added to the JSON request body (`registrationkey`) only at request time. It is never written to the catalog, manifests, raw files, job records or logs (`test_key_is_sent_but_never_stored`). Job errors redact key and token parameters.
- `.env` is git-ignored, and the repository holds no credentials. Do not commit the key, paste it into issues, or pass it as a command-line argument.
- The terms of service let BLS block a user who tries to exceed or get around the limits. Do not raise the request rate or run parallel refreshes. The ingest lock already prevents overlapping runs.

## Attribution

The terms of service require users to cite the date data were retrieved, and to state that BLS.gov cannot vouch for the data or analyses derived from them after retrieval. The API already does both. Each release's retrieval time is in its manifest and in `GET /api/v1/snapshots/{id}/releases` (`retrieved_at`), and the BLS disclaimer is in the attribution list of every response that includes BLS data (`backend/app/services/store.py`).

## Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| Release quarantined, `BLS limited the request` | Daily quota used, or the key expired or is invalid | Wait until the next day. Check the key, and renew the registration if a year has passed |
| Only `laus_sample_*` releases after setting the key | The variable is not exported in the process that ran the refresh | `export BLS_API_KEY`. For cron, set it in the job line |
| `BLS status 'REQUEST_NOT_PROCESSED'` | Rate or quota refusal | Do not retry the same day. The current snapshot is unchanged |
