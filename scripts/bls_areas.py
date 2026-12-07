"""Write configs/bls_laus_areas.json: the LAUS areas requested with a BLS key (all states, counties and 2023 metros).

Usage: uv run python scripts/bls_areas.py [--data-dir data]
Reads the current built snapshot's county boundaries and 2023 metro titles. Re-run after a geography update.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.services.store import Store  # noqa: E402
from pipelines.bls.laus import metro_principal_state  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("RE_DATA_DIR", ROOT / "data")))
    snap = Store(ap.parse_args().data_dir.resolve()).get()
    counties = sorted(f["properties"]["geo_id"] for f in json.loads((snap.path / "boundaries" / "county.geojson").read_text())["features"])
    metros, unresolved = {}, []
    for cbsa, title in snap.cursor().execute("SELECT geo_id, name FROM geographies WHERE geo_type='metro' AND geo_vintage='cbsa2023' ORDER BY 1").fetchall():
        st = metro_principal_state(title or "")
        if st:
            metros[cbsa] = st
        else:
            unresolved.append(cbsa)
    out = {"source_snapshot": snap.snapshot_id, "states": sorted({c[:2] for c in counties}), "counties": counties, "metros": metros,
           "unresolved_metros": unresolved}
    (ROOT / "configs" / "bls_laus_areas.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(out['states'])} states, {len(counties)} counties, {len(metros)} metros, {len(unresolved)} unresolved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
