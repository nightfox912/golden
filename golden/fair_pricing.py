"""California's Hospital Fair Pricing Act: can the family ask the hospital for its discount payment program?

Health and Safety Code 127400 and following, as amended by AB 1020 (2021). A patient at or below 400% of the
federal poverty level who is uninsured, or insured with "high medical costs", is eligible for the hospital's
charity care or discount payment policy. High medical costs, in the sense used here: the patient's out-of-pocket
costs at the hospital above 10% of family income. The hospital must also wait 180 days after the first bill
before reporting the debt or suing, and offer an extended payment plan without interest.

This is a question for the hospital, never part of a claim against the plan. Golden works out eligibility in
plain Python and says what to ask for; the hospital decides.
"""

from __future__ import annotations

from golden.config import rules
from golden.money import usd


def poverty_line(household: int) -> int:
    """The 2026 federal poverty guideline for the 48 contiguous states, in dollars."""
    f = rules()["fair_pricing"]
    return f["fpl_2026_first_person"] + f["fpl_2026_each_additional"] * max(0, household - 1)


def check(household: int, income_cents: int, hospital_out_of_pocket: int, insured: bool = True) -> dict:
    f = rules()["fair_pricing"]
    line = poverty_line(household) * 100
    fpl_pct = round(100 * income_cents / line, 1)
    within = fpl_pct <= f["fpl_pct_limit"]
    threshold = income_cents * f["high_cost_income_pct"] // 100
    high_costs = hospital_out_of_pocket > threshold
    eligible = within and (high_costs or not insured)
    if eligible:
        why = (f"Household of {household} with income of {usd(income_cents)}: {fpl_pct:g}% of the federal poverty level, "
               f"within the {f['fpl_pct_limit']}% limit. Your share of the hospital's charges, {usd(hospital_out_of_pocket)}, "
               f"is more than {f['high_cost_income_pct']}% of your income ({usd(threshold)}).")
    elif not within:
        why = f"Income is {fpl_pct:g}% of the federal poverty level, above the {f['fpl_pct_limit']}% limit."
    else:
        why = (f"Income is within the limit ({fpl_pct:g}% of the federal poverty level), but your share of the hospital's "
               f"charges ({usd(hospital_out_of_pocket)}) is not above {f['high_cost_income_pct']}% of income ({usd(threshold)}).")
    return {"eligible": eligible, "fpl_pct": fpl_pct, "household": household, "income": income_cents,
            "hospital_out_of_pocket": hospital_out_of_pocket, "high_cost_threshold": threshold, "why": why,
            "collections_wait_days": f["collections_wait_days"],
            "law": "California Hospital Fair Pricing Act (Health and Safety Code section 127400 and following, as amended by AB 1020)"}
