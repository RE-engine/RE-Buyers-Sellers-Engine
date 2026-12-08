"""ACS table-based summary file transform (metrics.yaml ACS definitions, quality.yaml ACS rules).

Inputs per logical release (e.g. acs5_2024): table artifacts, the release geography list and, when published,
table shells for label validation. Outputs survey estimates with paired MOEs, derived rates and shares with
Census-approximation MOEs, distributions, ratio of medians, and growth between comparable releases.
"""
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from backend.app.analytics import stats
from backend.app.schemas.data import ReleaseManifest
from pipelines.common.catalog import acs_column
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.geography.keys import TRACKED_SUMLEVELS, canonical_acs_geo
from pipelines.geography.reference import AcsGeo, iter_text_table, load_acs_geos

SPECIAL = {  # quality.yaml source_rules.acs.special_values (estimate side)
    "-666666666": "not_computable", "-999999999": "suppressed_by_source", "-888888888": "not_applicable",
    "-222222222": "not_computable", "-333333333": "not_computable", "-555555555": "not_computable",
}
MOE_CONTROLLED = "-555555555"
# Summary-file encodings of open-ended medians (table-based SF). Flagged, never treated as exact values.
# The home-value top code rose from 2,000,001 to 3,000,001 with the 2025 ACS. Both are kept for every year: a published
# home-value median is rounded to $100, so neither can be a real value.
# Rent and real-estate-tax codes read from every held release (2021-2025): each is the estimate on rows whose MOE is
# -333333333, which Census documents as "the median falls in the lowest or upper interval of an open-ended distribution".
CENSORED = {"B19013": {250001: "top_coded", 2499: "bottom_coded"},
            "B25077": {3000001: "top_coded", 2000001: "top_coded", 9999: "bottom_coded"},
            "B25064": {3501: "top_coded", 99: "bottom_coded"},
            "B25103": {10001: "top_coded", 199: "bottom_coded"},
            # Nationwide expansion tables, codes read the same way from every held release (2021-2025 1-year, 2020-2024
            # 5-year) on 2026-12-07. Median year built: "1939 or earlier" is 1938 (0 in the 2021 1-year file only),
            # "2020 or later" 2021. Owner costs differ by line: 4,001 caps lines 1-2, 1,501 caps units without a mortgage.
            "B25035": {1938: "bottom_coded", 0: "bottom_coded", 2021: "top_coded"},
            "B25088": {4001: "top_coded", 99: "bottom_coded"},
            "B25088_003": {1501: "top_coded", 99: "bottom_coded"},
            "B25058": {3501: "top_coded", 99: "bottom_coded"},
            "B25071": {51: "top_coded", 9: "bottom_coded"},
            "B25105": {4001: "top_coded", 99: "bottom_coded"}}
# Year codes (B25035) are not values: a censored year is withheld rather than shown as a number.
WITHHOLD_CENSORED = frozenset({"B25035"})
MOE_OPEN_INTERVAL = "-333333333"
ROUNDED_TO = {"B25077": 100}  # a value off this grid is an encoding this module does not know yet


def censoring(table: str, est: float | None, open_interval: bool = False, line: int = 1) -> str | None:
    if est is None:
        return None
    known = CENSORED.get(f"{table}_{line:03d}", CENSORED.get(table, {})).get(int(est))
    if known:
        return known
    if open_interval and table in CENSORED:  # Census says this median is a cap code, and it is not one we know
        return "unrecognized_censoring_code"
    step = ROUNDED_TO.get(table)
    return "unrecognized_censoring_code" if step and est % step else None


@dataclass(frozen=True)
class Cell:
    est: float | None
    moe: float | None
    reason: str | None  # estimate missing reason
    flags: tuple[str, ...] = ()
    open_interval: bool = False  # MOE -333333333: the estimate is an open-interval cap code


