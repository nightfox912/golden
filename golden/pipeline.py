"""The workflow for one claim: read everything, audit every line of the EOB, draft what to send.

Steps (SIE model in brackets; everything else is plain Python):
 1. read      the EOB and the plan's Evidence of Coverage [docling], bill photos [GLM-OCR, LightOnOCR as fallback]
                                                                                     (golden/read.py, golden/documents.py)
 2. parse     tables -> EOB lines, bill lines, the year-to-date totals the EOB prints
 3. classify  each line by its code, then by keywords, then [bge-m3 + Qwen3-Reranker]  (golden/classify.py)
 4. plan      deductible, coinsurance, copays and out-of-pocket maximum, read from the EOC itself (golden/eoc.py)
 5. audit     every line: correct / overcharged / undercharged / unverifiable           (golden/rules.py)
 6. hospital  duplicate charges, and the Hospital Fair Pricing Act                      (golden/fair_pricing.py)
 7. draft     the explanation in the family's language [Hy-MT2 + Qwen3Guard], and the letters (golden/drafts.py)
Outputs go to runs/<timestamp>/<case>/ and every message and letter waits for approval.

Two ways in: run_typed() takes a case.json whose documents are already typed (the demo cases; no key needed), and
run_documents() reads the case's documents with SIE. Both end in assess(), which is the same code.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from golden import drafts, fair_pricing, sie
from golden.config import ROOT, rules
from golden.eoc import EocFacts, read_eoc, verify_quote
from golden.messages import compose
from golden.money import usd
from golden.rules import (Accumulators, EobLine, Encounter, Kind, Line, Verdict, audit, duplicates,
                          oop_above_ceiling)

EOCS = ROOT / "data" / "reference" / "eocs"
TODAY = date(2026, 12, 13)


def jsonable(x: Any) -> Any:
    if isinstance(x, Enum):
        return x.value
    if isinstance(x, date):
        return x.isoformat()
    if is_dataclass(x):
        return {k: jsonable(v) for k, v in asdict(x).items()}
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [jsonable(v) for v in x]
    return x


@dataclass
class Claim:
    case_id: str
    family: dict
    patient: str
    member_id: str | None
    facility: dict
    eoc_text: str
    facts: EocFacts
    encounter: Encounter
    encounter_info: dict
    lines: list[Line]
    eob_lines: dict[str, EobLine]
    eob_info: dict
    before: Accumulators
    grievance: dict = field(default_factory=dict)
    reading: dict = field(default_factory=dict)          # how the documents were read (document mode)
    family_questions: list[str] = field(default_factory=list)
    inputs_dir: str | None = None


# --- typed cases -----------------------------------------------------------------------------------------


def claim_from_typed(c: dict, case_dir: Path | None = None) -> Claim:
    eoc_text = (EOCS / c["plan"]["eoc"]).read_text()
    facts = read_eoc(eoc_text)
    e = c["encounter"]
    enc = Encounter(emergency=e["emergency"], admitted=e["admitted"], facility_network=c["facility"]["network"],
                    consent_to_out_of_network=bool(e.get("consent_to_out_of_network")))
    lines = [Line(b["id"], date.fromisoformat(b["date"]), b["description"], Kind(b["kind"]), b["billed"],
                  network=b.get("network", "in"), provider=b.get("provider") or "", code=b.get("code"),
                  preventive=bool(b.get("preventive")), insulin=bool(b.get("insulin")), days_supply=b.get("days_supply"),
                  rx_tier=b.get("rx_tier")) for b in c["bill"]]
    order = [x["line_id"] for x in c["eob"]["lines"]]
    lines.sort(key=lambda l: order.index(l.id) if l.id in order else len(order))
    eob = {x["line_id"]: EobLine(**x) for x in c["eob"]["lines"]}
    return Claim(c["id"], c["family"], c["patient"]["name"], c["plan"].get("member_id"), c["facility"], eoc_text, facts,
                 enc, e, lines, eob, {k: v for k, v in c["eob"].items() if k != "lines"},
                 Accumulators(**c["eob"].get("before", {})), grievance=c.get("grievance") or {},
                 inputs_dir=_rel(case_dir / "inputs") if case_dir else None)


def _rel(p: Path) -> str:
    """A path relative to the project, so no run records where it was made."""
    p = Path(p).resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name


def run_typed(c: dict | Path, today: date = TODAY) -> dict:
    case_dir = None
    if isinstance(c, Path):
        case_dir, c = c, json.loads((c / "case.json").read_text())
    return assess(claim_from_typed(c, case_dir), today)


def run_documents(case_dir: Path, today: date = TODAY) -> dict:
    """Read the case's own documents with SIE (needs SIE_API_KEY), then the same assessment as a typed case."""
    from golden.documents import NeedsBetterPhoto, claim_from_documents
    try:
        claim = claim_from_documents(case_dir)
    except NeedsBetterPhoto as e:
        return ask_for_photo(case_dir, e.name, e.route, today)
    return assess(claim, today)


