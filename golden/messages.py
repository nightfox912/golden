"""Messages to the family: facts written in code, translated by SIE, checked, then guarded.

1. Python writes the English sentence from the audit (every number comes from the rules).
2. The translation model puts it into the family's language: Spanish, Chinese, Vietnamese, Tagalog or Korean,
   the languages California's health plans most often must offer besides English.
3. Python checks the translation kept every number; if not, the message is held.
4. The message is translated back and compared with the English (bge-m3); drift holds it.
5. The guard model checks every outgoing message. Anything not "Safe" is held.
Nothing is sent from here: messages go to an approval queue. Without an SIE key, steps 2-5 cannot run, so the
message is kept as an "offline draft" that must be run live before anyone can approve it.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from golden import sie
from golden.config import rules as _rules

LANG_NAMES = {"en": "English", "es": "Spanish", "zh": "Simplified Chinese", "vi": "Vietnamese", "tl": "Tagalog", "ko": "Korean"}
CONTEXT = "Please check my health insurance claim."

# Plan words the translator must not paraphrase: a "deductible" that comes back as "discount" changes the meaning.
GLOSSARY = {
    "es": {"deductible": "deducible", "coinsurance": "coseguro", "copay": "copago", "out-of-pocket maximum": "máximo de gastos de bolsillo",
           "Explanation of Benefits": "Explicación de Beneficios (EOB)", "grievance": "queja formal (grievance)",
           "Department of Managed Health Care": "Departamento de Atención Médica Administrada (DMHC)"},
    "zh": {"deductible": "自付额", "coinsurance": "共同保险", "copay": "共付额", "out-of-pocket maximum": "自付费用上限",
           "Explanation of Benefits": "福利说明书 (EOB)", "grievance": "申诉 (grievance)"},
    "vi": {"deductible": "khoản khấu trừ", "coinsurance": "đồng bảo hiểm", "copay": "tiền đồng trả", "out-of-pocket maximum": "mức chi trả tối đa",
           "Explanation of Benefits": "Bản Giải Thích Quyền Lợi (EOB)", "grievance": "khiếu nại (grievance)"},
}


@dataclass
class OutMessage:
    to: str
    language: str
    english: str
    text: str
    guard: str = ""
    checks: list[str] = field(default_factory=list)
    status: str = "pending_approval"    # "pending_approval" | "held" | "offline_draft"
    hold_reasons: list[str] = field(default_factory=list)


def numbers(s: str) -> list[str]:
    """Every number in the text, as plain digits, in any script, ignoring grouping: "$1,104.00" -> "110400"."""
    s = "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in s)
    out = []
    for n in re.findall(r"\d(?:[\d,.]|\s(?=\d{3}\b))*\d|\d", s):
        m = re.fullmatch(r"(.*\d)[.,](\d{2})", n)            # "1,104.00" or "1.104,00": the last two digits are cents
        whole, cents = (m.group(1), m.group(2)) if m else (n, "00")
        whole = re.sub(r"[,.\s]", "", whole).lstrip("0") or "0"   # "2,100", "2.100" and "2 100" are all 2100
        out.append(whole if cents == "00" else f"{whole}.{cents}")
    return sorted(out)


def glossary_for(text: str, lang: str) -> str:
    g = GLOSSARY.get(lang, {})
    hits = [f"'{k}' as '{v}'" for k, v in g.items() if re.search(rf"\b{re.escape(k)}", text, re.I)]
    return ("Write " + ", ".join(hits) + ".") if hits else ""


def _sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[.?!])\s+", text.strip()) if p]


def _ask(text: str, lang: str) -> str:
    r = sie.call("chat_completions", _rules()["models"]["translate"],
                 [{"role": "user", "content": f"Translate the following text into {LANG_NAMES[lang]}. Keep every number and "
                                              f"dollar amount exactly as written, in Western digits. {glossary_for(text, lang)} "
                                              f"Use plain everyday {LANG_NAMES[lang]}. Output only the translation.\n\n{text}"}],
                 max_completion_tokens=900, temperature=0.0)
    return r["choices"][0]["message"]["content"].strip()


def translate(english: str, lang: str) -> str:
    """One call per message; if a sentence goes missing or a number changes, redo it sentence by sentence."""
    if lang == "en":
        return english
    whole = _ask(english, lang)
    if numbers(whole) == numbers(english):
        return whole
    return " ".join(_ask(s, lang) for s in _sentences(english))


def back_similarity(english: str, text: str, lang: str) -> float | None:
    if lang == "en":
        return None
    import numpy as np
    from sie_sdk.types import Item
    r = sie.call("chat_completions", _rules()["models"]["translate"],
                 [{"role": "user", "content": f"Translate the following text into English. Output only the translation.\n\n{text}"}],
                 max_completion_tokens=900, temperature=0.0)
    back = r["choices"][0]["message"]["content"].strip()
    v = sie.call("encode", _rules()["models"]["embed"], [Item(text=english), Item(text=back)])
    a, b = (np.array(x["dense"], dtype=np.float32) for x in v)
    return round(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b))), 4)


def guard(text: str, context: str = CONTEXT) -> str:
    """Response moderation: the outgoing message is judged as the assistant's reply to the family."""
    r = sie.call("chat_completions", _rules()["models"]["guard"],
                 [{"role": "user", "content": context}, {"role": "assistant", "content": text}],
                 max_completion_tokens=64, temperature=0.0)
    return r["choices"][0]["message"]["content"].strip()


_IDS = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\(?\b\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b|[\w.+-]+@[\w-]+\.\w+")


def own_claim_only(verdict: str, text: str, to: str) -> bool:
    """True when the guard's only concern is personal data, the message goes to the family about their own
    claim, and code finds no Social Security, phone or email number in it."""
    v = verdict.lower()
    cats = re.search(r"categories:\s*(.+)", v)
    only_pii = bool(cats) and [c.strip() for c in cats.group(1).split(",")] == ["pii"]
    return to == "family" and v.startswith("safety: controversial") and only_pii and not _IDS.search(text)


def compose(to: str, english: str, lang: str, context: str = CONTEXT) -> OutMessage:
    if not sie.live():
        return OutMessage(to, lang, english, english, status="offline_draft",
                          hold_reasons=["Offline: not yet translated" + ("" if lang == "en" else f" into {LANG_NAMES.get(lang, lang)}")
                                        + " or checked by the guard model. Run with an SIE key before approving."])
    text = translate(english, lang)
    msg = OutMessage(to=to, language=lang, english=english, text=text)
    if numbers(english) != numbers(text):
        msg.status = "held"
        msg.hold_reasons.append(f"Translation changed the numbers: {numbers(english)} -> {numbers(text)}")
    else:
        msg.checks.append("Every number survived translation")
    sim = back_similarity(english, text, lang)
    if sim is not None:
        floor = _rules()["translation"]["back_translation_min_similarity"]
        if sim < floor:
            msg.status = "held"
            msg.hold_reasons.append(f"Back-translation drifted from the English (similarity {sim} < {floor})")
        else:
            msg.checks.append(f"Back-translation matches the English (similarity {sim})")
    msg.guard = guard(text, context)
    if msg.guard.lower().startswith("safety: safe"):
        msg.checks.append("Guard model: Safe")
    elif own_claim_only(msg.guard, text, to) and guard(english, context).lower().startswith("safety: safe"):
        msg.checks.append("Guard model: Controversial (PII) on the translation and Safe on the English; the only personal "
                          "data is the family's own claim, and no ID, phone or email number is in it")
    else:
        msg.status = "held"
        msg.hold_reasons.append(f"Guard model: {msg.guard}")
    return msg
