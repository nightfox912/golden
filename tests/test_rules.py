"""Each California rule on its own, on small claims worked out by hand."""
from datetime import date

from golden.rules import Accumulators, EobLine, Encounter, Kind, Line, Plan, Verdict, audit, expected_shares

D = date(2026, 6, 1)


def plan(**kw):
    base = dict(name="Test HMO", regulator="DMHC", market="large_group", deductible=200000, oop_max=500000,
                coinsurance_pct=20, er_copay=40000, er_copay_waived_if_admitted=True,
                rx_copays={"brand": {30: 7500, 90: 15000}, "generic": {30: 1000, 90: 2000}})
    base.update(kw)
    return Plan(**base)


def line(id, kind, billed, **kw):
    return Line(id, kw.pop("date", D), id, kind, billed, **kw)


def shares(lines, allowed, p=None, enc=None, before=None):
    return {e.line_id: e for e in expected_shares(lines, allowed, p or plan(), enc or Encounter(), before)}


def test_deductible_then_coinsurance():
    e = shares([line("a", Kind.FACILITY, 500000)], {"a": 300000})["a"]
    assert (e.deductible, e.coinsurance, e.patient) == (200000, 20000, 220000)   # 2,000 + 20% of 1,000


def test_er_copay_only_when_not_admitted():
    l = [line("er", Kind.ER, 300000)]
    assert shares(l, {"er": 150000}, enc=Encounter(emergency=True, admitted=False))["er"].patient == 40000
    admitted = shares(l, {"er": 150000}, enc=Encounter(emergency=True, admitted=True))["er"]
    assert admitted.copay == 0 and admitted.deductible == 150000


def test_out_of_pocket_maximum_caps_the_year():
    l = [line("a", Kind.ROOM, 900000), line("b", Kind.LAB, 50000)]
    s = shares(l, {"a": 600000, "b": 20000}, before=Accumulators(deductible_met=200000, oop_met=450000))
    assert s["a"].patient == 50000 and s["a"].oop_capped       # only 500 left of the 5,000 maximum
    assert s["b"].patient == 0


def test_emergency_out_of_network_gets_in_network_cost_sharing():
    l = [line("an", Kind.ANESTHESIA, 300000, network="out", provider="Group")]
    e = shares(l, {"an": 100000}, enc=Encounter(emergency=True), before=Accumulators(deductible_met=200000))["an"]
    assert e.tier == "in" and e.tier_reason == "emergency" and e.patient == 20000 and e.provider_may_collect == 20000


def test_ab72_needs_in_network_facility_and_no_consent():
    l = [line("an", Kind.ANESTHESIA, 300000, network="out", provider="Group")]
    before = Accumulators(deductible_met=200000)
    hmo = plan()
    assert shares(l, {"an": 100000}, hmo, Encounter(facility_network="in"), before)["an"].tier_reason == "surprise_bill"
    assert shares(l, {"an": 100000}, hmo, Encounter(facility_network="in", consent_to_out_of_network=True), before)["an"].tier == "not_covered"
    assert shares(l, {"an": 100000}, hmo, Encounter(facility_network="out"), before)["an"].tier == "not_covered"


def test_ab72_covers_professionals_not_facilities():
    l = [line("fac", Kind.FACILITY, 300000, network="out", provider="")]
    assert shares(l, {"fac": 100000}, plan(), Encounter(facility_network="in"))["fac"].tier == "not_covered"


def test_ppo_out_of_network_lets_the_provider_balance_bill():
    p = plan(out_of_network_covered=True, oon_deductible=0, oon_coinsurance_pct=40)
    l = [line("doc", Kind.PROFESSIONAL, 100000, network="out", provider="Dr", by_professional=True)]
    e = shares(l, {"doc": 50000}, p, Encounter(facility_network="out"))["doc"]
    assert e.patient == 20000 and e.provider_may_collect == 100000 - 30000   # billed less what the plan pays


def test_preventive_is_free_in_network():
    e = shares([line("col", Kind.FACILITY, 400000, preventive=True)], {"col": 150000})["col"]
    assert e.patient == 0


def test_insulin_cap_by_market_and_date():
    ins = [line("i", Kind.RX, 30000, insulin=True, days_supply=30, rx_tier="brand")]
    assert shares(ins, {"i": 28000}, plan(market="large_group"))["i"].copay == 3500
    assert shares(ins, {"i": 28000}, plan(market="individual"))["i"].copay == 7500          # individual plans: from 2027
    early = [line("i", Kind.RX, 30000, insulin=True, days_supply=30, rx_tier="brand", date=date(2025, 12, 1))]
    assert shares(early, {"i": 28000}, plan(market="large_group"))["i"].copay == 7500
    ninety = [line("i", Kind.RX, 90000, insulin=True, days_supply=90, rx_tier="brand")]
    assert shares(ninety, {"i": 85000}, plan())["i"].copay == 10500


def test_comfort_items_are_never_covered():
    e = shares([line("tv", Kind.COMFORT, 6000)], {"tv": 0})["tv"]
    assert e.tier == "not_covered" and e.patient == 6000


def test_audit_verdicts_and_tolerance():
    p = plan()
    l = [line("a", Kind.LAB, 10000), line("b", Kind.LAB, 10000), line("c", Kind.LAB, 10000)]
    before = Accumulators(deductible_met=200000)
    eob = {"a": EobLine("a", 5000, coinsurance=1000, plan_paid=4000, patient=1000),      # right
           "b": EobLine("b", 5000, coinsurance=1501, plan_paid=3499, patient=1501),      # 501 too much
           "c": EobLine("c", 5000, coinsurance=499, plan_paid=4501, patient=499)}        # 501 too little
    a = audit(l, eob, p, Encounter(), before)
    assert [x.verdict for x in a.lines] == [Verdict.CORRECT, Verdict.OVERCHARGED, Verdict.UNDERCHARGED]
    assert a.overcharged == 0      # the undercharge offsets the overcharge: the family's total is honest
    assert a.lines[1].at_stake == 501


def test_eob_that_does_not_add_up_is_a_question():
    l = [line("a", Kind.LAB, 10000)]
    eob = {"a": EobLine("a", 5000, coinsurance=1000, plan_paid=3000, patient=1000)}
    a = audit(l, eob, plan(), Encounter(), Accumulators(deductible_met=200000))
    assert any("does not match" in q for q in a.questions)


def test_missing_allowed_amount_is_unverifiable():
    l = [line("a", Kind.LAB, 10000)]
    a = audit(l, {"a": EobLine("a", None, patient=10000)}, plan(), Encounter())
    assert a.lines[0].verdict == Verdict.UNVERIFIABLE and a.questions
