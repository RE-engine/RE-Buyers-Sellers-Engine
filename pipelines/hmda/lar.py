"""HMDA LAR to aggregate purchase-origination metrics (metrics.yaml hmda_*).

Two inputs share one cohort definition: Data Browser county extracts (the sample counties, every year) and the
nationwide yearly file (`national.py`). For a year with a national file, the national values are used for every
geography and the county extracts of that year are only reconciled against them (reported in the build summary).

Only aggregate statistics are produced. Race, ethnicity and sex fields are never read. Applicant age is used
only for the published aggregate age distribution; no output supports decisions about individuals.
Metro values pool member-county loan records (2023 OMB delineation) and require every member county.
"""
import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from backend.app.analytics import stats
from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance

FILTERS = {"action_taken": {"1"}, "loan_purpose": {"1"}, "lien_status": {"1"}, "reverse_mortgage": {"2"},
           "open-end_line_of_credit": {"2"}, "business_or_commercial_purpose": {"2"}}
DWELLING = {"Single Family (1-4 Units):Site-Built", "Single Family (1-4 Units):Manufactured"}
EXEMPT = {"Exempt", "NA", "", "1111"}
OCCUPANCY = ("1", "2", "3")  # principal residence, second residence, investment property
AGES = ["<25", "25-34", "35-44", "45-54", "55-64", "65-74", ">74"]
READ_COLUMNS = list(FILTERS) + ["activity_year", "state_code", "county_code", "derived_dwelling_category",
                                "occupancy_type", "loan_amount", "income", "applicant_age"]
# Reporting-coverage changes (2020 closed-end threshold increase; 2022 vacatur restored the lower threshold).
THRESHOLD_CHANGE_YEARS = {2020, 2022}


@dataclass
class Summary:
    """What the metrics need from a cohort: counts and medians, not loan records."""
    eligible: int
    excluded_unknown: int
    occupancy: dict[str, int]
    income_median: float | None
    income_n: int
    amount_median: float | None
    amount_n: int
    ages: dict[str, int]
    age_missing: int

    @classmethod
    def empty(cls, excluded_unknown: int = 0) -> "Summary":
        return cls(0, excluded_unknown, dict.fromkeys(OCCUPANCY, 0), None, 0, None, 0, dict.fromkeys(AGES, 0), 0)

    def matches(self, o: "Summary", rel: float = 1e-12) -> bool:
        """Same counts, and medians equal up to floating-point rounding (two engines compute them)."""
        def close(a, b):
            return a == b or (a is not None and b is not None and abs(a - b) <= rel * max(abs(a), abs(b)))
        return (self.eligible, self.excluded_unknown, self.occupancy, self.income_n, self.amount_n, self.ages, self.age_missing) == \
            (o.eligible, o.excluded_unknown, o.occupancy, o.income_n, o.amount_n, o.ages, o.age_missing) and \
            close(self.income_median, o.income_median) and close(self.amount_median, o.amount_median)


@dataclass
class Cohort:
    eligible: int = 0
    excluded_unknown: int = 0
    occupancy: dict[str, int] = field(default_factory=dict)
    incomes: list[float] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    ages: dict[str, int] = field(default_factory=dict)
    age_missing: int = 0

    def merge(self, o: "Cohort") -> None:
        self.eligible += o.eligible
        self.excluded_unknown += o.excluded_unknown
        for k, v in o.occupancy.items():
            self.occupancy[k] = self.occupancy.get(k, 0) + v
        self.incomes += o.incomes
        self.amounts += o.amounts
        for k, v in o.ages.items():
            self.ages[k] = self.ages.get(k, 0) + v
        self.age_missing += o.age_missing

    def summary(self) -> Summary:
        return Summary(self.eligible, self.excluded_unknown, {k: self.occupancy.get(k, 0) for k in OCCUPANCY}, stats.median(self.incomes),
                       len(self.incomes), stats.median(self.amounts), len(self.amounts), {a: self.ages.get(a, 0) for a in AGES}, self.age_missing)


