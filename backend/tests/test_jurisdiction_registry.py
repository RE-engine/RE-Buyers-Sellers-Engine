"""The 50-state jurisdiction registry (configs/jurisdiction_registry.yaml) is complete and consistent with the build."""
import yaml

from pipelines.geography.keys import STATES_AND_DC
from pipelines.property import adapters
from pipelines.property import build as pb

REG = yaml.safe_load((adapters.ROOT / "configs" / "jurisdiction_registry.yaml").read_text())
STATUS = {"integrated_statewide", "integrated_partial", "candidate", "blocked", "nondisclosure", "no_source_found", "not_surveyed"}
ACCESS = {"open", "http_403", "login_required", "interactive_only", "paid", "no_license_stated", "prohibited"}
USE = {"permitted", "statistics_only", "prohibited", "unknown"}


def test_every_state_and_dc_once_with_known_vocabulary():
    assert set(REG["states"]) == set(STATES_AND_DC)
    for fips, e in REG["states"].items():
        assert e["status"] in STATUS and e["disclosure"] in {"full", "nondisclosure", "partial"}, fips
        assert e["disclosure_basis"] in {"verified", "secondary"}, fips
        assert (e["status"] == "nondisclosure") == (e["disclosure"] == "nondisclosure"), fips
        for s in e.get("sources") or []:
            assert ("source_id" in s) != ("name" in s) and s["access"] in ACCESS and s["commercial_use"] in USE, (fips, s)
            assert s["evidence"] in {"transaction_records", "latest_sale_records", "aggregate_only"} and s["checked"]


def test_registry_matches_the_approved_sources_and_build_groups():
    cfg = adapters.config()
    listed = {s["source_id"] for e in REG["states"].values() for s in e.get("sources") or [] if "source_id" in s}
    sale_sources = {k for k, v in cfg.items() if v.get("approved") and v.get("kind") in ("transactions", "parcels_and_last_sale")}
    assert sale_sources <= listed and listed <= set(cfg)  # every integrated sale source is accounted for, nothing invented
    integrated = {f for f, e in REG["states"].items() if e["status"].startswith("integrated")}
    group_states = {st for _, st in pb.GROUPS.values() if st} | {"17", "36", "42", "53", "27", "08", "31"}
    assert group_states == integrated
    for f, e in REG["states"].items():  # an integrated state lists an open, approved source
        if f in integrated:
            assert any(cfg.get(s.get("source_id"), {}).get("approved") for s in e["sources"]), f



def test_discovery_filters_keep_sales_and_drop_lookalikes():
    import importlib.util
    spec = importlib.util.spec_from_file_location("discover", adapters.ROOT / "scripts" / "discover_property_sources.py")
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    assert d.PRICE.search("saleamount") and d.PRICE.search("line_11_full_consideration") and not d.PRICE.search("assessed_value")
    for t in ("Treasurer - Annual Tax Sale", "Surplus Properties Sold", "Housing Median Sales Prices"):
        assert d.NOT_SALES.search(t), t
    assert {"5mzw-sjtu", "it54-y4c6", "wvhk-k5uv"} <= d.known()  # integrated sources are recognised


def test_discovery_licence_classes():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("disc", Path(__file__).resolve().parents[2] / "scripts" / "discover_property_sources.py")
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    assert d.licence_class("To the extent possible under law, Sarpy County has waived all copyright") == "open_public_domain"
    assert d.licence_class("This work is licensed under a Creative Commons Attribution 4.0 International License") == "open_attribution"
    assert d.licence_class("CC BY-SA") == "share_alike"
    assert d.licence_class("CC BY-NC-SA Spokane County") == "prohibited"
    assert d.licence_class("This product has been developed solely for internal use only") == "prohibited"
    assert d.licence_class("USE CONSTRAINTS - The City is not responsible") == "terms_or_disclaimer"
    assert d.licence_class("") == "no_license"
