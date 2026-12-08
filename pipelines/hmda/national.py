"""Nationwide HMDA LAR (one pinned yearly ZIP of the public loan-level CSV) to the same aggregates as `lar.py`.

The national file is about 0.67 GB compressed and over 4 GB uncompressed, so it is never loaded whole:
1. `extract` streams the CSV member once and keeps only loans that pass the `lar.py` cohort rules, and only the
   fields the metrics use. Race, ethnicity, sex, lender and tract fields are never read. Every row is checked: a
   ragged row, a row from another activity year or an unparsable loan amount fails the build, never a silent skip.
   The slim extract is cached under `data/cache/hmda/`, keyed by the artifact's sha256 and EXTRACT_VERSION, and
   written atomically, so a rebuild reuses it and a different payload can never reuse it.
2. `summaries` aggregates the extract with DuckDB for every county, state, metro and the nation. `median()` in
   DuckDB interpolates between the two middle values, as `stats.median` does, so county-file and national
   aggregates follow one definition.
"""
import csv
import io
import json
import os
import re
import time
import zipfile
from pathlib import Path

import duckdb

from pipelines.common.sql import path_literal
from pipelines.geography.keys import STATE_FIPS
from pipelines.hmda.lar import AGES, DWELLING, EXEMPT, FILTERS, READ_COLUMNS, Summary

EXTRACT_VERSION = "2"  # 2: unclassifiable rows counted among originated purchases only, as in the county extracts
COUNTY_RE = re.compile(r"\d{5}")
STATE_RE = re.compile(r"\d{2}")
# Verified on the 2024 One Year file: the national files spell this column with underscores only, where the Data
# Browser extracts use a hyphen. Same field (filing guide "Open-End Line of Credit"); no other name differs.
ALIASES = {"open-end_line_of_credit": ("open_end_line_of_credit",)}


def resolve(header: list[str]) -> tuple[dict[str, int], list[str], dict[str, str]]:
    """-> (column -> index, missing columns, aliases used)."""
    ix, missing, used = {}, [], {}
    for c in READ_COLUMNS:
        name = next((n for n in (c, *ALIASES.get(c, ())) if n in header), None)
        if name is None:
            missing.append(c)
        else:
            ix[c] = header.index(name)
            if name != c:
                used[c] = name
    return ix, missing, used


def state_fips(code: str) -> str | None:
    """The national files give state_code as the postal abbreviation ("TX"); FIPS codes are accepted as well."""
    return code if STATE_RE.fullmatch(code) else STATE_FIPS.get(code)
COLUMNS = {"state": "VARCHAR", "county": "VARCHAR", "occupancy": "VARCHAR", "income": "DOUBLE", "amount": "DOUBLE", "age": "VARCHAR"}


def _resource_fork(name: str) -> bool:
    """macOS archive metadata (the 2023 One Year ZIP carries __MACOSX/._<member>, 233 bytes): never data."""
    return name.startswith("__MACOSX/") or name.rsplit("/", 1)[-1].startswith("._")


def _member(z: zipfile.ZipFile, member: str) -> zipfile.ZipInfo:
    names = [i for i in z.infolist() if not i.is_dir() and not _resource_fork(i.filename)]
    if [i.filename for i in names] != [member]:
        raise ValueError(f"expected exactly one member {member!r}, found {[i.filename for i in names][:5]}")
    return names[0]


def payload_errors(path: Path, member: str, year: int, sample: int = 2000) -> list[str]:
    """Structure checks at ingest (the CRC of every byte is checked separately by testzip): one member, the required
    columns, and the first `sample` rows from the stated activity year with a full set of fields."""
    try:
        with zipfile.ZipFile(path) as z, z.open(_member(z, member)) as raw:
            r = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            header = [h.strip() for h in next(r)]
            ix, missing, _ = resolve(header)
            if missing:
                return [f"schema drift: missing required columns {missing}"]
            iy = ix["activity_year"]
            for n, row in enumerate(r):
                if n >= sample:
                    break
                if len(row) != len(header):
                    return [f"row {n + 2} has {len(row)} fields, header has {len(header)}"]
                if row[iy].strip() != str(year):
                    return [f"row {n + 2} is activity year {row[iy]!r}, expected {year}"]
    except (zipfile.BadZipFile, OSError, EOFError, ValueError, UnicodeDecodeError, StopIteration) as e:
        return [f"unreadable national LAR ({type(e).__name__}: {str(e)[:200]})"]
    return []


def cache_paths(data_dir: Path, sha256: str) -> tuple[Path, Path]:
    base = data_dir / "cache" / "hmda" / f"{sha256[:16]}-x{EXTRACT_VERSION}"
    return base.with_suffix(".parquet"), base.with_suffix(".json")


