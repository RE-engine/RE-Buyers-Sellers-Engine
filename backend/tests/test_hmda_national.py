"""Nationwide HMDA file: streaming extract, integrity checks, cache keying, aggregates and reconciliation."""
import io
import zipfile
from datetime import UTC, datetime

import pytest

from backend.tests.conftest import one, run_transform
from backend.tests.test_pep_fhfa_hmda import LAR_HDR, lar_row
from pipelines.hmda import lar, national

MEMBER = "2024_public_lar_one_year_csv.csv"
LM = datetime(2026, 6, 23, 13, 26, tzinfo=UTC)


# The national files' own conventions (verified on 2024): underscore column name and postal state codes.
NAT_HDR = LAR_HDR.replace("open-end_line_of_credit", "open_end_line_of_credit")
POSTAL = {"48": "TX", "06": "CA"}


def nrow(county, **kw) -> str:
    f = lar_row(county, 2024, **kw).split(",")
    f[2] = POSTAL.get(f[2], f[2])
    return ",".join(f)


def zipped(rows: list[str], member: str = MEMBER, extra: dict | None = None, header: str = NAT_HDR) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(member, header + "\n" + "\n".join(rows) + "\n")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def nat(mk, rows, **kw):
    return mk("hmda", "lar_2024_national_one_year", zipped(rows, **kw), suffix=".zip", last_modified=LM,
              attributes={"kind": "hmda_lar_national", "year": 2024, "dataset": "one_year", "member": MEMBER})


ROWS = [nrow("48001", income="100"), nrow("48001", income="NA", occ="3"), nrow("48001", lien="2"),
        nrow("48001", lien="1111"), nrow("48001", income="-5", age="8888"),
        nrow("48003", income="200", amount="405000", occ="2", age="<25"),
        nrow("48005", dwelling="Multifamily:Site-Built"),  # in the file, no eligible loan: a real zero
        nrow("NA", income="50").replace(",NA,NA,", ",TX,NA,"),  # Texas loan without a county
        nrow("06001", amount="805000"),
        nrow("48001", lien="1111").replace(",1,1,1111,", ",3,1,1111,"),  # denied: not counted as an unclassifiable origination
        nrow("NA", lien="2").replace(",NA,NA,", ",TX,NA,")]  # Texas record without a county that is not an eligible loan