def decode(raw_est: str, raw_moe: str) -> Cell:
    """Decode estimate and MOE independently (quality.yaml moe_missing rule)."""
    e, m = raw_est.strip(), raw_moe.strip()
    flags: list[str] = []
    if e == "" or e in ("N", "(X)"):
        return Cell(None, None, "not_published")
    if e in SPECIAL:
        return Cell(None, None, SPECIAL[e])
    try:
        est = float(e)
    except ValueError:
        return Cell(None, None, "schema_drift")
    moe: float | None
    if m == MOE_CONTROLLED:
        moe, flags = 0.0, ["moe_controlled"]
    elif m in SPECIAL or m in ("", "N", "(X)"):
        moe, flags = None, [f"moe_unavailable:{SPECIAL.get(m, 'not_published')}"]
    else:
        try:
            moe = float(m)
        except ValueError:
            moe, flags = None, ["moe_unavailable:schema_drift"]
    return Cell(est, moe, None, tuple(flags), m == MOE_OPEN_INTERVAL)


def read_shells(path: Path) -> dict[str, str]:
    """Unique ID (e.g. B25003_002) -> full label path 'Estimate!!Total:!!Owner occupied' built from indents."""
    labels: dict[str, str] = {}
    stack: list[str] = []
    current_table = None
    shift = 0
    for r in iter_text_table(path, "|"):
        tid, uid, label = r["Table ID"].strip(), r["Unique ID"].strip(), r["Label"].strip()
        if tid != current_table:
            stack, current_table, shift = [], tid, 0
        try:
            indent = int(float(r["Indent"]))
        except ValueError:
            continue
        if not uid:
            # A header row without an ID ("Average household size --", B25010/B25088/B25103) sits at indent 0 and
            # pushes every row under it one level deeper; without the shift, siblings nest under each other.
            shift = 1 if indent == 0 else shift
            continue
        indent = max(indent - shift, 0)
        stack = stack[:indent] + [label]
        labels[uid] = "Estimate!!" + "!!".join(stack)
    return labels


def norm_label(label: str) -> str:
    return "!!".join(seg.rstrip(":").strip() for seg in label.split("!!"))


def label_matches(actual: str | None, expected: str, end_year: int) -> bool:
    return actual is not None and norm_label(actual) == norm_label(expected.replace("{year}", str(end_year)))


def iter_table(path: Path, table: str, lines: list[int], geos: dict[str, AcsGeo], style: str = "prefix",
               sumlevels: frozenset[str] = TRACKED_SUMLEVELS) -> Iterator[tuple[str, dict[int, Cell]]]:
    """Stream (canonical GEO_ID, decoded cells) for the rows of tracked geographies: bounded memory at any level."""
    seen: set[str] = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        header = f.readline().rstrip("\r\n").split("|")
        idx = {h: i for i, h in enumerate(header)}
        cols = [(n, idx[acs_column(table, n, "E", style)], idx[acs_column(table, n, "M", style)]) for n in lines]
        for line in f:
            if line[:3] not in sumlevels:
                continue
            gid = canonical_acs_geo(line[: line.find("|")])
            if gid not in geos:
                continue
            parts = line.rstrip("\r\n").split("|")
            if len(parts) != len(header):
                raise ValueError(f"{path.name}: malformed row for {gid}")
            if gid in seen:
                raise ValueError(f"{path.name}: duplicate GEO_ID {gid}")
            seen.add(gid)
            yield gid, {n: decode(parts[e], parts[m]) for n, e, m in cols}


def read_table(path: Path, table: str, lines: list[int], geos: dict[str, AcsGeo], style: str = "prefix") -> dict[str, dict[int, Cell]]:
    return dict(iter_table(path, table, lines, geos, style))


