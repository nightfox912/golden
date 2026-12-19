"""Render each synthetic case's documents from its case.json, into data/cases/<id>/inputs/:

  eob.pdf                    the plan's Explanation of Benefits, as issued (mistakes included)
  plan_eoc.pdf               the plan's Evidence of Coverage excerpt
  hospital_bill_photo.jpg    the facility's itemized statement, as a phone photo (slight tilt, shadow, JPEG)
  <group>_bill_photo.jpg     an out-of-network group's own bill (the surprise bill), where there is one

Every page says SYNTHETIC DEMO DOCUMENT; every person, provider, plan and company is fictional.

    python scripts/make_docs.py            # all cases
    python scripts/make_docs.py c1_maria   # one case
"""

from __future__ import annotations

import json
import random
import sys
import zlib
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from golden.eoc import read_eoc  # noqa: E402

SYN = "SYNTHETIC DEMO DOCUMENT · every person, provider, plan and company is fictional"
FONTS = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/Library/Fonts/Arial Unicode.ttf"]
BOLD = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _font(paths: list[str]) -> str | None:
    return next((p for p in paths if Path(p).exists()), None)


REG, BLD = _font(FONTS), _font(BOLD)
if REG:
    pdfmetrics.registerFont(TTFont("Doc", REG))
    pdfmetrics.registerFont(TTFont("Doc-Bold", BLD or REG))
    F, FB = "Doc", "Doc-Bold"
else:   # Helvetica covers Spanish accents but not Vietnamese
    F, FB = "Helvetica", "Helvetica-Bold"


def usd(c: int) -> str:
    return f"${c / 100:,.2f}"


def mdy(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month:02d}/{d.day:02d}/{d.year}"


def short(name: str) -> str:
    return name.replace(" (fictional)", "").split(",")[0]


