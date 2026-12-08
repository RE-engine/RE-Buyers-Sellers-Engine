"""List candidate property-sale datasets from public catalogs, for a human terms review (nothing is ingested).

Queries the Socrata Discovery API and ArcGIS Online search (both public, no key) and keeps datasets that have a price
column (Socrata) or a sale-price field (ArcGIS layer), with each catalog's stated license. Datasets already in
configs/property_sources.yaml or configs/jurisdiction_registry.yaml are marked `known`. A listed license is the
catalog's statement only: terms are read and quoted before any source is approved.

    python scripts/discover_property_sources.py [--json out.json] [--evaluate]

--evaluate reads each new ArcGIS candidate's item (full licence text, publishing organization), its layer fields and
row count, and classifies the licence: open_public_domain, open_attribution, share_alike, prohibited (non-commercial
or internal use), terms_or_disclaimer (text that is not a licence: read it before any use) or no_license. The class
is a triage aid only; nothing is approved from it.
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


def licence_class(text: str | None) -> str:
    t = (text or "").lower()
    if re.search(r"non-?commercial|by-nc|internal use|not for commercial|nc-sa", t):
        return "prohibited"
    if re.search(r"to the extent possible under law|cc0|public domain|publicdomain", t):
        return "open_public_domain"
    if re.search(r"by-sa|sharealike|share-alike", t):
        return "share_alike"
    if re.search(r"creative commons attribution|cc by|cc-by|odc-by", t):
        return "open_attribution"
    return "terms_or_disclaimer" if t.strip() else "no_license"


def evaluate(client: httpx.Client, f: dict, orgs: dict) -> None:
    """Add org, licence_full, licence_class, price_fields and rows to an ArcGIS candidate (in place)."""
    def get(url, **p):
        try:
            r = client.get(url, params={"f": "json", **p})
            return r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            return {}
    it = get(f"https://www.arcgis.com/sharing/rest/content/items/{f['id']}")
    f["licence_full"] = re.sub(r"<[^>]+>|\s+", " ", it.get("licenseInfo") or "").strip()[:600]
    f["licence_class"] = licence_class(f["licence_full"])
    oid = it.get("orgId")
    if oid and oid not in orgs:
        orgs[oid] = get(f"https://www.arcgis.com/sharing/rest/portals/{oid}").get("name")
    f["org"] = orgs.get(oid)
    url = it.get("url") or ""
    svc = get(url) if url.startswith("https://") else {}
    layers = (svc.get("layers") or []) + (svc.get("tables") or [])
    lurl = url if "fields" in svc else (f"{url}/{layers[0]['id']}" if layers else None)
    if lurl:
        names = [x["name"] for x in get(lurl).get("fields") or []]
        f["price_fields"] = [n for n in names if PRICE.search(n) or re.search(r"price|salep\b|saleamt", n, re.I)][:4]
        f["rows"] = get(f"{lurl}/query", where="1=1", returnCountOnly="true").get("count")
    time.sleep(0.2)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, help="write the candidates here")
    ap.add_argument("--evaluate", action="store_true", help="read licence, organization, fields and row count of new ArcGIS candidates")
    a = ap.parse_args()
    seen = known()
    with httpx.Client(timeout=60, headers=UA) as c:
        found = socrata(c) + arcgis(c)
        orgs: dict = {}
        for f in found:
            f["known"] = f["id"] in seen
            if a.evaluate and not f["known"] and f["catalog"] == "arcgis":
                evaluate(c, f, orgs)
    found.sort(key=lambda f: (f["known"], f["catalog"], f["domain"] or "", f["title"]))
    if a.json:
        a.json.write_text(json.dumps(found, indent=1))
    for f in found:
        print(f"{'known' if f['known'] else 'NEW  '} {f['catalog']:7} {(f.get('org') or f['domain'] or ''):32.32} {f['title'][:55]:55} "
              f"{(f.get('licence_class') or f['license'] or 'no license stated')[:30]:30} {f.get('rows') or '':>8} {f['updated']} {f['url']}")
    print(f"{len(found)} candidates, {sum(not f['known'] for f in found)} new", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
