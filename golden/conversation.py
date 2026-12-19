"""The family's follow-up messages after the first explanation: what do they want, and what does Golden do?

Each message is matched to one intent. Live, Qwen3-Reranker on SIE scores the message against one plain description
per intent, and a message no intent fits goes to a person. Offline, short keyword lists in English and Spanish do
the same job for the demo. Whatever the intent, the reply's facts come from the audit, never from a model, and the
reply goes through the same translation and guard checks as every other message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from golden import sie
from golden.config import rules
from golden.drafts import _d
from golden.messages import OutMessage, compose
from golden.money import usd
from golden.numbers import parse_amounts
from golden.rules import CAUSES

INTENTS = {
    "explain_line": "asks why they were charged a particular amount or what a charge on the bill or EOB is",
    "approve": "agrees and approves sending the letter or grievance",
    "escalate_now": "wants to complain to the state, the DMHC, the Department of Insurance or a lawyer right away",
    "consent": "says whether they signed a form agreeing to see an out-of-network doctor",
    "resolved": "says the plan fixed the claim, sent a corrected EOB, or the refund arrived",
    "medical": "asks a medical question about symptoms, medicines or treatment",
}
KEYWORDS = {
    "approve": r"\b(?:s[ií],? (?:env[ií]e|m[aá]nde)\w*|approved?\b|go ahead\b|send it\b|est[aá] bien,? env\w*|adelante\b)",
    "escalate_now": r"\b(dmhc|department of (?:insurance|managed)|abogado|lawyer|queja al estado|complain to the state|demanda)\b",
    "consent": r"\b(sign(?:ed)?|firm[eé]|firmamos|consent|consentimiento)\b",
    "resolved": r"\b(refund|reembols|corrected eob|nueva eob|ya pagaron|they paid|me devolvieron|fixed)\b",
    "medical": r"\b(fever|fiebre|dolor|pain|medicine|medicina|pastilla|dose|dosis|s[ií]ntoma)\b",
    "explain_line": r"\b(why|por qu[eé]|what is|qu[eé] es|charge|cargo|cobr)",
}


@dataclass
class Turn:
    text: str
    intent: str | None
    score: float | None
    action: str
    reply: OutMessage
    facts: dict = field(default_factory=dict)


def classify(text: str) -> tuple[str | None, float | None]:
    if sie.live():
        from sie_sdk.types import Item
        names = list(INTENTS)
        r = sie.call("score", rules()["models"]["rerank"], Item(text=text), [Item(text=INTENTS[n]) for n in names],
                     instruction="What does this message from a family about their health insurance claim ask for?")
        top = max(r["scores"], key=lambda s: s["score"])
        score = round(float(top["score"]), 4)
        if score < rules()["conversation"]["intent_min_score"]:
            return None, score
        return names[int(top["item_id"].split("-")[1])], score
    for name, pat in KEYWORDS.items():
        if re.search(pat, text, re.I):
            return name, None
    return None, None


def _line_for(text: str, result: dict) -> dict | None:
    lines = result["audit"]["lines"]
    for amt in parse_amounts(text):
        for l in lines:
            if amt.cents in (l["billed"], l["eob_patient"], l["expected_patient"]):
                return l
    words = set(re.findall(r"[a-záéíóúñ]{4,}", text.lower()))
    best = max(lines, key=lambda l: len(words & set(re.findall(r"[a-z]{4,}", l["description"].lower()))), default=None)
    return best if best and words & set(re.findall(r"[a-z]{4,}", best["description"].lower())) else None


def handle(text: str, result: dict, today: date) -> Turn:
    lang = result["case"]["family"].get("language", "en")
    intent, score = classify(text)
    facts: dict = {}
    if intent == "explain_line":
        l = _line_for(text, result)
        if l is None:
            action, english = "asked_clarifying_question", "Which charge do you mean? Please send the amount or the name of the line on the EOB."
        else:
            facts = {"line": l["line_id"]}
            action = "explained_line"
            english = (f"'{l['description']}': the EOB puts {usd(l['eob_patient'])} on you, and under your plan your share is "
                       f"{usd(l['expected_patient'])}. " + ". ".join(x.rstrip(".") for x in l["reasons"]) + "."
                       + (f" The difference comes from this: {CAUSES[l['cause']]}." if l.get("cause") in CAUSES else ""))
    elif intent == "approve":
        action = "approved"
        facts = {"approved": result["approval"]["items"]}
        english = "Thank you. Your advisor will send the letter to the plan and keep a copy. The plan should answer within 30 days."
    elif intent == "escalate_now":
        wait = rules()["escalation"]["plan_grievance_wait_days"]
        sent = (result.get("grievance_status") or {}).get("sent_to_plan")
        if sent:
            ready = date.fromisoformat(sent) + timedelta(days=wait)
            if today >= ready:
                action, english = "complaint_released", "The plan has had its 30 days. The complaint to the state is ready for you to check and file."
            else:
                action = "complaint_held"
                english = (f"The state can take the complaint from {_d(ready)}, once the plan has had {wait} days to answer the grievance. "
                           f"I will have it ready that day.")
        else:
            action = "complaint_held"
            english = (f"The state first asks you to give the plan {wait} days to fix it. Once the grievance letter is sent, I will "
                       f"have the complaint ready for the day the {wait} days end.")
    elif intent == "consent":
        signed = not re.search(r"\b(no|not|didn'?t|never|nada|nunca|ning[uú]n)\b", text, re.I)
        facts = {"consent_to_out_of_network": signed}
        action = "recorded_fact"
        english = ("Thank you. Because you did not sign a consent form, you pay only the in-network share." if not signed else
                   "Thank you. If you signed a consent form in advance, the out-of-network provider may bill its own rate. Please send a "
                   "photo of the form so the advisor can check that it met the legal requirements.")
    elif intent == "resolved":
        action = "case_closed"
        english = "That is good news. Please send a photo of the corrected EOB or the refund, and I will check the amount and close the case."
    elif intent == "medical":
        action = "referred_to_doctor"
        english = "I can only help with the bill and the insurance. Please ask your doctor or nurse about this; if it is urgent, call 911."
    else:
        action = "handed_to_person"
        english = "I have passed your message to your advisor, who will reply to you."
    return Turn(text, intent, score, action, compose("family", english, lang, context=text), facts)
