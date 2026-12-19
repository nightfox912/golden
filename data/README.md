# Data

Everything here is synthetic. Every person, hospital, doctor, pharmacy, plan and company is fictional.

## `cases/`

Six claims, one folder each. `case.json` holds the case typed out (amounts in cents), the EOB as the plan issued
it, mistakes included, and the `expected` result, worked out by hand in `scripts/make_cases.py`. `inputs/` holds the
same case as documents, rendered by `scripts/make_docs.py`.

| Case | City | Language | Plan (regulator) | What went wrong | Family overcharged |
|---|---|---|---|---|---|
| `c1_maria` | Fresno | Spanish | Poppy State HMO (DMHC) | ER copay charged although admitted; out-of-network emergency anesthesia denied | $1,104.00, plus a $2,904.00 surprise bill not owed |
| `c2_kevin` | San Jose | English | Redwood Coast PPO (CDI) | Out-of-network anesthesiologist at an in-network surgery center, no consent (AB 72) | $896.00, plus $2,576.00 not owed |
| `c3_linh` | Westminster | Vietnamese | Sequoia Bay HMO (DMHC) | Coinsurance charged after the out-of-pocket maximum was reached | $2,934.50 |
| `c4_rosa` | Los Angeles | Spanish | Poppy State HMO (DMHC) | Screening colonoscopy re-coded as diagnostic because a polyp was removed | $2,089.00 |
| `c5_jun` | Oakland | Chinese | Redwood Coast PPO (CDI) | Insulin charged above the $35-a-month cap (SB 40, large group, 2026) | $205.00 |
| `c6_daniel` | Sacramento | English | Sequoia Bay HMO (DMHC) | Nothing: the EOB is right. A duplicate charge and fair-pricing help are questions for the hospital | $0.00 |

## `reference/eocs/`

Evidence of Coverage excerpts for the three fictional plans. Golden reads every rule from these with regular
expressions and quotes them word for word in its letters.
