"""The six synthetic cases: the engine against hand arithmetic, and the document path against the typed one."""
import json
from pathlib import Path

import pytest

from docmd import readings
from golden.documents import claim_from_readings
from golden.pipeline import assess, run_typed

CASES = sorted(p for p in (Path(__file__).resolve().parents[1] / "data" / "cases").iterdir() if p.is_dir())


@pytest.mark.parametrize("case_dir", CASES, ids=lambda p: p.name)
def test_typed_case_matches_hand_arithmetic(case_dir):
    x = json.loads((case_dir / "case.json").read_text())["expected"]
    a = run_typed(case_dir)["audit"]
    assert (a["expected_patient"], a["eob_patient"], a["overcharged"]) == (x["expected_patient"], x["eob_patient"], x["overcharged"])
    assert a["causes"] == x["causes"]
    assert sum(s["not_owed"] for s in a["surprise_bills"]) == x["surprise_not_owed"]


@pytest.mark.parametrize("case_dir", CASES, ids=lambda p: p.name)
def test_documents_path_gives_the_same_audit(case_dir):
    typed = run_typed(case_dir)["audit"]
    docs = assess(claim_from_readings(case_dir, readings(case_dir)))["audit"]
    for k in ("expected_patient", "eob_patient", "overcharged", "causes"):
        assert docs[k] == typed[k], k
    assert [l["verdict"] for l in docs["lines"]] == [l["verdict"] for l in typed["lines"]]


def test_eoc_quotes_are_verified_in_every_case():
    for d in CASES:
        r = run_typed(d)
        assert r["plan"]["quotes_verified_in_eoc"] and not r["plan"]["not_stated_in_eoc"]


def test_correct_eob_drafts_no_grievance():
    r = run_typed(next(d for d in CASES if d.name == "c6_daniel"))
    assert r["audit"]["overcharged"] == 0 and r["drafts"]["grievance"] is None and r["drafts"]["complaint"] is None
    assert "nothing to ask the plan for" in r["messages"][0]["english"]


def test_duplicate_charge_and_fair_pricing_go_to_the_hospital_not_the_plan():
    r = run_typed(next(d for d in CASES if d.name == "c6_daniel"))
    assert len(r["duplicates"]) == 1 and r["duplicates"][0]["count"] == 2
    assert r["fair_pricing"]["eligible"]
    assert "discount payment" in r["drafts"]["hospital"] and "billed twice" in r["drafts"]["hospital"]


def test_documents_path_asks_about_consent_when_it_matters():
    d = next(d for d in CASES if d.name == "c2_kevin")
    claim = claim_from_readings(d, readings(d))
    assert any("sign a form" in q and "out-of-network doctor" in q for q in claim.family_questions)
