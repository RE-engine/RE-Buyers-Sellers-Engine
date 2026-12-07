"""Freddie Mac Primary Mortgage Market Survey (PMMS), weekly U.S. average contract rates.

Source: https://www.freddiemac.com/pmms/docs/historicalweeklydata.xlsx. Freddie Mac states that the information "may
be used with proper attribution" and that alteration is prohibited, so values are stored as published (rounded only to
remove binary floating-point noise, at three decimals) and attributed. Each row is dated by its release week (PMMS
is published on Thursdays and not revised), so a row is available from its own week date, flagged
`available_from_release_week`. The national rate is context for affordability, not a local rate.
"""
from datetime import date, timedelta
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.observations import ObservationWriter, Provenance
from pipelines.common.xlsx import rows

EXCEL_EPOCH = date(1899, 12, 30)
SERIES = {1: "pmms_30yr_fixed_rate", 3: "pmms_15yr_fixed_rate"}  # column index -> metric


def parse(path: Path) -> list[tuple[date, dict[str, float]]]:
    out, header = [], False
    for r in rows(path):
        cells = [(c or "").strip() for c in r]
        if cells[:2] == ["Week", "FRM"]:
            header = True
            continue
        if not header or not cells or not cells[0].isdigit():
            continue
        week = EXCEL_EPOCH + timedelta(days=int(cells[0]))
        vals = {}
        for i, code in SERIES.items():
            raw = cells[i] if i < len(cells) else ""
            if raw:
                vals[code] = round(float(raw), 3)
        if vals:
            out.append((week, vals))
    return out


def payload_errors(path: Path) -> list[str]:
    try:
        data = parse(path)
    except Exception as e:  # noqa: BLE001 - any parse failure quarantines the artifact
        return [f"unreadable workbook: {type(e).__name__}"]
    if len(data) < 1000:
        return ["schema drift: 'Week, FRM' header or weekly rows not found"]
    weeks = [d for d, _ in data]
    if weeks != sorted(set(weeks)):
        return ["weeks not strictly increasing"]
    if any(not 0 < v < 25 for _, vals in data for v in vals.values()):
        return ["rate outside 0-25%"]
    return []


def transform(manifests: list[ReleaseManifest], data_dir: Path, w: ObservationWriter) -> dict:
    ms = sorted((m for m in manifests if m.attributes.get("kind") == "freddie_pmms_weekly"), key=lambda m: m.retrieved_at)
    if not ms:
        return {}
    m = ms[-1]
    prov = Provenance.of([m], f"pmms_{m.sha256[:12]}", "pmms_weekly", ["national_average", "available_from_release_week"])
    data = parse(data_dir / m.artifact_path)
    n = 0
    for week, vals in data:
        for code, v in vals.items():
            # Strictly the bytes held are known from the file's own availability; each published week was public on
            # its own date and PMMS is not revised, so the week date is the availability of that row.
            w.add(prov, geo_type="nation", geo_id="1", geo_vintage="census", metric_code=code, period_start=week,
                  period_end=week, period_label=week.isoformat(), value=v, unit="percent", observation_type="observed",
                  available_from=week, first_available_from=week)
            n += 1
    return {"rows": n, "first_week": str(data[0][0]) if data else None, "last_week": str(data[-1][0]) if data else None}
