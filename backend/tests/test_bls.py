"""BLS LAUS: request batching, payload validation and the transform, on invented API responses."""
import json
from datetime import UTC, date, datetime

import httpx
import pytest

from backend.tests.conftest import one, run_transform
from pipelines.bls import laus
from pipelines.common.download import fetch_release
from pipelines.common.validation import validate_release

TITLES = {"12420": "Austin-Round Rock-San Marcos, TX", "25540": "Hartford-West Hartford-East Hartford, CT"}


def point(year, period, value, prelim=False):
    return {"year": str(year), "period": period, "periodName": "", "value": value,
            "footnotes": [{"code": "P", "text": "Preliminary."}] if prelim else [{}]}


def payload(series: dict[str, list], status="REQUEST_SUCCEEDED", message=None) -> str:
    return json.dumps({"status": status, "responseTime": 10, "message": message or [],
                       "Results": {"series": [{"seriesID": s, "data": d} for s, d in series.items()]}})


def sid(t, g, m, st=None):
    return laus.series_id(laus.area_code(t, g, st), m)


def test_series_ids_round_trip_and_metro_state():
    assert sid("state", "48", "03") == "LAUST480000000000003"
    assert sid("county", "48453", "06") == "LAUCN484530000000006"
    assert sid("metro", "12420", "04", "48") == "LAUMT481242000000004"
    for s, want in [("LAUST480000000000003", ("state", "48", "03")), ("LAUCN484530000000006", ("county", "48453", "06")),
                    ("LAUMT481242000000004", ("metro", "12420", "04"))]:
        assert laus.parse_series_id(s) == want
    assert laus.metro_principal_state("New York-Newark-Jersey City, NY-NJ") == "36"
    with pytest.raises(ValueError):
        laus.area_code("metro", "12420")  # a metro series needs its principal state


@pytest.mark.parametrize("keyed,per,years", [(False, 25, 10), (True, 50, 20)])
def test_build_specs_stay_within_api_limits(keyed, per, years):
    areas = [("county", f"48{i:03d}", None) for i in range(1, 30)]  # 29 areas x 4 measures = 116 series
    specs = laus.build_specs(areas, "t", keyed, date(2026, 12, 5))
    assert sum(len(s.body["seriesid"]) for s in specs) == 116 and all(len(s.body["seriesid"]) <= per for s in specs)
    assert len({s.release_id for s in specs}) == len(specs)
    b = specs[0].body
    assert int(b["endyear"]) - int(b["startyear"]) + 1 == years and b["endyear"] == "2026"
    assert "registrationkey" not in b  # the key is added only at request time, never stored in the spec


def test_key_is_sent_but_never_stored(tmp_path, monkeypatch):
    monkeypatch.setenv("BLS_API_KEY", "secret-test-key")
    spec = laus.build_specs([("state", "48", None)], "t", True, date(2026, 12, 5))[0]
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        return httpx.Response(200, text=payload({s: [point(2026, "M10", "4.1")] for s in seen["seriesid"]}))
    m = fetch_release(spec, tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)), backoff=0)
    assert seen["registrationkey"] == "secret-test-key"
    assert validate_release(m, spec, tmp_path).status == "valid"
    stored = b"".join(p.read_bytes() for p in (tmp_path / "raw").rglob("*") if p.is_file())
    assert b"secret-test-key" not in stored


def test_api_requests_are_spaced_to_stay_under_the_rate_limit(tmp_path, monkeypatch):
    from pipelines.common import download
    monkeypatch.setattr(download, "_last_api_call", {})
    sleeps = []
    monkeypatch.setattr(download.time, "sleep", sleeps.append)
    specs = laus.build_specs([("state", s, None) for s in ("01", "02", "04")], "t", False, date(2026, 12, 5))
    specs = [specs[0], specs[0].model_copy(update={"release_id": "laus_t_002"})]

    def handler(req: httpx.Request) -> httpx.Response:
        ids = json.loads(req.content)["seriesid"]
        return httpx.Response(200, text=payload({s: [point(2026, "M10", "4.1")] for s in ids}))
    client = httpx.Client(transport=httpx.MockTransport(handler))
    for sp in specs:
        fetch_release(sp, tmp_path, client=client, backoff=0)
    # The first request goes at once; the second waits out most of the interval (at most 50 requests per 10 s).
    assert len(sleeps) == 1 and 0 < sleeps[0] <= download.API_MIN_INTERVAL and 10 / download.API_MIN_INTERVAL <= 50