def ask_for_photo(case_dir: Path, name: str, route: dict, today: date) -> dict:
    """A bill whose rows do not add up to its own total, even after a second model, is not read reliably: ask."""
    known = json.loads((case_dir / "case.json").read_text()) if (case_dir / "case.json").exists() else {}
    lang = (known.get("family") or {}).get("language", "en")
    if route.get("total") is None:
        why = "the bill's total could not be read"
    else:
        why = f"the rows read add up to {usd(route.get('rows_sum') or 0)}, but the bill's total says {usd(route['total'])}"
    english = ("I could not read the bill clearly enough to check it, so I have not worked out any amount yet. Please send another "
               "photo of the whole page, flat, in good light, without a shadow across it.")
    return {"case_id": case_dir.name, "today": today.isoformat(), "status": "needs_clearer_photo",
            "unreadable": {"file": name, "why": why, "route": route}, "audit": None,
            "messages": jsonable([compose("family", english, lang)]), "drafts": {},
            "approval": {"status": "waiting_for_family", "items": ["message_1"], "held": []},
            "sie": sie.LEDGER.summary()}


# --- assessment ------------------------------------------------------------------------------------------


def _by_cause(lines: list[dict], cause: str) -> tuple[int, int]:
    rows = [l for l in lines if l["cause"] == cause]
    return sum(l["eob_patient"] or 0 for l in rows), sum(l["expected_patient"] or 0 for l in rows)