def plan_header(c: dict) -> tuple[str, str]:
    text = (ROOT / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[0], lines[1].split(":")[0]


# --- PDFs ------------------------------------------------------------------------------------------------

S = {"h": ParagraphStyle("h", fontName=FB, fontSize=13, leading=16), "b": ParagraphStyle("b", fontName=F, fontSize=8.5, leading=11),
     "s": ParagraphStyle("s", fontName=F, fontSize=7, leading=9, textColor=colors.grey),
     "c": ParagraphStyle("c", fontName=F, fontSize=7, leading=8.5)}


def eob_pdf(c: dict, out: Path) -> None:
    company, product = plan_header(c)
    eoc = read_eoc((ROOT / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()).plan
    e, eob = c["encounter"], c["eob"]
    b = eob["before"]
    by_id = {x["id"]: x for x in c["bill"]}
    story = [Paragraph(company, S["h"]), Paragraph("EXPLANATION OF BENEFITS. THIS IS NOT A BILL.", S["b"]), Spacer(1, 6)]
    meta = [f"Member: {c['patient']['name']}", f"Member ID: {c['plan']['member_id']}", f"Plan: {product}",
            f"Claim number: {eob['claim_no']}", f"Statement date: {mdy(eob['date'])}", f"Patient: {c['patient']['name']}",
            f"Facility: {c['facility']['name']}", f"Type of care: {e['type']}",
            f"Dates of service: {mdy(e['from'])} to {mdy(e['to'])}", f"Diagnosis: {e['diagnosis']}"]
    story += [Paragraph(m, S["b"]) for m in meta]
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"Before this claim: deductible met {usd(b['deductible_met'])} of {usd(eoc.deductible)}; "
                           f"out-of-pocket maximum met {usd(b['oop_met'])} of {usd(eoc.oop_max)}.", S["b"]))
    if eoc.out_of_network_covered:
        story.append(Paragraph(f"Out-of-network before this claim: deductible met {usd(b.get('oon_deductible_met', 0))} of "
                               f"{usd(eoc.oon_deductible)}; out-of-pocket maximum met {usd(b.get('oon_oop_met', 0))} of "
                               f"{usd(eoc.oon_oop_max or 0)}.", S["b"]))
    story.append(Spacer(1, 8))
    head = ["Date", "Code", "Service", "Provider", "Network", "Billed", "Allowed", "Deductible", "Copay", "Coinsurance",
            "Not covered", "Plan paid", "Your share", "Remark"]
    rows = [head]
    remarks: dict[str, str] = {}
    tot = [0] * 8
    for x in eob["lines"]:
        l = by_id[x["line_id"]]
        code = ""
        if x["remark"]:
            code = remarks.setdefault(x["remark"], f"R{len(remarks) + 1}")
        vals = [l["billed"], x["allowed"], x["deductible"], x["copay"], x["coinsurance"], x["not_covered"], x["plan_paid"], x["patient"]]
        tot = [t + v for t, v in zip(tot, vals)]
        rows.append([mdy(l["date"]), l["code"], Paragraph(l["description"], S["c"]),
                     Paragraph(short(l["provider"]) if l["provider"] else short(c["facility"]["name"]), S["c"]),
                     "Out-of-network" if x["network"] == "out" else "In-network"] + [usd(v) for v in vals] + [code])
    rows.append(["Total", "", "", "", ""] + [usd(v) for v in tot] + [""])
    t = Table(rows, colWidths=[0.62, 0.72, 1.5, 1.08, 0.78, 0.68, 0.66, 0.66, 0.55, 0.72, 0.66, 0.66, 0.66, 0.45],
              repeatRows=1)
    t._argW = [w * inch for w in t._argW]
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), F, 7), ("FONT", (0, 0), (-1, 0), FB, 7), ("FONT", (0, -1), (-1, -1), FB, 7),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
                           ("ALIGN", (5, 1), (12, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [t, Spacer(1, 8)]
    for text, code in remarks.items():
        story.append(Paragraph(f"{code}: {text}", S["b"]))
    story += [Spacer(1, 10), Paragraph(f"Questions? Call Member Services. You have the right to file a grievance with {short(company).title()}.", S["b"]),
              Spacer(1, 14), Paragraph(SYN, S["s"])]
    SimpleDocTemplate(str(out), pagesize=landscape(letter), leftMargin=0.35 * inch, rightMargin=0.35 * inch,
                      topMargin=0.45 * inch, bottomMargin=0.45 * inch, title="Explanation of Benefits").build(story)


def eoc_pdf(c: dict, out: Path) -> None:
    text = (ROOT / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()
    blocks = text.strip().split("\n\n")
    head = blocks[0].splitlines()
    story = [Paragraph(head[0], S["h"])] + [Paragraph(h, S["b"]) for h in head[1:]] + [Spacer(1, 10)]
    for block in blocks[1:]:
        p = " ".join(block.split())
        style = ParagraphStyle("x", fontName=FB if len(p) < 70 else F, fontSize=10.5 if len(p) < 70 else 9.5, leading=13)
        story += [Paragraph(p, style), Spacer(1, 6)]
    story += [Spacer(1, 14), Paragraph(SYN, S["s"])]
    SimpleDocTemplate(str(out), pagesize=letter, title="Evidence of Coverage").build(story)


# --- photos ----------------------------------------------------------------------------------------------


def _pil_font(size: int, bold: bool = False):
    p = (BLD if bold else REG) or REG
    return ImageFont.truetype(p, size) if p else ImageFont.load_default()


def _photo(page: Image.Image, seed: int) -> Image.Image:
    """A flat page made to look like a phone photo: a slight tilt, a shadow from one side, a little blur, JPEG."""
    rnd = random.Random(seed)
    bg = Image.new("RGB", (page.width + 160, page.height + 160), (92, 84, 74))
    bg.paste(page, (80, 80))
    img = bg.rotate(rnd.uniform(-1.6, 1.6), resample=Image.BICUBIC, expand=False, fillcolor=(92, 84, 74))
    shade = Image.linear_gradient("L").rotate(90).resize(img.size)
    shade = shade.point(lambda v: int(255 - 70 * (v / 255)))
    img = Image.composite(img, Image.new("RGB", img.size, (0, 0, 0)), shade)
    img = ImageEnhance.Contrast(img).enhance(0.92).filter(ImageFilter.GaussianBlur(0.6))
    return img


def bill_photo(c: dict, lines: list[dict], out: Path, title: str, statement: str, due_col: bool = False) -> None:
    W, H = 1240, 1500
    page = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(page)
    y = 60
    d.text((70, y), title.upper(), font=_pil_font(38, True), fill="black"); y += 56
    d.text((70, y), statement, font=_pil_font(26), fill="black"); y += 50
    for t in (f"Patient: {c['patient']['name']}", f"Account: {c['facility'].get('account', '')}",
              f"Dates of service: {mdy(c['encounter']['from'])} to {mdy(c['encounter']['to'])}"):
        d.text((70, y), t, font=_pil_font(24), fill="black"); y += 36
    y += 24
    cols = [70, 250, 400, 1120]
    hdr = ["Date", "Code", "Description", "Charges"]
    d.rectangle([60, y - 6, W - 60, y + 36], fill=(232, 232, 232))
    for x, h in zip(cols, hdr):
        if h == "Charges":
            d.text((x, y), h, font=_pil_font(24, True), fill="black", anchor="ra")
        else:
            d.text((x, y), h, font=_pil_font(24, True), fill="black")
    y += 50
    total = 0
    for l in lines:
        d.text((cols[0], y), mdy(l["date"]), font=_pil_font(23), fill="black")
        d.text((cols[1], y), l["code"], font=_pil_font(23), fill="black")
        d.text((cols[2], y), l["description"][:46], font=_pil_font(23), fill="black")
        d.text((cols[3], y), usd(l["billed"]), font=_pil_font(23), fill="black", anchor="ra")
        total += l["billed"]
        y += 40
        d.line([60, y - 8, W - 60, y - 8], fill=(200, 200, 200))
    y += 16
    label = "Amount due" if due_col else "Total charges"
    d.text((cols[2], y), label, font=_pil_font(26, True), fill="black")
    d.text((cols[3], y), usd(total), font=_pil_font(26, True), fill="black", anchor="ra")
    y += 70
    if due_col:
        d.text((70, y), "Please pay the amount due within 30 days.", font=_pil_font(23), fill="black"); y += 40
    d.text((70, H - 70), SYN, font=_pil_font(18), fill=(120, 120, 120))
    _photo(page, zlib.crc32(out.name.encode())).save(out, "JPEG", quality=72)


def render(case_dir: Path) -> None:
    c = json.loads((case_dir / "case.json").read_text())
    inputs = case_dir / "inputs"
    inputs.mkdir(exist_ok=True)
    eob_pdf(c, inputs / "eob.pdf")
    eoc_pdf(c, inputs / "plan_eoc.pdf")
    facility = [l for l in c["bill"] if not l["provider"]]
    if facility and c["bill"][0]["kind"] != "rx":
        bill_photo(c, facility, inputs / "hospital_bill_photo.jpg", short(c["facility"]["name"]), "Itemized statement of charges")
    for l in c["bill"]:
        if l["network"] == "out" and l["provider"]:
            slug = l["kind"]
            bill_photo(c, [l], inputs / f"{slug}_bill_photo.jpg", short(l["provider"]), "Statement", due_col=True)
    print(f"{case_dir.name}: " + ", ".join(sorted(p.name for p in inputs.iterdir())))


if __name__ == "__main__":
    wanted = sys.argv[1:]
    for d in sorted((ROOT / "data" / "cases").iterdir()):
        if d.is_dir() and (not wanted or d.name in wanted):
            render(d)
