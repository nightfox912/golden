"""What the family should have been charged, line by line, and why. Plain Python; no model touches money.

Models read the documents and sort bill lines into kinds. This module does every cent of arithmetic, under the
plan's Evidence of Coverage (deductible, coinsurance, copays, out-of-pocket maximum) and California and federal
law (surprise bills, preventive care, the insulin cap). It cites the sentence or the law it used for each line,
and says where it cannot decide.

Main entry points
- expected_shares(lines, allowed, plan, encounter, before) -> what the family owes on each line under the plan
- audit(lines, eob, plan, encounter, before) -> each line of the plan's EOB marked correct, overcharged,
  undercharged or unverifiable, with the amount at stake and the cause
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from golden.config import rules
from golden.money import pct, usd


class Kind(str, Enum):
    """Kinds of charge the rules treat differently."""

    ROOM = "room"                    # room and board
    ICU = "icu"
    ER = "er"                        # emergency room facility charge
    PROFESSIONAL = "professional"    # surgeon, physician, hospitalist, assistant surgeon
    ANESTHESIA = "anesthesia"
    FACILITY = "facility"            # operating room, procedure room, outpatient facility fee
    IMAGING = "imaging"
    LAB = "lab"                      # laboratory and pathology
    PHARMACY = "pharmacy"            # drugs given in hospital
    SUPPLIES = "supplies"
    IMPLANT = "implant"
    THERAPY = "therapy"              # respiratory, physical therapy
    DME = "dme"                      # durable medical equipment (braces, crutches)
    RX = "rx"                        # an outpatient prescription fill
    COMFORT = "comfort"              # personal comfort items the EOC excludes (television, guest meals, toiletries)
    OTHER = "other"


PROFESSIONAL_KINDS = {Kind.PROFESSIONAL, Kind.ANESTHESIA}
TOLERANCE = 1  # cent


@dataclass
class Line:
    id: str
    date: date
    description: str
    kind: Kind
    billed: int                       # cents, as billed
    network: str = "in"               # the provider's network status: "in" | "out"
    provider: str = ""
    code: str | None = None           # CPT / HCPCS / revenue code, as printed
    by_professional: bool | None = None   # billed by an individual professional (AB 72); default from the kind
    preventive: bool = False          # a preventive service (screening code with a screening diagnosis)
    insulin: bool = False
    days_supply: int | None = None    # for prescription fills
    rx_tier: str | None = None        # "generic" | "brand"
    note: str | None = None

    @property
    def professional(self) -> bool:
        return self.by_professional if self.by_professional is not None else self.kind in PROFESSIONAL_KINDS


@dataclass
class Encounter:
    emergency: bool = False
    admitted: bool = False
    facility_network: str = "in"
    consent_to_out_of_network: bool = False   # a signed AB 72 consent form, given in advance


@dataclass
class Plan:
    """The rules of one plan. Values come from its Evidence of Coverage (golden/eoc.py)."""

    name: str
    regulator: str                    # "DMHC" (health care service plans) | "CDI" (health insurance policies)
    market: str                       # "individual" | "small_group" | "large_group"
    deductible: int
    oop_max: int
    coinsurance_pct: float
    er_copay: int = 0
    er_copay_waived_if_admitted: bool = True
    out_of_network_covered: bool = False
    oon_deductible: int = 0
    oon_coinsurance_pct: float = 0.0
    oon_oop_max: int | None = None
    rx_copays: dict[str, dict[int, int]] = field(default_factory=dict)   # tier -> {30: cents, 90: cents}
    quotes: dict[str, str] = field(default_factory=dict)                  # rule -> sentence quoted from the EOC


@dataclass
class Accumulators:
    """What the family had already paid this plan year, before this claim (the EOB prints it)."""

    deductible_met: int = 0
    oop_met: int = 0
    oon_deductible_met: int = 0
    oon_oop_met: int = 0


@dataclass
class Expected:
    line_id: str
    description: str
    kind: Kind
    billed: int
    allowed: int | None
    tier: str                         # "in" | "out" | "not_covered"
    tier_reason: str | None           # "emergency" | "surprise_bill" | None
    deductible: int | None
    copay: int | None
    coinsurance: int | None
    not_covered: int | None
    patient: int | None               # what the family owes on this line under the plan
    plan_pays: int | None
    provider_may_collect: int | None  # the most the provider may collect from the family
    oop_capped: bool = False
    reasons: list[str] = field(default_factory=list)
    clauses: list[str] = field(default_factory=list)


def insulin_cap_applies(plan: Plan, on: date) -> bool:
    starts = rules()["law"]["insulin_cap"]["starts"]
    start = starts.get(plan.market)
    return start is not None and on >= (start if isinstance(start, date) else date.fromisoformat(str(start)))


def _tier(line: Line, enc: Encounter) -> tuple[str, str | None]:
    if line.network == "in":
        return "in", None
    if enc.emergency:
        return "in", "emergency"
    if enc.facility_network == "in" and line.professional and not enc.consent_to_out_of_network:
        return "in", "surprise_bill"
    return "out", None


def _rx_copay(line: Line, plan: Plan) -> int:
    table = plan.rx_copays.get(line.rx_tier or "brand") or {}
    days = line.days_supply or 30
    if days > 30 and 90 in table:
        return table[90]
    return table.get(30, 0) * max(1, math.ceil(days / 30))


def expected_shares(lines: list[Line], allowed: dict[str, int | None], plan: Plan, enc: Encounter,
                    before: Accumulators | None = None) -> list[Expected]:
    """Each line's share under the plan, in the order given (the order the plan processed them)."""
    acc = Accumulators(**vars(before)) if before else Accumulators()
    law = rules()["law"]
    out: list[Expected] = []
    er_copay_taken = False
    for line in lines:
        tier, why = _tier(line, enc)
        a = allowed.get(line.id)
        reasons: list[str] = []
        clauses: list[str] = []
        if line.note:
            reasons.append(line.note)

        if line.kind == Kind.COMFORT:
            reasons.append("A personal comfort item: the plan does not cover it")
            clauses.append(plan.quotes.get("exclusions", "the plan's exclusions"))
            out.append(Expected(line.id, line.description, line.kind, line.billed, 0, "not_covered", None,
                                0, 0, 0, line.billed, line.billed, 0, line.billed, False, reasons, clauses))
            continue

        if tier == "out" and not plan.out_of_network_covered:
            reasons.append("Out-of-network, not emergency care, and the plan covers no out-of-network care")
            clauses.append(plan.quotes.get("out_of_network", "the plan's out-of-network rule"))
            out.append(Expected(line.id, line.description, line.kind, line.billed, 0, "not_covered", None,
                                0, 0, 0, line.billed, line.billed, 0, line.billed, False, reasons, clauses))
            continue

        if a is None:
            reasons.append("The EOB does not show an allowed amount for this line, so the share cannot be worked out")
            out.append(Expected(line.id, line.description, line.kind, line.billed, None, tier, why,
                                None, None, None, None, None, None, None, False, reasons, clauses))
            continue

        if why == "emergency":
            reasons.append("Out-of-network provider, but this was emergency care: in-network cost sharing applies, "
                           "and the provider may not bill you for the rest")
            clauses.append(law["surprise_bill_emergency"])
        elif why == "surprise_bill":
            reasons.append("Out-of-network professional at an in-network facility, with no signed consent: in-network "
                           "cost sharing applies, and the provider may not bill you for the rest")
            clauses.append(law["surprise_bill_nonemergency"])

        ded = copay = coins = 0
        if tier == "in":
            if line.preventive:
                reasons.append("Preventive care from an in-network provider: no cost sharing")
                clauses.append(plan.quotes.get("preventive") or law["preventive"])
            elif line.kind == Kind.RX:
                copay = _rx_copay(line, plan)
                clauses.append(plan.quotes.get(f"rx_{line.rx_tier or 'brand'}", "the plan's prescription copays"))
                if line.insulin and insulin_cap_applies(plan, line.date):
                    cap = law["insulin_cap"]["cents_per_30_days"] * max(1, math.ceil((line.days_supply or 30) / 30))
                    if copay > cap:
                        reasons.append(f"Insulin: the plan's copay would be {usd(copay)}, but the law caps it at "
                                       f"{usd(cap)} for a {line.days_supply or 30}-day supply")
                        clauses.append(law["insulin_cap"]["source"])
                        copay = cap
                copay = min(copay, a)
                reasons.append(f"Prescription copay {usd(copay)}")
            elif (line.kind == Kind.ER and plan.er_copay and not er_copay_taken
                  and not (enc.admitted and plan.er_copay_waived_if_admitted)):
                copay = min(plan.er_copay, a)
                er_copay_taken = True
                reasons.append(f"Emergency room copay {usd(copay)}")
                clauses.append(plan.quotes.get("er_copay", "the plan's emergency room copay"))
            else:
                if line.kind == Kind.ER and plan.er_copay and enc.admitted and plan.er_copay_waived_if_admitted:
                    reasons.append("No emergency room copay: it is waived when you are admitted")
                    clauses.append(plan.quotes.get("er_copay", "the plan's emergency room copay"))
                ded = min(a, max(0, plan.deductible - acc.deductible_met))
                coins = pct(a - ded, plan.coinsurance_pct)
                bits = []
                if ded:
                    bits.append(f"{usd(ded)} to the deductible")
                if a - ded:
                    bits.append(f"{plan.coinsurance_pct:g}% coinsurance on {usd(a - ded)} = {usd(coins)}")
                reasons.append("In-network: " + ", then ".join(bits) if bits else "In-network")
                clauses += [plan.quotes.get("deductible", "the plan's deductible"),
                            plan.quotes.get("coinsurance", "the plan's coinsurance")]
            capped = False
            room = max(0, plan.oop_max - acc.oop_met)
            if ded + copay + coins > room:
                capped = True
                ded = min(ded, room)
                copay = min(copay, room - ded)
                coins = min(coins, room - ded - copay)
                reasons.append(f"Out-of-pocket maximum: only {usd(room)} of the {usd(plan.oop_max)} maximum was left "
                               f"this year, so you owe {usd(ded + copay + coins)}")
                clauses.append(plan.quotes.get("oop_max", "the plan's out-of-pocket maximum"))
            acc.deductible_met += ded
            acc.oop_met += ded + copay + coins
            patient = ded + copay + coins
            out.append(Expected(line.id, line.description, line.kind, line.billed, a, tier, why, ded, copay, coins, 0,
                                patient, a - patient, patient, capped, reasons, clauses))
            continue

        # out-of-network, and the plan covers it (a PPO)
        ded = min(a, max(0, plan.oon_deductible - acc.oon_deductible_met))
        coins = pct(a - ded, plan.oon_coinsurance_pct)
        capped = False
        if plan.oon_oop_max is not None and ded + coins > max(0, plan.oon_oop_max - acc.oon_oop_met):
            room = max(0, plan.oon_oop_max - acc.oon_oop_met)
            ded, coins, capped = min(ded, room), min(coins, room - min(ded, room)), True
        acc.oon_deductible_met += ded
        acc.oon_oop_met += ded + coins
        patient = ded + coins
        reasons.append(f"Out-of-network: {usd(ded)} to the out-of-network deductible, {plan.oon_coinsurance_pct:g}% coinsurance "
                       f"{usd(coins)}; the provider may also bill the difference between its charge and the allowed amount")
        clauses.append(plan.quotes.get("out_of_network", "the plan's out-of-network rule"))
        out.append(Expected(line.id, line.description, line.kind, line.billed, a, "out", None, ded, 0, coins, 0,
                            patient, a - patient, line.billed - (a - patient), capped, reasons, clauses))
    return out