def extract(path: Path, sha256: str, member: str, year: int, data_dir: Path) -> tuple[Path, dict]:
    """-> (slim eligible-loan Parquet, integrity summary). Reuses a cached extract only when its recorded sha256,
    version and row count match."""
    out, meta = cache_paths(data_dir, sha256)
    if out.is_file() and meta.is_file():
        info = json.loads(meta.read_text())
        if info.get("sha256") == sha256 and info.get("extract_version") == EXTRACT_VERSION and \
                duckdb.connect().execute("SELECT count(*) FROM read_parquet(?)", [str(out)]).fetchall()[0][0] == info["eligible"]:
            return out, {**info, "cached": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp, slim = out.with_name(f".{out.name}.part"), out.with_name(f".{out.stem}.csv.part")
    t0 = time.perf_counter()
    rows = eligible = ragged = no_county = state_mismatch = 0
    aliases: dict[str, str] = {}
    rows_by_county: dict[str, int] = {}
    # "state|county" -> originated home-purchase loans with an exempt or unknown value in another filter. The county
    # extracts are requested with actions_taken=1&loan_purposes=1, so this is the same universe they count.
    excluded: dict[str, int] = {}
    no_county_by_state: dict[str, int] = {}
    try:
        with zipfile.ZipFile(path) as z, z.open(_member(z, member)) as raw, open(slim, "w", newline="") as sf:
            sw = csv.writer(sf, lineterminator="\n")
            r = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            header = [h.strip() for h in next(r)]
            ix, missing, aliases = resolve(header)
            if missing:
                raise ValueError(f"national LAR {year}: missing columns {missing}")
            fx = [(ix[k], ok) for k, ok in FILTERS.items()]
            width, ys = len(header), str(year)
            for row in r:
                rows += 1
                if len(row) != width:
                    ragged += 1
                    continue
                if row[ix["activity_year"]].strip() != ys:
                    raise ValueError(f"national LAR {year}: data row {rows} is activity year {row[ix['activity_year']]!r}")
                st, co = row[ix["state_code"]].strip(), row[ix["county_code"]].strip()
                st = state_fips(st)
                if COUNTY_RE.fullmatch(co):
                    rows_by_county[co] = rows_by_county.get(co, 0) + 1
                    if st is not None and co[:2] != st:
                        state_mismatch += 1
                    st = co[:2]  # the county code carries its state; a disagreeing state_code is counted, not used
                else:
                    co = None
                    no_county += 1
                    no_county_by_state[st or "NA"] = no_county_by_state.get(st or "NA", 0) + 1
                vals = [row[i].strip() for i, _ in fx]
                if any(v in EXEMPT for v in vals) and row[ix["action_taken"]].strip() == "1" and row[ix["loan_purpose"]].strip() == "1":
                    key = f"{st or ''}|{co or ''}"
                    excluded[key] = excluded.get(key, 0) + 1
                    continue
                if any(v not in ok for v, (_, ok) in zip(vals, fx)) or row[ix["derived_dwelling_category"]].strip() not in DWELLING:
                    continue
                eligible += 1
                inc = row[ix["income"]].strip()
                try:
                    income = None if inc in EXEMPT else float(inc)
                except ValueError:
                    income = None  # as lar.py: an unparsable income is not a valid value
                amt = row[ix["loan_amount"]].strip()
                age = row[ix["applicant_age"]].strip()
                amount = None if amt in EXEMPT else float(amt)
                # Empty field = NULL in the slim file; repr keeps every float exact.
                sw.writerow([st or "", co or "", row[ix["occupancy_type"]].strip(), "" if income is None else repr(income),
                             "" if amount is None else repr(amount), age if age in AGES else ""])
        if ragged:
            raise ValueError(f"national LAR {year}: {ragged} rows do not have {width} fields")
        con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2})
        con.execute(f"COPY (SELECT * FROM read_csv(?, header=false, delim=',', quote='\"', nullstr='', columns={COLUMNS!r}, "
                    f"auto_detect=false)) TO {path_literal(tmp)} (FORMAT parquet, COMPRESSION zstd)", [str(slim)])
        n = con.execute("SELECT count(*) FROM read_parquet(?)", [str(tmp)]).fetchall()[0][0]
        con.close()
        if n != eligible:
            raise ValueError(f"national LAR {year}: extract holds {n} rows, expected {eligible}")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        slim.unlink(missing_ok=True)
    info = {"sha256": sha256, "extract_version": EXTRACT_VERSION, "year": year, "member": member, "rows": rows,
            "eligible": eligible, "column_aliases": aliases, "no_county": no_county, "no_county_by_state": dict(sorted(no_county_by_state.items())),
            "state_code_disagrees_with_county": state_mismatch, "counties": len(rows_by_county),
            "rows_by_county": dict(sorted(rows_by_county.items())), "excluded_unknown": dict(sorted(excluded.items())),
            "extract_seconds": round(time.perf_counter() - t0, 1)}
    os.replace(tmp, out)
    meta.write_text(json.dumps(info, indent=1))
    return out, {**info, "cached": False}