def test_national_extract_aggregates_every_level_and_matches_county_definition(tmp_path, mk):
    m = nat(mk, ROWS)
    ext = [mk("hmda", "lar_2024_48001", LAR_HDR + "\n" + "\n".join(lar_row("48001", 2024, **kw) for kw in (
              {"income": "100"}, {"income": "NA", "occ": "3"}, {"lien": "2"}, {"lien": "1111"}, {"income": "-5", "age": "8888"})) + "\n",
              {"kind": "hmda_lar_county", "year": 2024, "county": "48001"}),
           mk("hmda", "lar_2023_48001", LAR_HDR + "\n" + lar_row("48001", 2023) + "\n" + lar_row("48001", 2023) + "\n",
              {"kind": "hmda_lar_county", "year": 2023, "county": "48001"})]
    summary = {}
    con = run_transform(tmp_path, lambda w: summary.update(lar.transform([m] + ext, tmp_path, w,
                                                                          {"99999": {"48001", "48003"}, "88888": {"48001", "48777"}})))
    q = lambda metric, gt, g: one(con, "SELECT value, quality_flags, release_id, available_from FROM observations WHERE metric_code=? "
                                       "AND geo_type=? AND geo_id=? AND period_label='2024' AND category=''", metric, gt, g)
    v, flags, rel, avail = q("hmda_purchase_originations", "county", "48001")
    assert v == 3.0 and "excluded_unknown_filters:1" in flags and rel == "hmda_2024_one_year" and str(avail) == "2026-06-23"
    assert "available_from_last_modified" in flags and "national_file" in flags
    assert q("hmda_median_applicant_income", "county", "48001")[0] == pytest.approx(47.5)  # same as the county-file rule
    assert q("hmda_owner_occupied_share", "county", "48001")[0] == pytest.approx(200 / 3)
    assert q("hmda_purchase_originations", "county", "48005")[0] == 0.0
    assert q("hmda_median_loan_amount", "county", "48005")[0] is None
    assert q("hmda_purchase_originations", "metro", "99999")[0] == 4.0
    assert q("hmda_median_loan_amount", "metro", "99999")[0] == 305000.0
    # Texas includes the loan without a county; the nation includes every eligible loan.
    v, flags, *_ = q("hmda_purchase_originations", "state", "48")
    assert v == 5.0 and "loans_without_county:1" in flags
    assert q("hmda_purchase_originations", "nation", "1")[0] == 6.0
    assert q("hmda_median_loan_amount", "nation", "1")[0] == 305000.0
    # A metro with a member county absent from the file gets no value, never a partial sum.
    assert one(con, "SELECT count(*) FROM observations WHERE geo_id='88888'") == (0,)
    # The 2024 county extract is reconciled, not emitted twice; growth spans the two inputs and says so.
    assert one(con, "SELECT count(*) FROM observations WHERE geo_id='48001' AND period_label='2024' AND metric_code='hmda_purchase_originations'") == (1,)
    rec = summary["national"][2024]["reconciliation"]
    assert rec == [{"county": "48001", "extract_eligible": 3, "national_eligible": 3, "extract_median_amount": 305000.0,
                    "national_median_amount": 305000.0, "match": True}]
    g, flags = one(con, "SELECT value, quality_flags FROM observations WHERE metric_code='hmda_purchase_origination_growth' AND geo_id='48001'")
    assert g == pytest.approx(50.0) and "endpoints_from_different_files" in flags and "national_file" in flags
    info = summary["national"][2024]
    assert info["rows"] == 11 and info["eligible"] == 6 and info["no_county"] == 2 and info["cached"] is False
    assert info["eligible_without_county"] == 1 and info["eligible_without_state"] == 0  # the flags count eligible loans only
    assert "loans_without_county:1" in q("hmda_purchase_originations", "nation", "1")[1]
    assert info["column_aliases"] == {"open-end_line_of_credit": "open_end_line_of_credit"}
    assert info["state_code_disagrees_with_county"] == 0
    assert info["geographies"] == {"nation": 1, "state": 2, "county": 4, "metro": 1} and info["metros_missing_members"] == {"88888": ["48777"]}
    assert one(con, "SELECT count(*) FROM observations WHERE category ILIKE '%white%' OR category ILIKE '%female%' OR metric_code ILIKE '%race%' OR metric_code ILIKE '%sex%'") == (0,)


def test_national_extract_is_cached_by_payload_and_version(tmp_path, mk):
    m = nat(mk, ROWS)
    p1, i1 = national.extract(tmp_path / m.artifact_path, m.sha256, MEMBER, 2024, tmp_path)
    p2, i2 = national.extract(tmp_path / m.artifact_path, m.sha256, MEMBER, 2024, tmp_path)
    assert p1 == p2 and i1["cached"] is False and i2["cached"] is True and i2["eligible"] == i1["eligible"]
    assert m.sha256[:16] in p1.name and f"-x{national.EXTRACT_VERSION}" in p1.name
    assert not list(p1.parent.glob(".*part"))  # temporary files are gone
    sums = national.summaries(p1, i1, {})  # no metros at all: counties, states and the nation still aggregate
    assert sums[("nation", "1")].eligible == 6 and not any(gt == "metro" for gt, _ in sums)
    other = nat(mk, ROWS[:2])
    p3, i3 = national.extract(tmp_path / other.artifact_path, other.sha256, MEMBER, 2024, tmp_path)
    assert p3 != p1 and i3["eligible"] == 2


