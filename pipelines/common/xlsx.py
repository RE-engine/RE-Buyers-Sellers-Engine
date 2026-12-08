"""Minimal streaming reader for simple .xlsx worksheets (shared and inline strings, numbers), standard library only.

Cells are placed by their A1 reference, so skipped empty cells never shift later values. Formulas, dates and styles
are not interpreted: values come back as the stored text.
"""
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from pathlib import Path

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_COL = re.compile(r"([A-Z]+)")


def _col(ref: str) -> int:
    n = 0
    for ch in _COL.match(ref).group(1):
        n = n * 26 + ord(ch) - 64
    return n - 1


def rows(path: Path, sheet: str = "xl/worksheets/sheet1.xml") -> Iterator[list[str | None]]:
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            with z.open("xl/sharedStrings.xml") as f:
                shared = ["".join(si.itertext()) for si in ET.parse(f).getroot().iter(f"{NS}si")]
        with z.open(sheet) as f:
            for _, el in ET.iterparse(f):
                if el.tag != f"{NS}row":
                    continue
                out: list[str | None] = []
                for c in el.iter(f"{NS}c"):
                    i = _col(c.get("r", "A1"))
                    t = c.get("t")
                    if t == "inlineStr":
                        val = "".join(c.itertext())
                    else:
                        v = c.find(f"{NS}v")
                        val = None if v is None else (shared[int(v.text)] if t == "s" else v.text)
                    out.extend([None] * (i + 1 - len(out)))
                    out[i] = val
                yield out
                el.clear()
