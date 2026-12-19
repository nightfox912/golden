"""The letters Golden drafts. Each is written from the audit's numbers and the plan's own sentences; none is sent.

- grievance:  to the plan, asking it to reprocess the claim and refund the difference
- complaint:  to the state regulator (DMHC for health plans, CDI for insurance policies), held until the plan
              has had its 30 days, and due within 6 months of the plan's decision
- provider:   to an out-of-network provider whose bill the law caps at the in-network share (a surprise bill)
- hospital:   to the hospital: duplicate charges, and the Hospital Fair Pricing Act application
"""

from __future__ import annotations

from datetime import date, timedelta

from golden.config import rules
from golden.money import usd


def short_name(name: str) -> str:
    """"Valley Oak Medical Center, Fresno (fictional)" -> "Valley Oak Medical Center"."""
    return name.replace(" (fictional)", "").split(",")[0]

FOOT = "(Draft prepared by Golden for the family to check. Nothing is sent until they approve it.)"
REGULATOR = {
    "DMHC": {"name": "California Department of Managed Health Care (DMHC) Help Center",
             "form": "the DMHC's online IMR/Complaint form (or call the Help Center at 1-888-466-2219)",
             "kind": "Consumer complaint"},
    "CDI": {"name": "California Department of Insurance (CDI), Consumer Services",
            "form": "the CDI's online Request for Assistance (or call 1-800-927-4357)",
            "kind": "Request for Assistance"},
}


def _d(iso: str | date | None) -> str:
    if not iso:
        return "[date]"
    d = iso if isinstance(iso, date) else date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def _ref(x: str | None, label: str) -> str:
    return x or f"[{label}]"


def cause_paragraph(cause: str, r: dict) -> str | None:
    a, plan, enc = r["audit"], r["plan"], r["encounter"]
    q = plan["quotes"]
    law = rules()["law"]
    bad = [l for l in a["lines"] if l["cause"] == cause]
    if cause == "er_copay_admitted":
        return (f"The EOB charges a {usd(plan['er_copay'])} emergency room copayment on the emergency room visit, but I was "
                f"admitted directly to the hospital as an inpatient from the emergency room. My Evidence of Coverage states: "
                f"\"{q.get('er_copay', '')}\"")
    if cause == "knock_on":
        return ("Because of that error, the deductible was used up on the wrong line, so the next line was charged more "
                "deductible than it should have been. The table below shows each line.")
    if cause in ("emergency_out_of_network", "surprise_bill"):
        out = []
        for l in bad:
            if cause == "emergency_out_of_network":
                out.append(f"{l['provider'] or 'The provider'} is not in the plan's network, but this was emergency care. For "
                           f"emergency services, my cost sharing must be the in-network amount, whoever the provider is "
                           f"({law['surprise_bill_emergency']}). The EOB instead treats {l['description'].lower()} as out-of-network.")
            else:
                out.append(f"{l['provider'] or 'The provider'} is not in the plan's network, but the service was given at "
                           f"{r['facility']['name']}, an in-network facility, and I did not sign any consent to out-of-network "
                           f"billing. Under {law['surprise_bill_nonemergency']}, I owe only the in-network cost sharing, and it "
                           f"counts toward my in-network deductible and out-of-pocket maximum. The EOB instead applies "
                           f"out-of-network cost sharing to {l['description'].lower()}.")
        return " ".join(out)
    if cause == "preventive":
        colon = any(l.get("code", "").startswith(("4537", "4538", "4539")) for l in a["lines"])
        what = ("This was a screening colonoscopy. Removing a polyp during a screening colonoscopy, the anesthesia for it, and "
                "the pathology exam of the removed polyp are part of the preventive screening under federal guidance on the "
                "Affordable Care Act's preventive care rule. " if colon else "This was a preventive service. ")
        return (what + f"Preventive services from in-network providers have no cost sharing ({law['preventive']}). "
                f"My Evidence of Coverage states: \"{q.get('preventive', '')}\" The EOB instead applies the deductible and coinsurance.")
    if cause == "insulin_cap":
        cap = law["insulin_cap"]
        quote = f" My Evidence of Coverage states: \"{q['rx_insulin']}\"" if q.get("rx_insulin") else ""
        return (f"Each insulin fill was charged the preferred-brand copayment. Under {cap['source']}, cost sharing for insulin "
                f"is capped at {usd(cap['cents_per_30_days'])} for a 30-day supply for my plan from "
                f"{_d(str(cap['starts'][plan['market']]))}.{quote}")
    if cause == "oop_max":
        b = r["eob"]["before"]
        room = max(0, plan["oop_max"] - b["oop_met"])
        return (f"The EOB itself shows that before this claim I had paid {usd(b['oop_met'])} of my {usd(plan['oop_max'])} "
                f"out-of-pocket maximum, so only {usd(room)} was left for the year. My Evidence of Coverage states: "
                f"\"{q.get('oop_max', '')}\" The EOB charges coinsurance on every line as if the maximum had not been reached.")
    if cause == "deductible":
        return (f"The EOB takes more deductible than was left for the year. My Evidence of Coverage states: \"{q.get('deductible', '')}\"")
    if cause == "other":
        return "The share the EOB puts on me does not follow my plan's cost sharing, as the table below shows."
    return None


