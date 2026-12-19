"""Parsing what the models read: bill tables, the EOB header, codes and the photo total check."""
from pathlib import Path

import pytest

from golden import classify
from golden.documents import NeedsBetterPhoto, checked_photo, parse_bill, parse_eob_header
from golden.read import Reading
from golden.rules import Kind


@pytest.mark.parametrize("code,desc,kind", [
    ("0450", "Emergency room visit", Kind.ER), ("0120", "Room and board", Kind.ROOM), ("0997", "Admission kit", Kind.COMFORT),
    ("0994", "Television", Kind.COMFORT), ("00840", "Anesthesia", Kind.ANESTHESIA), ("74177", "CT abdomen", Kind.IMAGING),
    ("85025", "CBC", Kind.LAB), ("99223", "Hospitalist", Kind.PROFESSIONAL), ("L1832", "Knee brace", Kind.DME),
    ("29881", "Outpatient surgery facility fee: knee arthroscopy", Kind.FACILITY), ("29881", "Surgeon: knee arthroscopy", Kind.PROFESSIONAL),
    ("NDC 0088-2220-05", "Insulin glargine", Kind.RX), (None, "Guest meal tray", Kind.COMFORT), (None, "Semi-private room", Kind.ROOM)])
def test_codes_and_keywords(code, desc, kind):
    assert classify.classify(desc, code).kind == kind


def test_screening_codes_need_a_screening_diagnosis():
    assert classify.preventive("45385", "Encounter for screening for malignant neoplasm of colon (Z12.11)")
    assert classify.preventive("00812", "screening colonoscopy")
    assert not classify.preventive("45385", "Rectal bleeding (K62.5)")
    assert not classify.preventive("74177", "screening")


def test_ocr_bill_table_and_total():
    md = ("<table><tr><th>Date</th><th>Code</th><th>Description</th><th>Charges</th></tr>"
          "<tr><td>10/03/2026</td><td>0450</td><td>Emergency room visit</td><td>$3,850.00</td></tr>"
          "<tr><td>10/03/2026</td><td>0300</td><td>Laboratory</td><td>$486.00</td></tr>"
          "<tr><td></td><td></td><td>Total charges</td><td>$4,336.00</td></tr></table>")
    rows, total = parse_bill(md)
    assert [r["amount"] for r in rows] == [385000, 48600] and total == 433600 and rows[0]["code"] == "0450"


def test_pipe_table_without_outer_pipes():
    md = "Date | Code | Description | Charges\n10/03/2026 | 0450 | ER visit | 3,850.00\n | | Total charges | 3,850.00\n"
    rows, total = parse_bill(md)
    assert rows[0]["amount"] == 385000 and total == 385000


def test_a_photo_whose_rows_do_not_add_up_is_read_again_then_refused(monkeypatch, tmp_path):
    from PIL import Image
    p = tmp_path / "hospital_bill_photo.jpg"
    Image.new("RGB", (600, 800), "white").save(p)
    bad = Reading(p.name, "photo", "ocr", "| Description | Charges |\n|---|---|\n| ER | 3,850.00 |\n| Total | 4,850.00 |\n")
    monkeypatch.setattr("golden.documents.read_photo", lambda path, model=None, turn=0: bad)
    with pytest.raises(NeedsBetterPhoto) as e:
        checked_photo(p, bad)
    assert e.value.route["rows_sum"] == 385000 and e.value.route["total"] == 485000
    good = Reading(p.name, "photo", "ocr2", "| Description | Charges |\n|---|---|\n| ER | 3,850.00 |\n| Total | 3,850.00 |\n")
    monkeypatch.setattr("golden.documents.read_photo", lambda path, model=None, turn=0: good)
    reading, route = checked_photo(p, bad)
    assert reading.model == "ocr2" and route["ok"]


def test_eob_header():
    md = ("Claim number: PSH-26-0099812\n\nStatement date: 11/12/2026\n\nType of care: Emergency, admitted as inpatient\n\n"
          "Dates of service: 10/03/2026 to 10/05/2026\n\nBefore this claim: deductible met $1,500.00 of $1,500.00; "
          "out-of-pocket maximum met $5,240.00 of $6,000.00.\n")
    h = parse_eob_header(md)
    assert h["claim_no"] == "PSH-26-0099812" and h["date"] == "2026-11-12" and h["from"] == "2026-10-03" and h["to"] == "2026-10-05"
    assert (h["before"].deductible_met, h["before"].oop_met) == (150000, 524000)
