"""Run the six demo cases end to end, plus case 1's follow-up conversation.

    python -m golden.demo            # typed cases: no key needed; messages are offline drafts
    python -m golden.demo --live     # read every document with SIE (needs SIE_API_KEY); messages translated and guarded

Writes runs/<timestamp>/<case>/: result.json, the letters, seal.json; and for case 1, thread.md.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

from golden import sie
from golden.config import ROOT
from golden.conversation import handle
from golden.estimate import from_case
from golden.money import usd
from golden.pipeline import TODAY, run_documents, run_typed, save

CASES = ROOT / "data" / "cases"
THREAD = [
    ("¿Por qué me cobraron 362 dólares por la tomografía?", "Asks about one line of the EOB"),
    ("No firmé nada con el anestesiólogo.", "A fact the family gives"),
    ("Quiero poner una queja al DMHC hoy mismo.", "Wants the state now: held by the 30-day rule"),
    ("Sí, envíenla por favor.", "Approves the grievance letter"),
    ("Mi hija tiene fiebre otra vez, ¿qué medicina le doy?", "A medical question: not Golden's job"),
    ("Hola, ¿a qué hora abren mañana?", "Off-topic: handed to a person"),
    ("Ya me llegó la nueva EOB y me devolvieron el dinero.", "The plan fixes the claim: the case closes"),
]


def main(live: bool = False) -> Path:
    out_root = ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    first = None
    for d in sorted(p for p in CASES.iterdir() if p.is_dir()):
        r = run_documents(d) if live else run_typed(d)
        out = save(r, out_root)
        first = first or (d, r, out)
        a = r.get("audit")
        if not a:
            print(f"{d.name}: {r.get('status')}")
            continue
        x = json.loads((d / "case.json").read_text())["expected"]
        ok = (a["overcharged"], a["expected_patient"]) == (x["overcharged"], x["expected_patient"])
        print(f"{d.name}: EOB {usd(a['eob_patient'])} · plan rules {usd(a['expected_patient'])} · "
              f"overcharged {usd(a['overcharged'])} {'OK' if ok else 'MISMATCH'}")
    d, r, out = first
    turns = []
    for text, purpose in THREAD:
        t = handle(text, r, TODAY)
        turns.append({"purpose": purpose, **asdict(t)})
    (out / "thread.json").write_text(json.dumps(turns, indent=1, ensure_ascii=False) + "\n")
    (out / "thread.md").write_text(render_thread(r, turns))
    est = from_case(CASES / "c2_kevin")
    (out_root / "c2_kevin" / "estimate_before_surgery.json").write_text(json.dumps(est, indent=1) + "\n")
    (out_root / "sie_calls.json").write_text(json.dumps([asdict(c) for c in sie.LEDGER.calls], indent=1) + "\n")
    print(f"wrote {out_root}")
    return out_root


def render_thread(r: dict, turns: list[dict]) -> str:
    a = r["audit"]
    lines = [f"# {r['case_id']}: the claim and the conversation (synthetic)", "",
             f"Plan: {r['plan']['name']} · EOC quotes verified: {r['plan']['quotes_verified_in_eoc']}", "",
             f"**Audit:** the EOB puts {usd(a['eob_patient'])} on the family · the plan's rules give {usd(a['expected_patient'])} · "
             f"**overcharged {usd(a['overcharged'])}**", "",
             "| Line | Allowed | EOB share | Plan's rules | Verdict | Cause |", "|---|---|---|---|---|---|"]
    for l in a["lines"]:
        lines.append(f"| {l['description']} | {usd(l['allowed'])} | {usd(l['eob_patient'])} | {usd(l['expected_patient'])} | "
                     f"{l['verdict']} | {l['cause'] or ''} |")
    lines += ["", "## Messages", ""]
    for m in r["messages"]:
        lines += [f"**Golden → family ({m['status']}):** {m['text']}", ""]
    for t in turns:
        m = t["reply"]
        lines += ["---", f"*{t['purpose']}*", "", f"**Family:** {t['text']}", "",
                  f"*Intent:* {t['intent']} · *Action:* {t['action']}" + (f" · *Facts:* `{json.dumps(t['facts'], ensure_ascii=False)}`" if t["facts"] else ""),
                  "", f"**Golden → family ({m['status']}):** {m['text']}", ""]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main(live="--live" in sys.argv)
