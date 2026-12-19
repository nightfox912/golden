from pathlib import Path

import pytest

from golden.eoc import read_eoc, verify_quote

EOCS = sorted((Path(__file__).resolve().parents[1] / "data" / "reference" / "eocs").glob("*.txt"))


@pytest.mark.parametrize("path", EOCS, ids=lambda p: p.stem)
def test_every_rule_is_read_and_every_quote_is_in_the_document(path):
    text = path.read_text()
    f = read_eoc(text)
    assert not f.missing and f.regulator in ("DMHC", "CDI") and f.market
    assert f.plan.deductible > 0 and f.plan.oop_max > 0 and f.plan.coinsurance_pct > 0
    assert all(verify_quote(q, text) for q in f.plan.quotes.values())


def test_the_three_plans():
    by = {p.stem: read_eoc(p.read_text()).plan for p in EOCS}
    poppy, redwood, sequoia = by["poppy_state_valley_hmo_2000"], by["redwood_coast_ppo_3500"], by["sequoia_bay_hmo_1500"]
    assert (poppy.deductible, poppy.oop_max, poppy.coinsurance_pct, poppy.er_copay) == (200000, 870000, 20, 40000)
    assert (redwood.regulator, redwood.market, redwood.out_of_network_covered) == ("CDI", "large_group", True)
    assert (redwood.oon_deductible, redwood.oon_coinsurance_pct, redwood.oon_oop_max) == (700000, 40, 1400000)
    assert sequoia.market == "small_group" and not sequoia.out_of_network_covered
    assert poppy.rx_copays == {"generic": {30: 1500, 90: 3000}, "brand": {30: 6000, 90: 12000}}


def test_a_changed_word_fails_verification():
    text = EOCS[0].read_text()
    q = read_eoc(text).plan.quotes["oop_max"]
    assert verify_quote(q, text.replace("\n", " "))
    assert not verify_quote(q.replace("$8,700", "$7,800"), text)
