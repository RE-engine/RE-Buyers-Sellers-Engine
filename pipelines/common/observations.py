"""Processed observation rows: streamed to TSV by transforms, loaded and checked in DuckDB, written to Parquet."""
import csv
import functools
import gzip
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.snapshot import available_from

# What an observation's `available_from` rests on, weakest last. A release combining several files takes its weakest
# file's basis, as its availability is their latest. Nothing here is estimated: a date without evidence is null.
#   publication_date      the documented publication date (catalog `published_at` with its publication_evidence page)
#   file_last_modified    the file's HTTP Last-Modified; the source documents no publication date
#   republished_file      a publication date exists, but the file was re-posted later and the later date governs
#   row_release_date      a per-row release date the source publishes with each row (PMMS weekly rates)
#   source_stated_date    an update date stated inside the file itself (FHFA county workbook), no other date known
#   retrieval_date        the day the engine downloaded it: an upper bound, never earlier than the truth (query-generated
#                         artifacts only: BLS LAUS API, property records, FEMA NRI; Provenance.with_retrieval_fallback)
#   unknown               no date at all: excluded from every as-of view
BASIS_ORDER = ("publication_date", "row_release_date", "source_stated_date", "republished_file", "file_last_modified",
               "retrieval_date", "unknown")


def availability_basis(m: ReleaseManifest) -> str:
    lm = m.last_modified.date() if m.last_modified else None
    if m.published_at:
        return "publication_date" if lm is None or lm <= m.published_at else "republished_file"
    return "file_last_modified" if lm else "unknown"

COLUMNS: dict[str, str] = {
    "geo_type": "VARCHAR", "geo_id": "VARCHAR", "geo_vintage": "VARCHAR", "metric_code": "VARCHAR",
    "category": "VARCHAR", "period_start": "DATE", "period_end": "DATE", "period_label": "VARCHAR",
    "value": "DOUBLE", "moe": "DOUBLE", "unit": "VARCHAR", "source_id": "VARCHAR", "release_id": "VARCHAR",
    "product": "VARCHAR", "published_at": "DATE", "available_from": "DATE", "first_available_from": "DATE",
    "retrieved_at": "TIMESTAMP", "observation_type": "VARCHAR", "quality_flags": "VARCHAR",
    "missing_reason": "VARCHAR", "lineage": "VARCHAR", "availability_basis": "VARCHAR",
}
KEY = ["geo_type", "geo_id", "geo_vintage", "metric_code", "category", "period_start", "period_end", "source_id", "release_id"]
NULL = r"\N"


@dataclass
class Provenance:
    """Release-level fields shared by all observations from the same input artifacts."""
    source_id: str
    release_id: str
    product: str
    published_at: date | None
    available_from: date | None
    retrieved_at: datetime
    lineage: str
    flags: list[str] = field(default_factory=list)
    availability_basis: str = "unknown"

    def with_retrieval_fallback(self) -> "Provenance":
        """For artifacts a query generates at request time (APIs, ArcGIS, Socrata, CKAN), which never carry a publication
        date or Last-Modified: the retrieval date is a safe upper bound (the values were certainly public then), so
        point-in-time views see them from that day instead of never."""
        if self.available_from is None:
            self.available_from = self.retrieved_at.date()
            self.flags.append("available_from_retrieval")
            self.availability_basis = "retrieval_date"
        return self

    @classmethod
    def of(cls, manifests: list[ReleaseManifest], release_id: str, product: str, flags: list[str] | None = None) -> "Provenance":
        """Combine artifacts: availability is the latest input availability (unknown if any input is unknown)."""
        avail = [available_from(m) for m in manifests]
        pubs = [m.published_at for m in manifests]
        return cls(
            source_id=manifests[0].source_id,
            release_id=release_id,
            product=product,
            published_at=None if None in pubs else max(pubs),
            available_from=None if None in avail else max(avail),
            retrieved_at=max(m.retrieved_at for m in manifests),
            lineage=";".join(sorted(f"{m.release_id}@{m.sha256[:12]}" for m in manifests)),
            flags=list(flags or []),
            availability_basis=max((availability_basis(m) for m in manifests), key=BASIS_ORDER.index),
        )


