# Golden: a California family's health claim, checked line by line

**Live demo:** [xs507fnxzlmy.vercel.app](https://xs507fnxzlmy.vercel.app) (the claims desk, with the six synthetic cases)

Built for the Tech for Good: Smarter Communities 2026 hackathon
by Tech for Good California. **Track: AI Agents for Public Services.**

- **Workflow:** A patient advocate, insurance broker or family member looks after a hospital claim from the day a
  procedure is scheduled to the day the plan pays. Today someone reads the plan's Explanation of Benefits (EOB) against
  a long Evidence of Coverage by hand, guesses which charges are wrong, and usually just pays.
- **Input:** What a family actually has: the EOB as a PDF, phone photos of the hospital bill and of any doctor's bill,
  and the plan's Evidence of Coverage (EOC).
- **Action:** Golden rebuilds the claim line by line. It works out what the family should owe under the plan's own
  deductible, coinsurance, copays and out-of-pocket maximum, and under California and federal law: surprise-bill
  protection, free preventive care, and the $35 insulin cap. It explains the result in the family's language (Spanish,
  Chinese, Vietnamese, Tagalog, Korean or English), drafts the
  grievance to the plan and the letter to an out-of-network provider, and drafts the complaint to the DMHC or the
  Department of Insurance, held until the plan has had its 30 days. It also checks whether the family can ask the
  hospital for help under the Hospital Fair Pricing Act. Nothing is sent until a person approves it.
- **Where the money is decided:** [`golden/rules.py`](golden/rules.py), in plain Python, to the cent. Models read the
  documents and sort the lines; no model touches a dollar.

## The claims desk

`index.html` is the advisor's view of a run: one static page, no server (live demo linked at the top).

![Case 1: every line of the EOB checked, two lines overcharged](screenshots/audit.png)

| The letters, ready for approval | The family's follow-up questions, in Spanish |
|---|---|
| ![Grievance letter to the plan](screenshots/letters.png) | ![Conversation with the family](screenshots/conversation.png) |

![Before you schedule: $2,236 without signing anything, up to $4,812 if the consent form is signed](screenshots/before_you_schedule.png)

## The six demo cases

All synthetic: every person, provider, plan and company is fictional. `python -m golden.demo` runs them, with no key.

| Case | What went wrong | EOB says | Plan and law say | Overcharged |
|---|---|---|---|---|
| María, Fresno (Spanish) | A $400 ER copay although she was admitted; out-of-network anesthesia for an emergency appendectomy denied | $6,283.40 | $5,179.40 | **$1,104.00**, and $2,904.00 of the anesthesia bill not owed |
| Kevin, San Jose (English) | An out-of-network anesthesiologist at an in-network surgery center; he signed no consent (AB 72) | $3,132.00 | $2,236.00 | **$896.00**, and $2,576.00 not owed |
| Linh, Westminster (Vietnamese) | Coinsurance charged on every line after she had reached her out-of-pocket maximum | $3,754.50 | $820.00 | **$2,934.50** |
| Rosa, Los Angeles (Spanish) | A screening colonoscopy re-coded as diagnostic because a polyp was removed | $2,089.00 | $0.00 | **$2,089.00** |
| Jun, Oakland (Chinese) | Insulin charged $75 a month; California's cap for his plan is $35 | $460.00 | $255.00 | **$205.00** |
| Daniel, Sacramento (English) | Nothing: the EOB is right, and Golden says so. A duplicate blood test and the hospital's discount program are questions for the hospital | $3,772.80 | $3,772.80 | $0.00 |

Each case's expected numbers were worked out by hand in [`scripts/make_cases.py`](scripts/make_cases.py), with the
arithmetic in the comments, and the engine is checked against them; it does not produce them.

## What Golden checks

| Rule | Source | Where |
|---|---|---|
| Deductible, coinsurance, copays, out-of-pocket maximum | The plan's own EOC, read with regular expressions; every quoted sentence is checked word for word against the document | [`golden/eoc.py`](golden/eoc.py) |
| ER copay waived when admitted | The plan's EOC | [`golden/rules.py`](golden/rules.py) |
| Out-of-network emergency care costs the in-network share | Federal No Surprises Act; Health and Safety Code 1371.4 | `golden/rules.py` |
| Out-of-network doctor at an in-network facility, no consent: in-network share | California AB 72 (Health and Safety Code 1371.9; Insurance Code 10112.8) | `golden/rules.py` |
| Preventive care from in-network providers is free | Affordable Care Act; Health and Safety Code 1367.002 | `golden/rules.py`, [`golden/classify.py`](golden/classify.py) |
| Insulin at most $35 for a 30-day supply | California SB 40 (2025): large group plans from 2026, individual and small group from 2027 | `golden/rules.py` |
| Discount payment for patients at or below 400% of the poverty level with high medical costs; 180 days before collections | Hospital Fair Pricing Act, as amended by AB 1020 | [`golden/fair_pricing.py`](golden/fair_pricing.py) |
| Grievance first; the DMHC or CDI after 30 days, within 6 months of the plan's decision | DMHC and CDI complaint processes | [`golden/drafts.py`](golden/drafts.py) |
| The same charge billed twice on the same day | The bill itself | `golden/rules.py` |

