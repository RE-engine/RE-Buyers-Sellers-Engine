"""List candidate property-sale datasets from public catalogs, for a human terms review (nothing is ingested).

Queries the Socrata Discovery API and ArcGIS Online search (both public, no key) and keeps datasets that have a price
column (Socrata) or a sale-price field (ArcGIS layer), with each catalog's stated license. Datasets already in
configs/property_sources.yaml or configs/jurisdiction_registry.yaml are marked `known`. A listed license is the
catalog's statement only: terms are read and quoted before any source is approved.

    python scripts/discover_property_sources.py [--json out.json]
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOCRATA = "https://api.us.socrata.com/api/catalog/v1"
ARCGIS = "https://www.arcgis.com/sharing/rest/search"
TERMS = ("real estate sales", "property sales", "parcel sales", "sales disclosure", "transfer declaration", "deed transfers")
PRICE = re.compile(r"sale_?price|saleamount|sale_?amount|consideration|amt_sale|sale_?prc|considr", re.I)
SALEISH = re.compile(r"sale|transfer|deed|conveyance|ptax|retr", re.I)
NOT_SALES = re.compile(r"tax sale|surplus|auction|summary|median|annual report|tif|excise tax on", re.I)
UA = {"User-Agent": "re-engine-discovery/1.0"}


def known() -> set[str]:
    text = "".join((ROOT / "configs" / f).read_text() for f in ("property_sources.yaml", "jurisdiction_registry.yaml", "catalog.yaml"))
    return set(re.findall(r"[a-z0-9]{4}-[a-z0-9]{4}|[0-9a-f]{32}", text))


def socrata(client: httpx.Client) -> list[dict]:
    out = {}
    for q in TERMS:
        r = client.get(SOCRATA, params={"q": q, "only": "datasets", "limit": 100})
        r.raise_for_status()
        for x in r.json()["results"]:
            res, meta = x["resource"], x["metadata"]
            cols = res.get("columns_field_name") or []
            if not any(PRICE.search(c) for c in cols) or not SALEISH.search(res["name"]) or NOT_SALES.search(res["name"]):
                continue
            out[res["id"]] = {"catalog": "socrata", "id": res["id"], "domain": meta["domain"], "title": res["name"],
                              "license": res.get("license") or meta.get("license"), "updated": (res.get("data_updated_at") or "")[:10],
                              "price_columns": [c for c in cols if PRICE.search(c)][:3],
                              "url": f"https://{meta['domain']}/d/{res['id']}"}
        time.sleep(0.5)
    return list(out.values())


def arcgis(client: httpx.Client) -> list[dict]:
    out = {}
    for q in TERMS:
        r = client.get(ARCGIS, params={"q": f'"{q}" AND type:"Feature Service"', "num": 100, "f": "json",
                                       "sortField": "numviews", "sortOrder": "desc"})
        r.raise_for_status()
        for x in r.json().get("results", []):
            if NOT_SALES.search(x["title"]) or not SALEISH.search(x["title"]):
                continue
            lic = re.sub("<[^>]+>", "", x.get("licenseInfo") or "").strip()
            out[x["id"]] = {"catalog": "arcgis", "id": x["id"], "domain": x.get("owner"), "title": x["title"],
                            "license": lic[:200] or None, "updated": time.strftime("%Y-%m-%d", time.gmtime((x.get("modified") or 0) / 1000)),
                            "price_columns": None, "url": x.get("url")}
        time.sleep(0.5)
    return list(out.values())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, help="write the candidates here")
    a = ap.parse_args()
    seen = known()
    with httpx.Client(timeout=60, headers=UA) as c:
        found = socrata(c) + arcgis(c)
    for f in found:
        f["known"] = f["id"] in seen
    found.sort(key=lambda f: (f["known"], f["catalog"], f["domain"] or "", f["title"]))
    if a.json:
        a.json.write_text(json.dumps(found, indent=1))
    for f in found:
        print(f"{'known' if f['known'] else 'NEW  '} {f['catalog']:7} {f['domain'] or '':32.32} {f['title'][:55]:55} "
              f"{(f['license'] or 'no license stated')[:30]:30} {f['updated']} {f['url']}")
    print(f"{len(found)} candidates, {sum(not f['known'] for f in found)} new", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
