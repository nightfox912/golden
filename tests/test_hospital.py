from golden import fair_pricing


def test_2026_poverty_line_matches_the_published_400_percent_figures():
    assert fair_pricing.poverty_line(1) * 4 == 63840
    assert fair_pricing.poverty_line(4) * 4 == 132000


def test_eligibility_needs_income_within_400_percent_and_high_costs():
    yes = fair_pricing.check(3, 4100000, 471340)          # c1: 150% FPL, share above 10% of income
    assert yes["eligible"] and yes["fpl_pct"] == 150.1
    low_cost = fair_pricing.check(3, 4100000, 300000)     # share below 10% of income
    assert not low_cost["eligible"]
    rich = fair_pricing.check(1, 9000000, 5000000)        # 564% FPL
    assert not rich["eligible"] and "above the 400% limit" in rich["why"]
    assert fair_pricing.check(1, 3000000, 0, insured=False)["eligible"]   # uninsured: income alone