Every legal value is in [`rules.yaml`](rules.yaml) with its source. Laws change: check the current text before relying
on a date or an amount. Golden is not legal advice.

## How it works

```
EOB (PDF) ─────────┐  docling                         ┌─ audit, line by line (rules.py)
Plan EOC (PDF) ────┤  docling ── eoc.py: rules + quotes ┤─ hospital: duplicates, fair pricing
Bill photos ───────┘  GLM-OCR, LightOnOCR if the rows   ├─ messages: English from code → translated
                      don't add up to the total         │    → numbers checked → back-translated → guarded
                                                        └─ letters: grievance, complaint (held), provider, hospital
                      classify.py: billing code → keywords → reranker
```

Every model call goes to Superlinked SIE through [`golden/sie.py`](golden/sie.py), with a ledger of each call and a disk
cache, so a rerun costs nothing.

| Step | Model on SIE |
|---|---|
| Bill photos | `zai-org/GLM-OCR`; `lightonai/LightOnOCR-3-4B` re-reads when the rows don't add up to the bill's total |
| EOB and EOC PDFs | `docling` |
| Lines with no usable billing code; the family's follow-up messages | `BAAI/bge-m3`, `Qwen/Qwen3-Reranker-4B` |
| Messages in the family's language, and back | `tencent/Hy-MT2-1.8B` |
| Safety check on every outgoing message | `Qwen/Qwen3Guard-Gen-4B` |

Safeguards that do not depend on a model:

- **A bill photo is trusted only if its rows add up to its own total.** Otherwise a second OCR model reads it; if that
  fails too, Golden asks for a clearer photo rather than audit numbers it may have misread.
- **A translated message keeps every number.** If a translation changes an amount, the message is held.
- **Golden asks instead of guessing:** an EOB with no allowed amount, an EOB whose columns don't add up, a missing
  year-to-date total, whether the family signed an out-of-network consent form.
- **Golden says when the plan is right** (case 6), and when the plan charged the family *less* than it could have.
- **Every run is sealed:** `seal.json` holds the SHA-256 of each input document and each letter, signed with Ed25519.
  `python -m golden.seal verify runs/<run>/c1_maria data/cases/c1_maria/inputs` says whether anything changed.

## Run it

```bash
uv venv --python 3.12 .venv && uv pip install -e ".[dev]"
python -m pytest -q tests          # 84 tests, no key needed
python scripts/make_cases.py       # the six cases against hand arithmetic
python -m golden.demo              # all six cases, letters and case 1's conversation, into runs/
python scripts/build_site.py       # index.html: the claims desk, from the newest run
python -m golden.estimate data/cases/c2_kevin    # before surgery: $2,236.00, or $4,812.00 if he signs the consent
```

With an `SIE_API_KEY` in `.env`, `python -m golden.demo --live` reads every document with SIE instead of the typed
case, and the messages are translated, checked and guarded. Without a key, every message is kept as an *offline draft*
that cannot be approved until it has been through those checks.

## Deploy the claims desk

The page is static, so it can go on any static host. To redeploy on Vercel, from the project folder:

```bash
vercel          # a preview deployment
vercel --prod   # production
```

`vercel.json` tells Vercel there is nothing to build, and `.vercelignore` uploads only `index.html` and `data/`
(the case documents the page links to). The Python code, the runs and `.env` never leave your machine. The agent
itself is a command-line program, not a web service, so it is not deployed: run it locally and rebuild the page.

## What is tested, and what is not

- **Tested (84 tests):** every rule on hand-worked claims; the six cases against hand arithmetic; 2,500 random claims
  against invariants (never negative, never above the allowed amount, never past the out-of-pocket maximum, an EOB
  that follows the rules is never called wrong); EOC reading and quote checks; parsing of EOB and bill tables in the
  shapes docling and OCR return, which gives the same audit as the typed cases; amounts written in Spanish and English words;
  the letters, deadlines and the 30-day hold; the seal.
- **Not yet measured:** the live reading of these documents by the SIE models, and the translation into each language.
  Those need a key and a real run, and no accuracy figure is claimed for them here.
- **Limits:** the EOB's allowed amounts are taken as given (Golden cannot know a plan's negotiated rates); one EOB per
  claim; the plan's own rules must be in its EOC in the phrasing `golden/eoc.py` reads, and a rule it cannot find is
  reported, not guessed.

## Layout

```
golden/       the agent: rules.py (money), eoc.py, classify.py, documents.py, pipeline.py, drafts.py,
              messages.py, conversation.py, estimate.py, fair_pricing.py, numbers.py, seal.py, sie.py
data/         six synthetic cases and three fictional plans' EOCs (see data/README.md)
scripts/      make_cases.py, make_docs.py, build_site.py
tests/        pytest suite
index.html    the claims desk (built by scripts/build_site.py; vercel.json and .vercelignore deploy it)
screenshots/  the pictures in this README
seal_public_key.txt   the public key that checks a run's seal
runs/         the committed demo run
```
