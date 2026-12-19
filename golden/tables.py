"""Turn the Markdown that OCR and docling return into rows of cells, in plain Python.

OCR models write HTML <table>s; docling writes pipe tables; some OCR output has pipe rows without the outer pipes.
All become lists of rows (lists of cell strings).
"""

from __future__ import annotations

import html
import re

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<t[hd][^>]*>(.*?)</t[hd]>", re.S | re.I)
_TAGS = re.compile(r"<[^>]+>")


def _clean(cell: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", cell))).strip().strip("*").strip()


def html_tables(md: str) -> list[list[list[str]]]:
    out = []
    for t in re.findall(r"<table.*?</table>", md, re.S | re.I):
        rows = [[_clean(c) for c in _CELL.findall(r)] for r in _ROW.findall(t)]
        out.append([r for r in rows if any(r)])
    return out


def pipe_tables(md: str) -> list[list[list[str]]]:
    out, cur = [], []
    for line in md.splitlines() + [""]:
        s = line.strip()
        if (s.startswith("|") and s.endswith("|")) or (s.count("|") >= 2 and (cur or "|" in s)):
            cells = [c.strip() for c in (s[1:] if s.startswith("|") else s).rstrip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            cur.append([_clean(c) for c in cells])
        elif cur:
            out.append(cur)
            cur = []
    return out


def tables(md: str) -> list[list[list[str]]]:
    return html_tables(md) + pipe_tables(md)


def find_columns(rows: list[list[str]], spec: dict[str, tuple[str, ...]], required: tuple[str, ...]) -> tuple[int, dict[str, int]] | None:
    """The header row and the column of each field, for the many ways bills and EOBs name their columns.

    `spec` maps a field to its names, most specific first ("your share" before "share"); a name matches a header cell
    that contains it as a word. Each column is used for one field only, and fields are filled in the order given.
    """
    for i, row in enumerate(rows[:12]):
        low = [re.sub(r"\s+", " ", c.lower()).strip() for c in row]
        cols: dict[str, int] = {}
        for field, names in spec.items():
            for n in names:
                j = next((k for k, c in enumerate(low) if k not in cols.values() and re.search(rf"(?<![a-z]){re.escape(n)}", c)), None)
                if j is not None:
                    cols[field] = j
                    break
        if all(f in cols for f in required):
            return i, cols
    return None