# --- audit ----------------------------------------------------------------------------------------------


class Verdict(str, Enum):
    CORRECT = "correct"
    OVERCHARGED = "overcharged"       # the EOB puts more on the family than the plan allows
    UNDERCHARGED = "undercharged"     # the EOB puts less on the family than the plan allows (we say so honestly)
    UNVERIFIABLE = "unverifiable"     # the documents do not show enough: ask


@dataclass
class EobLine:
    """One line of the plan's Explanation of Benefits, as printed."""

    line_id: str
    allowed: int | None
    network: str = "in"               # how the plan processed it: "in" | "out"
    deductible: int = 0
    copay: int = 0
    coinsurance: int = 0
    not_covered: int = 0
    plan_paid: int | None = None
    patient: int | None = None        # "your share" / "you may owe"
    remark: str = ""


@dataclass
class LineAudit:
    line_id: str
    description: str
    billed: int
    expected: Expected
    eob: EobLine | None
    verdict: Verdict
    at_stake: int                     # cents the EOB charged the family above the plan's rules on this line
    cause: str | None
    reasons: list[str]
    clauses: list[str]


@dataclass
class Audit:
    lines: list[LineAudit]
    expected_patient: int
    eob_patient: int
    overcharged: int                  # what the family can ask back: the EOB's total share less the plan's
    surprise_bills: list[dict]
    questions: list[str]
    causes: list[str]


