"""Title blocks, scope, schedules, and OCR for plan sets.

A quantity is recorded only when a number is actually read. Low confidence
stays a check. Nothing here invents a count.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

SHEET_ID = re.compile(
    r"^(?:[A-Z]{1,3}\d{1,2}(?:\.\d{1,2})?|[A-Z]{1,3}-\d{1,2}(?:\.\d{1,2})?|T-24)$",
    re.I,
)
MARK = re.compile(r"^(?:[WD]\d{1,2}|SD|FD|WD)$", re.I)
AREA = re.compile(
    r"(\d{1,3}(?:,\d{3})*|\d{2,5})(?:\.(\d+))?\s*[\"']?\s*(?:SQ\.?\s*(?:FT|FEET)\.?|SF)\b",
    re.I,
)
SCALE = re.compile(
    r"SCALE\s*:?\s*(AS SHOWN|NOT TO SCALE|NONE|(?:\d+\s*/\s*\d+)?\s*[\"']?\s*(?:=\s*)?1\s*['\u2032]\s*-?\s*0\s*[\"']?)",
    re.I,
)
LABELS = ("carport", "deck", "jadu", "garage", "patio", "dining", "kitchen", "bathroom", "addition", "duplex")


def norm(text: str) -> str:
    return (
        (text or "")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u2032", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2033", '"')
        .replace("\u00a0", " ")
        .strip()
    )


def sheet_key(text: str) -> str:
    token = norm(text).upper().replace(" ", "")
    token = token.strip(".,:;")
    return token


def is_sheet_id(text: str) -> bool:
    token = sheet_key(text)
    if token.startswith(("R-", "U-")):
        return False
    return bool(SHEET_ID.fullmatch(token))


def words_from_page(page) -> list[dict]:
    found = []
    for word in page.get_text("words"):
        text = norm(word[4])
        if not text:
            continue
        found.append({
            "text": text,
            "x0": word[0],
            "y0": word[1],
            "x1": word[2],
            "y1": word[3],
            "conf": 100.0,
        })
    return found


def page_text(words: list[dict]) -> str:
    if not words:
        return ""
    lines = group_lines(words, tol=3)
    return "\n".join(" ".join(word["text"] for word in line) for line in lines)


def alnum_count(text: str) -> int:
    return sum(character.isalnum() for character in text)


def group_lines(words: list[dict], tol: float = 6) -> list[list[dict]]:
    ordered = sorted(words, key=lambda word: ((word["y0"] + word["y1"]) / 2, word["x0"]))
    lines: list[list[dict]] = []
    centers: list[float] = []
    for word in ordered:
        center = (word["y0"] + word["y1"]) / 2
        if lines and abs(center - centers[-1]) <= tol:
            lines[-1].append(word)
        else:
            lines.append([word])
            centers.append(center)
    for line in lines:
        line.sort(key=lambda word: word["x0"])
    return lines


def _tesseract() -> str | None:
    return shutil.which("tesseract")


def _ocr_png(path: str) -> list[dict]:
    binary = _tesseract()
    if not binary:
        return []
    try:
        completed = subprocess.run(
            [binary, path, "stdout", "--psm", "6", "tsv"],
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
        )
    except subprocess.TimeoutExpired:
        return []
    rows = []
    for line in completed.stdout.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 12:
            continue
        try:
            conf = float(parts[10])
            left, top, width, height = (int(parts[6]), int(parts[7]), int(parts[8]), int(parts[9]))
        except ValueError:
            continue
        text = norm(parts[11])
        if conf < 0 or not text:
            continue
        rows.append({"text": text, "left": left, "top": top, "width": width, "height": height, "conf": conf})
    return rows


def ocr_region(page, clip, zoom: float) -> list[dict]:
    matrix = pymupdf.Matrix(zoom, zoom)
    pixmap = page.get_pixmap(matrix=matrix, clip=clip, alpha=False)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
        path = handle.name
    try:
        pixmap.save(path)
        rows = _ocr_png(path)
    finally:
        Path(path).unlink(missing_ok=True)
    words = []
    for row in rows:
        words.append({
            "text": row["text"],
            "x0": clip.x0 + row["left"] / zoom,
            "y0": clip.y0 + row["top"] / zoom,
            "x1": clip.x0 + (row["left"] + row["width"]) / zoom,
            "y1": clip.y0 + (row["top"] + row["height"]) / zoom,
            "conf": row["conf"],
        })
    return words


def _render(page, clip, zoom: float) -> tuple[str, pymupdf.Rect, float]:
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    path = handle.name
    handle.close()
    pixmap.save(path)
    return path, clip, zoom


def read_pages(doc) -> list[dict]:
    """One record per page. Sparse pages are OCR'd. Rendering stays on this thread."""
    pages = []
    jobs = []
    for index, page in enumerate(doc):
        words = words_from_page(page)
        raw = page.get_text("text")
        item = {
            "index": index,
            "number": index + 1,
            "width": page.rect.width,
            "height": page.rect.height,
            "words": words,
            "text": page_text(words) or raw,
            "ocr": False,
            "confidence": 100.0 if words else 0.0,
        }
        pages.append(item)
        count = alnum_count(raw)
        if _tesseract() and count < 500:
            # A scan has little or no text layer. A short text layer keeps its words; OCR only adds notes.
            scan = count < 90
            full = _render(page, page.rect, (100 if scan else 100) / 72)
            corner = pymupdf.Rect(page.rect.width * 0.90, page.rect.height * 0.86, page.rect.width * 0.995, page.rect.height * 0.98)
            jobs.append((index, scan, full, _render(page, corner, 2.4 if scan else 2.0)))
    if not jobs:
        return pages

    def _ocr(job):
        index, replace, full, corner = job
        try:
            full_words = _words_from_png(*full)
            corner_words = _words_from_png(*corner)
            cell_id, cell_conf = _sheet_cell(corner[0])
            plain = _plain_ocr(full[0])
            if cell_id:
                clip = corner[1]
                corner_words.append({
                    "text": "Sheet",
                    "x0": clip.x0 + 4,
                    "y0": clip.y0 + 4,
                    "x1": clip.x0 + 40,
                    "y1": clip.y0 + 16,
                    "conf": cell_conf,
                })
                corner_words.append({
                    "text": cell_id,
                    "x0": clip.x1 - 36,
                    "y0": clip.y1 - 28,
                    "x1": clip.x1 - 8,
                    "y1": clip.y1 - 8,
                    "conf": cell_conf,
                    "cell": True,
                })
        finally:
            Path(full[0]).unlink(missing_ok=True)
            Path(corner[0]).unlink(missing_ok=True)
        return index, replace, full_words, corner_words, plain

    for job in jobs:
        index, replace, full_words, corner_words, plain = _ocr(job)
        if replace:
            words = full_words + corner_words
        else:
            have = {word["text"].lower() for word in pages[index]["words"]}
            extra = [word for word in full_words if word["text"].lower() not in have and word["conf"] >= 50 and not is_sheet_id(word["text"])]
            words = pages[index]["words"] + extra
        pages[index]["words"] = words
        joined = page_text(words)
        pages[index]["text"] = plain if replace and len(plain or "") > len(joined) else joined
        pages[index]["ocr"] = replace
        pages[index]["confidence"] = _mean_conf(corner_words or full_words)
    return pages