def _table(r: dict) -> str:
    rows = [l for l in r["audit"]["lines"] if l["verdict"] == "overcharged"]
    head = "| Date | Service | Allowed | My share on the EOB | My share under the plan | Difference |\n|---|---|---|---|---|---|\n"
    return head + "\n".join(f"| {_d(l['date'])} | {l['description']} | {usd(l['allowed'])} | {usd(l['eob_patient'])} | "
                            f"{usd(l['expected_patient'])} | {usd(l['at_stake'])} |" for l in rows)


def grievance(r: dict) -> str:
    a, c, plan, eob, enc = r["audit"], r["case"], r["plan"], r["eob"], r["encounter"]
    paras = [p for p in (cause_paragraph(k, r) for k in a["causes"]) if p]
    numbered = "\n\n".join(f"{i + 1}. {p}" for i, p in enumerate(paras))
    surprise = ""
    for s in a["surprise_bills"]:
        surprise += (f"\n\nPlease also confirm in writing, to me and to {s['provider']}, that I owe {s['provider']} no more than "
                     f"{usd(s['may_collect'])}, my in-network cost sharing, that the plan pays the provider directly, and that "
                     f"what I pay counts toward my in-network deductible and out-of-pocket maximum.")
    kind = "grievance" if plan["regulator"] == "DMHC" else "complaint and request for review"
    return f"""To: {plan['name']}, Grievances and Appeals
From: {c['patient']} · Member ID {_ref(c.get('member_id'), 'member ID')} · Claim {_ref(eob.get('claim_no'), 'claim number')}
Re: Explanation of Benefits dated {_d(eob.get('date'))} · {enc['type']} at {r['facility']['name']}, {_d(enc['from'])} to {_d(enc['to'])}
Subject: {kind.capitalize()}: the EOB charges me {usd(a['overcharged'])} more than my plan allows. Please reprocess the claim.

To whom it may concern,

I am filing a {kind} about the Explanation of Benefits above. It puts {usd(a['eob_patient'])} on me. Under my Evidence of
Coverage and California law, my share is {usd(a['expected_patient'])}.

{numbered}

{_table(r)}

Please reprocess the claim, send me a corrected Explanation of Benefits, and refund or credit the difference of
{usd(a['overcharged'])}.{surprise}

Please answer in writing within 30 days.

Sincerely,
[Signature]
{c['patient']}

{FOOT}"""


