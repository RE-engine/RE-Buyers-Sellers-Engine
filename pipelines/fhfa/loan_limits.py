"""FHFA conforming loan limits by county: the largest loan Fannie Mae and Freddie Mac may acquire in a calendar year
(HERA-based "full county loan limit list", https://www.fhfa.gov/data/conforming-loan-limit, read 2026-12-07).

A limit is set by statute and announced in late November for the next calendar year, so the newest file covers a
year that may not have started yet: its period is that calendar year (the year of acquisition), never a forecast.
Loans above the one-unit limit are jumbo (non-conforming) loans. Limits are published for 1- to 4-unit properties.

Files: CSV from 2024 and workbooks for 2022-2023 (older years are PDFs and are not read). Header text and number
formatting vary by year ("One-Unit\\nLimit" vs "One_Unit_Limit", "$832,750 " vs 766550), so columns are found by
their normalized names and values are parsed strictly. Counties are kept as published: Connecticut changes from its
eight counties to nine planning regions in 2025, and both sets exist in the county geography. Island areas other than
Puerto Rico (AS, GU, MP, VI) have no county geography here and are counted as skipped.
"""
import csv
import io
import re
from datetime import date
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import Provenance
from pipelines.common.xlsx import rows as xlsx_rows

METRICS = {"oneunitlimit": "fhfa_conforming_loan_limit", "twounitlimit": "fhfa_conforming_loan_limit_2unit",
           "threeunitlimit": "fhfa_conforming_loan_limit_3unit", "fourunitlimit": "fhfa_conforming_loan_limit_4unit"}
KEYS = ("fipsstatecode", "fipscountycode")
STATES = {f"{i:02d}" for i in range(1, 57)} - {"03", "07", "14", "43", "52"} | {"72"}


def _norm(h: str | None) -> str:
    return re.sub(r"[^a-z]", "", (h or "").lower())


def _usd(s: str | None) -> float | None:
    s = re.sub(r"[$,\s]", "", s or "")
    return float(s) if re.fullmatch(r"\d+(\.\d+)?", s) else None


def read(path: Path) -> list[tuple[str, dict[str, float | None]]]:
    """(county fips, {metric: value}) for every row with a numeric state and county code."""
    if path.suffix == ".xlsx":
        table = [[c or "" for c in r] for r in xlsx_rows(path)]
    else:
        table = list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig", errors="replace"))))
    head = next(i for i, r in enumerate(table[:10]) if {_norm(c) for c in r} >= set(KEYS) | set(METRICS))
    idx = {_norm(c): j for j, c in enumerate(table[head])}
    out = []
    for r in table[head + 1:]:
        st, co = (r[idx[k]].strip() if idx[k] < len(r) else "" for k in KEYS)
        if not (st.isdigit() and co.isdigit()):
            continue
        out.append((st.zfill(2) + co.zfill(3), {m: _usd(r[idx[k]]) if idx[k] < len(r) else None for k, m in METRICS.items()}))
    return out


def payload_errors(path: Path) -> list[str]:
    try:
        data = read(path)
    except (StopIteration, KeyError, OSError, ValueError) as e:  # quarantine, never crash
        return [f"schema drift: loan limit columns not found ({type(e).__name__})"]
    if len({c for c, _ in data}) < 3100:
        return [f"schema drift: {len(data)} counties"]
    for c, v in data:
        vals = [v[m] for m in METRICS.values()]
        if any(x is None or not 100_000 <= x <= 5_000_000 for x in vals) or vals != sorted(vals):
            return [f"implausible limits for county {c}: {vals}"]
    return []


def transform(manifests: list[ReleaseManifest], data_dir: Path, w) -> dict:
    latest: dict[int, ReleaseManifest] = {}
    for m in manifests:
        if m.source_id == "fhfa_loan_limits":
            y = int(m.attributes["year"])
            if y not in latest or m.retrieved_at > latest[y].retrieved_at:
                latest[y] = m
    summary = {}
    for y, m in sorted(latest.items()):
        prov = Provenance.of([m], f"cll_{y}_{m.sha256[:12]}", "fhfa_loan_limits", ["calendar_year_of_acquisition"])
        s = summary[y] = {"counties": 0, "skipped_island_areas": 0}
        for county, vals in read(data_dir / m.artifact_path):
            if county[:2] not in STATES:
                s["skipped_island_areas"] += 1
                continue
            for metric, v in vals.items():
                w.add(prov, geo_type="county", geo_id=county, geo_vintage="census", metric_code=metric,
                      period_start=date(y, 1, 1), period_end=date(y, 12, 31), period_label=str(y), value=v, unit="USD",
                      observation_type="observed", missing_reason=None if v is not None else "schema_drift")
            s["counties"] += 1
    return summary
