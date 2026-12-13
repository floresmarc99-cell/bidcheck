"""Read a plan set and turn a cost on only when a sheet shows it.

Not detected stays off. An ambiguous note is marked confirm and is not priced.
The sheet id and a short snippet stay on the finding so the line can show them.
"""

from __future__ import annotations

import re
from pathlib import Path

PREFIX = r"(?:FP|T24|[ASMEPCL])"
SHEET_ID = re.compile(rf"\b({PREFIX}\d{{1,2}}(?:\.\d{{1,2}})?)\b", re.I)

CHECKS = (
    "sprinklers",
    "structural",
    "survey",
    "soils",
    "demolition",
    "finish",
    "title24",
    "utilities",
    "adu",
    "hillside",
    "fire_zone",
    "flood",
)


def detect_pdf(path: str | Path) -> dict:
    import pymupdf

    doc = pymupdf.open(path)
    try:
        pages = [{"sheet": f"page {index + 1}", "title": "", "text": page.get_text() or "", "number": index + 1} for index, page in enumerate(doc)]
    finally:
        doc.close()
    return detect_pages(pages)


def detect_pages(pages: list[dict]) -> dict:
    """`pages` are dicts with text, and sheet or number when known."""
    sheets = _sheet_index(pages)
    known = {row["sheet"] for row in sheets}
    findings = {key: _off(key) for key in CHECKS}
    findings["sprinklers"] = _sprinklers(pages, sheets)
    findings["structural"] = _structural(pages, sheets)
    findings["survey"] = _search(pages, r"\b(?:boundary survey|topographic survey|topo(?:graphic)? survey|ALTA survey)\b|\btopograph", "survey", known)
    findings["soils"] = _search(pages, r"\b(?:soils?\s+report|geotech(?:nical)?(?:\s+report)?)\b", "soils", known)
    findings["demolition"] = _demolition(pages, known)
    findings["finish"] = _finish(pages, known)
    findings["title24"] = _search(pages, r"\b(?:HERS|Title\s*24|California Energy Code)\b", "title24", known)
    findings["utilities"] = _search(pages, r"\b\d{2,3}\s*amp\s+meter\b|\bnew\s+(?:utility|electrical|gas|water)\s+service\b", "utilities", known)
    findings["adu"] = _adu(pages, known)
    findings["hillside"] = _search(pages, r"\bhillside\b", "hillside", known)
    findings["fire_zone"] = _search(pages, r"\b(?:VHFHSZ|WUI|very high fire|fire hazard severity zone)\b", "fire_zone", known)
    findings["flood"] = _flood(pages, known)
    return {
        "plans_already_drawn": bool(pages),
        "sheets": sheets,
        "items": findings,
        "finish_areas": findings["finish"].get("areas") or {},
        "units": findings["adu"].get("units"),
    }


def _off(key: str) -> dict:
    return {"key": key, "status": "off", "sheet": "", "snippet": "", "areas": {}, "units": None}


def _hit(key: str, status: str, sheet: str, snippet: str, **extra) -> dict:
    row = _off(key)
    row.update({"status": status, "sheet": sheet, "snippet": snippet, **extra})
    return row


def _sheet_index(pages: list[dict]) -> list[dict]:
    found = []
    seen = set()
    for page in pages:
        text = page.get("text") or ""
        if "SHEET INDEX" not in text.upper() and "SHEET NO" not in text.upper():
            continue
        for match in re.finditer(
            rf"\b({PREFIX}\d{{1,2}}(?:\.\d{{1,2}})?)\s{{1,12}}([A-Za-z][A-Za-z0-9 /&-]{{2,48}})",
            text,
        ):
            sheet = match.group(1).upper()
            if sheet in seen:
                continue
            seen.add(sheet)
            title = " ".join(match.group(2).split())
            prefix = re.match(r"[A-Z]+", sheet)
            found.append({"sheet": sheet, "title": title, "prefix": prefix.group(0) if prefix else ""})
    return found


def _evidence(page: dict, start: int, end: int, known: set[str] | None = None) -> tuple[str, str]:
    text = page.get("text") or ""
    snippet = " ".join(text[max(0, start - 70):end + 70].split())[:180]
    before = text[max(0, start - 800):start] + text[end:end + 300]
    ids = [item.upper() for item in SHEET_ID.findall(before)]
    sheet = ""
    for ident in reversed(ids):
        if known and ident not in known:
            continue
        sheet = ident
        break
    return sheet or (page.get("sheet") or ""), snippet


def _scan(pages: list[dict], pattern: str, known: set[str] | None = None) -> tuple[str, str] | None:
    regex = re.compile(pattern, re.I)
    for page in pages:
        match = regex.search(page.get("text") or "")
        if match:
            return _evidence(page, match.start(), match.end(), known)
    return None


