"""Read a PDF or an image. Text first, OCR only when the file has no text layer."""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

from app.money import cents_of

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".gif"}
MIN_TEXT = 20


def parse_amount(text: str):
    """Dollars to cents. Blank is missing. A bad string is an error, not zero."""
    raw = (text or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if raw == "":
        return None, True
    try:
        return cents_of(raw), True
    except Exception:
        return None, False


def parse_qty(text: str):
    raw = (text or "").strip().replace(",", "")
    if raw == "":
        return None, True
    try:
        number = float(raw)
    except ValueError:
        return None, False
    if number < 0:
        return None, False
    return number, True


def parse_iso_date(text: str) -> str:
    """Return YYYY-MM-DD when a date is printed. Otherwise an empty string."""
    raw = (text or "").strip()
    if not raw:
        return ""
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", raw)
    if iso:
        return _valid(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
    mdy = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", raw)
    if mdy:
        return _valid(int(mdy.group(3)), int(mdy.group(1)), int(mdy.group(2)))
    months = {
        "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
        "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
        "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
        "nov": 11, "november": 11, "dec": 12, "december": 12,
    }
    named = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2}),?\s+(20\d{2})",
        raw,
        re.I,
    )
    if named:
        return _valid(int(named.group(3)), months[named.group(1).lower()], int(named.group(2)))
    return ""


def _valid(year: int, month: int, day: int) -> str:
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return ""


def ocr_available() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
    except Exception:
        return False
    return True


def read_text(path: Path) -> dict:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = _pdf_text(path)
        if len(text.strip()) >= MIN_TEXT:
            return {"text": text, "method": "text"}
        if ocr_available():
            ocr = _pdf_ocr(path)
            if ocr.strip():
                return {"text": ocr, "method": "ocr"}
        return {"text": text, "method": "text" if text.strip() else "none"}
    if suffix in IMAGES:
        if not ocr_available():
            return {"text": "", "method": "none"}
        text = _ocr_image(path)
        return {"text": text, "method": "ocr" if text.strip() else "none"}
    return {"text": "", "method": "none"}


def _pdf_text(path: Path) -> str:
    import pymupdf

    doc = pymupdf.open(path)
    text = "\n".join(page.get_text("text") for page in doc)
    doc.close()
    return text


def _pdf_ocr(path: Path) -> str:
    import pymupdf
    import pytesseract
    from PIL import Image

    doc = pymupdf.open(path)
    chunks = []
    for page in doc:
        image = Image.open(io.BytesIO(page.get_pixmap(dpi=200).tobytes("png")))
        chunks.append(pytesseract.image_to_string(image) or "")
    doc.close()
    return "\n".join(chunks)


def _ocr_image(path: Path) -> str:
    import pytesseract

    return pytesseract.image_to_string(str(path)) or ""
