"""SQL string literals for file paths, where DuckDB takes no bound parameter (CREATE VIEW, COPY ... TO)."""
from pathlib import Path


def path_literal(p: Path | str) -> str:
    """A quoted DuckDB string literal for a path: a directory name with an apostrophe must not end the string."""
    s = p.as_posix() if isinstance(p, Path) else str(p)
    return "'" + s.replace("'", "''") + "'"

# Largest DuckDB spill directory a build connection may use. With the compressed staging files this keeps a build's
# temporary storage under the 8 GiB budget (docs/nationwide/storage.md); a query that needs more fails, never grows.
SPILL_CAP = "4GB"


def copy_sorted(con, table: str, chunk: list[str], order: str, dest: Path, options: str) -> None:
    """COPY `table` to `dest` in `order` with a bounded spill: one sort per distinct value of the `chunk` expressions,
    which must be the leading keys of `order` (so chunk order then in-chunk order is the global order), appended to a
    staging table whose insertion order the final COPY keeps. A single ORDER BY of a wide table spills it whole."""
    con.execute(f"CREATE OR REPLACE TABLE _sorted AS SELECT * FROM {table} LIMIT 0")
    cols = ", ".join(chunk)
    match = " AND ".join(f"{c} IS NOT DISTINCT FROM ?" for c in chunk)
    for key in con.execute(f"SELECT DISTINCT {cols} FROM {table} ORDER BY {cols}").fetchall():
        con.execute(f"INSERT INTO _sorted SELECT * FROM {table} WHERE {match} ORDER BY {order}", list(key))
    con.execute(f"COPY _sorted TO {path_literal(dest)} ({options})")
    con.execute("DROP TABLE _sorted")