def _search(pages: list[dict], pattern: str, key: str, known: set[str] | None = None) -> dict:
    found = _scan(pages, pattern, known)
    if not found:
        return _off(key)
    sheet, snippet = found
    return _hit(key, "on", sheet, snippet)


def _prefixes(sheets: list[dict]) -> set[str]:
    return {row["prefix"] for row in sheets}


def _sprinklers(pages: list[dict], sheets: list[dict]) -> dict:
    known = {row["sheet"] for row in sheets}
    if "FP" in _prefixes(sheets):
        sheet = next(row["sheet"] for row in sheets if row["prefix"] == "FP")
        return _hit("sprinklers", "on", sheet, f"Sheet index lists {sheet}.")
    definite = _scan(pages, r"\bNFPA\s*13\s*[DR]\b|\bfire\s+sprinklers?\s*[:=]\s*yes\b(?!\s*/)", known)
    if definite:
        return _hit("sprinklers", "on", *definite)
    blank = _scan(pages, r"\bfire\s+sprinklers?\s*[:=]\s*yes\s*/\s*no\b", known)
    if blank:
        sheet, snippet = blank
        cover = next((row["sheet"] for row in sheets if "COVER" in row["title"].upper()), sheet)
        return _hit("sprinklers", "confirm", cover, snippet)
    deferred = _scan(pages, r"deferred\s+submittal.{0,80}sprinkler|sprinkler.{0,80}deferred\s+submittal", known)
    if deferred:
        return _hit("sprinklers", "confirm", *deferred)
    absent = _scan(pages, r"fire\s+sprinklers?\s*[:=]\s*not\s+provided|not\s+provided\s+with\s+an?\s+automatic\s+sprinkler", known)
    if absent:
        return _hit("sprinklers", "off", *absent)
    return _off("sprinklers")


def _structural(pages: list[dict], sheets: list[dict]) -> dict:
    known = {row["sheet"] for row in sheets}
    if "S" in _prefixes(sheets):
        sheet = next(row["sheet"] for row in sheets if row["prefix"] == "S")
        return _hit("structural", "on", sheet, f"Sheet index lists {sheet}.")
    definite = _scan(pages, r"\b(?:structural\s+engineer|shear\s+walls?|hold-?downs?)\b", known)
    if definite:
        return _hit("structural", "on", *definite)
    calcs = _scan(pages, r"\btruss\s+calcs?\s+required\b|\bstructural\s+calcs?\b", known)
    if calcs:
        return _hit("structural", "confirm", *calcs)
    return _off("structural")


def _demolition(pages: list[dict], known: set[str] | None = None) -> dict:
    found = _scan(pages, r"\b(?:demo(?:lition)?\s+plan|to\s+be\s+demolished|existing\s+to\s+be\s+removed)\b", known)
    if not found:
        return _off("demolition")
    return _hit("demolition", "on", *found)


def _finish(pages: list[dict], known: set[str] | None = None) -> dict:
    found = _scan(pages, r"\bfinish\s+schedule\b", known)
    if not found:
        return _off("finish")
    areas = {}
    for page in pages:
        for kind, pattern in (
            ("Flooring", r"flooring[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(?:sq\.?\s*ft|sf)\b"),
            ("Paint", r"paint[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(?:sq\.?\s*ft|sf)\b"),
        ):
            match = re.search(pattern, page.get("text") or "", re.I)
            if match:
                areas[kind] = match.group(1)
    status = "on" if areas else "confirm"
    sheet, snippet = found
    return _hit("finish", status, sheet, snippet, areas=areas)


def _adu(pages: list[dict], known: set[str] | None = None) -> dict:
    duplex = _scan(pages, r"\bduplex\b(?!\s+(?:outlet|receptacle))", known)
    if duplex:
        return _hit("adu", "on", *duplex, units=2)
    adu = _scan(pages, r"\b(?:accessory\s+dwelling(?:\s+unit)?|ADU)\b", known)
    if adu:
        return _hit("adu", "on", *adu, units=1)
    return _off("adu")


def _flood(pages: list[dict], known: set[str] | None = None) -> dict:
    found = _scan(pages, r"\b(?:flood\s*zone|floodplain|special\s+flood|FEMA)\b", known)
    if not found:
        return _off("flood")
    return _hit("flood", "on", *found)


def scope_state(spec: dict, key: str) -> str:
    """A saved on/off wins. Otherwise the plan finding. No plan means off."""
    override = spec.get(f"scope_{key}")
    if override in {"on", "1", "yes"}:
        return "on"
    if override in {"off", "0", "no"}:
        return "off"
    items = ((spec.get("plan_scope") or {}).get("items") or {})
    return (items.get(key) or {}).get("status") or "off"


def plans_already_drawn(spec: dict) -> bool:
    saved = spec.get("plans_already_drawn")
    if saved not in (None, ""):
        return str(saved) not in {"0", "false", "False", "off"}
    return bool((spec.get("plan_scope") or {}).get("plans_already_drawn"))