def _sheet_cell(path: str) -> tuple[str, float]:
    """Read the sheet-number cell after the border rules are removed."""
    try:
        from PIL import Image
    except ImportError:
        return "", 0.0
    image = Image.open(path).convert("L")
    width, height = image.size
    image = image.crop((int(width * 0.08), int(height * 0.18), int(width * 0.78), int(height * 0.82)))
    width, height = image.size
    pixels = image.load()
    for y in range(height):
        run = 0
        for x in range(width + 1):
            dark = x < width and pixels[x, y] < 90
            if dark:
                run += 1
            elif run > width * 0.45:
                for index in range(x - run, x):
                    pixels[index, y] = 255
                run = 0
            else:
                run = 0
    for x in range(width):
        run = 0
        for y in range(height + 1):
            dark = y < height and pixels[x, y] < 90
            if dark:
                run += 1
            elif run > height * 0.55:
                for index in range(y - run, y):
                    pixels[x, index] = 255
                run = 0
            else:
                run = 0
    image = image.resize((max(1, width // 3), max(1, height // 3)))
    small = path + ".cell.png"
    image.save(small)
    binary = _tesseract()
    if not binary:
        Path(small).unlink(missing_ok=True)
        return "", 0.0
    try:
        completed = subprocess.run([binary, small, "stdout", "--psm", "6"], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        Path(small).unlink(missing_ok=True)
        return "", 0.0
    Path(small).unlink(missing_ok=True)
    text = norm(completed.stdout)
    tokens = re.findall(r"[A-Z]{1,3}-\d{1,2}|\b\d{1,2}\b", text, re.I)
    for token in reversed(tokens):
        if is_sheet_id(token):
            return sheet_key(token), 70.0
        if token.isdigit() and 1 <= int(token) <= 40:
            return str(int(token)), 60.0
    return "", 0.0


def _plain_ocr(path: str) -> str:
    binary = _tesseract()
    if not binary:
        return ""
    try:
        completed = subprocess.run([binary, path, "stdout", "--psm", "6"], capture_output=True, text=True, timeout=45)
    except subprocess.TimeoutExpired:
        return ""
    return completed.stdout or ""


def _words_from_png(path: str, clip, zoom: float) -> list[dict]:
    words = []
    for row in _ocr_png(path):
        words.append({
            "text": row["text"],
            "x0": clip.x0 + row["left"] / zoom,
            "y0": clip.y0 + row["top"] / zoom,
            "x1": clip.x0 + (row["left"] + row["width"]) / zoom,
            "y1": clip.y0 + (row["top"] + row["height"]) / zoom,
            "conf": row["conf"],
        })
    return words


def _mean_conf(words: list[dict]) -> float:
    if not words:
        return 0.0
    return round(sum(word["conf"] for word in words) / len(words), 1)


def title_block(words: list[dict], width: float, height: float, allow_bare: bool = False) -> dict:
    """Sheet id, title, and scale from the title block, not from a callout in the drawing."""
    corner = [word for word in words if word["x0"] > width * 0.75 and word["y0"] > height * 0.72]
    bottom = [word for word in words if word["y0"] > height * 0.74 and word["x0"] < width * 0.72]
    id_region = [word for word in words if word["x0"] > width * 0.78 and word["y0"] > height * 0.80]
    sheet = ""
    sheet_words: list[dict] = []
    title = ""
    scale = ""
    corner_lines = group_lines(corner, tol=5)
    for index, line in enumerate(corner_lines):
        text = " ".join(word["text"] for word in line)
        if not scale:
            match = SCALE.search(text)
            if match:
                scale = norm(match.group(0))
        if "SHEET TITLE" not in text.upper():
            continue
        for follow in corner_lines[index + 1:index + 4]:
            follow_text = " ".join(word["text"] for word in follow)
            upper = follow_text.upper()
            if upper.startswith("DATE") or upper.startswith("SCALE") or upper.startswith("SHEET NO") or upper.startswith("SHEET TITLE"):
                continue
            if is_sheet_id(follow_text):
                continue
            title = follow_text
            break
    if not title:
        for line in group_lines(bottom + corner, tol=5):
            text = " ".join(word["text"] for word in line)
            upper = text.upper()
            if upper.startswith("DATE") or upper.startswith("SCALE") or "SHEET TITLE" in upper:
                continue
            if any(key in upper for key in ("FLOOR PLAN", "FOUNDATION", "ELEVATION", "ROOF", "BRACED", "GENERAL NOTES", "COVER", "DETAIL", "SCHEDULE")):
                if len(text) > len(title):
                    title = text
    for word in sorted(id_region or corner, key=lambda item: item["y0"], reverse=True):
        if is_sheet_id(word["text"]):
            sheet = sheet_key(word["text"])
            sheet_words = [word]
            break
    if not sheet and allow_bare:
        for word in sorted(id_region or corner, key=lambda item: item["y0"], reverse=True):
            if not word.get("cell"):
                continue
            token = sheet_key(word["text"])
            if is_sheet_id(token) or (token.isdigit() and 1 <= int(token) <= 40):
                sheet = token if not token.isdigit() else str(int(token))
                sheet_words = [word]
                break
    if not scale:
        for word in bottom:
            match = SCALE.search(word["text"])
            if match:
                scale = norm(match.group(0))
                break
    confidence = _mean_conf(sheet_words) if sheet_words else _mean_conf((id_region or corner)[:6])
    if sheet_words and not is_sheet_id(sheet) and sheet_words[0]["conf"] < 45:
        sheet = ""
    return {"sheet": sheet, "title": title.strip(" -|"), "scale": scale, "confidence": confidence}


def sheet_index(pages: list[dict]) -> dict[str, str]:
    entries: dict[str, str] = {}
    for page in pages:
        text = page.get("text") or ""
        if "SHEET INDEX" not in text.upper() and "SHEET NO" not in text.upper():
            continue
        for line in group_lines(page["words"], tol=4):
            ids = [word for word in line if is_sheet_id(word["text"]) and word["x0"] < page["width"] * 0.35]
            if ids:
                ident = ids[0]
                title = " ".join(word["text"] for word in line if word["x0"] > ident["x1"] + 6)
                entries.setdefault(sheet_key(ident["text"]), title.strip(" -—|:"))
            joined = " ".join(word["text"] for word in line)
            match = re.search(
                r"SHEET\s+No\.?\s*([A-Z]{0,3}-?\d{1,2}(?:\.\d{1,2})?)\s*[,:]?\s*[-—_=]{2,}\s*(.+)",
                joined,
                re.I,
            )
            if match:
                entries.setdefault(sheet_key(match.group(1)), match.group(2).strip(" -—|:"))
        for match in re.finditer(
            r"SHEET\s+No\.?\s*([A-Z]{0,3}-?\d{1,2}(?:\.\d{1,2})?)\b[^\n]{0,12}[-—_=]{2,}\s*([^\n]{3,80})",
            text,
            re.I,
        ):
            entries.setdefault(sheet_key(match.group(1)), match.group(2).strip(" -—|:"))
    return {key: value for key, value in entries.items() if key}


def _number(text: str) -> float | None:
    cleaned = text.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _kind(clause: str) -> str:
    lowered = clause.lower()
    if any(token in lowered for token in ("legalize", "as-built", "as built", "unpermitted", "to be legal")):
        return "legalize"
    if "remodel" in lowered:
        return "remodel"
    if "new" in lowered:
        return "new"
    return "stated"


def parse_scope(pages: list[dict]) -> dict:
    cover = pages[0] if pages else {"text": "", "number": 1, "confidence": 0, "ocr": False}
    blob = "\n".join(page.get("text") or "" for page in pages[:3])
    full = "\n".join(page.get("text") or "" for page in pages)
    block = ""
    start = blob.upper().find("SCOPE OF WORK")
    if start >= 0:
        rest = blob[start:start + 1600]
        stop = rest.upper().find("PROJECT INFORMATION")
        block = rest if stop < 0 else rest[:stop]
    source = block or blob
    items = []
    seen = set()
    previous = 0
    for area in AREA.finditer(source):
        value = _number(area.group(1))
        if area.group(2):
            value = _number(f"{area.group(1)}.{area.group(2)}")
        if value is None or not 10 <= value <= 20000:
            continue
        start = max(previous, area.start() - 70)
        previous = area.end()
        clause = " ".join(source[start:area.end()].split()).lstrip(" ,);")
        if clause.upper().startswith("SCOPE OF WORK"):
            clause = clause.split(":", 1)[-1].strip()
        label = _kind(clause)
        key = (round(value, 2), label, clause[-40:])
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "description": clause,
            "area": value,
            "kind": label,
            "sheet": cover.get("sheet") or f"page {cover.get('number')}",
            "page": cover.get("number"),
        })
    occupancy = ""
    construction = ""
    climate = ""
    found = re.search(r"OCCUPANCY\s+GROUP\s*=\s*([A-Z0-9-]+)", full, re.I)
    if found:
        occupancy = found.group(1).upper()
    found = re.search(r"TYPE\s+OF\s+CONSTRUCTION\s*=\s*([A-Z0-9-]+)", full, re.I)
    if found:
        construction = found.group(1).upper()
    for found in re.finditer(r"climate\s+zone\s+(\d{1,2})\b", full, re.I):
        window = full[max(0, found.start() - 12):found.end() + 12]
        if re.search(r"zones", window, re.I):
            continue
        climate = found.group(1)
        break
    confidence = cover.get("confidence") or 0
    return {
        "items": items,
        "occupancy": occupancy,
        "construction_type": construction,
        "climate_zone": climate,
        "sprinklers": _sprinklers(full),
        "as_built": any(item["kind"] == "legalize" for item in items) or bool(re.search(r"legalize|as-built|as built", source, re.I)),
        "confidence": confidence,
        "ocr": bool(cover.get("ocr")),
        "source_page": cover.get("number"),
    }


def _sprinklers(text: str) -> str:
    if re.search(r"FIRE\s+SPRINKLERS\s*=\s*NOT\s+PROVIDED", text, re.I):
        return "not provided"
    if re.search(r"NOT\s+(?:BY|PROVIDED\s+WITH\s+AN?)\s+AUTOMATIC\s+SPRINKLER", text, re.I):
        return "not provided"
    if re.search(r"FIRE\s+SPRINKLERS\s*=\s*PROVIDED", text, re.I):
        return "provided"
    return ""


def schedule_rows(words: list[dict]) -> list[dict]:
    """Window and door schedule rows. A row without a printed quantity is omitted."""
    lines = group_lines(words, tol=8)
    headers = []
    marks = [word for word in words if word["text"].upper().startswith("MARK")]
    qtys = [word for word in words if "QTY" in word["text"].upper()]
    for mark in marks:
        for qty in qtys:
            if abs(mark["y0"] - qty["y0"]) > 20 or qty["x0"] < mark["x0"] + 40:
                continue
            headers.append({"y": mark["y0"], "mark_x": mark["x0"], "qty_x": qty["x0"], "conf": _mean_conf([mark, qty])})
    rows = []
    seen = set()
    for header in headers:
        for line in lines:
            if line[0]["y0"] < header["y"] + 8:
                continue
            if line[0]["y0"] - header["y"] > 280:
                continue
            mark = None
            for word in line:
                if abs(word["x0"] - header["mark_x"]) > 90:
                    continue
                if MARK.fullmatch(word["text"].strip(".")):
                    mark = word
                    break
            if not mark:
                continue
            qty_word = None
            for word in words:
                if abs(word["y0"] - mark["y0"]) > 16:
                    continue
                if abs(((word["x0"] + word["x1"]) / 2) - header["qty_x"]) > 55:
                    continue
                if re.fullmatch(r"0*\d{1,2}", word["text"].strip(".")):
                    qty_word = word
                    break
            if qty_word is None:
                continue
            quantity = int(qty_word["text"].strip("."))
            if quantity <= 0 or quantity > 40:
                continue
            size_bits = []
            for word in line:
                if word["x0"] <= mark["x1"]:
                    continue
                if qty_word and word["x0"] >= qty_word["x0"] - 4:
                    continue
                if re.search(r"\d", word["text"]):
                    size_bits.append(word["text"])
            size = " ".join(size_bits[:6])
            kind = "door" if mark["text"].upper()[:1] == "D" or mark["text"].upper() in {"SD", "FD"} else "window"
            key = (kind, mark["text"].upper())
            if key in seen:
                continue
            seen.add(key)
            confidence = _mean_conf([mark, qty_word])
            rows.append({
                "mark": mark["text"].upper(),
                "kind": kind,
                "quantity": quantity,
                "size": size,
                "confidence": confidence,
                "bbox": [mark["x0"], mark["y0"], mark["x1"], mark["y1"]],
                "header_confidence": header["conf"],
            })
    return rows


def area_values(text: str) -> list[dict]:
    found = []
    for match in AREA.finditer(text or ""):
        value = _number(match.group(1))
        if match.group(2):
            value = _number(f"{match.group(1)}.{match.group(2)}")
        if value is None or not 20 <= value <= 20000:
            continue
        window = text[max(0, match.start() - 36):match.start()].lower()
        label = ""
        nearest = -1
        for name in LABELS:
            position = window.rfind(name)
            if position > nearest:
                nearest = position
                label = name
        if nearest < 0 or (len(window) - nearest) > 24:
            continue
        if label != "duplex" and value > 2500:
            continue
        found.append({"label": label, "area": value, "quote": f"{label} {value:g} sq ft"})
    return found


def area_conflicts(pages: list[dict], scope: dict) -> list[dict]:
    """Same label, two areas. A deck note that the scope does not mention."""
    grouped: dict[str, list] = {}
    for page in pages:
        for mention in area_values(page.get("text") or ""):
            grouped.setdefault(mention["label"], []).append({**mention, "page": page})
    conflicts = []
    for label, mentions in grouped.items():
        # The same label on two sheets. Two areas in one scope list are different items.
        distinct = []
        for mention in mentions:
            if any(abs(mention["area"] - other["area"]) < 2 and other["page"]["number"] != mention["page"]["number"] for other in distinct):
                continue
            if any(abs(mention["area"] - other["area"]) < 2 for other in distinct):
                continue
            distinct.append(mention)
        pages_used = {item["page"]["number"] for item in distinct}
        if len(pages_used) < 2 or len(distinct) < 2:
            continue
        values = [item["area"] for item in distinct]
        first, second = distinct[0], distinct[1]
        conflicts.append({
            "kind": "area mismatch",
            "summary": (
                f"The {label} is stated as {first['area']:g} sq ft and as {second['area']:g} sq ft."
            ),
            "label": label,
            "areas": values,
            "sources": [
                {"page": first["page"], "quote": first["quote"]},
                {"page": second["page"], "quote": second["quote"]},
            ],
            "rfi": f"Please confirm the {label} area. The sheets do not state the same square footage.",
        })
    scope_text = " ".join(item.get("description") or "" for item in scope.get("items") or [])
    if "deck" not in scope_text.lower():
        for page in pages:
            if re.search(r"single level deck", page.get("text") or "", re.I):
                conflicts.append({
                    "kind": "note outside scope",
                    "summary": "A sheet notes a single level deck. The scope of work does not mention a deck.",
                    "label": "deck",
                    "areas": [],
                    "sources": [{"page": page, "quote": "single level deck"}],
                    "rfi": "Please confirm whether the single level deck is in this scope. It is not in the scope of work.",
                })
                break
    return conflicts
