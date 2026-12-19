"""Write case.json for the six synthetic California cases, then check each against hand arithmetic.

Every person, hospital, doctor, pharmacy, plan and insurer here is fictional. Amounts are in cents.

The EOB in each case is the plan's statement as issued, mistakes included. The "expected" block was worked out
by hand (the arithmetic is in the comments) and is only cross-checked against golden.rules here: the rules
engine does not produce it.

    python scripts/make_cases.py           # write data/cases/*/case.json and check them
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOTE = "Synthetic demo case. Every person, provider, plan and company in it is fictional."


def D(s: str) -> int:
    """Dollars as written ("2,100.00") -> cents."""
    whole, _, frac = s.replace(",", "").partition(".")
    return int(whole) * 100 + int((frac or "0").ljust(2, "0"))


def B(id, date, code, desc, kind, billed, provider="", network="in", **kw):
    return {"id": id, "date": date, "code": code, "description": desc, "kind": kind, "billed": D(billed),
            "provider": provider, "network": network, **kw}


def E(line_id, allowed, *, network="in", ded="0", copay="0", coins="0", not_covered="0", remark=""):
    a, d, c, k, n = D(allowed), D(ded), D(copay), D(coins), D(not_covered)
    return {"line_id": line_id, "allowed": a, "network": network, "deductible": d, "copay": c, "coinsurance": k,
            "not_covered": n, "plan_paid": a - d - c - k - (n if a else 0), "patient": d + c + k + n, "remark": remark}


def case(id, family, patient, facility, plan, encounter, bill, eob, expected, grievance=None):
    return {"id": id, "synthetic": True, "note": NOTE, "family": family, "patient": patient, "facility": facility,
            "plan": plan, "encounter": encounter, "bill": bill, "eob": eob,
            "grievance": grievance or {"sent_to_plan": None, "reply_received": False}, "expected": expected}


POPPY = "poppy_state_valley_hmo_2000.txt"
REDWOOD = "redwood_coast_ppo_3500.txt"
SEQUOIA = "sequoia_bay_hmo_1500.txt"

# c1 Fresno. Emergency appendectomy, admitted. Poppy State HMO: $2,000 deductible, 20%, $400 ER copay waived if admitted.
# Nothing paid toward the deductible this year.
#   The plan should have charged (in EOB order):
#   L1 ER, allowed 2,100: no copay (admitted); 2,000 deductible + 20% of 100 = 20       -> 2,020.00
#   L2 CT 610 x 20% = 122.00 · L3 lab 92 x 20% = 18.40 · L4 room 5,200 -> 1,040.00 · L5 OR 6,800 -> 1,360.00
#   L6 pharmacy 540 -> 108.00 · L7 surgeon 1,350 -> 270.00
#   L8 anesthesia, out-of-network but emergency care: in-network 20% of 980 = 196.00
#   L9 admission kit: not covered, 45.00
#   total 2,020 + 122 + 18.40 + 1,040 + 1,360 + 108 + 270 + 196 + 45 = 5,179.40
# The EOB as issued: a $400 ER copay plus 1,700 deductible on L1 (2,100), the last 300 of the deductible on L2
# (300 + 20% of 310 = 362), and L8 not covered as out-of-network (980). Total 6,283.40.
#   overcharged 6,283.40 - 5,179.40 = 1,104.00   (= L1 80 + L2 240 + L8 784)
#   the anesthesia group billed 3,100 and may collect only 196: 2,904.00 is not owed.
# Fair pricing: household of 3, income $41,000 -> 400% FPL is 4 x 27,320 = 109,280, so within it. Her share of the
# hospital's own charges (L1-L6, L9) is 2,020 + 122 + 18.40 + 1,040 + 1,360 + 108 + 45 = 4,713.40, above 10% of
# income (4,100): "high medical costs", so she can apply for the hospital's discount payment program.
c1 = case(
    "c1_maria",
    {"contact": "María Hernández (self)", "language": "es", "city": "Fresno", "household": {"size": 3, "income": D("41,000")}},
    {"name": "María Hernández", "age": 47},
    {"name": "Valley Oak Medical Center, Fresno (fictional)", "network": "in", "account": "VO-2026-118734"},
    {"eoc": POPPY, "member_id": "PSH-4471902"},
    {"type": "Emergency, admitted as inpatient", "emergency": True, "admitted": True, "from": "2026-10-03",
     "to": "2026-10-05", "diagnosis": "Acute appendicitis (K35.80)", "consent_to_out_of_network": False},
    [B("L1", "2026-10-03", "0450", "Emergency room visit, level 4", "er", "3,850.00"),
     B("L2", "2026-10-03", "74177", "CT abdomen and pelvis with contrast", "imaging", "2,940.00"),
     B("L3", "2026-10-03", "0300", "Laboratory: metabolic panel and blood count", "lab", "486.00"),
     B("L4", "2026-10-03", "0120", "Room and board, semi-private, 2 days", "room", "9,800.00"),
     B("L5", "2026-10-04", "0360", "Operating room services", "facility", "14,200.00"),
     B("L6", "2026-10-04", "0250", "Pharmacy", "pharmacy", "1,960.00"),
     B("L7", "2026-10-04", "44970", "Laparoscopic appendectomy, surgeon", "professional", "4,200.00",
       provider="Dr. Elena Ruiz, MD (fictional)"),
     B("L8", "2026-10-04", "00840", "Anesthesia for abdominal surgery", "anesthesia", "3,100.00",
       provider="Central Valley Anesthesia Partners (fictional)", network="out"),
     B("L9", "2026-10-03", "0997", "Admission kit and toiletries", "comfort", "45.00")],
    {"claim_no": "PSH-26-0099812", "date": "2026-11-12", "before": {"deductible_met": 0, "oop_met": 0},
     "lines": [E("L1", "2,100.00", copay="400.00", ded="1,700.00", remark="ER copay applied"),
               E("L2", "610.00", ded="300.00", coins="62.00"),
               E("L3", "92.00", coins="18.40"),
               E("L4", "5,200.00", coins="1,040.00"),
               E("L5", "6,800.00", coins="1,360.00"),
               E("L6", "540.00", coins="108.00"),
               E("L7", "1,350.00", coins="270.00"),
               E("L8", "980.00", network="out", not_covered="980.00", remark="Out-of-network provider: not covered by your HMO"),
               E("L9", "0", not_covered="45.00", remark="Personal comfort item: not covered")]},
    {"expected_patient": D("5,179.40"), "eob_patient": D("6,283.40"), "overcharged": D("1,104.00"),
     "causes": ["er_copay_admitted", "knock_on", "emergency_out_of_network"],
     "surprise_not_owed": D("2,904.00"), "fair_pricing_eligible": True},
)

# c2 San Jose. Scheduled knee arthroscopy at an in-network surgery center; the anesthesiologist is out of network
# and Kevin signed no consent form. Redwood Coast PPO (CDI, large group): in-network deductible $3,500 already met,
# $4,120 of the $7,000 out-of-pocket maximum met; out-of-network deductible $7,000, none met.
#   L1 facility 7,900 x 20% = 1,580.00 · L2 surgeon 1,850 x 20% = 370.00 · L4 brace 310 x 20% = 62.00
#   L3 anesthesia: AB 72, in-network cost sharing: 1,120 x 20% = 224.00
#   total 2,236.00 (within the 2,880 left of the maximum)
# The EOB processed L3 as out-of-network: all 1,120 to the out-of-network deductible. Total 3,132.00.
#   overcharged 896.00; the anesthesia group billed 2,800 and may collect 224: 2,576.00 not owed.
c2 = case(
    "c2_kevin",
    {"contact": "Kevin O'Brien (self)", "language": "en", "city": "San Jose", "household": None},
    {"name": "Kevin O'Brien", "age": 52},
    {"name": "Coyote Creek Surgery Center, San Jose (fictional)", "network": "in", "account": "CCSC-77120"},
    {"eoc": REDWOOD, "member_id": "RCI-880312-01"},
    {"type": "Outpatient surgery, scheduled", "emergency": False, "admitted": False, "from": "2026-08-19",
     "to": "2026-08-19", "diagnosis": "Tear of medial meniscus, right knee (S83.241A)", "consent_to_out_of_network": False},
    [B("L1", "2026-08-19", "29881", "Outpatient surgery facility fee: knee arthroscopy with meniscectomy", "facility", "18,400.00"),
     B("L2", "2026-08-19", "29881", "Surgeon: knee arthroscopy with meniscectomy", "professional", "5,600.00",
       provider="Dr. Marcus Lee, MD (fictional)"),
     B("L3", "2026-08-19", "01400", "Anesthesia for knee surgery", "anesthesia", "2,800.00",
       provider="Bayside Anesthesia Group (fictional)", network="out"),
     B("L4", "2026-08-19", "L1832", "Knee brace, hinged", "dme", "640.00")],
    {"claim_no": "RCI-26-5530147", "date": "2026-09-24",
     "before": {"deductible_met": D("3,500.00"), "oop_met": D("4,120.00"), "oon_deductible_met": 0, "oon_oop_met": 0},
     "lines": [E("L1", "7,900.00", coins="1,580.00"),
               E("L2", "1,850.00", coins="370.00"),
               E("L3", "1,120.00", network="out", ded="1,120.00", remark="Out-of-network deductible applied"),
               E("L4", "310.00", coins="62.00")]},
    {"expected_patient": D("2,236.00"), "eob_patient": D("3,132.00"), "overcharged": D("896.00"),
     "causes": ["surprise_bill"], "surprise_not_owed": D("2,576.00"), "fair_pricing_eligible": False},
)

# c3 Westminster. Pneumonia, admitted through the ER. Sequoia Bay HMO (DMHC, small group): $1,500 deductible
# (met), 30%, $6,000 out-of-pocket maximum with $5,240 met before this claim, so $760 left.
#   L1 ER 1,650: copay waived (admitted), 30% = 495.00; 265.00 left of the maximum
#   L2 room 8,400: 30% would be 2,520, but only 265.00 is left -> 265.00; the maximum is now reached
#   L3-L7: nothing (pharmacy 910, respiratory therapy 390, x-ray 95, lab 260, hospitalist 610)
#   L8 television and telephone: not covered, 60.00
#   total 495 + 265 + 60 = 820.00
# The EOB charged 30% on every line, as if the maximum were not reached (the EOB itself prints $5,240 of $6,000 met):
#   495 + 2,520 + 273 + 117 + 28.50 + 78 + 183 + 60 = 3,754.50 -> overcharged 2,934.50
c3 = case(
    "c3_linh",
    {"contact": "Trần Minh (son)", "language": "vi", "city": "Westminster", "household": {"size": 2, "income": D("58,000")}},
    {"name": "Nguyễn Thị Linh", "age": 61},
    {"name": "Harbor Lights Medical Center, Westminster (fictional)", "network": "in", "account": "HL-551920"},
    {"eoc": SEQUOIA, "member_id": "SHP-2210457"},
    {"type": "Emergency, admitted as inpatient", "emergency": True, "admitted": True, "from": "2026-11-02",
     "to": "2026-11-06", "diagnosis": "Pneumonia, unspecified organism (J18.9)", "consent_to_out_of_network": False},
    [B("L1", "2026-11-02", "0450", "Emergency room visit, level 5", "er", "4,100.00"),
     B("L2", "2026-11-02", "0120", "Room and board, 4 days", "room", "16,800.00"),
     B("L3", "2026-11-02", "0250", "Pharmacy", "pharmacy", "3,240.00"),
     B("L4", "2026-11-03", "0410", "Respiratory therapy", "therapy", "1,180.00"),
     B("L5", "2026-11-02", "71046", "Chest x-ray, 2 views", "imaging", "420.00"),
     B("L6", "2026-11-02", "0300", "Laboratory", "lab", "1,350.00"),
     B("L7", "2026-11-02", "99223", "Hospitalist: admission and daily visits", "professional", "1,640.00",
       provider="Dr. Anh Pham, MD (fictional)"),
     B("L8", "2026-11-02", "0994", "Television and telephone", "comfort", "60.00")],
    {"claim_no": "SHP-26-3318806", "date": "2026-12-01", "before": {"deductible_met": D("1,500.00"), "oop_met": D("5,240.00")},
     "lines": [E("L1", "1,650.00", coins="495.00"),
               E("L2", "8,400.00", coins="2,520.00"),
               E("L3", "910.00", coins="273.00"),
               E("L4", "390.00", coins="117.00"),
               E("L5", "95.00", coins="28.50"),
               E("L6", "260.00", coins="78.00"),
               E("L7", "610.00", coins="183.00"),
               E("L8", "0", not_covered="60.00", remark="Personal comfort item: not covered")]},
    {"expected_patient": D("820.00"), "eob_patient": D("3,754.50"), "overcharged": D("2,934.50"),
     "causes": ["oop_max"], "surprise_not_owed": 0, "fair_pricing_eligible": False},
)

# c4 Los Angeles. A screening colonoscopy; a polyp was removed. Poppy State HMO, nothing met this year.
# A polyp removed during a screening colonoscopy, the anesthesia and the pathology exam of the polyp are part of the
# preventive screening: no cost sharing from in-network providers. Expected total 0.00.
# The EOB re-coded it as diagnostic: deductible on L1 (1,480) and L2 (520, which completes the 2,000), then 20% on
# L3 (360 -> 72.00) and L4 (85 -> 17.00). Total 2,089.00 -> overcharged 2,089.00.
c4 = case(
    "c4_rosa",
    {"contact": "Rosa Martínez (self)", "language": "es", "city": "Los Angeles", "household": None},
    {"name": "Rosa Martínez", "age": 52},
    {"name": "Mission Bell Endoscopy Center, Los Angeles (fictional)", "network": "in", "account": "MBE-30981"},
    {"eoc": POPPY, "member_id": "PSH-6620815"},
    {"type": "Outpatient, preventive screening", "emergency": False, "admitted": False, "from": "2026-09-15",
     "to": "2026-09-15", "diagnosis": "Encounter for screening for malignant neoplasm of colon (Z12.11); one polyp removed",
     "consent_to_out_of_network": False},
    [B("L1", "2026-09-15", "45385", "Facility fee: screening colonoscopy with polyp removal", "facility", "4,600.00", preventive=True),
     B("L2", "2026-09-15", "45385", "Gastroenterologist: colonoscopy with polyp removal", "professional", "1,900.00",
       provider="Dr. Sofia Alvarez, MD (fictional)", preventive=True),
     B("L3", "2026-09-15", "00812", "Anesthesia for screening colonoscopy", "anesthesia", "1,100.00",
       provider="Westside Anesthesia Medical Group (fictional)", preventive=True),
     B("L4", "2026-09-15", "88305", "Pathology: polyp tissue exam", "lab", "410.00",
       provider="Pacific Pathology Associates (fictional)", preventive=True)],
    {"claim_no": "PSH-26-0081177", "date": "2026-10-20", "before": {"deductible_met": 0, "oop_met": 0},
     "lines": [E("L1", "1,480.00", ded="1,480.00", remark="Diagnostic: polyp removed"),
               E("L2", "520.00", ded="520.00", remark="Diagnostic: polyp removed"),
               E("L3", "360.00", coins="72.00", remark="Diagnostic: polyp removed"),
               E("L4", "85.00", coins="17.00", remark="Diagnostic: polyp removed")]},
    {"expected_patient": 0, "eob_patient": D("2,089.00"), "overcharged": D("2,089.00"),
     "causes": ["preventive"], "surprise_not_owed": 0, "fair_pricing_eligible": False},
)

# c5 Oakland. Insulin. Redwood Coast PPO, large group: California's $35 cap for a 30-day supply applies from
# 1 January 2026. The pharmacy charged the $75 preferred-brand copay for each 30-day fill and $150 for a 90-day
# mail-order fill.
#   expected: 4 x 35 + 105 (3 x 35 for 90 days) + 10 (metformin, generic) = 255.00
#   EOB:      4 x 75 + 150 + 10 = 460.00 -> overcharged 205.00
INS = "Insulin glargine pens, 5 x 3 mL"
c5 = case(
    "c5_jun",
    {"contact": "陈军 Chen Jun (self)", "language": "zh", "city": "Oakland", "household": None},
    {"name": "Chen Jun", "age": 58},
    {"name": "Lake Merritt Pharmacy, Oakland (fictional)", "network": "in", "account": "RX-40417"},
    {"eoc": REDWOOD, "member_id": "RCI-771045-02"},
    {"type": "Prescription drugs", "emergency": False, "admitted": False, "from": "2026-07-02", "to": "2026-11-02",
     "diagnosis": "Type 2 diabetes (E11.9)", "consent_to_out_of_network": False},
    [B("L1", "2026-07-02", "NDC 0088-2220-05", f"{INS}, 30-day supply", "rx", "342.00", insulin=True, days_supply=30, rx_tier="brand"),
     B("L2", "2026-07-02", "NDC 0093-1048-01", "Metformin 500 mg tablets, 30-day supply", "rx", "18.00", days_supply=30, rx_tier="generic"),
     B("L3", "2026-08-01", "NDC 0088-2220-05", f"{INS}, 30-day supply", "rx", "342.00", insulin=True, days_supply=30, rx_tier="brand"),
     B("L4", "2026-09-01", "NDC 0088-2220-05", f"{INS}, 30-day supply", "rx", "342.00", insulin=True, days_supply=30, rx_tier="brand"),
     B("L5", "2026-10-01", "NDC 0088-2220-05", f"{INS}, 30-day supply", "rx", "342.00", insulin=True, days_supply=30, rx_tier="brand"),
     B("L6", "2026-11-02", "NDC 0088-2220-05", "Insulin glargine pens, 15 x 3 mL, 90-day supply by mail order", "rx", "1,026.00",
       insulin=True, days_supply=90, rx_tier="brand")],
    {"claim_no": "RCI-RX-26-H2", "date": "2026-11-30",
     "before": {"deductible_met": D("1,210.00"), "oop_met": D("1,890.00"), "oon_deductible_met": 0, "oon_oop_met": 0},
     "lines": [E("L1", "286.40", copay="75.00"), E("L2", "12.60", copay="10.00"), E("L3", "286.40", copay="75.00"),
               E("L4", "286.40", copay="75.00"), E("L5", "286.40", copay="75.00"), E("L6", "859.20", copay="150.00")]},
    {"expected_patient": D("255.00"), "eob_patient": D("460.00"), "overcharged": D("205.00"),
     "causes": ["insulin_cap"], "surprise_not_owed": 0, "fair_pricing_eligible": False},
)

# c6 Sacramento. Cellulitis, admitted through the ER. Sequoia Bay HMO, nothing met this year. The EOB is right:
#   L1 ER 1,400: copay waived (admitted); all 1,400 to the deductible -> 1,400.00 (100 of the deductible left)
#   L2 room 6,150: 100 + 30% of 6,050 = 1,815 -> 1,915.00 · L3 pharmacy 820 -> 246.00 · L4 lab 180 -> 54.00
#   L5 and L6, the same blood count twice on 22 September: 28 -> 8.40 each · L7 hospitalist 470 -> 141.00
#   total 3,772.80; the EOB says the same, so there is nothing to ask the plan for.
# Questions for the hospital: was the blood count done twice? And fair pricing: household of 4, income $34,500
# (105% of the 2026 guideline of 33,000). His share of the hospital's own charges (L1-L6) is 3,631.80, above 10%
# of income (3,450): he can apply for the hospital's discount payment program.
c6 = case(
    "c6_daniel",
    {"contact": "Daniel Okafor (self)", "language": "en", "city": "Sacramento", "household": {"size": 4, "income": D("34,500")}},
    {"name": "Daniel Okafor", "age": 39},
    {"name": "Capitol Park Hospital, Sacramento (fictional)", "network": "in", "account": "CPH-0092217"},
    {"eoc": SEQUOIA, "member_id": "SHP-3390012"},
    {"type": "Emergency, admitted as inpatient", "emergency": True, "admitted": True, "from": "2026-09-21",
     "to": "2026-09-24", "diagnosis": "Cellulitis of right lower limb (L03.115)", "consent_to_out_of_network": False},
    [B("L1", "2026-09-21", "0450", "Emergency room visit, level 4", "er", "3,200.00"),
     B("L2", "2026-09-21", "0120", "Room and board, 3 days", "room", "11,700.00"),
     B("L3", "2026-09-21", "0250", "Pharmacy: IV antibiotics", "pharmacy", "2,860.00"),
     B("L4", "2026-09-21", "0300", "Laboratory panel", "lab", "940.00"),
     B("L5", "2026-09-22", "85025", "Blood count (CBC) with differential", "lab", "142.00"),
     B("L6", "2026-09-22", "85025", "Blood count (CBC) with differential", "lab", "142.00"),
     B("L7", "2026-09-21", "99222", "Hospitalist: admission and daily visits", "professional", "1,280.00",
       provider="Dr. Priya Shah, MD (fictional)")],
    {"claim_no": "SHP-26-2201934", "date": "2026-10-28", "before": {"deductible_met": 0, "oop_met": 0},
     "lines": [E("L1", "1,400.00", ded="1,400.00"),
               E("L2", "6,150.00", ded="100.00", coins="1,815.00"),
               E("L3", "820.00", coins="246.00"),
               E("L4", "180.00", coins="54.00"),
               E("L5", "28.00", coins="8.40"),
               E("L6", "28.00", coins="8.40"),
               E("L7", "470.00", coins="141.00")]},
    {"expected_patient": D("3,772.80"), "eob_patient": D("3,772.80"), "overcharged": 0,
     "causes": [], "surprise_not_owed": 0, "fair_pricing_eligible": True, "duplicates": 1},
)

CASES = [c1, c2, c3, c4, c5, c6]


def check(c: dict) -> list[str]:
    """Cross-check a case's hand arithmetic against the rules engine."""
    from golden.pipeline import run_typed
    r = run_typed(c)
    a, x = r["audit"], c["expected"]
    bad = []
    for k in ("expected_patient", "eob_patient", "overcharged"):
        if a[k] != x[k]:
            bad.append(f"{k}: engine {a[k]} != hand {x[k]}")
    if a["causes"] != x["causes"]:
        bad.append(f"causes: engine {a['causes']} != hand {x['causes']}")
    not_owed = sum(s["not_owed"] for s in a["surprise_bills"])
    if not_owed != x["surprise_not_owed"]:
        bad.append(f"surprise not owed: engine {not_owed} != hand {x['surprise_not_owed']}")
    fp = (r.get("fair_pricing") or {}).get("eligible", False)
    if fp != x["fair_pricing_eligible"]:
        bad.append(f"fair pricing: engine {fp} != hand {x['fair_pricing_eligible']}")
    return bad


def main() -> int:
    failures = 0
    for c in CASES:
        d = ROOT / "data" / "cases" / c["id"]
        (d / "inputs").mkdir(parents=True, exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n")
        bad = check(c)
        failures += bool(bad)
        print(f"{c['id']}: " + ("OK" if not bad else "MISMATCH " + "; ".join(bad)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
