"""Transaction cleaning and area statistics, ready for an authorized source (none is integrated).

Cleaning, in order, each step counted:
1. corrections: a record that supersedes another removes it (latest recorded wins);
2. duplicates: the same county, document id, or the same parcel set + date + price, are kept once;
3. exclusions from price statistics (rows stay counted, with reasons): missing price, nominal price (under
   NOMINAL_PRICE), non-market transfers, multi-parcel sales (price not attributable to one property), and a
   recording delay over MAX_RECORDING_LAG_DAYS (flagged, still used);
4. statistics only from arms-length or unknown-type single-parcel sales with a price.

A statistic is published only when at least MIN_SALES qualifying sales support it (MIN_SALES_PER_SQFT for price
per square foot); otherwise it is null with `below_display_threshold`. Assessed or modelled values are never used.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median, quantiles

from pipelines.property.schema import TransactionRecord

NOMINAL_PRICE = 1_000.0
MIN_SALES = 30
MIN_SALES_PER_SQFT = 30
MAX_RECORDING_LAG_DAYS = 120


@dataclass
class Cleaned:
    usable: list[TransactionRecord]
    counts: dict[str, int]


def clean(records: list[TransactionRecord]) -> Cleaned:
    counts = defaultdict(int)
    counts["input"] = len(records)
    superseded = {(r.county_fips, r.supersedes) for r in records if r.supersedes}
    live = [r for r in records if (r.county_fips, r.transaction_id) not in superseded]
    counts["superseded"] = len(records) - len(live)
    seen_doc, seen_sig, dedup = set(), set(), []
    # latest recording first, so a re-recorded duplicate keeps its newest version
    for r in sorted(live, key=lambda r: (r.recorded_date or r.transaction_date or date.min, r.transaction_id), reverse=True):
        doc = (r.county_fips, r.transaction_id)
        sig = (tuple(sorted(k.uid for k in r.parcel_keys)), r.transaction_date, r.sale_price)
        if doc in seen_doc or sig in seen_sig:
            counts["duplicate"] += 1
            continue
        seen_doc.add(doc)
        seen_sig.add(sig)
        dedup.append(r)
    usable = []
    for r in dedup:
        if r.transaction_date and r.recorded_date and (r.recorded_date - r.transaction_date).days > MAX_RECORDING_LAG_DAYS:
            r.quality_flags.append("delayed_recording")
            counts["delayed_recording"] += 1
        if r.sale_price is None:
            counts["excluded_missing_price"] += 1
        elif r.sale_price < NOMINAL_PRICE:
            counts["excluded_nominal_price"] += 1
        elif r.transfer_type == "non_market":
            counts["excluded_non_market"] += 1
        elif len(r.parcel_keys) > 1:
            counts["excluded_multi_parcel"] += 1
        else:
            usable.append(r)
    counts["usable"] = len(usable)
    return Cleaned(usable, dict(counts))


def area_statistics(sales: list[TransactionRecord]) -> dict:
    """Median price, quartiles, count and volume; price per square foot only from sales with building area."""
    n = len(sales)
    out: dict = {"sales": n, "volume": sum(s.sale_price for s in sales) if sales else 0.0}
    if n < MIN_SALES:
        out.update(median_price=None, p25_price=None, p75_price=None, missing_reason="below_display_threshold")
    else:
        prices = sorted(s.sale_price for s in sales)
        q = quantiles(prices, n=4, method="inclusive")
        out.update(median_price=median(prices), p25_price=q[0], p75_price=q[2], missing_reason=None)
    per = [s.sale_price / s.building_area_sqft for s in sales if s.building_area_sqft and s.building_area_sqft > 0]
    out["sales_with_area"] = len(per)
    out["median_price_per_sqft"] = median(per) if len(per) >= MIN_SALES_PER_SQFT else None
    if out["sales"] and sum(1 for s in sales if s.transfer_type == "unknown") / n > 0.5:
        out["flags"] = ["transfer_type_mostly_unknown"]
    return out
