"""Read a case's own documents into a Claim: the EOB, the plan's Evidence of Coverage, and bill photos.

A case folder holds, in inputs/:
  eob.pdf                   the plan's Explanation of Benefits (required)
  plan_eoc.pdf              the plan's Evidence of Coverage (required: every rule is read from it)
  hospital_bill_photo.jpg   the hospital's itemized statement, as a phone photo (optional)
  *_bill_photo.jpg          a doctor's or group's own bill, e.g. a surprise bill (optional)
and case.json may add what the family told their advisor (language, household size and income).

Parsing is plain Python on the text the SIE models return. A bill photo is trusted only when its rows add up to its
own total; otherwise a second OCR model reads it again, and if that fails too Golden asks for a clearer photo.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from golden import classify
from golden.eoc import read_eoc
from golden.money import to_cents
from golden.pipeline import Claim, _rel
from golden.read import Reading, is_landscape, read_any, read_photo
from golden.rules import Accumulators, EobLine, Encounter, Kind, Line
from golden.tables import find_columns, tables
from golden.config import rules

EOB_COLS = {"date": ("date of service", "service date", "date"), "code": ("code", "cpt", "procedure"),
            "service": ("service", "description"), "provider": ("provider",), "network": ("network",),
            "billed": ("billed", "charge"), "allowed": ("allowed", "plan allowance", "negotiated"),
            "deductible": ("deductible",), "copay": ("copay",), "coinsurance": ("coinsurance",),
            "not_covered": ("not covered", "non-covered"), "plan_paid": ("plan paid", "paid by plan", "plan pays"),
            "patient": ("your share", "you may owe", "you owe", "patient responsibility"), "remark": ("remark",)}
BILL_COLS = {"date": ("date",), "code": ("code", "cpt", "rev"), "description": ("description", "service", "item"),
             "amount": ("charges", "amount due", "amount", "total")}


class NeedsBetterPhoto(Exception):
    def __init__(self, name: str, route: dict):
        super().__init__(f"{name} could not be read reliably")
        self.name, self.route = name, route


def _date(s: str | None) -> date | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date()
    except ValueError:
        return None


def _field(md: str, label: str) -> str | None:
    m = re.search(rf"{label}\W*:?\**\s*([^\n|]+?)(?:\s{{2,}}|\s\|\s|\n|$|\s(?=[A-Z][a-z]+(?: [a-z]+)*:))", md, re.I)
    return m.group(1).strip(" *") if m else None


def parse_eob_header(md: str) -> dict:
    flat = re.sub(r"[ \t]+", " ", md)
    out = {"claim_no": _field(flat, r"Claim number"), "date": None, "member_id": _field(flat, r"Member ID"),
           "patient": _field(flat, r"Patient"), "type": _field(flat, r"Type of care"), "diagnosis": _field(flat, r"Diagnosis"),
           "facility": _field(flat, r"Facility")}
    d = _date(_field(flat, r"Statement date"))
    out["date"] = d.isoformat() if d else None
    m = re.search(r"Dates? of service\W*:?\s*(\d{1,2}/\d{1,2}/\d{4})(?:\s*(?:to|-)\s*(\d{1,2}/\d{1,2}/\d{4}))?", flat, re.I)
    if m:
        out["from"] = _date(m.group(1)).isoformat()
        out["to"] = (_date(m.group(2)) or _date(m.group(1))).isoformat()
    before = Accumulators()
    m = re.search(r"(?<!Out-of-network )Before this claim\W*deductible met \$?([\d,.]+) of \$?[\d,.]+;?\s*out-of-pocket maximum met \$?([\d,.]+)", flat, re.I)
    if m:
        before.deductible_met, before.oop_met = to_cents(m.group(1)), to_cents(m.group(2))
    m = re.search(r"Out-of-network before this claim\W*deductible met \$?([\d,.]+) of \$?[\d,.]+;?\s*out-of-pocket maximum met \$?([\d,.]+)", flat, re.I)
    if m:
        before.oon_deductible_met, before.oon_oop_met = to_cents(m.group(1)), to_cents(m.group(2))
    out["before"] = before
    out["before_found"] = bool(re.search(r"Before this claim", flat, re.I))
    return out


def parse_eob_lines(md: str) -> list[dict]:
    for t in tables(md):
        h = find_columns(t, EOB_COLS, ("service", "billed", "allowed", "patient"))
        if not h:
            continue
        i, cols = h
        cell = lambda r, k: r[cols[k]] if k in cols and len(r) > cols[k] else ""
        out = []
        for r in t[i + 1:]:
            desc = cell(r, "service")
            if not desc or re.match(r"^\W*total", desc, re.I) or re.match(r"^\W*total", cell(r, "date"), re.I):
                continue
            out.append({"date": _date(cell(r, "date")), "code": cell(r, "code") or None, "description": desc,
                        "provider": cell(r, "provider"), "network": "out" if re.search(r"out", cell(r, "network"), re.I) else "in",
                        **{k: to_cents(cell(r, k)) for k in ("billed", "allowed", "deductible", "copay", "coinsurance",
                                                             "not_covered", "plan_paid", "patient")},
                        "remark": cell(r, "remark")})
        return out
    raise ValueError("No EOB table with Service / Billed / Allowed / Your share columns")


def parse_bill(md: str) -> tuple[list[dict], int | None]:
    """Rows of an itemized bill and the bill's own total."""
    for t in tables(md):
        h = find_columns(t, BILL_COLS, ("description", "amount"))
        if not h:
            continue
        i, cols = h
        rows, total = [], None
        for r in t[i + 1:]:
            desc = r[cols["description"]] if len(r) > cols["description"] else ""
            amt = to_cents(r[cols["amount"]]) if len(r) > cols["amount"] else None
            label = " ".join(r).lower()
            if re.search(r"\btotal\b|amount due", label):
                total = amt if amt is not None else total
                continue
            if desc and amt is not None:
                rows.append({"date": _date(r[cols["date"]]) if "date" in cols and len(r) > cols["date"] else None,
                             "code": r[cols["code"]] if "code" in cols and len(r) > cols["code"] else None,
                             "description": desc, "amount": amt})
        if total is None:
            m = re.search(r"(?:total charges|amount due|total)\W+\$?([\d,]+\.\d{2})", md, re.I)
            total = to_cents(m.group(1)) if m else None
        return rows, total
    raise ValueError("No bill table with Description / Charges columns")


