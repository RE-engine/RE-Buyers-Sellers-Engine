"""FHFA NMDB aggregate statistics: validation, geography mapping, suppression, scaling and categories."""
import io
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from pipelines.fhfa import nmdb

HEAD = "SOURCE,FREQUENCY,GEOLEVEL,GEOID,GEONAME,MARKET,PERIOD,YEAR,QUARTER,MONTH,SUPPRESSED,SERIESID,VALUE1,VALUE2"


def _zip(path, member: str, rows: list[str]) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(member, "\n".join([HEAD] + rows) + "\n")
    path.write_bytes(buf.getvalue())


def _row(level, gid, name, market, y, q, sid, v, supp="0", freq="Quarterly"):
    return f'NMDB,{freq},{level},{gid},"{name}",{market},{y}Q{q},{y},{q},{3 * q:02d},{supp},{sid},{v},'


def _performance(path):
    rows = []
    for sid in nmdb.SERIES["nmdb_performance"][1]:
        rows += [_row("National", "USA", "United States", "All Mortgages", 2026, 2, sid, "1.5"),
                 _row("Census Region", "RS", "South", "All Mortgages", 2026, 2, sid, "1.9"),
                 _row("Census Division", "DSA", "South Atlantic", "All Mortgages", 2026, 2, sid, "1.8"),
                 _row("State", "TX", "Texas", "All Mortgages", 2026, 2, sid, "2.1"),
                 _row("State", "WY", "Wyoming", "All Mortgages", 2026, 2, sid, "", supp="1"),
                 _row("Metro", "12420", "Austin-Round Rock-San Marcos, TX", "All Mortgages", 2026, 2, sid, "1.2"),
                 _row("Metro", "19124", "Dallas-Plano-Irving, TX (MSAD)", "All Mortgages", 2026, 2, sid, "1.4"),
                 _row("State", "TX", "Texas", "Enterprise Acquisitions", 2026, 2, sid, "0.9")]
    _zip(path, "nmdb-mortgage-performance-statistics-all-quarterly.csv", rows)


class Writer:
    def __init__(self):
        self.rows = []

    def add(self, prov, **k):
        self.rows.append(k)


@pytest.fixture
def prov(monkeypatch):
    monkeypatch.setattr(nmdb.Provenance, "of", classmethod(lambda cls, ms, rid, product, flags=None: SimpleNamespace(flags=flags)))


def _manifest(kind, name):
    return SimpleNamespace(source_id="fhfa_nmdb", release_id=kind, attributes={"kind": kind}, artifact_path=name,
                           sha256="0" * 64, retrieved_at=1)


def test_performance_maps_regions_states_metros_and_keeps_suppressed_null(tmp_path, prov):
    _performance(tmp_path / "p.zip")
    assert nmdb.payload_errors(tmp_path / "p.zip", "nmdb_performance") == []
    w = Writer()
    s = nmdb.transform([_manifest("nmdb_performance", "p.zip")], tmp_path, w, {"12420": set()}, {"19124"})["nmdb_performance"]
    keys = {(r["geo_type"], r["geo_id"]) for r in w.rows}
    assert keys == {("nation", "1"), ("region", "3"), ("census_division", "5"), ("state", "48"), ("state", "56"),
                    ("metro", "12420"), ("metro_division", "19124")}
    assert s["metro_division_rows"] == 4 and s["skipped_levels"] == 0 and s["suppressed"] == 4
    assert s["unmatched_geographies"] == []
    assert next(r for r in w.rows if r["geo_type"] == "metro_division")["geo_vintage"] == "cbsa2023"
    w2 = Writer()
    s2 = nmdb.transform([_manifest("nmdb_performance", "p.zip")], tmp_path, w2, {"12420": set()})["nmdb_performance"]
    assert s2["unmatched_geographies"] == ["Metro:19124 Dallas-Plano-Irving, TX (MSAD)"]  # never dropped silently
    wy = [r for r in w.rows if r["geo_id"] == "56"]
    assert all(r["value"] is None and r["missing_reason"] == "suppressed_by_source" for r in wy)
    tx = next(r for r in w.rows if r["geo_id"] == "48" and r["metric_code"] == "nmdb_share_90_plus_days_past_due")
    assert tx["value"] == 2.1 and tx["period_start"] == date(2026, 4, 1) and tx["period_end"] == date(2026, 6, 30)
    assert tx["period_label"] == "2026Q2" and tx["category"] == ""  # Enterprise submarket row not kept
    assert next(r for r in w.rows if r["geo_type"] == "metro")["geo_vintage"] == "cbsa2023"


