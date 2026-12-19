"""Dollar amounts in what a family writes, in Spanish or English words or in digits.

"dos mil cien dólares" -> $2,100.00 · "two thousand eighty-nine" -> $2,089.00 · "$3,754" -> $3,754.00 · "75美元" -> $75.00

Golden uses these to tell which charge a follow-up question is about (golden/conversation.py).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from golden.money import to_cents

ES_UNITS = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
            "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
            "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiun": 21,
            "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
            "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40,
            "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
ES_HUNDREDS = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300,
               "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600,
               "seiscientas": 600, "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800,
               "novecientos": 900, "novecientas": 900}
EN_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
            "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
            "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"mil": 1000, "thousand": 1000, "millon": 1_000_000, "millones": 1_000_000, "million": 1_000_000}
JOINERS = {"y", "and"}


@dataclass
class Amount:
    text: str
    cents: int


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _words_value(words: list[str]) -> int | None:
    total, current, seen = 0, 0, False
    for w in words:
        if w in JOINERS:
            continue
        if w in ES_UNITS or w in EN_UNITS:
            current += ES_UNITS.get(w, EN_UNITS.get(w, 0))
        elif w in ES_HUNDREDS:
            current += ES_HUNDREDS[w]
        elif w in ("hundred",):
            current = (current or 1) * 100
        elif w in SCALES:
            total += (current or 1) * SCALES[w]
            current = 0
        else:
            return None
        seen = True
    return total + current if seen else None


_NUMWORD = set(ES_UNITS) | set(ES_HUNDREDS) | set(EN_UNITS) | set(SCALES) | {"hundred"}
_DIGITS = re.compile(r"\$?\s?\d[\d,]*(?:\.\d{1,2})?")


def parse_amounts(text: str) -> list[Amount]:
    """Every amount in the text, in order: digit groups first, then runs of number words."""
    out: list[Amount] = []
    for m in _DIGITS.finditer(text):
        c = to_cents(m.group())
        if c is not None:
            out.append(Amount(m.group().strip(), c))
    tokens = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", text)
    run: list[str] = []
    raw: list[str] = []

    def flush():
        while run and run[-1] in JOINERS:
            run.pop()
            raw.pop()
        if run and not (len(run) == 1 and run[0] in ("un", "una", "a", "uno", "one")):
            v = _words_value(run)
            if v:
                out.append(Amount(" ".join(raw), v * 100))
        run.clear()
        raw.clear()

    for t in tokens:
        parts = _fold(t).split("-")
        if all(p in _NUMWORD for p in parts) or (run and _fold(t) in JOINERS):
            run.extend(parts)
            raw.append(t)
        else:
            flush()
    flush()
    return out
