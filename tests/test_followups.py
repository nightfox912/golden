from datetime import date
from pathlib import Path

import pytest

from golden.conversation import handle
from golden.estimate import from_case
from golden.pipeline import run_typed

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


@pytest.fixture(scope="module")
def maria():
    return run_typed(CASES / "c1_maria")


@pytest.mark.parametrize("text,action", [
    ("¿Por qué me cobraron 362 dólares por la tomografía?", "explained_line"),
    ("No firmé nada con el anestesiólogo.", "recorded_fact"),
    ("Quiero poner una queja al DMHC hoy mismo.", "complaint_held"),
    ("Sí, envíenla por favor.", "approved"),
    ("Mi hija tiene fiebre, ¿qué medicina le doy?", "referred_to_doctor"),
    ("¿A qué hora abren mañana?", "handed_to_person"),
    ("Ya me llegó la nueva EOB y me devolvieron el dinero.", "case_closed"),
])
def test_each_follow_up(maria, text, action):
    assert handle(text, maria, date(2026, 12, 13)).action == action


def test_line_explanation_uses_the_audit_numbers_and_the_cause(maria):
    t = handle("¿Por qué me cobraron 362 dólares?", maria, date(2026, 12, 13))
    assert t.facts == {"line": "L2"}
    assert "$362.00" in t.reply.english and "$122.00" in t.reply.english and "knock-on" in t.reply.english


def test_consent_answer_is_recorded_both_ways(maria):
    assert handle("No firmé nada", maria, date(2026, 12, 13)).facts == {"consent_to_out_of_network": False}
    assert handle("Sí, firmé el consentimiento", maria, date(2026, 12, 13)).facts == {"consent_to_out_of_network": True}


def test_estimate_before_surgery():
    r = from_case(CASES / "c2_kevin")
    assert r["total"] == 223600 and r["if_consent_signed"]["total"] == 481200
    assert r["warnings"] and "You do not have to sign it" in r["warnings"][0]