AGE_COLS = ", ".join(f"count(*) FILTER (WHERE age = '{a}') AS \"age_{i}\"" for i, a in enumerate(AGES))
AGG = f"""count(*) AS eligible,
  count(*) FILTER (WHERE occupancy = '1') AS occ1, count(*) FILTER (WHERE occupancy = '2') AS occ2,
  count(*) FILTER (WHERE occupancy = '3') AS occ3,
  median(income) AS income_median, count(income) AS income_n, median(amount) AS amount_median, count(amount) AS amount_n,
  {AGE_COLS}, count(*) FILTER (WHERE age IS NULL) AS age_missing"""


def eligible_without_county(extract_path: Path) -> dict[str, int]:
    """Eligible loans with no county code, by state FIPS ("" when the state is unknown too). These count in the state
    and national values but in no county or metro. The integrity summary's `no_county` counts every LAR record without a
    county (applications, refinances and the rest), so it is not this number."""
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2})
    rows = con.execute("SELECT coalesce(state, ''), count(*) FROM read_parquet(?) WHERE county IS NULL GROUP BY 1",
                       [str(extract_path)]).fetchall()
    con.close()
    return dict(sorted(rows))


def summaries(extract_path: Path, info: dict, metros: dict[str, set[str]]) -> dict[tuple[str, str], Summary]:
    """(geo_type, geo_id) -> Summary for every county present in the file (zero eligible loans included), every
    state, the nation, and every 2023 metro whose member counties all appear in the file."""
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2})
    con.execute("CREATE TABLE e AS SELECT * FROM read_parquet(?)", [str(extract_path)])
    con.execute("CREATE TABLE members (cbsa VARCHAR, county VARCHAR)")
    pairs = [(m, c) for m, cs in sorted(metros.items()) for c in sorted(cs)]
    if pairs:  # executemany rejects an empty list
        con.executemany("INSERT INTO members VALUES (?, ?)", pairs)
    present = set(info["rows_by_county"])
    excl: dict[tuple[str, str], int] = {}
    for key, n in info["excluded_unknown"].items():
        st, co = key.split("|")
        for k in ([("county", co)] if co else []) + ([("state", st)] if st else []) + [("nation", "1")]:
            excl[k] = excl.get(k, 0) + n
    for cbsa, cs in metros.items():
        excl[("metro", cbsa)] = sum(excl.get(("county", c), 0) for c in cs)
    queries = {
        "county": f"SELECT county, {AGG} FROM e WHERE county IS NOT NULL GROUP BY county",
        "state": f"SELECT state, {AGG} FROM e WHERE state IS NOT NULL GROUP BY state",
        "nation": f"SELECT '1', {AGG} FROM e",
        "metro": f"SELECT m.cbsa, {AGG} FROM e JOIN members m ON e.county = m.county GROUP BY m.cbsa",
    }
    out: dict[tuple[str, str], Summary] = {}
    for gt, q in queries.items():
        for r in con.execute(q).fetchall():
            gid, eligible, o1, o2, o3, im, inn, am, an, *rest = r
            ages, age_missing = rest[:len(AGES)], rest[len(AGES)]
            out[(gt, gid)] = Summary(eligible=eligible, excluded_unknown=excl.get((gt, gid), 0),
                                     occupancy={"1": o1, "2": o2, "3": o3}, income_median=im, income_n=inn,
                                     amount_median=am, amount_n=an, ages=dict(zip(AGES, ages)), age_missing=age_missing)
    con.close()
    for co in present:  # in the file but no eligible loan: a real zero, not missing
        out.setdefault(("county", co), Summary.empty(excl.get(("county", co), 0)))
    for st in {c[:2] for c in present}:
        out.setdefault(("state", st), Summary.empty(excl.get(("state", st), 0)))
    for cbsa, cs in metros.items():
        if cs <= present:
            out.setdefault(("metro", cbsa), Summary.empty(excl[("metro", cbsa)]))
        else:
            out.pop(("metro", cbsa), None)  # a member county absent from the file: no metro value, never a partial sum
    return out