@pytest.mark.parametrize("rows,extra,match", [
    (ROWS + [lar_row("48001", 2023)], None, "activity year"),
    (ROWS + ["2024,LEI,48,48001"], None, "fields"),
    (ROWS, {"second.csv": "x"}, "exactly one member"),
])
def test_national_integrity_failures_stop_the_build(tmp_path, mk, rows, extra, match):
    m = nat(mk, rows, extra=extra)
    with pytest.raises(ValueError, match=match):
        national.extract(tmp_path / m.artifact_path, m.sha256, MEMBER, 2024, tmp_path)
    assert not list((tmp_path / "cache" / "hmda").glob("*.parquet"))


def test_national_payload_checks_at_ingest(tmp_path, mk):
    ok = nat(mk, ROWS)
    assert national.payload_errors(tmp_path / ok.artifact_path, MEMBER, 2024) == []
    assert "activity year" in national.payload_errors(tmp_path / ok.artifact_path, MEMBER, 2023)[0]
    assert national.payload_errors(tmp_path / mk("hmda", "fips", zipped(ROWS, header=LAR_HDR), suffix=".zip").artifact_path, MEMBER, 2024) == []
    bad = mk("hmda", "x", zipped(ROWS, header=NAT_HDR.replace("occupancy_type", "occupancy")), suffix=".zip")
    assert "missing required columns ['occupancy_type']" in national.payload_errors(tmp_path / bad.artifact_path, MEMBER, 2024)[0]
    broken = mk("hmda", "y", b"PK\x03\x04 not a zip", suffix=".zip")
    assert "unreadable" in national.payload_errors(tmp_path / broken.artifact_path, MEMBER, 2024)[0]


def test_catalog_pins_the_2024_national_file_and_validation_runs_the_checks(tmp_path, mk):
    from pipelines.common.catalog import all_specs, select
    from pipelines.common.validation import validate_release
    spec = select(all_specs(), {"hmda"}, {"lar_2024_national_one_year"})[0]
    assert spec.url.startswith("https://files.ffiec.cfpb.gov/") and spec.required_members == [MEMBER]
    assert spec.attributes == {"kind": "hmda_lar_national", "year": 2024, "dataset": "one_year", "member": MEMBER}
    good = nat(mk, ROWS)
    assert validate_release(good.model_copy(update={"release_id": spec.release_id}), spec, tmp_path).status == "valid"
    bad = mk("hmda", spec.release_id, zipped([nrow("48001").replace("2024,", "2023,", 1)]), suffix=".zip")
    r = validate_release(bad, spec, tmp_path)
    assert r.status == "quarantined" and "activity year" in r.errors[0]


def test_historical_national_files_are_pinned_but_not_fetched_until_approved():
    import yaml

    from pipelines.common.catalog import _hmda, all_specs
    cfg = yaml.safe_load(open("configs/catalog.yaml"))["hmda"]
    pinned = {y: n for y, n in cfg["national"].items() if y < 2024}
    assert sorted(pinned) == [2018, 2019, 2020, 2021, 2022, 2023]
    assert all(n["approved"] is False and n["decision"] == "8" and n["url"].startswith("https://files.ffiec.cfpb.gov/")
               for n in pinned.values())
    active = {s.attributes["year"] for s in _hmda(cfg) if s.attributes["kind"] == "hmda_lar_national"}
    assert active == {2024}
    assert not [s for s in all_specs() if s.attributes.get("kind") == "hmda_lar_national" and s.attributes["year"] < 2024]
    approved = dict(cfg, national={2023: dict(pinned[2023], approved=True)})
    assert [s.release_id for s in _hmda(approved) if "national" in s.release_id] == ["lar_2023_national_one_year"]


def test_macos_resource_fork_members_are_ignored(tmp_path, mk):
    m = mk("hmda", "fork", zipped(ROWS, extra={f"__MACOSX/._{MEMBER}": "\x00\x05\x16\x07"}), suffix=".zip")
    assert national.payload_errors(tmp_path / m.artifact_path, MEMBER, 2024) == []
    two = mk("hmda", "two", zipped(ROWS, extra={"other.csv": "x"}), suffix=".zip")
    assert "expected exactly one member" in national.payload_errors(tmp_path / two.artifact_path, MEMBER, 2024)[0]