def test_new_originations_scale_categories_and_property_value_flag(tmp_path, prov):
    rows = []
    for sid in nmdb.SERIES["nmdb_new"][1]:
        for market in ("All Mortgages", "All Mortgages (Home Purchase)", "All Mortgages (Refinance)", "Jumbo Market"):
            rows.append(f"NMDB,Annual,National,USA,United States,{market},2024,2024,4,12,0,{sid},365,370")
    rows.append("NMDB,Annual,State,AK,Alaska,All Mortgages (Home Purchase),2024,2024,4,12,0,PCT_BLK,1.0,")  # never kept
    _zip(tmp_path / "n.zip", "nmdb-new-mortgage-statistics-all-annual.csv", rows)
    assert nmdb.payload_errors(tmp_path / "n.zip", "nmdb_new") == ["schema drift: geography levels ['Census Region'] not found"]
    w = Writer()
    nmdb.transform([_manifest("nmdb_new", "n.zip")], tmp_path, w, {})
    amt = {r["category"]: r for r in w.rows if r["metric_code"] == "nmdb_avg_origination_amount"}
    assert set(amt) == {"all", "purchase", "refinance"} and amt["purchase"]["value"] == 365000.0
    assert amt["all"]["period_start"] == date(2024, 1, 1) and amt["all"]["period_label"] == "2024"
    assert {r["category"] for r in w.rows if r["metric_code"] == "nmdb_first_time_buyer_share"} == {"purchase"}
    assert {r["category"] for r in w.rows if r["metric_code"] == "nmdb_refinance_share"} == {"all"}
    assert all("not_sale_price" in r["flags"] for r in w.rows if r["metric_code"] == "nmdb_avg_origination_property_value")
    assert not any(r["metric_code"].endswith("blk") for r in w.rows) and len({r["metric_code"] for r in w.rows}) == 12


def test_payload_errors_detect_drift_and_damage(tmp_path):
    p = tmp_path / "o.zip"
    _zip(p, "x.csv", [_row("National", "USA", "United States", "All Mortgages", 2026, 2, "TOT_LOANS", "1")])
    assert "series" in nmdb.payload_errors(p, "nmdb_outstanding")[0]
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("x.csv", "A,B\n1,2\n")
    assert "header" in nmdb.payload_errors(bad, "nmdb_outstanding")[0]
    (tmp_path / "junk.zip").write_bytes(b"not a zip")
    assert "unreadable" in nmdb.payload_errors(tmp_path / "junk.zip", "nmdb_outstanding")[0]


def test_catalog_metrics_and_registry_agree():
    import yaml

    from pipelines.common.catalog import catalog_specs
    specs = [s for s in catalog_specs() if s.source_id == "fhfa_nmdb"]
    assert {s.release_id for s in specs} == set(nmdb.SERIES) and all(s.url.startswith("https://www.fhfa.gov/") for s in specs)
    metrics = yaml.safe_load(open("configs/metrics.yaml"))
    codes = {spec[0] for _, series in nmdb.SERIES.values() for spec in series.values()}
    assert codes == {k for k, v in metrics["metrics"].items() if v["source"] == "fhfa_nmdb"}
    assert codes <= set(metrics["display_names"])


def test_metro_division_geography_and_overlap():
    from backend.app.api.v1 import check_geo, overlap
    from pipelines.geography.keys import normalize_geoid
    assert check_geo("metro_division", "35614") == "35614" and normalize_geoid("metro_division", "35614") == "35614"
    m = {"35614": {"36061", "34017"}, "35620": {"36061", "34017", "36059"}, "35004": {"36059"}, "12420": {"48453"}}
    assert overlap(("metro_division", "35614"), ("metro", "35620"), m) is True  # a division of the metro
    assert overlap(("metro_division", "35614"), ("metro", "12420"), m) is False
    assert overlap(("metro_division", "35614"), ("metro_division", "35004"), m) is False  # one type tiles
    assert overlap(("metro_division", "35614"), ("county", "36061"), m) is True
    assert overlap(("county", "36059"), ("metro_division", "35614"), m) is False
    assert overlap(("state", "34"), ("metro_division", "35614"), m) is True and overlap(("region", "3"), ("metro_division", "35614"), m) is False
    assert overlap(("metro_division", "99994"), ("metro", "35620"), {"35620": {"1"}, "99994": None}) is None


def test_census_division_geography_and_overlap():
    import pytest

    from backend.app.api.v1 import ApiError, check_geo, overlap
    from pipelines.geography.keys import DIVISION_STATES, REGION_STATES, STATE_DIVISION, STATE_FIPS, STATE_REGION
    assert sorted(s for sts in DIVISION_STATES.values() for s in sts) == sorted(v for k, v in STATE_FIPS.items() if k != "PR")
    assert all(len({STATE_REGION[s] for s in sts}) == 1 for sts in DIVISION_STATES.values())  # each nests in one region
    assert set(STATE_DIVISION) == {s for sts in REGION_STATES.values() for s in sts}
    assert check_geo("census_division", "9") == "9"
    with pytest.raises(ApiError):
        check_geo("census_division", "0")
    assert overlap(("census_division", "7"), ("state", "48"), {}) is True and overlap(("county", "06037"), ("census_division", "7"), {}) is False
    assert overlap(("census_division", "2"), ("region", "1"), {}) is True and overlap(("region", "3"), ("census_division", "2"), {}) is False
    assert overlap(("census_division", "2"), ("metro_division", "35614"), {"35614": {"36061"}}) is True
