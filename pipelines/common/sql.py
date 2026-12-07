"""SQL string literals for file paths, where DuckDB takes no bound parameter (CREATE VIEW, COPY ... TO)."""
from pathlib import Path


def path_literal(p: Path | str) -> str:
    """A quoted DuckDB string literal for a path: a directory name with an apostrophe must not end the string."""
    s = p.as_posix() if isinstance(p, Path) else str(p)
    return "'" + s.replace("'", "''") + "'"
