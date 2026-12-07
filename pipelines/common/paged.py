"""Paged retrieval from ArcGIS REST feature layers, Socrata (SODA) and CKAN DataStore resources into one gzip CSV.

Used for property sources published as query APIs rather than files (configs/catalog.yaml `property_records`).
Only the listed columns are requested, so fields that are not needed (owner names, mailing addresses) never reach
disk; a requested column that looks personal is refused before any request. Rows are fetched in a stable order
(ArcGIS: keyset on the object id; Socrata: `:id`), each page is retried a bounded number of times, and the row count
is checked against the server's own count. The gzip header carries no timestamp, so identical rows hash identically.
"""
import csv
import gzip
import io
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

# "own" only at a word start (OWNER1, OWN_ADDR, owner_name), so TOWN_ID and township_code are not refused.
PERSONAL = re.compile(r"(^|_)own|mail|grant(or|ee)|taxpayer|tax_(name|add)|buyer|seller|phone", re.I)
# Exact column names that match PERSONAL but hold no personal data: the Illinois PTAX-203 line 10 check boxes
# ("seller or buyer is a relocation company", "buyer is a real estate investment trust", ...) are true/false flags.
# Each is listed by its full name and its values are checked to be booleans (pipelines/property/sources.py).
PERSONAL_EXEMPT = frozenset({"line_10j_seller_buyer_is", "line_10k_seller_buyer_is", "line_10l_buyer_is_a_real",
                             "line_10m_buyer_is_a_pension", "line_10n_buyer_is_an_adjacent", "line_10o_buyer_is_exercising"})


def personal(name: str) -> bool:
    return name not in PERSONAL_EXEMPT and bool(PERSONAL.search(name))
PAGE_RETRIES = 4
PAGE_PAUSE = 0.1  # seconds between pages to one host
COUNT_TOLERANCE = 0.001  # a live layer may change slightly while it is paged


class PagedError(RuntimeError):
    pass


def check_fields(fields: list[str]) -> None:
    bad = [f for f in fields if personal(f)]
    if bad:
        raise PagedError(f"personal fields may not be requested: {bad}")


def _get(client: httpx.Client, url: str, params: dict, what: str):
    last = None
    for attempt in range(PAGE_RETRIES):
        try:
            r = client.get(url, params=params)
            if r.status_code == 429 or r.status_code >= 500:
                wait = float(r.headers.get("retry-after") or 2 ** attempt)
                last = PagedError(f"{what}: HTTP {r.status_code}")
                time.sleep(min(wait, 60))
                continue
            r.raise_for_status()
            body = r.json()
            if isinstance(body, dict) and "error" in body:  # ArcGIS reports failures inside a 200 response
                last = PagedError(f"{what}: {body['error']}")
                time.sleep(2 ** attempt)
                continue
            return body
        except (httpx.TransportError, ValueError) as e:
            last = e
            time.sleep(2 ** attempt)
    raise PagedError(f"{what}: gave up after {PAGE_RETRIES} attempts: {last}")


def _cell(v, date_field: bool) -> str:
    if v is None:
        return ""
    if date_field:
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
    return str(v).replace("\r", " ").replace("\n", " ")


def _progress(label: str, rows: int, total: int | None) -> None:
    print(f"[fetch] {label}: {rows:,}" + (f" of {total:,}" if total else "") + " rows", file=sys.stderr, flush=True)


def arcgis(client: httpx.Client, endpoint: str, fields: list[str], out, where: str = "1=1", page: int = 2000,
           label: str = "") -> int:
    """Write every row of an ArcGIS feature layer (selected fields) to `out`; returns the row count."""
    meta = _get(client, endpoint, {"f": "json"}, f"{label} metadata")
    types = {f["name"]: f.get("type") for f in meta.get("fields") or []}
    missing = [f for f in fields if f not in types]
    if missing:
        raise PagedError(f"{label}: schema drift, fields not in layer: {missing}")
    oid = meta.get("objectIdField") or next((n for n, t in types.items() if t == "esriFieldTypeOID"), None)
    if not oid:
        raise PagedError(f"{label}: layer has no object id field")
    page = min(page, int(meta.get("maxRecordCount") or page))
    total = _get(client, f"{endpoint}/query", {"where": where, "returnCountOnly": "true", "f": "json"}, f"{label} count")["count"]
    dates = {f for f in fields if types[f] == "esriFieldTypeDate"}
    w = csv.writer(out, lineterminator="\n")
    w.writerow(fields)
    last, rows, pages = -1, 0, 0
    while True:
        body = _get(client, f"{endpoint}/query", {
            "where": f"({where}) AND {oid} > {last}", "outFields": ",".join(dict.fromkeys(fields + [oid])),
            "orderByFields": oid, "resultRecordCount": page, "returnGeometry": "false", "f": "json"}, f"{label} page {pages}")
        feats = body.get("features") or []
        if not feats:
            break
        for f in feats:
            a = f["attributes"]
            w.writerow([_cell(a.get(k), k in dates) for k in fields])
        rows += len(feats)
        last = feats[-1]["attributes"][oid]
        pages += 1
        if pages % 100 == 0:
            _progress(label, rows, total)
        time.sleep(PAGE_PAUSE)
    if abs(rows - total) > max(1, total * COUNT_TOLERANCE):
        raise PagedError(f"{label}: fetched {rows} rows, server counted {total}")
    _progress(label, rows, total)
    return rows


