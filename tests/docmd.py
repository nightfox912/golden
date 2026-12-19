"""What the SIE readers return for a case's documents, written from case.json, for tests that need no key.

The EOB and the EOC come back from docling as Markdown with pipe tables; a bill photo comes back from OCR as an
HTML table. These texts follow the layout scripts/make_docs.py renders, so the parsing, classification and audit of
the document path are tested end to end. What they cannot test is the reading itself: that needs SIE.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from golden.eoc import read_eoc
from golden.read import Reading

ROOT = Path(__file__).resolve().parents[1]


def usd(c: int) -> str:
    return f"${c / 100:,.2f}"


def mdy(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month:02d}/{d.day:02d}/{d.year}"


def short(name: str) -> str:
    return name.replace(" (fictional)", "").split(",")[0]


def eob_md(c: dict) -> str:
    text = (ROOT / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()
    company, product = text.splitlines()[0], text.splitlines()[1].split(":")[0]
    plan = read_eoc(text).plan
    e, eob, b = c["encounter"], c["eob"], c["eob"]["before"]
    by_id = {x["id"]: x for x in c["bill"]}
    out = [f"## {company}", "", "EXPLANATION OF BENEFITS. THIS IS NOT A BILL.", ""]
    for m in (f"Member: {c['patient']['name']}", f"Member ID: {c['plan']['member_id']}", f"Plan: {product}",
              f"Claim number: {eob['claim_no']}", f"Statement date: {mdy(eob['date'])}", f"Patient: {c['patient']['name']}",
              f"Facility: {c['facility']['name']}", f"Type of care: {e['type']}",
              f"Dates of service: {mdy(e['from'])} to {mdy(e['to'])}", f"Diagnosis: {e['diagnosis']}"):
        out += [m, ""]
    out += [f"Before this claim: deductible met {usd(b['deductible_met'])} of {usd(plan.deductible)}; "
            f"out-of-pocket maximum met {usd(b['oop_met'])} of {usd(plan.oop_max)}.", ""]
    if plan.out_of_network_covered:
        out += [f"Out-of-network before this claim: deductible met {usd(b.get('oon_deductible_met', 0))} of {usd(plan.oon_deductible)}; "
                f"out-of-pocket maximum met {usd(b.get('oon_oop_met', 0))} of {usd(plan.oon_oop_max or 0)}.", ""]
    out.append("| Date | Code | Service | Provider | Network | Billed | Allowed | Deductible | Copay | Coinsurance | Not covered | Plan paid | Your share | Remark |")
    out.append("|" + "---|" * 14)
    for x in eob["lines"]:
        l = by_id[x["line_id"]]
        prov = short(l["provider"]) if l["provider"] else short(c["facility"]["name"])
        vals = [l["billed"], x["allowed"], x["deductible"], x["copay"], x["coinsurance"], x["not_covered"], x["plan_paid"], x["patient"]]
        out.append(f"| {mdy(l['date'])} | {l['code']} | {l['description']} | {prov} | "
                   f"{'Out-of-network' if x['network'] == 'out' else 'In-network'} | " + " | ".join(usd(v) for v in vals) + " | |")
    return "\n".join(out) + "\n"


def bill_html(c: dict, lines: list[dict], due: bool = False) -> str:
    rows = "".join(f"<tr><td>{mdy(l['date'])}</td><td>{l['code']}</td><td>{l['description']}</td><td>{usd(l['billed'])}</td></tr>" for l in lines)
    total = sum(l["billed"] for l in lines)
    label = "Amount due" if due else "Total charges"
    return (f"# {short(c['facility']['name']).upper()}\n\nItemized statement of charges\n\n"
            f"<table><tr><th>Date</th><th>Code</th><th>Description</th><th>Charges</th></tr>{rows}"
            f"<tr><td></td><td></td><td>{label}</td><td>{usd(total)}</td></tr></table>")


def readings(case_dir: Path) -> dict[str, Reading]:
    c = json.loads((case_dir / "case.json").read_text())
    eoc = (ROOT / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()
    out = {"eob.pdf": Reading("eob.pdf", "pdf", "docling", eob_md(c)),
           "plan_eoc.pdf": Reading("plan_eoc.pdf", "pdf", "docling", "## " + eoc)}
    facility = [l for l in c["bill"] if not l["provider"]]
    if facility and c["bill"][0]["kind"] != "rx":
        out["hospital_bill_photo.jpg"] = Reading("hospital_bill_photo.jpg", "photo", "ocr", bill_html(c, facility))
    for l in c["bill"]:
        if l["network"] == "out" and l["provider"]:
            n = f"{l['kind']}_bill_photo.jpg"
            out[n] = Reading(n, "photo", "ocr", bill_html(c, [l], due=True))
    return out