# metric -> (table, line, unit, aggregation note)
SIMPLE = {
    "acs_population": ("B01003", 1, "persons", "Estimate!!Total"),
    "acs_households": ("B11001", 1, "households", "Estimate!!Total:"),
    "acs_housing_units": ("B25001", 1, "housing units", "Estimate!!Total"),
    "acs_owner_occupied_units": ("B25003", 2, "housing units", "Estimate!!Total:!!Owner occupied"),
    "acs_median_household_income": ("B19013", 1, "USD", "Estimate!!Median household income in the past 12 months (in {year} inflation-adjusted dollars)"),
    "acs_median_home_value": ("B25077", 1, "USD", "Estimate!!Median value (dollars)"),
    "acs_median_gross_rent": ("B25064", 1, "USD", "Estimate!!Median gross rent"),
    "acs_median_real_estate_taxes": ("B25103", 1, "USD", "Estimate!!Total"),
    "acs_median_year_built": ("B25035", 1, "year", "Estimate!!Median year structure built"),
    "acs_median_owner_costs": ("B25088", 1, "USD per month", "Estimate!!Total"),
    "acs_median_owner_costs_with_mortgage": ("B25088", 2, "USD per month", "Estimate!!Housing units with a mortgage (dollars)"),
    "acs_median_owner_costs_without_mortgage": ("B25088", 3, "USD per month", "Estimate!!Housing units without a mortgage (dollars)"),
    "acs_median_contract_rent": ("B25058", 1, "USD per month", "Estimate!!Median contract rent"),
    "acs_median_rent_to_income": ("B25071", 1, "percent", "Estimate!!Median gross rent as a percentage of household income"),
    "acs_median_housing_costs": ("B25105", 1, "USD per month", "Estimate!!Median monthly housing costs"),
    "acs_average_household_size": ("B25010", 1, "persons per household", "Estimate!!Total"),
    "acs_average_household_size_owner": ("B25010", 2, "persons per household", "Estimate!!Total!!Owner occupied"),
    "acs_average_household_size_renter": ("B25010", 3, "persons per household", "Estimate!!Total!!Renter occupied"),
}
# metric -> (table, numerator lines, denominator lines, label check for numerator, caveat flag)
RATES = {
    "acs_homeownership_rate": ("B25003", [2], [1], "owner occupied"),
    "acs_vacancy_rate": ("B25002", [3], [1], "vacant"),
    "acs_moved_past_year_rate": ("B07001", [33, 49, 65, 81], [1], "moved"),
    "acs_moved_from_different_state_rate": ("B07001", [65], [1], "different state"),
    "acs_moved_from_abroad_rate": ("B07001", [81], [1], "abroad"),
    "acs_owner_cost_burden_share": ("B25091", [8, 9, 10, 11, 19, 20, 21, 22], [3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15, 16, 17, 18, 19, 20, 21, 22], "percent"),
    "acs_renter_cost_burden_share": ("B25070", [7, 8, 9, 10], [2, 3, 4, 5, 6, 7, 8, 9, 10], "percent"),
    "acs_unemployment_rate": ("B23025", [5], [3], "unemployed"),
    "acs_households_with_children_share": ("B11005", [2], [1], "under 18"),
    "acs_mortgaged_share": ("B25081", [2], [1], "mortgage"),
    "acs_single_family_detached_share": ("B25024", [2], [1], "detached"),
    "acs_built_2010_or_later_share": ("B25034", [2, 3], [1], "built"),
}
DISTRIBUTIONS = {
    "acs_owner_age_distribution": ("B25007", list(range(3, 12)), "housing units", "owner"),
    "acs_year_moved_in_distribution": ("B25038", [3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15], "housing units", None),
    "acs_household_income_distribution": ("B19001", list(range(2, 18)), "households", None),
    "acs_mobility_by_tenure": ("B07013", [5, 6, 8, 9, 11, 12, 14, 15, 17, 18], "persons", None),
    "acs_vacancy_status_distribution": ("B25004", [2, 3, 4, 5, 6, 7, 8], "housing units", None),
    "acs_year_built_distribution": ("B25034", list(range(2, 12)), "housing units", "built"),
    "acs_units_in_structure_distribution": ("B25024", list(range(2, 12)), "housing units", None),
}
# Rates across two tables, by Census definition (ACS subject definitions, "Rental vacancy rate" and "Homeowner vacancy
# rate"): metric -> (numerator cells, denominator cells), each cell (table, line).
CROSS_RATES = {
    "acs_rental_vacancy_rate": ([("B25004", 2)], [("B25003", 3), ("B25004", 2), ("B25004", 3)]),
    "acs_homeowner_vacancy_rate": ([("B25004", 4)], [("B25003", 2), ("B25004", 4), ("B25004", 5)]),
}
CROSS_CELLS = frozenset(c for n, d in CROSS_RATES.values() for c in n + d)
RATE_UNIT = "percent"


