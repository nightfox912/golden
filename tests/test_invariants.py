"""Random claims against what must always hold, whatever the plan and the EOB."""
import random
from datetime import date

from golden.rules import Accumulators, EobLine, Encounter, Kind, Line, Plan, Verdict, audit, expected_shares

KINDS = [k for k in Kind if k not in (Kind.RX,)]


def random_claim(rnd: random.Random):
    p = Plan("P", "DMHC", rnd.choice(["individual", "small_group", "large_group"]), deductible=rnd.randrange(0, 600001, 5000),
             oop_max=rnd.randrange(200000, 1060001, 10000), coinsurance_pct=rnd.choice([0, 10, 20, 30, 40]),
             er_copay=rnd.choice([0, 25000, 40000]), er_copay_waived_if_admitted=rnd.random() < 0.8,
             out_of_network_covered=rnd.random() < 0.4, oon_deductible=rnd.randrange(0, 1000001, 10000),
             oon_coinsurance_pct=rnd.choice([30, 40, 50]))
    enc = Encounter(emergency=rnd.random() < 0.4, admitted=rnd.random() < 0.5, facility_network=rnd.choice(["in", "in", "out"]),
                    consent_to_out_of_network=rnd.random() < 0.2)
    before = Accumulators(deductible_met=rnd.randrange(0, p.deductible + 1, 100) if p.deductible else 0,
                          oop_met=rnd.randrange(0, p.oop_max + 1, 100))
    lines, allowed = [], {}
    for i in range(rnd.randint(1, 12)):
        billed = rnd.randrange(1000, 3000001)
        kind = rnd.choice(KINDS)
        lines.append(Line(f"L{i}", date(2026, 5, 1), f"line {i}", kind, billed, network=rnd.choice(["in", "in", "out"]),
                          provider="" if rnd.random() < 0.5 else "Dr", preventive=rnd.random() < 0.1))
        allowed[f"L{i}"] = 0 if kind == Kind.COMFORT else rnd.randrange(0, billed + 1)
    return p, enc, before, lines, allowed


def test_shares_are_never_negative_and_never_above_allowed_or_the_maximum():
    rnd = random.Random(7)
    for _ in range(2500):
        p, enc, before, lines, allowed = random_claim(rnd)
        exp = expected_shares(lines, allowed, p, enc, before)
        in_network_total = 0
        for e in exp:
            assert e.patient is not None and e.patient >= 0
            if e.tier == "in":
                assert e.patient <= e.allowed and e.plan_pays >= 0
                assert e.provider_may_collect == e.patient          # in-network rules: no balance bill
                in_network_total += e.patient
            if e.tier == "not_covered":
                assert e.patient == e.billed
        assert before.oop_met + in_network_total <= max(p.oop_max, before.oop_met)


def test_order_of_lines_does_not_change_the_total_when_one_coinsurance_rate_applies():
    rnd = random.Random(11)
    for _ in range(500):
        p, enc, before, lines, allowed = random_claim(rnd)
        lines = [l for l in lines if l.network == "in" and l.kind not in (Kind.ER, Kind.COMFORT)]
        a = sum(e.patient for e in expected_shares(lines, allowed, p, enc, before))
        b = sum(e.patient for e in expected_shares(lines[::-1], allowed, p, enc, before))
        assert abs(a - b) <= len(lines)      # rounding to the cent, at most a cent a line


def test_an_eob_that_follows_the_rules_is_never_called_wrong():
    rnd = random.Random(3)
    for _ in range(1000):
        p, enc, before, lines, allowed = random_claim(rnd)
        exp = expected_shares(lines, allowed, p, enc, before)
        eob = {e.line_id: EobLine(e.line_id, e.allowed, "in" if e.tier == "in" else "out", e.deductible or 0, e.copay or 0,
                                  e.coinsurance or 0, e.not_covered or 0, e.plan_pays, e.patient) for e in exp}
        a = audit(lines, eob, p, enc, before)
        assert a.overcharged == 0 and all(l.verdict == Verdict.CORRECT for l in a.lines)


def test_overcharged_never_exceeds_the_sum_of_line_overcharges():
    rnd = random.Random(5)
    for _ in range(1000):
        p, enc, before, lines, allowed = random_claim(rnd)
        exp = expected_shares(lines, allowed, p, enc, before)
        eob = {e.line_id: EobLine(e.line_id, e.allowed, "in", patient=max(0, e.patient + rnd.randint(-5000, 5000)))
               for e in exp}
        a = audit(lines, eob, p, enc, before)
        assert 0 <= a.overcharged <= sum(l.at_stake for l in a.lines)
