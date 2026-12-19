"""Read what the family sends, with SIE: photos (OCR) and PDFs (docling).

Each reader returns text plus where it came from; nothing here interprets money.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from golden import sie
from golden.config import rules as _rules

MAX_EDGE = 2048


@dataclass
class Reading:
    source: str          # file name
    kind: str            # "photo" | "pdf"
    model: str
    text: str


def _png(path: Path, turn: int = 0) -> bytes:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    if turn:
        im = im.rotate(turn, expand=True)
    im.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def is_landscape(path: Path) -> bool:
    w, h = ImageOps.exif_transpose(Image.open(path)).size
    return w > 1.15 * h


def read_photo(path: Path, model: str | None = None, turn: int = 0) -> Reading:
    """`turn` rotates the photo first (degrees, counter-clockwise), for pages photographed sideways."""
    from sie_sdk.types import Item
    model = model or _rules()["models"]["ocr"]
    r = sie.call("extract", model, Item(id=f"ocr/{path.stem}", images=[_png(path, turn)]))
    text = next((e.get("text", "") for e in r.get("entities") or [] if e.get("label") == "markdown"), None)
    if text is None:
        raise RuntimeError(f"{model} replied without a markdown entity for {path.name}")
    return Reading(path.name, "photo", model, text)


def read_pdf(path: Path) -> Reading:
    from sie_sdk.types import Item
    model = _rules()["models"]["pdf"]
    r = sie.call("extract", model, Item(id=path.stem, document={"data": path.read_bytes(), "format": "pdf"}))
    data = r.get("data") or {}
    if "markdown" not in data:
        raise RuntimeError(f"{model} replied without data.markdown for {path.name}")
    return Reading(path.name, "pdf", model, data["markdown"])


def read_any(path: Path) -> Reading:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        return read_photo(path)
    if ext == ".pdf":
        return read_pdf(path)
    raise ValueError(f"Don't know how to read {path.name}")