def _cost_label_ok(label: str, numerator: bool) -> bool:
    low = label.lower()
    if "not computed" in low:
        return False
    first = re.search(r"(\d+(?:\.\d+)?)", low.split("!!")[-1])
    if first is None:
        return False
    return (float(first.group(1)) >= 30.0) == numerator if numerator else True


def validate_labels(labels: dict[str, str] | None, end_year: int) -> dict[str, str]:
    """metric -> failure reason for metrics whose release labels do not match the definition."""
    if labels is None:
        return {}
    bad: dict[str, str] = {}
    for metric, (table, line, _, expected) in SIMPLE.items():
        uid = f"{table}_{line:03d}"
        if uid in labels and not label_matches(labels[uid], expected, end_year):
            bad[metric] = f"label {labels[uid]!r} != {expected!r}"
    for metric, (table, num, den, word) in RATES.items():
        for n in num:
            lab = labels.get(f"{table}_{n:03d}")
            if lab is None:
                continue
            ok = _cost_label_ok(lab, True) if "cost_burden" in metric else word in lab.lower() or (metric == "acs_moved_past_year_rate")
            if not ok:
                bad[metric] = f"numerator label {lab!r} unexpected"
        if "cost_burden" in metric:
            for d in den:
                lab = labels.get(f"{table}_{d:03d}")
                if lab is not None and not _cost_label_ok(lab, False):
                    bad[metric] = f"denominator label {lab!r} unexpected"
    for metric, (table, lines, _, word) in DISTRIBUTIONS.items():
        for n in lines:
            lab = labels.get(f"{table}_{n:03d}")
            if lab is not None and word and word not in lab.lower():
                bad[metric] = f"bin label {lab!r} lacks {word!r}"
    return bad


@dataclass
class AcsRelease:
    release: str
    product: str
    end_year: int
    cbsa_vintage: str
    prototype: bool
    column_style: str
    tables: dict[str, ReleaseManifest]
    geos: ReleaseManifest
    shells: ReleaseManifest | None


def group_releases(manifests: list[ReleaseManifest]) -> list[AcsRelease]:
    by: dict[str, dict] = {}
    for m in manifests:
        a = m.attributes
        if m.source_id != "acs" or a.get("kind") not in ("acs_table", "acs_geos", "acs_shells"):
            continue
        g = by.setdefault(a["release"], {"tables": {}, "geos": None, "shells": None, "attrs": a})
        if a["kind"] == "acs_table":
            g["tables"][a["table"]] = m
        elif a["kind"] == "acs_geos":
            g["geos"] = m
        else:
            g["shells"] = m
    out = []
    for rel, g in sorted(by.items()):
        if g["geos"] is None:
            continue  # a release without its geography list cannot be interpreted
        a = g["attrs"]
        out.append(AcsRelease(rel, a["product"], int(a["end_year"]), a["cbsa_vintage"], bool(a["prototype"]), a.get("column_style") or "prefix", g["tables"], g["geos"], g["shells"]))
    return out


# Decennial geography behind ACS tracts, block groups and ZCTAs, by 5-year release end year. Only end years whose
# geography is established are listed: 2015-2019 tables use 2010 tracts and ZCTAs, 2020-2024 tables 2020 ones. An
# unlisted year is refused (KeyError) rather than guessed, so a new release must be added here deliberately.
DECENNIAL_GEOGRAPHY = {2019: "census2010", 2024: "census2020"}
DECENNIAL_TYPES = frozenset({"tract", "block_group", "zcta"})


def _geo_vintage(geo: AcsGeo, rel: AcsRelease) -> str:
    if geo.geo_type in DECENNIAL_TYPES:
        return DECENNIAL_GEOGRAPHY[rel.end_year]
    if geo.geo_type in ("place", "county_subdivision"):
        return f"acs{rel.end_year}"  # boundaries as of January 1 of the end year; redrawn annually
    if geo.geo_type in ("metro", "micro"):
        return rel.cbsa_vintage
    if geo.geo_type.startswith("school_district"):
        return f"sd{rel.end_year}"
    return "census"