def checked_photo(path: Path, reading: Reading) -> tuple[Reading, dict]:
    """Keep an OCR reading only if its rows add up to the bill's own total; else turn it or re-read with the fallback."""
    def adds_up(r: Reading):
        try:
            rows, total = parse_bill(r.text)
        except ValueError:
            return False, None, None
        got = sum(x["amount"] for x in rows)
        return bool(rows) and total is not None and abs(got - total) <= 1, got, total
    ok, got, want = adds_up(reading)
    route = {"first": reading.model, "rows_sum": got, "total": want, "ok": ok}
    if ok:
        return reading, route
    if is_landscape(path):
        for turn in (270, 90):
            turned = read_photo(path, turn=turn)
            if adds_up(turned)[0]:
                route.update({"turned": turn, "ok": True})
                return turned, route
    fallback = rules()["models"]["ocr_fallback"]
    second = read_photo(path, fallback)
    ok2, got2, _ = adds_up(second)
    route.update({"fallback": fallback, "fallback_rows_sum": got2, "ok": ok2})
    if not ok2:
        raise NeedsBetterPhoto(path.name, route)
    return second, route


def _known(case_dir: Path) -> dict:
    return json.loads((case_dir / "case.json").read_text()) if (case_dir / "case.json").exists() else {}


def claim_from_documents(case_dir: Path) -> Claim:
    """Read every input with SIE, then parse."""
    inputs = case_dir / "inputs"
    readings = {p.name: read_any(p) for p in sorted(inputs.iterdir()) if not p.name.startswith(".")}
    return claim_from_readings(case_dir, readings)


