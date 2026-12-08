"""FEMA National Risk Index (FEMA's ArcGIS layer) and CFPB Mortgage Performance Trends (public-domain CSVs)."""
import gzip

from backend.tests.conftest import make_manifest
from pipelines.cfpb import mpt
from pipelines.common import paged
from pipelines.common.catalog import catalog_specs
from pipelines.common.observations import ObservationWriter
from pipelines.fema import nri


def _rows(path):
    lines = [r.split("\t") for r in gzip.decompress(path.read_bytes()).decode().splitlines()]
    return [dict(zip(lines[0], r)) for r in lines[1:]]


def _nri_csv(n=3100, version="December 2025"):
    out = [",".join(nri.FIELDS)]
    for i in range(n):
        vals = [f"{1000 + i:05d}", version, "Relatively Low", "57.5", "19756570.05", "40.1", "38.0", "55.1"] + \
               ["" if h == "CFLD" else "12.5" for h in nri.HAZARDS]
        out.append(",".join(vals))
    return gzip.compress(("\n".join(out) + "\n").encode(), mtime=0)


def test_nri_catalog_validation_and_transform(tmp_path):
    spec = [s for s in catalog_specs() if s.source_id == "fema_nri"][0]
    assert spec.attributes["fetcher"] == "arcgis" and spec.attributes["version"] == "December 2025"
    paged.check_fields(str(spec.attributes["fields"]).split(","))
    p = tmp_path / "n.csv.gz"
    p.write_bytes(_nri_csv())
    assert nri.payload_errors(p, "December 2025") == []
    assert "update configs/catalog.yaml" in nri.payload_errors(p, "March 2023")[0]
    p.write_bytes(_nri_csv(n=10))
    assert "distinct" in nri.payload_errors(p, "December 2025")[0]
    m = make_manifest(tmp_path, "fema_nri", "fema_nri_counties_2025-12", _nri_csv(n=2),
                      {"kind": "fema_nri_counties", "version": "December 2025"}, suffix=".csv.gz")
    w = ObservationWriter(tmp_path / "rows.tsv.gz")
    s = nri.transform([m], tmp_path, w)
    w.close()
    assert s["counties"] == 2 and s["rows"] == 2 * (len(nri.SCALARS) + len(nri.HAZARDS))
    rec = _rows(tmp_path / "rows.tsv.gz")
    v = {(r["geo_id"], r["metric_code"], r["category"]): r for r in rec}
    assert float(v[("01000", "fema_nri_expected_annual_loss", "")]["value"]) == 19756570.05
    coastal = v[("01000", "fema_nri_hazard_risk_score", "coastal_flooding")]
    assert coastal["value"] in ("", "\\N") and coastal["missing_reason"] == "not_applicable"
    assert {r["period_label"] for r in rec} == {"2025-12"} and "planning_index_not_local_assessment" in rec[0]["quality_flags"]


STATE = "RegionType,Name,FIPSCode,2008-01,2026-03\nNational,United States,-----,1.6,1.0\nState,Wyoming,'56',0.8,1.0\n"
METRO = ("RegionType,Name,CBSACode,2008-01,2026-03\nNational,United States,-----,1.6,1.0\n"
         "MetroArea,\"Indianapolis-Carmel-Greenwood, IN\",'26900',1.2,0.9\nMetroArea,Gone,'99999',1,1\n"
         "NonMetroArea,Wisconsin,55-non,1.1,0.5\n")
COUNTY = "RegionType,State,Name,FIPSCode,2008-01,2026-03\nNational,,United States,-----,3.6,3.0\nCounty,WI,Winnebago County,'55139',1.3,\n"


def test_cfpb_specs_checks_and_transform(tmp_path):
    specs = [s for s in catalog_specs() if s.source_id == "cfpb_mpt"]
    assert len(specs) == 6 and all(s.url.endswith("-thru-2026-03.csv") for s in specs)
    p = tmp_path / "s.csv"
    p.write_text(STATE)
    assert "only 2 rows" in mpt.payload_errors(p, "state", "2026-03")[0]
    assert any("do not run" in e for e in mpt.payload_errors(p, "state", "2026-06"))
    p.write_text(STATE.replace("0.8", "abc"))
    assert any("not percentages" in e for e in mpt.payload_errors(p, "state", "2026-03"))
    ms = [make_manifest(tmp_path, "cfpb_mpt", f"cfpb_mpt_{lvl}_90-plus_thru_2026-03", text,
                        {"kind": "cfpb_mpt", "level": lvl, "metric": "90-plus", "through": "2026-03"})
          for lvl, text in (("state", STATE), ("metro", METRO), ("county", COUNTY))]
    old = make_manifest(tmp_path, "cfpb_mpt", "cfpb_mpt_state_90-plus_thru_2025-12", STATE.replace("1.0", "9.9"),
                        {"kind": "cfpb_mpt", "level": "state", "metric": "90-plus", "through": "2025-12"})
    w = ObservationWriter(tmp_path / "rows.tsv.gz")
    s = mpt.transform(ms + [old], tmp_path, w, {"26900"})
    w.close()
    assert s["through"] == "2026-03" and s["skipped_areas"] == 2  # unknown CBSA and the non-metro part of a state
    rec = _rows(tmp_path / "rows.tsv.gz")
    v = {(r["geo_type"], r["geo_id"], r["period_label"]): r for r in rec}
    assert len([k for k in v if k[0] == "nation"]) == 2  # the national row is kept once, not once per file
    assert float(v[("state", "56", "2026-03")]["value"]) == 1.0  # the newest vintage only (older one says 9.9)
    assert v[("metro", "26900", "2008-01")]["geo_vintage"] == "cbsa2023"
    assert v[("county", "55139", "2026-03")]["missing_reason"] == "suppressed_by_source"
    assert len({r["release_id"] for r in rec}) == 1