def validate(tmp_path, mk, text, requested):
    spec = laus.build_specs([("state", "48", None)], "t", False, date(2026, 12, 5))[0]
    spec = spec.model_copy(update={"attributes": {**spec.attributes, "series": ",".join(requested)}})
    m = mk("bls_laus", spec.release_id, text, {"kind": "bls_laus_api"}, suffix="", validated=False)
    return validate_release(m, spec, tmp_path)


def test_truncated_refused_or_incomplete_responses_are_quarantined(tmp_path, mk):
    a, b = sid("state", "48", "03"), sid("state", "48", "06")
    ok = validate(tmp_path, mk, payload({a: [point(2026, "M10", "4.1")], b: []}), [a, b])
    assert ok.status == "valid"  # an empty series ("does not exist") is a complete answer
    cases = [
        payload({a: []}, message=["Year range has been reduced to the system-allowed limit of 10 years."]),
        payload({}, status="REQUEST_NOT_PROCESSED", message=["daily threshold for total number of requests allocated has been exceeded"]),
        payload({a: []}),  # b missing
        "<html>maintenance</html>",
    ]
    for text in cases:
        r = validate(tmp_path, mk, text, [a, b])
        assert r.status == "quarantined" and r.errors, text


def test_transform_annual_monthly_preliminary_and_dedupe(tmp_path, mk):
    rate, lf = sid("county", "48453", "03"), sid("county", "48453", "06")
    metro = sid("metro", "12420", "03", "48")
    unknown_metro = sid("metro", "99999", "03", "48")
    ct_legacy = sid("county", "09003", "03")
    old = mk("bls_laus", "laus_sample_001", payload({rate: [point(2025, "M12", "9.9")], lf: [point(2025, "M13", "700000")]}),
             {"kind": "bls_laus_api"}, suffix="")
    new_text = payload({
        rate: [point(2026, "M10", "3.4", prelim=True), point(2026, "M09", "-"), point(2025, "M13", "3.3"), point(2025, "M12", "3.1")],
        metro: [point(2026, "M10", "3.5", prelim=True)],
        unknown_metro: [point(2026, "M10", "5.0")],
        ct_legacy: [],
    })
    new = mk("bls_laus", "laus_sample_002", new_text, {"kind": "bls_laus_api"}, suffix="")
    new = new.model_copy(update={"retrieved_at": datetime(2026, 12, 6, tzinfo=UTC)})
    summary = {}
    con = run_transform(tmp_path, lambda w: summary.update(laus.transform([old, new], tmp_path, w, TITLES)))
    assert summary["skipped_unknown_metro"] == 1 and summary["empty_series"] == 1
    # Newest artifact wins for the rate series; the old one still supplies the labor force series it alone holds.
    rows = con.execute("SELECT period_label, category, value, missing_reason, quality_flags, release_id, available_from FROM observations "
                       "WHERE metric_code='bls_unemployment_rate' AND geo_id='48453' ORDER BY period_label, category").fetchall()
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [
        ("2025", "", 3.3, None), ("2025-12", "monthly", 3.1, None), ("2026-09", "monthly", None, "not_published"),
        ("2026-10", "monthly", 3.4, None)]
    assert {r[5] for r in rows} == {"laus_2026m10"} and {r[6] for r in rows} == {date(2026, 12, 6)}
    assert {r[0] for r in con.execute("SELECT DISTINCT availability_basis FROM observations").fetchall()} == {"retrieval_date"}
    assert "preliminary" in rows[-1][4] and "preliminary" not in rows[1][4] and "not_seasonally_adjusted" in rows[0][4]
    assert one(con, "SELECT value, release_id FROM observations WHERE metric_code='bls_labor_force'") == (700000.0, "laus_2025m12")
    gv, flags = one(con, "SELECT geo_vintage, quality_flags FROM observations WHERE geo_type='metro'")
    assert gv == "cbsa2023" and "bls_metro_delineation" in flags
    assert not con.execute("SELECT 1 FROM observations WHERE value = 0").fetchall()  # missing is never zero


def test_catalog_keyless_covers_states_and_samples(monkeypatch):
    from pipelines.common.catalog import _bls
    monkeypatch.delenv("BLS_API_KEY", raising=False)
    cfg = {"areas_file": "configs/bls_laus_areas.json", "sample_counties": ["48453", "09110"], "sample_metros": ["12420", "25540"]}
    specs = _bls(cfg)
    ids = {s for spec in specs for s in spec.body["seriesid"]}
    assert len(ids) == (52 + 2 + 2) * 4 and len(specs) <= 25  # inside the anonymous daily limit
    assert sid("metro", "25540", "03", "09") in ids and sid("state", "72", "03") in ids