def _period(rel: AcsRelease) -> tuple[date, date, str]:
    start = rel.end_year - (4 if rel.product == "acs5" else 0)
    return date(start, 1, 1), date(rel.end_year, 12, 31), f"{start}-{rel.end_year}" if start != rel.end_year else str(rel.end_year)


@dataclass(frozen=True)
class Scope:
    """Which geographies one pass emits. CORE is the original set (nation to metro and school districts);
    small-area passes (pipelines/small_area.py) read the same files for tracts, ZCTAs and the rest."""
    sumlevels: frozenset[str]
    load_geos: Callable[[Path], dict[str, AcsGeo]]
    products: frozenset[str] = frozenset({"acs1", "acs5"})
    growth: bool = True


CORE = Scope(TRACKED_SUMLEVELS, load_acs_geos)


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter, names: dict, scope: Scope = CORE) -> dict:
    """Emit ACS observations. `names` collects (geo_type, geo_id, geo_vintage) -> name. Returns stats."""
    levels: dict[tuple, dict] = {}  # (product, geo_type, geo_id, vintage) -> {end_year: {metric: (v, moe)}}
    summary = {}
    for rel in group_releases(manifests):
        if rel.product not in scope.products:
            continue
        geos = scope.load_geos(data_dir / rel.geos.artifact_path)
        labels = read_shells(data_dir / rel.shells.artifact_path) if rel.shells else None
        bad = validate_labels(labels, rel.end_year)
        start, end, label = _period(rel)
        base_flags = (["prototype_summary_file"] if rel.prototype else []) + ([] if labels else ["labels_unverified"])
        prov = Provenance.of(list(rel.tables.values()) + [rel.geos] + ([rel.shells] if rel.shells else []),
                             rel.release, rel.product, base_flags)
        for g in geos.values():
            names.setdefault((g.geo_type, g.geo_id, _geo_vintage(g, rel)), g.name)
        n0 = w.rows

        # Defined and called within one iteration of the release loop, so it always sees this release's values.
        def emit(geo: AcsGeo, metric: str, value, moe, unit, otype, flags=(), reason=None, category=""):
            if value is None and reason is None:
                reason = "not_computable"
            q = list(flags)
            # Derived rates and ratios carry propagated MOEs (flagged moe_approximate), so they are graded too: the band
            # is as approximate as the MOE it comes from. Without a MOE there is no band, never a default one.
            if value is not None and moe is not None and otype in ("survey", "derived"):
                band = stats.reliability(value, moe)
                if band:
                    q.append(f"cv:{band}")
            w.add(prov, geo_type=geo.geo_type, geo_id=geo.geo_id, geo_vintage=_geo_vintage(geo, rel), metric_code=metric,  # noqa: B023
                  category=category, period_start=start, period_end=end, period_label=label, value=value, moe=moe,  # noqa: B023
                  unit=unit, observation_type=otype, flags=q, missing_reason=None if value is not None else reason)

        # Rows stream one at a time; only the two medians and the cross-rate cells are kept per geography.
        medians: dict[str, dict[str, tuple]] = {}
        cross: dict[str, dict[tuple[str, int], tuple]] = {}  # (est, moe, reason)
        done_tables = []
        for t in sorted(rel.tables):
            simple = {m: v for m, v in SIMPLE.items() if v[0] == t}
            rates = {m: v for m, v in RATES.items() if v[0] == t}
            dists = {m: v for m, v in DISTRIBUTIONS.items() if v[0] == t}
            keep = sorted(ln for (tt, ln) in CROSS_CELLS if tt == t)
            if not (simple or rates or dists or keep):
                continue
            lines = sorted({v[1] for v in simple.values()} | {ln for (_, n, d, _) in rates.values() for ln in n + d}
                           | {ln for (_, ls, *_) in dists.values() for ln in ls} | set(keep))
            done_tables.append(t)
            for gid, row in iter_table(data_dir / rel.tables[t].artifact_path, t, lines, geos, rel.column_style, scope.sumlevels):
                geo = geos[gid]
                lv = (levels.setdefault((rel.product, geo.geo_type, geo.geo_id, _geo_vintage(geo, rel)), {}).setdefault(rel.end_year, {})
                      if scope.growth else {})
                if keep:
                    cross.setdefault(gid, {}).update({(t, ln): (row[ln].est, row[ln].moe, row[ln].reason) for ln in keep})
                for metric, (_, ln, unit, _) in simple.items():
                    c = row[ln]
                    flags = list(c.flags)
                    cens = censoring(t, c.est, c.open_interval, ln)
                    if cens:
                        flags.append(cens)
                    if metric in bad:
                        emit(geo, metric, None, None, unit, "survey", flags + ["label_mismatch"], "schema_drift")
                        continue
                    if cens and t in WITHHOLD_CENSORED:
                        emit(geo, metric, None, None, unit, "survey", flags, "not_computable")
                        continue
                    emit(geo, metric, c.est, c.moe, unit, "survey", flags, c.reason)
                    lv[metric] = (c.est, c.moe)
                    if t in ("B19013", "B25077"):
                        medians.setdefault(gid, {})[t] = (c.est, c.moe, cens)
                for metric, (_, num, den, _) in rates.items():
                    if metric in bad:
                        emit(geo, metric, None, None, RATE_UNIT, "derived", ["label_mismatch"], "schema_drift")
                        continue
                    parts = [row[n] for n in num] + [row[d] for d in den]
                    if any(p.est is None for p in parts):
                        emit(geo, metric, None, None, RATE_UNIT, "derived", [], next(p.reason for p in parts if p.est is None))
                        continue
                    n_val = sum(row[n].est for n in num)
                    d_val = sum(row[d].est for d in den)
                    n_moe = row[num[0]].moe if len(num) == 1 else stats.moe_sum([row[n].moe for n in num])
                    d_moe = row[den[0]].moe if len(den) == 1 else stats.moe_sum([row[d].moe for d in den])
                    flags = ["moe_approximate"] if len(num) > 1 or len(den) > 1 else []
                    if d_val == 0:
                        emit(geo, metric, None, None, RATE_UNIT, "derived", flags, "zero_denominator")
                        continue
                    pm, fallback = stats.moe_proportion(n_val, d_val, n_moe, d_moe)
                    emit(geo, metric, stats.share(n_val, d_val), None if pm is None else 100 * pm, RATE_UNIT, "derived",
                         flags + (["moe_ratio_fallback"] if fallback else []) + ([] if pm is not None else ["moe_unavailable"]))
                for metric, (_, ls, unit, _) in dists.items():
                    for n in ls:
                        c = row[n]
                        uid = f"{t}_{n:03d}"
                        cat = norm_label(labels[uid]).removeprefix("Estimate!!") if labels and uid in labels else uid
                        if metric in bad:
                            emit(geo, metric, None, None, unit, "survey", ["label_mismatch"], "schema_drift", cat)
                        else:
                            emit(geo, metric, c.est, c.moe, unit, "survey", list(c.flags), c.reason, cat)
        for gid, cells in cross.items():
            geo = geos[gid]
            for metric, (num, den) in CROSS_RATES.items():
                if any(c not in cells for c in num + den):
                    continue  # a table missing from this release: the metric is not emitted at all
                parts = [cells[c] for c in num + den]
                if any(p[0] is None for p in parts):
                    emit(geo, metric, None, None, RATE_UNIT, "derived", [], next(p[2] for p in parts if p[0] is None))
                    continue
                n_val, d_val = sum(cells[c][0] for c in num), sum(cells[c][0] for c in den)
                if d_val == 0:
                    emit(geo, metric, None, None, RATE_UNIT, "derived", ["moe_approximate"], "zero_denominator")
                    continue
                pm, fallback = stats.moe_proportion(n_val, d_val, stats.moe_sum([cells[c][1] for c in num]),
                                                    stats.moe_sum([cells[c][1] for c in den]))
                emit(geo, metric, stats.share(n_val, d_val), None if pm is None else 100 * pm, RATE_UNIT, "derived",
                     ["moe_approximate"] + (["moe_ratio_fallback"] if fallback else []) + ([] if pm is not None else ["moe_unavailable"]))
        del cross
        if "acs_median_household_income" not in bad and "acs_median_home_value" not in bad:
            for gid, med in medians.items():
                if "B19013" not in med or "B25077" not in med:
                    continue
                geo = geos[gid]
                (inc, inc_m, inc_c), (val, val_m, val_c) = med["B19013"], med["B25077"]
                if inc_c or val_c:
                    emit(geo, "acs_price_to_income", None, None, "ratio", "derived", ["censored_input"], "not_computable")
                elif inc is None or val is None:
                    emit(geo, "acs_price_to_income", None, None, "ratio", "derived", [], "not_computable")
                elif inc <= 0:
                    emit(geo, "acs_price_to_income", None, None, "ratio", "derived", [], "zero_denominator" if inc == 0 else "not_computable")
                else:
                    emit(geo, "acs_price_to_income", val / inc, stats.moe_ratio(val, inc, val_m, inc_m), "ratio", "derived",
                         ["ratio_of_medians_different_universes"])
        cells = done_tables
        summary[rel.release] = {"rows": w.rows - n0, "geographies": len(geos), "tables": cells, "label_failures": bad}
    if scope.growth:
        summary["growth_rows"] = _growth(levels, manifests, w)
    return summary


