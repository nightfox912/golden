"""What kind of charge is a bill line? Its billing code first, then keywords, then the SIE reranker.

US bills carry codes that already say most of it: a hospital revenue code (0120 room and board, 0450 emergency
room, 0994 television), a CPT code (00100-01999 anesthesia, 70010-79999 imaging, 80047-89398 lab), a HCPCS code
(L-codes are braces), or a drug's NDC. Code ranges decide when they can, so the result is explainable. A line with
no usable code goes to keywords, and only then to Qwen3-Reranker against one plain-English definition per kind.

Preventive care is decided here too: a screening diagnosis (Z12.11 for a screening colonoscopy) makes the
colonoscopy, the polyp removal, its anesthesia and the pathology exam of the polyp part of the screening.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from golden import sie
from golden.config import rules as _rules
from golden.rules import Kind


@dataclass
class KindChoice:
    kind: Kind
    how: str           # "revenue code" | "CPT" | "HCPCS" | "NDC" | "keyword" | "reranker"
    score: float | None = None


REVENUE = [((100, 199), Kind.ROOM), ((200, 219), Kind.ICU), ((250, 259), Kind.PHARMACY), ((270, 277), Kind.SUPPLIES),
           ((278, 278), Kind.IMPLANT), ((279, 279), Kind.SUPPLIES), ((300, 319), Kind.LAB), ((320, 359), Kind.IMAGING),
           ((360, 369), Kind.FACILITY), ((400, 409), Kind.IMAGING), ((410, 449), Kind.THERAPY), ((450, 459), Kind.ER),
           ((490, 499), Kind.FACILITY), ((610, 619), Kind.IMAGING), ((710, 719), Kind.FACILITY), ((750, 759), Kind.FACILITY),
           ((960, 989), Kind.PROFESSIONAL), ((990, 999), Kind.COMFORT)]
CPT = [((100, 1999), Kind.ANESTHESIA), ((10004, 69990), Kind.PROFESSIONAL), ((70010, 79999), Kind.IMAGING),
       ((80047, 89398), Kind.LAB), ((90281, 99199), Kind.OTHER), ((99202, 99499), Kind.PROFESSIONAL)]

KEYWORDS: list[tuple[Kind, re.Pattern[str]]] = [
    (Kind.COMFORT, re.compile(r"\b(television|tv|telephone|guest (?:meal|tray)|admission kit|toiletr|personal (?:care|hygiene) kit|cafeteria)\b", re.I)),
    (Kind.ICU, re.compile(r"\b(icu|intensive care|critical care)\b", re.I)),
    (Kind.ROOM, re.compile(r"\b(room and board|room & board|semi-?private|private room|bed charge)\b", re.I)),
    (Kind.ER, re.compile(r"\b(emergency (?:room|department)|\ber visit)\b", re.I)),
    (Kind.ANESTHESIA, re.compile(r"\banesthe", re.I)),
    (Kind.FACILITY, re.compile(r"\b(facility fee|operating room|surgery center|recovery room|procedure room)\b", re.I)),
    (Kind.PROFESSIONAL, re.compile(r"\b(surgeon|physician|hospitalist|consult|office visit|md\b|dr\.)", re.I)),
    (Kind.IMAGING, re.compile(r"\b(x-?ray|ct |mri|ultrasound|radiology|imaging|mammo)", re.I)),
    (Kind.LAB, re.compile(r"\b(lab|laboratory|blood count|cbc|panel|pathology|culture)\b", re.I)),
    (Kind.PHARMACY, re.compile(r"\b(pharmacy|drugs?|iv antibiotic|injection)\b", re.I)),
    (Kind.SUPPLIES, re.compile(r"\b(supplies|supply|sterile)\b", re.I)),
    (Kind.IMPLANT, re.compile(r"\b(implant|stent|prosthe)", re.I)),
    (Kind.THERAPY, re.compile(r"\b(therapy|respiratory)\b", re.I)),
    (Kind.DME, re.compile(r"\b(brace|crutch|walker|wheelchair)\b", re.I)),
]

DEFINITIONS: dict[Kind, str] = {
    Kind.ROOM: "hospital room and board", Kind.ICU: "intensive care unit charges", Kind.ER: "emergency room facility charge",
    Kind.PROFESSIONAL: "a doctor's or surgeon's professional fee", Kind.ANESTHESIA: "anesthesia services",
    Kind.FACILITY: "operating room, procedure room or outpatient facility fee", Kind.IMAGING: "x-ray, CT, MRI or other imaging",
    Kind.LAB: "laboratory tests or pathology", Kind.PHARMACY: "drugs given in hospital", Kind.SUPPLIES: "medical supplies",
    Kind.IMPLANT: "an implant or device placed in the body", Kind.THERAPY: "respiratory or physical therapy",
    Kind.DME: "durable medical equipment such as a brace or crutches", Kind.RX: "a prescription filled at a pharmacy",
    Kind.COMFORT: "a personal comfort item such as television, telephone or guest meals", Kind.OTHER: "another hospital charge",
}

SCREENING_DX = re.compile(r"\bZ12\.1[12]\b|\bZ80\.0\b|\bZ12\.31\b|\bZ00\.0[01]\b|\bscreening\b", re.I)
SCREENING_CODES = re.compile(r"^(4537[89]|453[89]\d|G010[45]|G0121|0081[123]|88305|77067|G0202)$")


def by_code(code: str | None, description: str = "") -> KindChoice | None:
    c = (code or "").strip().upper()
    if c.startswith("NDC") or re.fullmatch(r"\d{4,5}-\d{3,4}-\d{1,2}", c):
        return KindChoice(Kind.RX, "NDC")
    if re.fullmatch(r"0\d{3}", c):
        n = int(c)
        for (lo, hi), k in REVENUE:
            if lo <= n <= hi:
                return KindChoice(k, "revenue code")
    if re.fullmatch(r"\d{5}", c):
        n = int(c)
        for (lo, hi), k in CPT:
            if lo <= n <= hi:
                if k == Kind.PROFESSIONAL and n <= 69990 and re.search(r"\b(facility|outpatient surgery|hospital)\b", description, re.I):
                    return KindChoice(Kind.FACILITY, "CPT")   # the facility's claim for a surgical code
                return KindChoice(k, "CPT")
    if re.fullmatch(r"[A-V]\d{4}", c):
        if c[0] in "LEK":
            return KindChoice(Kind.DME, "HCPCS")
        if c[0] == "J":
            return KindChoice(Kind.PHARMACY, "HCPCS")
    return None


def classify(description: str, code: str | None = None) -> KindChoice:
    k = by_code(code, description)
    if k:
        return k
    for kind, pat in KEYWORDS:
        if pat.search(description):
            return KindChoice(kind, "keyword")
    if not sie.live():
        return KindChoice(Kind.OTHER, "no code or keyword")
    from sie_sdk.types import Item
    kinds = list(DEFINITIONS)
    r = sie.call("score", _rules()["models"]["rerank"], Item(text=description), [Item(text=DEFINITIONS[k]) for k in kinds],
                 instruction="Which kind of medical charge is this line from a US hospital bill or Explanation of Benefits?")
    top = max(r["scores"], key=lambda s: s["score"])
    return KindChoice(kinds[int(top["item_id"].split("-")[1])], "reranker", round(float(top["score"]), 4))


def preventive(code: str | None, diagnosis: str) -> bool:
    """A screening code billed with a screening diagnosis."""
    return bool(SCREENING_DX.search(diagnosis or "") and SCREENING_CODES.match((code or "").strip().upper()))


def insulin(description: str) -> bool:
    return bool(re.search(r"\binsulin\b|glargine|lispro|aspart|detemir|degludec", description, re.I))


def days_supply(description: str) -> int | None:
    m = re.search(r"(\d{1,3})-day supply", description, re.I)
    return int(m.group(1)) if m else None
