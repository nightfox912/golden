"""The letters: right amounts, right law, right addressee, and the complaint held until it may be filed."""
import json
from datetime import date
from pathlib import Path

from golden.drafts import complaint
from golden.pipeline import claim_from_typed, assess, run_typed

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def test_grievance_quotes_the_plan_and_asks_for_the_exact_amount():
    r = run_typed(CASES / "c1_maria")
    g = r["drafts"]["grievance"]
    assert "$1,104.00" in g and "Grievances and Appeals" in g
    assert "The emergency room copayment is waived if you are admitted directly to the hospital as an inpatient." in g
    assert "No Surprises Act" in g and "never" not in g.lower()


def test_complaint_goes_to_the_right_regulator():
    assert "DEPARTMENT OF MANAGED HEALTH CARE" in run_typed(CASES / "c1_maria")["drafts"]["complaint"]
    assert "DEPARTMENT OF INSURANCE" in run_typed(CASES / "c2_kevin")["drafts"]["complaint"]


def test_complaint_is_held_for_30_days_after_the_grievance():
    c = json.loads((CASES / "c4_rosa" / "case.json").read_text())
    assert "Held" in run_typed(c)["drafts"]["complaint"]
    c["grievance"] = {"sent_to_plan": "2026-12-01", "reply_received": False}
    early = assess(claim_from_typed(c), date(2026, 12, 13))
    assert "December 31, 2026, 18 days from today" in early["drafts"]["complaint"]
    late = complaint(early, date(2027, 1, 5))
    assert "(today or later)" in late


def test_grievance_deadline_is_180_days_after_the_eob():
    assert run_typed(CASES / "c1_maria")["deadlines"]["grievance_by"] == "2027-05-11"   # EOB of 12 November 2026


def test_surprise_bill_letter_caps_what_the_provider_may_collect():
    letters = run_typed(CASES / "c2_kevin")["drafts"]["provider_letters"]
    assert len(letters) == 1
    t = letters[0]["text"]
    assert "Bayside Anesthesia Group" in letters[0]["provider"]
    assert "$2,800.00" in t and "$224.00" in t and "$2,576.00" in t and "AB 72" in t


def test_insulin_letter_cites_the_cap_and_the_plans_own_sentence():
    g = run_typed(CASES / "c5_jun")["drafts"]["grievance"]
    assert "SB 40" in g and "$35.00" in g and "Insulin: you pay no more than $35 for a 30-day supply" in g


def test_nothing_is_sent_without_approval():
    for d in CASES.iterdir():
        if d.is_dir():
            r = run_typed(d)
            assert r["approval"]["status"] == "waiting_for_family"
            assert all(m["status"] != "sent" for m in r["messages"])
            for name in ("grievance", "complaint", "hospital"):
                if r["drafts"].get(name):
                    assert "Nothing is sent until they approve it." in r["drafts"][name]