def complaint(r: dict, today: date) -> str:
    a, c, plan, eob = r["audit"], r["case"], r["plan"], r["eob"]
    reg = REGULATOR[plan["regulator"]]
    esc = rules()["escalation"]
    g = r.get("grievance_status") or {}
    sent = date.fromisoformat(g["sent_to_plan"]) if g.get("sent_to_plan") else None
    if sent:
        ready = sent + timedelta(days=esc["plan_grievance_wait_days"])
        status = (f"The grievance went to the plan on {_d(sent)}. This complaint can be filed from {_d(ready)}"
                  + (" (today or later)." if today >= ready else f", {(ready - today).days} days from today."))
    else:
        status = (f"Held. The grievance must go to the plan first; the plan then has {esc['plan_grievance_wait_days']} days. "
                  f"File this if the plan does not fix the claim in that time, or within {esc['regulator_filing_months']} "
                  f"months of its decision.")
    causes = "; ".join(COMPLAINT_CAUSES.get(k, k) for k in a["causes"] if k != "knock_on")
    return f"""{reg['kind'].upper()} TO THE {reg['name'].upper()}
Status: {status}
Copy each answer into {reg['form']}. It is free.

1. Person filing: [full name, address, phone, email]. Patient: {c['patient']}. Relationship: [self / parent / child].
2. {'Health plan' if plan['regulator'] == 'DMHC' else 'Insurance company'}: {plan['name']}. Member ID {_ref(c.get('member_id'), 'member ID')}.
3. What happened: the plan's Explanation of Benefits dated {_d(eob.get('date'))} for claim {_ref(eob.get('claim_no'), 'claim number')}
   charges me {usd(a['eob_patient'])}. Under my Evidence of Coverage and California law, my share is {usd(a['expected_patient'])}:
   {causes}.
4. Grievance with the {'plan' if plan['regulator'] == 'DMHC' else 'insurer'}: filed on {_d(sent) if sent else '[date]'} (copy attached). Answer: {'[date and summary, copy attached]' if g.get('reply_received') else '[none yet]'}.
5. What I am asking for: that the plan reprocess the claim and refund or credit {usd(a['overcharged'])}.
6. Attached: the Explanation of Benefits, the itemized bills, my grievance letter and the plan's reply, if any.

[Signature]          Date: [ ]

{FOOT}"""


COMPLAINT_CAUSES = {
    "er_copay_admitted": "the plan charged an emergency room copayment although I was admitted, and my plan waives it then",
    "emergency_out_of_network": "the plan charged out-of-network cost sharing for emergency care, where the law requires in-network cost sharing",
    "surprise_bill": ("the plan charged out-of-network cost sharing for an out-of-network doctor at an in-network facility, "
                      "although I signed no consent; under AB 72 I owe in-network cost sharing"),
    "preventive": "the plan charged cost sharing for preventive care from in-network providers, which must have none",
    "insulin_cap": "the plan charged more for insulin than California's $35 cap for a 30-day supply",
    "oop_max": "the plan charged cost sharing after I had reached my out-of-pocket maximum for the year",
    "deductible": "the plan took more deductible than I had left for the year",
    "other": "the plan's cost sharing does not follow my Evidence of Coverage",
}


def provider_letter(r: dict, s: dict) -> str:
    c = r["case"]
    when = ("this was emergency care" if s["why"] == "emergency" else
            f"the service was given at {r['facility']['name']}, an in-network facility, and I did not sign any consent to "
            f"out-of-network billing")
    return f"""To: {s['provider']}, Billing Office
From: {c['patient']}
Re: {s['description']}, {_d(s['date'])}

To whom it may concern,

Your bill asks me for {usd(s['billed'])}. You are not in my plan's network, but {when}. Under {s['law']},
you may collect from me only my in-network cost sharing, which is {usd(s['may_collect'])}. The rest, {usd(s['not_owed'])},
is not mine to pay; your payment for it comes from my plan, {r['plan']['name']}.

I have asked the plan to reprocess the claim. Please correct your bill to {usd(s['may_collect'])}, and do not send the
account to collections while the claim is reprocessed.

Sincerely,
[Signature]
{c['patient']}

{FOOT}"""


def hospital_letter(r: dict) -> str | None:
    fp, dups = r.get("fair_pricing"), r.get("duplicates") or []
    if not (fp and fp["eligible"]) and not dups:
        return None
    c = r["case"]
    parts = []
    if dups:
        parts.append("Billing question. " + " ".join(x["letter"] for x in dups))
    if fp and fp["eligible"]:
        parts.append(f"Financial assistance. Please send me your discount payment and charity care application. My household is "
                     f"{fp['household']} people with an income of {usd(fp['income'])} a year, which is {fp['fpl_pct']:g}% of the "
                     f"federal poverty level, and my share of your charges, {usd(fp['hospital_out_of_pocket'])}, is more than 10% of "
                     f"that income. Under the {fp['law']}, I believe I am eligible. Please also offer me an extended payment plan "
                     f"without interest, and do not report this account or begin collection while my application is considered.")
    body = "\n\n".join(parts)
    return f"""To: {r['facility']['name']}, Patient Financial Services
From: {c['patient']} · Account {_ref(r['facility'].get('account'), 'account number')}
Re: Stay of {_d(r['encounter']['from'])} to {_d(r['encounter']['to'])}

To whom it may concern,

{body}

Sincerely,
[Signature]
{c['patient']}

{FOOT}"""
