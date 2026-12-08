"""Adapter registry for parcel, transaction, listing-aggregate and rental-benchmark sources.

An adapter turns one provider's files into the records of pipelines/property/schema.py (or, for aggregates, rows for
an ObservationWriter). Every adapter is gated by configs/property_sources.yaml: `enabled()` is false unless the entry
says approved: true, so nothing is fetched or parsed by default. The engine never scrapes, never bypasses
authentication and never fetches from a provider whose terms forbid it.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs" / "property_sources.yaml"


class NotApproved(PermissionError):
    pass


def config(path: Path = CONFIG) -> dict:
    return yaml.safe_load(path.read_text())["sources"]


def enabled(source_id: str, path: Path = CONFIG) -> bool:
    return config(path).get(source_id, {}).get("approved") is True


def require(source_id: str, path: Path = CONFIG) -> dict:
    """The entry for an approved source, or NotApproved naming the decision that gates it."""
    entry = config(path).get(source_id)
    if entry is None:
        raise NotApproved(f"{source_id}: not registered in {path.name}")
    if entry.get("approved") is not True:
        raise NotApproved(f"{source_id}: gated ({entry.get('decision')})")
    return entry


def status(path: Path = CONFIG) -> list[dict]:
    return [{"source_id": k, "kind": v.get("kind"), "approved": v.get("approved") is True, "category": v.get("category"),
             "decision": v.get("decision")} for k, v in config(path).items()]


def parse_specs(path: Path = CONFIG) -> dict:
    """source_id -> declarative `parse:` spec of every approved source that has one (pipelines/property/sources.py
    generic_sales)."""
    return {sid: e["parse"] for sid, e in config(path).items() if e.get("approved") is True and e.get("parse")}


def fingerprint(path: Path = CONFIG) -> str:
    """Hash of the parse specs: part of the property stage key, so editing a spec rebuilds the stage."""
    import hashlib
    import json
    return hashlib.sha256(json.dumps(parse_specs(path), sort_keys=True).encode()).hexdigest()[:16]
