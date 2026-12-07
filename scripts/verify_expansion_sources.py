"""Independent corroboration check of the corporate expansion register's cited sources (read-only).

For every evidence URL in configs/intelligence/corporate_expansion_events.json, fetch the page once and record:
- the HTTP outcome (status, or the error class);
- whether the page text names the organization (any distinctive word of its name);
- whether it states the announced job count (as 4,000 / 4000 / "4 000"), when the register gives one;
- whether it mentions the municipality or state named in the register.

A page "corroborates" an event when it is reachable, names the organization and either states the job figure or
names the place. This checks that the cited source says what the register says. It is not a check that the
investment happened. Pages that block automated requests are "unchecked", not "contradicted". The register is
never modified; the report is written separately.

Each event is then classified:
- confirmed_announcement: a company, government or regulatory source corroborates it;
- reported_only: only news reports corroborate it, or the register status is "reported";
- unverified: no cited source could be corroborated in this run.

Usage: uv run python scripts/verify_expansion_sources.py --out docs/research/expansion-verification.json [--delay 1.0]
"""
import argparse
import html
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "configs" / "intelligence" / "corporate_expansion_events.json"
UA = "Mozilla/5.0 (compatible; research-citation-check/1.0)"
STOP = {"inc", "inc.", "corp", "corp.", "corporation", "company", "co", "co.", "llc", "ltd", "group", "the", "of", "and",
        "north", "america", "american", "usa", "us", "u.s.", "international", "holdings", "motor", "motors", "manufacturing",
        "technologies", "technology", "industries", "plc", "ag", "se", "sa", "na", "&"}
PRIMARY = {"company_release", "government_release", "regulatory_filing"}
STATES = {"01": "Alabama", "04": "Arizona", "05": "Arkansas", "06": "California", "08": "Colorado", "09": "Connecticut", "10": "Delaware",
          "12": "Florida", "13": "Georgia", "16": "Idaho", "17": "Illinois", "18": "Indiana", "19": "Iowa", "20": "Kansas", "21": "Kentucky",
          "22": "Louisiana", "23": "Maine", "24": "Maryland", "25": "Massachusetts", "26": "Michigan", "27": "Minnesota", "28": "Mississippi",
          "29": "Missouri", "30": "Montana", "31": "Nebraska", "32": "Nevada", "33": "New Hampshire", "34": "New Jersey", "35": "New Mexico",
          "36": "New York", "37": "North Carolina", "38": "North Dakota", "39": "Ohio", "40": "Oklahoma", "41": "Oregon", "42": "Pennsylvania",
          "44": "Rhode Island", "45": "South Carolina", "46": "South Dakota", "47": "Tennessee", "48": "Texas", "49": "Utah", "50": "Vermont",
          "51": "Virginia", "53": "Washington", "54": "West Virginia", "55": "Wisconsin", "56": "Wyoming", "02": "Alaska", "15": "Hawaii",
          "11": "District of Columbia"}


def page_text(body: str) -> str:
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", body))).lower()


def name_tokens(org: str) -> list[str]:
    words = [w.strip(",.()").lower() for w in org.split()]
    return [w for w in words if len(w) >= 3 and w not in STOP] or [org.lower()]


def job_patterns(n: int | None) -> list[str]:
    if not n:
        return []
    return [f"{n:,}", str(n), f"{n:,}".replace(",", " "), f"{n:,}".replace(",", ".")]


def check(text: str, event: dict) -> dict:
    org = any(t in text for t in name_tokens(event["organization"]))
    # The current figure or, for revised events, the figure at announcement: either one stated is a match.
    figures = [n for n in (event.get("jobs_announced"), event.get("initial_jobs_announced")) if n]
    job_hit = None if not figures else any(re.search(rf"(?<![\d,.]){re.escape(p)}(?![\d])", text)
                                           for n in figures for p in job_patterns(n))
    place_words = [w.strip().lower() for w in re.split(r",", event.get("municipality") or "") if len(w.strip()) > 2]
    state = STATES.get(event.get("state") or "", "")
    place = any(w in text for w in place_words) or (bool(state) and state.lower() in text)
    return {"names_organization": org, "states_job_figure": job_hit, "names_place": place,
            "corroborates": org and (bool(job_hit) or place)}


def fetch(client: httpx.Client, url: str) -> tuple[str, int | None, str | None]:
    try:
        r = client.get(url)
    except httpx.HTTPError as e:
        return "error", None, type(e).__name__
    if r.status_code in (401, 403, 429) or r.status_code == 503:
        return "blocked", r.status_code, None
    if r.status_code >= 400:
        return "http_error", r.status_code, None
    ctype = r.headers.get("content-type", "")
    if "html" not in ctype and "text" not in ctype:
        return "non_html", r.status_code, ctype.split(";")[0]
    return "ok", r.status_code, r.text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    a = ap.parse_args()
    reg = json.loads(REGISTER.read_text())
    results = []
    with httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": UA, "Accept": "text/html,*/*"}) as client:
        for e in reg["events"]:
            ev = {"event_id": e["event_id"], "organization": e["organization"], "register_status": e["status"],
                  "register_verification_status": e.get("verification_status"), "sources": []}
            for x in e["evidence"]:
                outcome, status, payload = fetch(client, x["url"])
                src = {"url": x["url"], "source_type": x["source_type"], "outcome": outcome, "http_status": status}
                if outcome == "ok":
                    src.update(check(page_text(payload), e))
                elif payload:
                    src["detail"] = payload
                ev["sources"].append(src)
                time.sleep(a.delay)
            good = [s for s in ev["sources"] if s.get("corroborates")]
            if any(s["source_type"] in PRIMARY for s in good) and e["status"] != "reported":
                ev["classification"] = "confirmed_announcement"
            elif good:
                ev["classification"] = "reported_only"
            else:
                ev["classification"] = "unverified"
            ev["unchecked_sources"] = sum(s["outcome"] in ("blocked", "error", "non_html") for s in ev["sources"])
            results.append(ev)
            print(f"{ev['classification']:24} {e['event_id']}", file=sys.stderr)
    counts = {}
    for r in results:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    outcomes = {}
    for r in results:
        for s in r["sources"]:
            outcomes[s["outcome"]] = outcomes.get(s["outcome"], 0) + 1
    report = {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "register_generated_on": reg.get("generated_on"),
              "events": len(results), "sources": sum(len(r["sources"]) for r in results), "classification_counts": counts,
              "fetch_outcomes": outcomes,
              "method": "automated text corroboration of cited pages; not an analyst verification of the underlying facts",
              "results": results}
    a.out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