def _growth(levels: dict, manifests: list[ReleaseManifest], w: ObservationWriter) -> int:
    """Household and housing-unit growth plus demand pressure between comparable releases.

    acs1: consecutive single years only (2020 is not a standard release). acs5: non-overlapping windows only,
    reported as cumulative window-to-window change. Metro growth requires the same verified OMB delineation;
    county and state codes are compared by identity, so a renumbered county (Connecticut 2022) has no pair.
    """
    rels = {r.release: r for r in group_releases(manifests)}
    by_key = {(r.product, r.end_year): r for r in rels.values()}
    n0 = w.rows
    for (prod, gt, gid, gv), years in levels.items():
        if gt.startswith("school_district") or gv.startswith("unverified"):
            continue
        ys = sorted(years)
        for prev, cur in zip(ys, ys[1:]):
            if prod == "acs1" and cur - prev != 1:
                continue
            if prod == "acs5" and cur - prev < 5:
                continue
            r_prev, r_cur = by_key[(prod, prev)], by_key[(prod, cur)]
            prov = Provenance.of(list(r_prev.tables.values()) + list(r_cur.tables.values()), f"{r_prev.release}..{r_cur.release}", prod,
                                 (["prototype_summary_file"] if r_prev.prototype or r_cur.prototype else []))
            p_start = date(prev - (4 if prod == "acs5" else 0), 1, 1)
            label = f"{prev}->{cur}" if prod == "acs1" else f"{prev - 4}-{prev}->{cur - 4}-{cur}"
            rates = {}
            for metric, src in (("household_growth_rate", "acs_households"), ("housing_unit_growth_rate", "acs_housing_units")):
                a, b = years[prev].get(src), years[cur].get(src)
                if a is None or b is None:
                    continue
                g = stats.growth_rate(b[0], a[0])
                reason = None if g is not None else ("zero_denominator" if a[0] == 0 else "not_computable")
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code=metric, period_start=p_start,
                      period_end=date(cur, 12, 31), period_label=label, value=g, moe=stats.moe_percent_change(b[0], a[0], b[1], a[1]),
                      unit="percent", observation_type="derived", missing_reason=reason,
                      flags=["cumulative_window_change"] if prod == "acs5" else [])
                rates[metric] = g
            if len(rates) == 2:
                hh, hu = rates["household_growth_rate"], rates["housing_unit_growth_rate"]
                w.add(prov, geo_type=gt, geo_id=gid, geo_vintage=gv, metric_code="demand_pressure", period_start=p_start,
                      period_end=date(cur, 12, 31), period_label=label, value=None if hh is None or hu is None else hh - hu,
                      unit="percentage points", observation_type="derived",
                      missing_reason=None if hh is not None and hu is not None else "not_computable",
                      flags=["moe_unavailable:joint_variance", "not_a_shortage_measure"])
    return w.rows - n0
