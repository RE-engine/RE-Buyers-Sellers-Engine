"""first_available_from can never be later than the verified availability of the held bytes (QCEW 2026Q2 case)."""
import csv
from datetime import date, datetime

from pipelines.common.observations import ObservationWriter, Provenance


def test_first_available_capped_at_verified_availability(tmp_path):
    prov = Provenance("bls_qcew", "qcew_2026_q2", "qcew_quarterly_total_covered", None, date(2026, 11, 18),
                      datetime(2026, 12, 7), "x", ["revised_vintage_values"], "last_modified")
    w = ObservationWriter(tmp_path / "o.tsv")
    common = dict(geo_type="county", geo_vintage="2020", metric_code="qcew_employment", period_start=date(2026, 4, 1),
                  period_end=date(2026, 6, 30), period_label="2026Q2", value=1.0, unit="jobs", observation_type="observed")
    w.add(prov, geo_id="01001", first_available_from=date(2026, 12, 17), **common)  # estimate after the held release
    w.add(prov, geo_id="01003", first_available_from=date(2026, 10, 1), **common)   # consistent: unchanged
    w.close()
    rows = list(csv.DictReader(open(tmp_path / "o.tsv"), delimiter="\t"))
    assert [(r["first_available_from"], "first_available_capped" in r["quality_flags"]) for r in rows] == \
        [("2026-11-18", True), ("2026-10-01", False)]
    assert all(r["available_from"] == "2026-11-18" for r in rows)


def test_release_calendar_sets_first_publication_not_strict_availability(tmp_path):
    from pipelines.common.observations import release_calendar
    cal = release_calendar()
    assert cal[("population_estimates", "pep_v2023")] == date(2024, 3, 14)
    assert cal[("population_estimates", "pep_v2024")] == date(2025, 3, 31)  # month precision: last day
    prov = Provenance("population_estimates", "pep_v2023", "pep", None, date(2024, 6, 1), datetime(2026, 12, 7), "x")
    w = ObservationWriter(tmp_path / "o.tsv")
    w.add(prov, geo_type="county", geo_id="01001", geo_vintage="2020", metric_code="pep_population",
          period_start=date(2023, 7, 1), period_end=date(2023, 7, 1), period_label="2023", value=1.0, unit="persons",
          observation_type="estimate")
    w.close()
    r = next(csv.DictReader(open(tmp_path / "o.tsv"), delimiter="\t"))
    assert (r["available_from"], r["first_available_from"]) == ("2024-06-01", "2024-03-14")
    assert "first_published_calendar" in r["quality_flags"]


def test_release_calendar_entries_cite_publisher_pages():
    import yaml

    from pipelines.common.observations import CALENDAR
    for e in yaml.safe_load(CALENDAR.read_text())["releases"]:
        assert e["precision"] in ("day", "month")
        assert e["evidence"].startswith(("https://www.census.gov/", "https://www.ffiec.gov/", "https://www.consumerfinance.gov/"))
