"""Parcel/transaction contracts and statistics on invented records; adapters stay gated."""
from datetime import date

import pytest

from pipelines.property import adapters
from pipelines.property.schema import Licence, ParcelKey, PrivacyError, TransactionRecord, refuse_personal_fields
from pipelines.property.transactions import MIN_SALES, area_statistics, clean

LIC = Licence("test", "https://example.test/terms", "A", "none", date(2026, 12, 7))


def key(pid, county="06065"):
    return ParcelKey(county[:2], county, "county", pid)


def tx(i, price, *, county="06065", parcels=None, ttype="arms_length", rec=date(2026, 1, 10), supersedes=None, area=None):
    return TransactionRecord(f"D{i}", county, parcels or (key(f"P{i}", county),), date(2026, 1, 1), rec, price, "sfr", LIC,
                             transfer_type=ttype, supersedes=supersedes, building_area_sqft=area)


def test_parcel_ids_are_jurisdiction_scoped_and_text():
    a, b = key("001-23", "06065"), key("001-23", "06071")
    assert a.uid != b.uid  # same published id in two counties is two parcels
    with pytest.raises(ValueError):
        ParcelKey("6", "06065", "county", "1")  # leading zero required
    with pytest.raises(ValueError):
        ParcelKey("06", "48453", "county", "1")  # county outside the state


def test_personal_fields_refused():
    with pytest.raises(PrivacyError):
        refuse_personal_fields(["APN", "Owner_Name", "sale_price"])
    refuse_personal_fields(["APN", "sale_price", "year_built"])


def test_cleaning_rules():
    recs = [tx(1, 500_000), tx(2, 10), tx(3, 400_000, ttype="non_market"), tx(4, None),
            tx(5, 900_000, parcels=(key("A"), key("B"))), tx(6, 300_000), tx(7, 310_000, supersedes="D6"),
            tx(8, 500_000, parcels=(key("P1"),)), tx(9, 250_000, rec=date(2026, 9, 1))]
    c = clean(recs)
    assert c.counts["superseded"] == 1 and c.counts["duplicate"] == 1  # D8 repeats D1's parcel, date and price
    assert c.counts["excluded_nominal_price"] == 1 and c.counts["excluded_non_market"] == 1
    assert c.counts["excluded_missing_price"] == 1 and c.counts["excluded_multi_parcel"] == 1
    assert sorted(r.transaction_id for r in c.usable) == ["D7", "D8", "D9"]  # deterministic: later id wins a tie
    assert "delayed_recording" in next(r for r in c.usable if r.transaction_id == "D9").quality_flags


def test_minimum_sample_and_no_substitution():
    few = [tx(i, 100_000 + i) for i in range(MIN_SALES - 1)]
    s = area_statistics(few)
    assert s["median_price"] is None and s["missing_reason"] == "below_display_threshold" and s["sales"] == MIN_SALES - 1
    many = [tx(i, 100_000 + 1000 * i, area=1000) for i in range(MIN_SALES)]
    s = area_statistics(many)
    assert s["median_price"] == pytest.approx(114_500) and s["median_price_per_sqft"] == pytest.approx(114.5)


def test_adapters_gated_by_default():
    assert not any(x["approved"] for x in adapters.status())
    with pytest.raises(adapters.NotApproved, match="decision"):
        adapters.require("regrid_parcels")