CAUSES = {
    "er_copay_admitted": "an emergency room copay was charged although you were admitted, and the plan waives it then",
    "emergency_out_of_network": "out-of-network emergency care was charged at out-of-network rates; the law gives in-network rates",
    "surprise_bill": "an out-of-network doctor at an in-network facility was charged at out-of-network rates; the law gives in-network rates",
    "preventive": "a preventive service was charged cost sharing; it must be free from an in-network provider",
    "insulin_cap": "insulin was charged more than the $35-a-month cap",
    "oop_max": "cost sharing was charged after you had reached your out-of-pocket maximum",
    "deductible": "more deductible was taken than was left for the year",
    "knock_on": "a knock-on effect: the error above used up the deductible in the wrong place",
    "other": "the EOB's share does not follow the plan's rules",
}


def _cause(line: Line, e: Expected, b: EobLine, plan: Plan, enc: Encounter) -> str | None:
    if line.kind == Kind.ER and enc.admitted and plan.er_copay_waived_if_admitted and b.copay > 0:
        return "er_copay_admitted"
    if e.tier_reason and b.network == "out":
        return "emergency_out_of_network" if e.tier_reason == "emergency" else "surprise_bill"
    if line.preventive and e.patient == 0:
        return "preventive"
    if line.insulin and b.copay > (e.copay or 0):
        return "insulin_cap"
    if e.oop_capped:
        return "oop_max"
    return None


