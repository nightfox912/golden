"""Money is kept in whole cents (int) everywhere. These two functions are the only way in and out."""

from __future__ import annotations

import re

_AMOUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?![\d,])")


def usd(cents: int | None) -> str:
    """123456 -> "$1,234.56"; whole dollars keep their cents so every figure reads the same way."""
    if cents is None:
        return "-"
    sign = "-" if cents < 0 else ""
    c = abs(int(cents))
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def to_cents(text: str | float | int | None) -> int | None:
    """Cents in "$1,234.56", "1234.5", "(45.00)" (a negative, as EOBs print credits) or 1234.56; None if absent or ambiguous."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(round(float(text) * 100))
    s = str(text).strip()
    negative = s.startswith("(") and s.endswith(")") or s.startswith("-") or s.startswith("$-")
    found = _AMOUNT.findall(s.replace("$", " ").replace("USD", " "))
    if len(found) != 1:
        return None
    whole, frac = found[0]
    v = int(whole.replace(",", "")) * 100 + (int(frac.ljust(2, "0")) if frac else 0)
    return -v if negative else v


def pct(amount: int, percent: float) -> int:
    """percent of an amount in cents, rounded half up to the cent, as claim systems do."""
    x = amount * percent / 100
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)