def claim_from_readings(case_dir: Path, readings: dict[str, Reading]) -> Claim:
    """Parse what the models read. Plain Python from here on."""
    inputs = case_dir / "inputs"
    known = _known(case_dir)
    family = known.get("family") or {"language": "en"}
    reading_notes: dict = {"files": {k: {"kind": v.kind, "model": v.model} for k, v in readings.items()}}
    eob_md = readings["eob.pdf"].text
    eoc_text = re.sub(r"^[#*\s]+|\*+$", "", readings["plan_eoc.pdf"].text, flags=re.M)
    facts = read_eoc(eoc_text)

    head = parse_eob_header(eob_md)
    rows = parse_eob_lines(eob_md)
    fac_name = head.get("facility") or (known.get("facility") or {}).get("name", "")
    fac_short = fac_name.replace(" (fictional)", "").split(",")[0].lower()
    type_ = head.get("type") or ""
    enc = Encounter(emergency=bool(re.search(r"emergenc", type_, re.I)), admitted=bool(re.search(r"admitted|inpatient", type_, re.I)),
                    facility_network="in", consent_to_out_of_network=False)
    family_questions = []
    lines, eob = [], {}
    for k, r in enumerate(rows):
        lid = f"L{k + 1}"
        choice = classify.classify(r["description"], r["code"])
        is_facility = not r["provider"] or (fac_short and fac_short in r["provider"].lower())
        if is_facility and r["network"] == "out":
            enc.facility_network = "out"
        tier = None
        if choice.kind == Kind.RX:
            gen = (facts.plan.rx_copays.get("generic") or {})
            tier = "generic" if r["copay"] in gen.values() else "brand"
        lines.append(Line(lid, r["date"] or date.fromisoformat(head.get("from") or "2026-01-01"), r["description"], choice.kind,
                          r["billed"] or 0, network=r["network"], provider="" if is_facility else r["provider"], code=r["code"],
                          preventive=classify.preventive(r["code"], head.get("diagnosis") or ""),
                          insulin=classify.insulin(r["description"]), days_supply=classify.days_supply(r["description"]),
                          rx_tier=tier, note=None))
        eob[lid] = EobLine(lid, r["allowed"], r["network"], r["deductible"] or 0, r["copay"] or 0, r["coinsurance"] or 0,
                           r["not_covered"] or 0, r["plan_paid"], r["patient"], r["remark"] or "")
        reading_notes.setdefault("classification", []).append({"line": lid, "kind": choice.kind.value, "how": choice.how, "score": choice.score})
    if not head["before_found"]:
        family_questions.append("The EOB does not show what you had already paid toward your deductible and out-of-pocket maximum this "
                                "year. Golden assumed nothing; please send a recent statement that shows it.")
    if not enc.emergency and enc.facility_network == "in" and any(l.network == "out" and l.professional for l in lines):
        family_questions.append("Did you sign a form, before the procedure, agreeing to be treated by an out-of-network doctor? "
                                "Golden assumed you did not. If you did, California's surprise-bill protection may not apply.")

    # Bill photos: every row should be on the EOB at the same amount.
    routes = {}
    for name, r in readings.items():
        if not name.endswith("_bill_photo.jpg"):
            continue
        r, routes[name] = checked_photo(inputs / name, r)
        bill_rows, _ = parse_bill(r.text)
        for b in bill_rows:
            hit = next((l for l in lines if abs(l.billed - b["amount"]) <= 1 and (not b["code"] or not l.code or b["code"] == l.code)), None)
            if hit is None:
                family_questions.append(f"'{b['description']}' is on {name.replace('_photo.jpg', '').replace('_', ' ')} but not on the EOB. "
                                        f"It may not have been sent to the plan yet.")
    reading_notes["ocr_route"] = routes
    return Claim(case_dir.name, family, head.get("patient") or "", head.get("member_id"),
                 {"name": fac_name, "network": enc.facility_network, "account": (known.get("facility") or {}).get("account")},
                 eoc_text, facts, enc,
                 {"type": type_, "from": head.get("from"), "to": head.get("to"), "diagnosis": head.get("diagnosis")},
                 lines, eob, {"claim_no": head.get("claim_no"), "date": head.get("date")}, head["before"],
                 grievance=known.get("grievance") or {}, reading=reading_notes,
                 family_questions=family_questions, inputs_dir=_rel(inputs))
