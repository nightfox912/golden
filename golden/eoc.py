"""Read a plan's rules from its Evidence of Coverage, and keep the exact sentence each rule came from.

Every number the audit uses (deductible, coinsurance, out-of-pocket maximum, copays) is read here with plain
regular expressions, never by a model, and each is kept with the sentence it came from. verify_quote() then
checks that sentence word for word against the document, so a letter never quotes a clause the plan doesn't have.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from golden.money import to_cents
from golden.rules import Plan


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def sentences(text: str) -> list[str]:
    """Sentences within each paragraph, without a leading clause number ("3.1", "A6"), so a heading with no full stop
    never runs into the sentence after it. Each is still a verbatim piece of the document."""
    out = []
    for para in re.split(r"\n\s*\n", text):
        for s in re.split(r"(?<=[.!?])\s+", _flat(para)):
            s = re.sub(r"^(?:\d+\.\d+|[A-Z]\d+)\s+", "", s)
            if s:
                out.append(s)
    return out


@dataclass
class EocFacts:
    name: str
    regulator: str | None
    market: str | None
    plan: Plan
    quotes: dict[str, str]
    missing: list[str] = field(default_factory=list)   # rules the document did not state


def _find(sents: list[str], pattern: str) -> tuple[re.Match | None, str | None]:
    for s in sents:
        m = re.search(pattern, s, re.I)
        if m:
            return m, s
    return None, None


def read_eoc(text: str) -> EocFacts:
    sents = sentences(text)
    head = [l.strip() for l in text.splitlines() if l.strip()]
    company = re.sub(r"\s*\(fictional\)", "", head[0]).title() if head else "Plan"
    product = head[1].split(":")[0] if len(head) > 1 else ""
    name = f"{company}, {product}".strip(", ")
    flat = _flat(text)
    regulator = "DMHC" if re.search(r"Department of Managed Health Care", flat) else "CDI" if re.search(r"Department of Insurance", flat) else None
    market = ("individual" if re.search(r"\bindividual and family plan\b", flat, re.I) else
              "small_group" if re.search(r"\bsmall group\b", flat, re.I) else
              "large_group" if re.search(r"\blarge group\b", flat, re.I) else None)
    quotes: dict[str, str] = {}
    missing: list[str] = []

    def money(rule: str, pattern: str, group: int = 1) -> int | None:
        m, s = _find(sents, pattern)
        if not m:
            missing.append(rule)
            return None
        quotes[rule] = s
        return to_cents(m.group(group))

    deductible = money("deductible", r"deductible is \$([\d,]+) per (?:member|person)")
    oon_deductible = money("oon_deductible", r"\$([\d,]+) per (?:member|person) for out-of-network services") if re.search(
        r"out-of-network services", flat) else None
    if oon_deductible is not None:
        quotes.pop("oon_deductible", None)
    oop = money("oop_max", r"out-of-pocket maximum is \$([\d,]+) per (?:member|person)")
    m, s = _find(sents, r"out-of-pocket maximum is .*?and \$([\d,]+) per (?:member|person) for out-of-network")
    oon_oop = to_cents(m.group(1)) if m else None
    m, s = _find(sents, r"you pay (\d+(?:\.\d+)?)% of the allowed amount")
    coins = float(m.group(1)) if m else None
    if m:
        quotes["coinsurance"] = s
    else:
        missing.append("coinsurance")
    m, _ = _find(sents, r"(\d+(?:\.\d+)?)% of the allowed amount for out-of-network")
    oon_coins = float(m.group(1)) if m else 0.0
    er = money("er_copay", r"\$([\d,]+) copay(?:ment)? per visit for emergency room")
    waived, s = _find(sents, r"emergency room copay(?:ment)? is waived if you are admitted")
    if waived:
        quotes["er_copay"] = quotes.get("er_copay", "") + " " + s
    m, s = _find(sents, r"you pay nothing for preventive care")
    if m:
        quotes["preventive"] = s
    else:
        missing.append("preventive")
    m, s = _find(sents, r"(?:not plan providers|out-of-network providers).*?(not covered|are covered)")
    oon_covered = bool(m and m.group(1).lower() == "are covered")
    if m:
        quotes["out_of_network"] = s
    m, s = _find(sents, r"personal comfort items.*not covered")
    if m:
        quotes["exclusions"] = s
    rx: dict[str, dict[int, int]] = {}
    for tier, label in (("generic", "Generic drugs"), ("brand", "Preferred brand drugs")):
        m, s = _find(sents, rf"(?:^|\. |^\S+ ){label}: \$([\d,]+) copay(?:ment)? per 30-day supply")
        if not m:
            m, s = _find(sents, rf"{label}: \$([\d,]+) copay(?:ment)? per 30-day supply")
        if m:
            rx.setdefault(tier, {})[30] = to_cents(m.group(1))
            quotes[f"rx_{tier}"] = s
        m, _ = _find(sents, rf"{label} by mail order: \$([\d,]+) copay(?:ment)? per 90-day supply")
        if m:
            rx.setdefault(tier, {})[90] = to_cents(m.group(1))
    m, s = _find(sents, r"Insulin: .*\$([\d,]+) for a 30-day supply")
    if m:
        quotes["rx_insulin"] = s

    plan = Plan(name=name, regulator=regulator or "DMHC", market=market or "individual",
                deductible=deductible or 0, oop_max=oop or 0, coinsurance_pct=coins or 0.0,
                er_copay=er or 0, er_copay_waived_if_admitted=bool(waived),
                out_of_network_covered=oon_covered, oon_deductible=oon_deductible or 0,
                oon_coinsurance_pct=oon_coins, oon_oop_max=oon_oop, rx_copays=rx, quotes=quotes)
    return EocFacts(name, regulator, market, plan, quotes, missing)


def verify_quote(quote: str, text: str) -> bool:
    """True when the quoted sentence appears in the document word for word (whitespace aside)."""
    return bool(quote and quote.strip()) and _flat(quote) in _flat(text)