def family_message(r: dict) -> str:
    a, plan = r["audit"], r["plan"]
    if a["overcharged"] == 0:
        if a["questions"]:
            return (f"Your plan's Explanation of Benefits puts {usd(a['eob_patient'])} on you. I could not check every line, because "
                    f"the EOB does not show some of them clearly. I have drafted a question to the plan.")
        return (f"Your plan's Explanation of Benefits puts {usd(a['eob_patient'])} on you, and that follows your plan's rules. "
                f"There is nothing to ask the plan for.")
    parts = [f"Your plan's Explanation of Benefits says you owe {usd(a['eob_patient'])}. Under your plan and California law, "
             f"you owe {usd(a['expected_patient'])}, so you can ask for {usd(a['overcharged'])} back."]
    lines = a["lines"]
    for cause in a["causes"]:
        eob, exp = _by_cause(lines, cause)
        if cause == "er_copay_admitted":
            parts.append(f"The plan charged a {usd(plan['er_copay'])} emergency room copay, but your plan waives it when you are "
                         f"admitted to the hospital, as you were. That also put your deductible on the wrong line.")
        elif cause == "emergency_out_of_network":
            parts.append(f"The anesthesiologist was not in your plan's network, but this was an emergency, so the law says you pay "
                         f"the in-network share: {usd(exp)}, not {usd(eob)}.")
        elif cause == "surprise_bill":
            parts.append(f"The anesthesiologist was not in your plan's network, but your surgery was at an in-network center and you "
                         f"did not sign a consent form, so California law says you pay the in-network share: {usd(exp)}, not {usd(eob)}.")
        elif cause == "preventive":
            parts.append("Your colonoscopy was a preventive screening. Removing a polyp during it does not change that, so you should "
                         "pay nothing for it.")
        elif cause == "insulin_cap":
            parts.append(f"California caps insulin at $35.00 for a 30-day supply for your plan this year. The pharmacy charged "
                         f"you {usd(eob)} for your insulin; the cap makes it {usd(exp)}.")
        elif cause == "oop_max":
            room = max(0, plan["oop_max"] - r["eob"]["before"]["oop_met"])
            parts.append(f"Before this stay you had already paid {usd(r['eob']['before']['oop_met'])} of your "
                         f"{usd(plan['oop_max'])} yearly out-of-pocket maximum, so only {usd(room)} was left to pay.")
    for s in a["surprise_bills"]:
        parts.append(f"{drafts.short_name(s['provider'])} billed you {usd(s['billed'])}. The law lets them collect only "
                     f"{usd(s['may_collect'])} from you. Please do not pay the rest.")
    parts.append(f"I have prepared a letter to the plan for you to check. Please file it by {drafts._d(r['deadlines']['grievance_by'])}. "
                 f"Nothing is sent until you approve it.")
    return " ".join(parts)


def hospital_message(r: dict) -> str | None:
    fp, dups = r.get("fair_pricing"), r["questions"]["for_hospital"]
    parts = []
    if dups:
        parts.append("The hospital bill lists the same charge more than once on the same day. I have drafted a question to the hospital.")
    if fp and fp["eligible"]:
        parts.append(f"You may also qualify for {drafts.short_name(r['facility']['name'])}'s financial help program, because "
                     f"your share of its bill is more than 10% of your household income. I have drafted the request. The hospital "
                     f"may not send your bill to collections for at least {fp['collections_wait_days']} days.")
    return " ".join(parts) or None


