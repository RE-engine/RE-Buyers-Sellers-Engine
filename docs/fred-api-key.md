# FRED API key: registration and configuration

Status: **prepared, not registered.** Without a key the catalog lists no FRED releases and nothing changes.

## What it adds

Five national monthly series from 2000, all published by U.S. government agencies (`pipelines/fred/series.py`):
CPI-U all items (CPIAUCSL), CPI rent of primary residence (CUSR0000SEHA), owners' equivalent rent (CUSR0000SEHC),
effective federal funds rate (FEDFUNDS), and the 10-year Treasury yield (GS10). That is 10 requests per refresh
(series metadata plus observations for each series).

FRED terms (https://fred.stlouisfed.org/docs/api/terms_of_use.html, read 2026-12-07) say that third-party series may
be copyrighted and that their notes then contain the word "Copyright". Only government series are listed here, and
each series' metadata is downloaded with it. If the notes of a listed series ever mention a copyright, validation
fails and that snapshot is not promoted. The required notice is part of the `fred` attribution: "This product uses
the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."

## Register (owner)

1. Create a free St. Louis Fed account at https://fredaccount.stlouisfed.org/ (email address and password).
2. Request an API key at https://fredaccount.stlouisfed.org/apikeys. You state the application's purpose and accept
   the API terms there. The key is a 32-character lowercase alphanumeric string.

## Configure

The key is read only from the `FRED_API_KEY` environment variable. It is sent as the `api_key` query parameter at
request time only: it is never written to the catalog URL, a manifest, a snapshot or a log, and download errors
replace it with `***`.

```sh
read -rs FRED_API_KEY && export FRED_API_KEY   # paste the key, press Enter; nothing is echoed
[ -n "$FRED_API_KEY" ] && echo "FRED_API_KEY is set (${#FRED_API_KEY} characters)"
uv run python scripts/ingest.py --source fred
```

Never commit the key. `.env` is git-ignored, and `.env.example` holds only the empty variable name.