def read_cohort(path: Path, county: str, year: int) -> Cohort:
    c = Cohort()
    with open(path, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        missing = [k for k in READ_COLUMNS if k not in r.fieldnames]
        if missing:
            raise ValueError(f"{path.name}: missing columns {missing}")
        for row in r:
            if row["county_code"].strip() != county or int(row["activity_year"]) != year:
                raise ValueError(f"{path.name}: row outside requested county/year ({row['county_code']}, {row['activity_year']})")
            vals = {k: row[k].strip() for k in FILTERS}
            if any(v in EXEMPT for v in vals.values()):
                c.excluded_unknown += 1  # exempt/unknown filter values cannot qualify the base cohort
                continue
            if any(vals[k] not in ok for k, ok in FILTERS.items()) or row["derived_dwelling_category"].strip() not in DWELLING:
                continue
            c.eligible += 1
            occ = row["occupancy_type"].strip()
            c.occupancy[occ] = c.occupancy.get(occ, 0) + 1
            inc = row["income"].strip()
            if inc not in EXEMPT:
                try:
                    c.incomes.append(float(inc))  # thousand USD; valid zero and negatives retained
                except ValueError:
                    pass
            amt = row["loan_amount"].strip()
            if amt not in EXEMPT:
                c.amounts.append(float(amt))
            age = row["applicant_age"].strip()
            if age in AGES:
                c.ages[age] = c.ages.get(age, 0) + 1
            else:
                c.age_missing += 1
    return c


def _emit(w: ObservationWriter, prov: Provenance, gt: str, gid: str, gv: str, year: int, c: Summary, extra: list[str]) -> None:
    start, end, label = date(year, 1, 1), date(year, 12, 31), str(year)
    base = dict(geo_type=gt, geo_id=gid, geo_vintage=gv, period_start=start, period_end=end, period_label=label)
    w.add(prov, metric_code="hmda_purchase_originations", value=float(c.eligible), unit="loans", observation_type="observed",
          flags=extra + [f"excluded_unknown_filters:{c.excluded_unknown}", "excludes_cash_purchases"], **base)
    known = sum(c.occupancy.get(k, 0) for k in ("1", "2", "3"))
    s = stats.share(c.occupancy.get("1", 0), known)
    w.add(prov, metric_code="hmda_owner_occupied_share", value=s, unit="percent", observation_type="derived",
          missing_reason=None if s is not None else "zero_denominator", flags=extra + [f"valid_n:{known}", f"eligible_n:{c.eligible}"], **base)
    for metric, med, n, unit in (("hmda_median_applicant_income", c.income_median, c.income_n, "thousand USD"),
                                 ("hmda_median_loan_amount", c.amount_median, c.amount_n, "USD")):
        w.add(prov, metric_code=metric, value=med, unit=unit, observation_type="observed",
              missing_reason=None if med is not None else "not_computable",
              flags=extra + [f"valid_n:{n}", f"eligible_n:{c.eligible}", "nominal_dollars"]
              + (["interval_midpoints"] if metric == "hmda_median_loan_amount" else []), **base)
    for a in AGES:
        w.add(prov, metric_code="hmda_applicant_age_distribution", category=a, value=float(c.ages.get(a, 0)), unit="loans",
              observation_type="observed", flags=extra + [f"age_not_reported:{c.age_missing}"], **base)


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, metros: dict[str, set[str]]) -> dict:
    from pipelines.hmda import national
    nat = {int(m.attributes["year"]): m for m in manifests if m.attributes.get("kind") == "hmda_lar_national"}
    files = {(int(m.attributes["year"]), m.attributes["county"]): m for m in manifests if m.attributes.get("kind") == "hmda_lar_county"}
    n0 = w.rows
    out: dict = {"county_years": 0}
    # counts[(geo_type, geo_id)][year] = (eligible loans, provenance, input kind) for the growth metric
    counts: dict[tuple[str, str], dict[int, tuple[float, Provenance, str]]] = {}
    cohorts: dict[tuple[int, str], Cohort] = {}
    for (year, county), m in sorted(files.items()):
        cohorts[(year, county)] = read_cohort(data_dir / m.artifact_path, county, year)
    for (year, county), c in sorted(cohorts.items()):
        if year in nat:
            continue  # reconciled below; the national file is the value of record for this year
        prov = Provenance.of([files[(year, county)]], f"hmda_{year}", "hmda_lar")
        _emit(w, prov, "county", county, "census", year, c.summary(), [])
        counts.setdefault(("county", county), {})[year] = (float(c.eligible), prov, "county_extract")
        out["county_years"] += 1
    for cbsa, members in sorted(metros.items()):
        for year in sorted({y for y, _ in files} - set(nat)):
            if not members & {c for y, c in files if y == year}:
                continue  # metro not in the sample at all: no row rather than a misleading null
            if not all((year, c) in cohorts for c in members):
                continue
            pooled = Cohort()
            for c in sorted(members):
                pooled.merge(cohorts[(year, c)])
            prov = Provenance.of([files[(year, c)] for c in sorted(members)], f"hmda_{year}", "hmda_lar")
            _emit(w, prov, "metro", cbsa, "cbsa2023", year, pooled.summary(), ["derived_from_members", "delineation_2023_applied"])
            counts.setdefault(("metro", cbsa), {})[year] = (float(pooled.eligible), prov, "county_extract")
    out["national"] = {}
    for year, m in sorted(nat.items()):
        path, info = national.extract(data_dir / m.artifact_path, m.sha256, m.attributes["member"], year, data_dir)
        sums = national.summaries(path, info, metros)
        no_county = national.eligible_without_county(path)  # eligible loans only; info["no_county"] counts every record
        prov = Provenance.of([m], f"hmda_{year}_{m.attributes.get('dataset', 'national')}", "hmda_lar", ["national_file"])
        if prov.available_from is not None and m.published_at is None:
            prov.flags.append("available_from_last_modified")
        for (gt, gid), sm in sorted(sums.items()):
            extra = [] if gt == "county" else ["derived_from_members"] + (["delineation_2023_applied"] if gt == "metro" else [])
            if gt in ("state", "nation"):
                extra.append(f"loans_without_county:{no_county.get(gid, 0) if gt == 'state' else sum(no_county.values())}")
            _emit(w, prov, gt, gid, "cbsa2023" if gt == "metro" else "census", year, sm, extra)
            # the dataset is part of the kind: a 2018 Three Year to 2019 One Year growth rate is flagged as mixing files
            counts.setdefault((gt, gid), {})[year] = (float(sm.eligible), prov, f"national_file:{m.attributes.get('dataset')}")
        recon = []
        for (y, county), c in sorted(cohorts.items()):
            if y != year:
                continue
            a, b = c.summary(), sums.get(("county", county))
            recon.append({"county": county, "extract_eligible": a.eligible, "national_eligible": b.eligible if b else None,
                          "extract_median_amount": a.amount_median, "national_median_amount": b.amount_median if b else None,
                          "match": b is not None and a.matches(b)} | ({} if b else {"note": "county code absent from the national file"}))
        out["national"][year] = {k: v for k, v in info.items() if k not in ("rows_by_county", "excluded_unknown")} | {
            "eligible_without_county": sum(no_county.values()), "eligible_without_state": no_county.get("", 0),
            "geographies": {gt: sum(1 for g, _ in sums if g == gt) for gt in ("nation", "state", "county", "metro")},
            "metros_missing_members": {cb: sorted(metros[cb] - set(info["rows_by_county"])) for cb in sorted(metros)
                                       if ("metro", cb) not in sums}, "reconciliation": recon}
    for (gt, gid), series in counts.items():
        for y in sorted(series):
            if y - 1 not in series:
                continue
            (cur, prov, k1), (prev, _, k0) = series[y], series[y - 1]
            g = stats.growth_rate(cur, prev)
            w.add(prov, geo_type=gt, geo_id=gid, geo_vintage="cbsa2023" if gt == "metro" else "census",
                  metric_code="hmda_purchase_origination_growth", period_start=date(y - 1, 1, 1), period_end=date(y, 12, 31),
                  period_label=f"{y - 1}->{y}", value=g, unit="percent", observation_type="derived",
                  missing_reason=None if g is not None else "zero_denominator",
                  flags=(["threshold_change"] if y in THRESHOLD_CHANGE_YEARS else []) + (["endpoints_from_different_files"] if k0 != k1 else []))
    out["rows"] = w.rows - n0
    return out