def flat(rows: list[tuple]) -> str:
    lines = ["series_id                     \tyear\tperiod\t       value\tfootnote_codes"]
    lines += [f"{s}      \t{y}\t{p}\t{v:>12}\t{c}" for s, y, p, v, c in rows]
    return "\n".join(lines) + "\n"


def test_flat_files_are_gated_and_need_an_approved_contact(tmp_path, monkeypatch):
    import yaml

    from pipelines.common.catalog import _bls
    from pipelines.common.download import DownloadError
    cfg = yaml.safe_load(open("configs/catalog.yaml"))["bls_laus"]
    monkeypatch.delenv("BLS_API_KEY", raising=False)
    assert cfg["bulk"]["approved"] is False
    assert not [s for s in _bls(cfg) if s.attributes["kind"] == "bls_laus_bulk"]
    specs = [s for s in _bls(dict(cfg, bulk=dict(cfg["bulk"], approved=True))) if s.attributes["kind"] == "bls_laus_bulk"]
    assert [s.url.rsplit("/", 1)[1] for s in specs] == ["la.data.64.County", "la.data.60.Metro"]
    monkeypatch.delenv("BLS_CONTACT", raising=False)
    with pytest.raises(DownloadError, match="BLS_CONTACT is not set"):
        fetch_release(specs[0], tmp_path, client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    monkeypatch.setenv("BLS_CONTACT", "owner@example.org")
    seen = {}

    def handler(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, text=flat([(sid("county", "48453", "03"), 2026, "M10", "3.4", "P")]))
    m = fetch_release(specs[0], tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)), backoff=0)
    assert seen["ua"] == "re-engine/1.0 (owner@example.org)"
    assert validate_release(m, specs[0], tmp_path).status == "valid"
    stored = b"".join(p.read_bytes() for p in (tmp_path / "raw").rglob("*") if p.is_file())
    assert b"owner@example.org" not in stored  # the contact goes in the request only, never in a manifest


def test_flat_file_payload_checks(tmp_path):
    ok = tmp_path / "ok.txt"
    ok.write_text(flat([(sid("county", "48453", "03"), 2026, "M10", "3.4", "")]))
    assert laus.bulk_payload_errors(ok, "county") == []
    assert "no metro series" in laus.bulk_payload_errors(ok, "metro")[0]
    refusal = tmp_path / "refusal.txt"
    refusal.write_text("<html><body>Access Denied</body></html>")
    assert "not a LAUS flat file" in laus.bulk_payload_errors(refusal, "county")[0]
    ragged = tmp_path / "ragged.txt"
    ragged.write_text(flat([]) + "LAUCN484530000000003\t2026\tM10\n")
    assert "unreadable" in laus.bulk_payload_errors(ragged, "county")[0]


def test_flat_file_transform_streams_and_newer_api_values_win(tmp_path, mk):
    rate, travis_lf = sid("county", "48453", "03"), sid("county", "48453", "06")
    loving = sid("county", "48301", "03")
    micro = "LAUMC481234000000003"  # micropolitan: no geography key here
    bulk = mk("bls_laus", "laus_bulk_county", flat([
        (rate, 2026, "M10", "9.9", ""), (rate, 2026, "M09", "3.6", ""), (travis_lf, 2025, "M13", "700000", ""),
        (loving, 2026, "M10", "-", ""), (loving, 2026, "M09", "2.0", "P"), (micro, 2026, "M10", "4.0", "")]),
        {"kind": "bls_laus_bulk", "area_type": "county"}, suffix="")
    api = mk("bls_laus", "laus_sample_001", payload({rate: [point(2026, "M10", "3.4")]}), {"kind": "bls_laus_api"}, suffix="")
    api = api.model_copy(update={"retrieved_at": datetime(2026, 12, 7, tzinfo=UTC)})
    summary = {}
    con = run_transform(tmp_path, lambda w: summary.update(laus.transform([bulk, api], tmp_path, w, TITLES)))
    assert summary["bulk_files"] == 1
    # The newer API artifact holds the Travis rate series, so the flat file's copy of that series is not used at all.
    assert con.execute("SELECT period_label, value FROM observations WHERE geo_id='48453' AND metric_code='bls_unemployment_rate'"
                       ).fetchall() == [("2026-10", 3.4)]
    assert one(con, "SELECT value FROM observations WHERE metric_code='bls_labor_force'") == (700000.0,)
    loving_rows = dict(con.execute("SELECT period_label, coalesce(missing_reason, quality_flags::VARCHAR) FROM observations "
                                   "WHERE geo_id='48301'").fetchall())
    assert loving_rows["2026-10"] == "not_published" and "preliminary" in loving_rows["2026-09"]
    assert not con.execute("SELECT 1 FROM observations WHERE geo_id LIKE '%1234%'").fetchall()