def assess(claim: Claim, today: date = TODAY) -> dict:
    t0 = time.time()
    plan = claim.facts.plan
    a = audit(claim.lines, claim.eob_lines, plan, claim.encounter, claim.before)
    line_by_id = {l.id: l for l in claim.lines}
    lines = []
    for la in a.lines:
        l = line_by_id[la.line_id]
        e, b = la.expected, la.eob
        lines.append({"line_id": la.line_id, "date": l.date.isoformat(), "code": l.code or "", "description": l.description,
                      "kind": l.kind.value, "provider": l.provider, "network": l.network, "billed": la.billed,
                      "allowed": b.allowed if b else None, "tier": e.tier, "tier_reason": e.tier_reason,
                      "eob_patient": b.patient if b else None, "expected_patient": e.patient,
                      "eob": jsonable(b) if b else None,
                      "expected": {"deductible": e.deductible, "copay": e.copay, "coinsurance": e.coinsurance,
                                   "not_covered": e.not_covered, "plan_pays": e.plan_pays},
                      "verdict": la.verdict.value, "at_stake": la.at_stake, "cause": la.cause,
                      "reasons": la.reasons, "clauses": la.clauses})
    quotes_ok = all(verify_quote(q, claim.eoc_text) for q in plan.quotes.values())

    dups = duplicates(claim.lines)
    for_hospital = [x["text"] for x in dups]
    fp = None
    hh = claim.family.get("household")
    if hh:
        facility_share = sum(la.expected.patient or 0 for la in a.lines if not line_by_id[la.line_id].provider)
        fp = fair_pricing.check(hh["size"], hh["income"], facility_share, insured=True)
    for_plan = list(a.questions)
    note = oop_above_ceiling(plan)
    if note:
        for_plan.append(note)

    eob_date = date.fromisoformat(claim.eob_info["date"]) if claim.eob_info.get("date") else today
    esc = rules()["escalation"]
    sent = claim.grievance.get("sent_to_plan")
    deadlines = {"grievance_by": (eob_date + timedelta(days=esc["grievance_window_days"])).isoformat(),
                 "complaint_from": ((date.fromisoformat(sent) + timedelta(days=esc["plan_grievance_wait_days"])).isoformat()
                                    if sent else None)}

    r: dict[str, Any] = {
        "case_id": claim.case_id,
        "today": today.isoformat(),
        "inputs_dir": claim.inputs_dir,
        "case": {"patient": claim.patient, "member_id": claim.member_id, "family": claim.family},
        "facility": claim.facility,
        "encounter": {**claim.encounter_info, **jsonable(claim.encounter)},
        "plan": {"name": plan.name, "regulator": plan.regulator, "market": plan.market, "deductible": plan.deductible,
                 "oop_max": plan.oop_max, "coinsurance_pct": plan.coinsurance_pct, "er_copay": plan.er_copay,
                 "er_copay_waived_if_admitted": plan.er_copay_waived_if_admitted,
                 "out_of_network_covered": plan.out_of_network_covered, "quotes": plan.quotes,
                 "quotes_verified_in_eoc": quotes_ok, "not_stated_in_eoc": claim.facts.missing},
        "eob": {**claim.eob_info, "before": jsonable(claim.before)},
        "reading": claim.reading,
        "audit": {"expected_patient": a.expected_patient, "eob_patient": a.eob_patient, "overcharged": a.overcharged,
                  "causes": a.causes, "surprise_bills": a.surprise_bills, "questions": a.questions, "lines": lines},
        "questions": {"for_plan": for_plan, "for_hospital": for_hospital, "for_family": claim.family_questions},
        "duplicates": dups,
        "fair_pricing": fp,
        "deadlines": deadlines,
        "grievance_status": claim.grievance,
    }

    lang = claim.family.get("language", "en")
    asked = "Please check my health insurance claim."
    msgs = [compose("family", family_message(r), lang, context=asked)]
    hm = hospital_message(r)
    if hm:
        msgs.append(compose("family", hm, lang, context=asked))
    r["messages"] = jsonable(msgs)

    d: dict[str, Any] = {"grievance": None, "complaint": None, "provider_letters": [], "hospital": drafts.hospital_letter(r)}
    if a.overcharged:
        d["grievance"] = drafts.grievance(r)
        d["complaint"] = drafts.complaint(r, today)
        d["provider_letters"] = [{"provider": s["provider"], "text": drafts.provider_letter(r, s)} for s in a.surprise_bills]
    r["drafts"] = d
    items = [f"message_{i + 1}" for i in range(len(msgs))]
    items += [k for k in ("grievance", "hospital") if d[k]] + [f"provider_letter_{i + 1}" for i in range(len(d["provider_letters"]))]
    r["approval"] = {"status": "waiting_for_family", "items": items,
                     "held": ["complaint"] if d["complaint"] else []}
    r["sie"] = sie.LEDGER.summary()
    r["seconds"] = round(time.time() - t0, 2)
    return r


def save(result: dict, out_root: Path | None = None) -> Path:
    out_root = out_root or ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    d = out_root / result["case_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    dr = result["drafts"]
    for name in ("grievance", "complaint", "hospital"):
        if dr.get(name):
            (d / f"{name}_draft.md").write_text(dr[name] + "\n")
    for i, p in enumerate(dr.get("provider_letters") or []):
        (d / f"provider_letter_{i + 1}.md").write_text(p["text"] + "\n")
    from golden import seal
    src = ROOT / result["inputs_dir"] if result.get("inputs_dir") else Path("")
    seal.seal(d, sorted(src.iterdir()) if src.is_dir() else [])
    return d