def _fmt(v) -> str:
    if v is None:
        return NULL
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    s = str(v)
    if "\t" in s or "\n" in s or s == NULL:
        raise ValueError(f"unsafe text in observation field: {s!r}")
    return s


CALENDAR = Path(__file__).resolve().parents[2] / "configs" / "release_calendar.yaml"


@functools.cache
def release_calendar(path: Path = CALENDAR) -> dict[tuple[str, str], date]:
    """(source_id, release_id) -> verified original publication date (configs/release_calendar.yaml); a month-precision
    date is the month's last day."""
    import calendar as cal

    import yaml
    out = {}
    for e in yaml.safe_load(path.read_text())["releases"]:
        d = date.fromisoformat(e["first_published"])
        if e.get("precision") == "month":
            d = d.replace(day=cal.monthrange(d.year, d.month)[1])
        out[(e["source_id"], e["release_id"])] = d
    return out


class ObservationWriter:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        # A .gz path is written with fast gzip: the staging file is the largest temporary artifact of a build.
        self._f = gzip.open(path, "wt", compresslevel=1, newline="") if path.suffix == ".gz" else open(path, "w", newline="")
        self._w = csv.writer(self._f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar=None, lineterminator="\n")
        self._w.writerow(COLUMNS)
        self.rows = 0

    def add(self, prov: Provenance, *, geo_type: str, geo_id: str, geo_vintage: str, metric_code: str,
            period_start: date, period_end: date, period_label: str, value: float | None, unit: str,
            observation_type: str, moe: float | None = None, category: str = "", flags: list[str] | None = None,
            missing_reason: str | None = None, first_available_from: date | None = None,
            available_from: date | None = None) -> None:
        if value is None and missing_reason is None:
            raise ValueError(f"{metric_code} {geo_type}:{geo_id}: null value needs a missing_reason")
        if value is not None and missing_reason is not None:
            raise ValueError(f"{metric_code}: value with missing_reason")
        if value is not None and value != value:  # NaN must never stand in for missing
            raise ValueError(f"{metric_code}: NaN value")
        avail = available_from or prov.available_from
        extra = list(flags or [])
        if first_available_from is None and (cal := release_calendar().get((prov.source_id, prov.release_id))):
            first_available_from = cal
            extra.append("first_published_calendar")
        # A period cannot first appear after the held revision was already public: an estimated first-release date
        # (period end + a typical lag) later than the verified availability of the held bytes is capped at it.
        if first_available_from and avail and first_available_from > avail:
            first_available_from = avail
            extra.append("first_available_capped")
        all_flags = sorted(set(prov.flags + extra))
        self._w.writerow([_fmt(x) for x in (
            geo_type, geo_id, geo_vintage, metric_code, category, period_start, period_end, period_label,
            None if value is None else float(value), None if moe is None else float(moe), unit, prov.source_id,
            prov.release_id, prov.product, prov.published_at, avail,
            first_available_from, prov.retrieved_at, observation_type, ";".join(all_flags), missing_reason, prov.lineage,
            "row_release_date" if available_from else prov.availability_basis,
        )])
        self.rows += 1

    def close(self) -> None:
        self._f.close()


def load_observations(con, tsv: Path, append: bool = False) -> None:
    """Load into table `observations` (or append to it), rejecting duplicate keys (never silently de-duplicated)."""
    cols = ", ".join(f"'{k}': '{v}'" for k, v in COLUMNS.items())
    con.execute(f"""
        {'INSERT INTO observations' if append else 'CREATE OR REPLACE TABLE observations AS'}
        SELECT * REPLACE (CASE WHEN quality_flags IS NULL OR quality_flags = '' THEN []::VARCHAR[]
                               ELSE string_split(quality_flags, ';') END AS quality_flags,
                          coalesce(category, '') AS category)
        FROM read_csv(?, delim='\t', header=true, nullstr='\\N', quote='', escape='', columns={{{cols}}})
    """, [str(tsv)])
    dup = con.execute(f"SELECT {', '.join(KEY)}, count(*) n FROM observations GROUP BY ALL HAVING n > 1 LIMIT 5").fetchall()
    if dup:
        raise ValueError(f"duplicate observation keys: {dup}")