def audit(lines: list[Line], eob: dict[str, EobLine], plan: Plan, enc: Encounter,
          before: Accumulators | None = None) -> Audit:
    """Compare the EOB's share on each line with the plan's. Lines are processed in the EOB's order."""
    exp = expected_shares(lines, {k: v.allowed for k, v in eob.items()}, plan, enc, before)
    by_id = {l.id: l for l in lines}
    out: list[LineAudit] = []
    questions: list[str] = []
    for e in exp:
        line, b = by_id[e.line_id], eob.get(e.line_id)
        if b is None or b.patient is None or e.patient is None:
            v, stake = Verdict.UNVERIFIABLE, 0
            questions.append(f"The EOB does not show your share for '{e.description}'")
        elif b.patient > e.patient + TOLERANCE:
            v, stake = Verdict.OVERCHARGED, b.patient - e.patient
        elif b.patient + TOLERANCE < e.patient:
            v, stake = Verdict.UNDERCHARGED, 0
        else:
            v, stake = Verdict.CORRECT, 0
        if b is not None and b.patient is not None and e.tier != "not_covered":
            parts = b.deductible + b.copay + b.coinsurance + b.not_covered
            if abs(parts - b.patient) > TOLERANCE:
                questions.append(f"On '{e.description}' the EOB's deductible, copay and coinsurance add up to {usd(parts)}, "
                                 f"but it shows your share as {usd(b.patient)}")
            cost = b.deductible + b.copay + b.coinsurance
            if b.allowed is not None and b.plan_paid is not None and abs(max(0, b.allowed - cost - b.not_covered) - b.plan_paid) > TOLERANCE:
                questions.append(f"On '{e.description}' the plan paid {usd(b.plan_paid)} of an allowed {usd(b.allowed)}, "
                                 f"which does not match the cost sharing it shows")
        cause = _cause(line, e, b, plan, enc) if v == Verdict.OVERCHARGED else None
        out.append(LineAudit(e.line_id, e.description, e.billed, e, b, v, stake, cause, e.reasons, e.clauses))

    specific = {l.cause for l in out if l.cause}
    for l in out:
        if l.verdict == Verdict.OVERCHARGED and l.cause is None:
            b, e = l.eob, l.expected
            if specific:
                l.cause = "knock_on"
            elif b and e.deductible is not None and b.deductible > e.deductible:
                l.cause = "deductible"
            else:
                l.cause = "other"
    known = [l for l in out if l.eob and l.eob.patient is not None and l.expected.patient is not None]
    eob_total = sum(l.eob.patient for l in known)
    exp_total = sum(l.expected.patient for l in known)
    surprise = [{"line_id": l.line_id, "date": by_id[l.line_id].date.isoformat(), "provider": by_id[l.line_id].provider,
                 "description": l.description,
                 "billed": l.billed, "may_collect": l.expected.patient, "not_owed": l.billed - l.expected.patient,
                 "why": l.expected.tier_reason,
                 "law": rules()["law"]["surprise_bill_emergency" if l.expected.tier_reason == "emergency" else "surprise_bill_nonemergency"]}
                for l in out if l.expected.tier_reason and l.expected.patient is not None]
    causes = []
    for l in out:
        if l.cause and l.cause not in causes:
            causes.append(l.cause)
    return Audit(out, exp_total, eob_total, max(0, eob_total - exp_total), surprise, questions, causes)