def socrata(client: httpx.Client, endpoint: str, fields: list[str], out, where: str | None = None, page: int = 50000,
            label: str = "") -> int:
    """Write every row of a Socrata dataset (selected fields, ordered by :id) to `out`; returns the row count."""
    base = {"$where": where} if where else {}
    total = int(_get(client, endpoint, {**base, "$select": "count(*) as n"}, f"{label} count")[0]["n"])
    w = csv.writer(out, lineterminator="\n")
    w.writerow(fields)
    rows = 0
    while True:
        batch = _get(client, endpoint, {**base, "$select": ",".join(fields), "$order": ":id", "$limit": page,
                                        "$offset": rows}, f"{label} offset {rows}")
        if not batch:
            break
        for r in batch:
            w.writerow([_cell(r.get(k), False) for k in fields])
        rows += len(batch)
        _progress(label, rows, total)
        if len(batch) < page:
            break
        time.sleep(PAGE_PAUSE)
    if abs(rows - total) > max(1, total * COUNT_TOLERANCE):
        raise PagedError(f"{label}: fetched {rows} rows, server counted {total}")
    return rows


def ckan(client: httpx.Client, endpoint: str, fields: list[str], out, where: str | None = None, page: int = 32000,
         label: str = "") -> int:
    """Write every row of a CKAN DataStore resource (selected fields, ordered by _id) to `out`. `endpoint` is the
    datastore_search action URL with `?resource_id=...`; `where` is not supported (DataStore filters are equality only)."""
    if where:
        raise PagedError(f"{label}: ckan fetcher takes no where clause")
    url, _, query = endpoint.partition("?")
    rid = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("resource_id")
    if not rid or not url.endswith("/datastore_search"):
        raise PagedError(f"{label}: endpoint must be .../datastore_search?resource_id=<id>")
    w = csv.writer(out, lineterminator="\n")
    w.writerow(fields)
    rows, total = 0, None
    while True:
        body = _get(client, url, {"resource_id": rid, "fields": ",".join(fields), "sort": "_id", "limit": page,
                                  "offset": rows, "include_total": "true"}, f"{label} offset {rows}")
        if not body.get("success"):
            raise PagedError(f"{label}: CKAN reported failure")
        res = body["result"]
        if total is None:
            total = int(res["total"])
            got = [f["id"] for f in res.get("fields") or []]
            if set(fields) - set(got):
                raise PagedError(f"{label}: schema drift, fields not in resource: {sorted(set(fields) - set(got))}")
        batch = res.get("records") or []
        for r in batch:
            w.writerow([_cell(r.get(k), False) for k in fields])
        rows += len(batch)
        _progress(label, rows, total)
        if len(batch) < page:
            break
        time.sleep(PAGE_PAUSE)
    if abs(rows - total) > max(1, total * COUNT_TOLERANCE):
        raise PagedError(f"{label}: fetched {rows} rows, server counted {total}")
    return rows


FETCHERS = {"arcgis": arcgis, "socrata": socrata, "ckan": ckan}


def fetch_to(path: Path, client: httpx.Client, fetcher: str, endpoint: str, fields: list[str], where: str | None,
             page: int | None, label: str) -> int:
    """Fetch into `path` as a timestamp-free gzip CSV. Returns the row count."""
    check_fields(fields)
    if not endpoint.startswith("https://"):
        raise PagedError("only https endpoints are allowed")
    kw = {"where": where} if where else {}
    if page:
        kw["page"] = page
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=6) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="") as out:
        return FETCHERS[fetcher](client, endpoint, fields, out, label=label, **kw)