def duplicates(lines: list[Line]) -> list[dict]:
    """Bill lines with the same code, date and amount: a question for the provider, not the plan."""
    seen: dict[tuple, list[Line]] = {}
    for l in lines:
        if l.code:
            seen.setdefault((l.code, l.date, l.billed), []).append(l)
    out = []
    for g in seen.values():
        if len(g) < 2:
            continue
        times = {2: "twice", 3: "three times"}.get(len(g), f"{len(g)} times")
        first = g[0]
        out.append({"description": first.description, "code": first.code, "date": first.date.isoformat(), "count": len(g),
                    "billed": first.billed, "line_ids": [l.id for l in g],
                    "text": f"'{first.description}' ({first.code}) is billed {times} on {first.date:%B} {first.date.day}, at "
                            f"{usd(first.billed)} each. Ask the hospital whether it was done {times}.",
                    "letter": f"'{first.description}' ({first.code}) is billed {times} on {first.date:%B} {first.date.day}, at "
                              f"{usd(first.billed)} each. Please confirm whether it was done {times}. If it was not, please "
                              f"remove the extra charge and send a corrected claim to my plan."})
    return out


def oop_above_ceiling(plan: Plan) -> str | None:
    ceiling = rules()["law"]["oop_ceiling_2026_cents"]["self_only"]
    if plan.oop_max > ceiling:
        return (f"The plan's out-of-pocket maximum of {usd(plan.oop_max)} is above the 2026 federal limit of {usd(ceiling)} "
                f"for one person. Ask the plan to confirm it.")
    return None
