"""Subcontractor quotes. A saved quote is only what the user confirmed."""

from __future__ import annotations

import json
import uuid
from datetime import date

from app.docread import parse_amount, parse_iso_date, parse_qty, read_text
from app.pricing import STALE_DAYS, age_days
from app.trades import canon, trade_label, trades_mentioned

SECTION_ITEMS = ("line items", "items")
SECTION_IN = ("inclusions", "inclusion", "includes", "included")
SECTION_OUT = ("exclusions", "exclusion", "excludes", "excluded", "not included")


def new_quote_id() -> str:
    return uuid.uuid4().hex[:12]


def parse_quote(text: str) -> dict:
    """Pull fields that are printed. Missing fields stay blank."""
    raw = text or ""
    sections = _sections(raw)
    items = []
    for line in sections["items"] or _pipe_lines(raw):
        item = _pipe_item(line)
        if item:
            items.append(item)
    return {
        "sub_name": _labeled(raw, ("subcontractor", "sub contractor", "from", "company", "prepared by")),
        "trade": canon(_labeled(raw, ("trade",))),
        "quote_date": _find_date(raw),
        "total_cents": _find_total(raw),
        "line_items": items,
        "inclusions": _bullets(sections["inclusions"]),
        "exclusions": _bullets(sections["exclusions"]),
    }


def _sections(text: str) -> dict:
    buckets = {"head": [], "items": [], "inclusions": [], "exclusions": []}
    current = "head"
    for line in text.splitlines():
        kind, rest = _header(line)
        if kind:
            current = kind
            if rest and kind != "items":
                buckets[kind].append(rest)
            continue
        buckets[current].append(line)
    return buckets


def _header(line: str) -> tuple[str, str]:
    stripped = line.strip().lstrip("-*• ").strip()
    low = stripped.lower().rstrip(":")
    rest = ""
    if ":" in stripped:
        rest = stripped.split(":", 1)[1].strip()
        low = stripped.split(":", 1)[0].strip().lower()
    if low in SECTION_ITEMS:
        return "items", rest
    if low in SECTION_IN:
        return "inclusions", rest
    if low in SECTION_OUT:
        return "exclusions", rest
    return "", ""


def _labeled(text: str, names: tuple[str, ...]) -> str:
    wanted = {name.lower() for name in names}
    for line in text.splitlines():
        stripped = line.strip()
        if ":" not in stripped:
            continue
        label, value = stripped.split(":", 1)
        if label.strip().lower() in wanted and value.strip():
            return value.strip()
    return ""


def _find_date(text: str) -> str:
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith("date"):
            found = parse_iso_date(line)
            if found:
                return found
    return parse_iso_date(text)


def _find_total(text: str) -> int | None:
    chosen = None
    for line in text.splitlines():
        stripped = line.strip()
        low = stripped.lower()
        if low.startswith("subtotal") or low.startswith("sub total"):
            continue
        if not any(low.startswith(prefix) for prefix in ("total", "quote total", "grand total", "amount due", "total due")):
            continue
        amount = _money_on_line(stripped)
        if amount is not None:
            chosen = amount
    return chosen


def _money_on_line(line: str) -> int | None:
    import re
    match = re.search(r"\$?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*$", line.replace(" ", ""))
    if not match:
        match = re.search(r"\$?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", line)
    if not match:
        return None
    cents, ok = parse_amount(match.group(1))
    if not ok:
        return None
    return cents


def _pipe_lines(text: str):
    return [line for line in text.splitlines() if line.count("|") >= 3]


def _pipe_item(line: str) -> dict | None:
    if line.count("|") < 3:
        return None
    parts = [part.strip() for part in line.split("|")]
    if len(parts) < 4:
        return None
    desc, qty_text, unit, amount_text = parts[-4], parts[-3], parts[-2], parts[-1]
    if not desc or desc.lower() in {"description", "item"}:
        return None
    qty, qty_ok = parse_qty(qty_text)
    cents, money_ok = parse_amount(amount_text)
    if not qty_ok or not money_ok or cents is None:
        return None
    return {
        "description": desc,
        "qty": qty,
        "unit": unit,
        "amount_cents": cents,
    }


def _bullets(lines: list[str]) -> list[str]:
    items = []
    for line in lines:
        text = line.strip().lstrip("-*• ").strip()
        if text:
            items.append(text)
    return items


def quote_flags(quote: dict, other_trades: set[str], today: date) -> list[dict]:
    flags = []
    age = age_days(quote.get("quote_date") or "", today)
    if not quote.get("quote_date"):
        flags.append({"kind": "undated", "detail": "This quote has no date, so it is not checked against 30 days."})
    elif age is not None and age > STALE_DAYS:
        flags.append({"kind": "stale", "detail": f"This quote is {age} days old, which is older than 30 days."})
    own = canon(quote.get("trade") or "")
    for exclusion in quote.get("exclusions") or []:
        for trade in trades_mentioned(exclusion, skip=own):
            where = "on this job" if trade in other_trades else "another trade"
            flags.append({
                "kind": "overlap",
                "trade": trade,
                "detail": f"Exclusion “{exclusion}” overlaps {trade_label(trade)} ({where}).",
            })
    return flags


def quote_label(quote: dict) -> str:
    name = (quote.get("sub_name") or "").strip() or "unnamed sub"
    when = (quote.get("quote_date") or "").strip()
    if when:
        return f"sub quote: {name}, {when}"
    return f"sub quote: {name}"


def apply_selected_quotes(lines: list[dict], quotes: list[dict]) -> list[str]:
    """Replace the trade's dollars with the quote the user marked for use.

    The previous dollars stay on pre_quote_cents so accuracy can still see Bidcheck's estimate.
    """
    chosen = {}
    for quote in quotes:
        if quote.get("status") != "confirmed" or not quote.get("selected"):
            continue
        if quote.get("total_cents") is None:
            continue
        trade = canon(quote.get("trade") or "")
        if not trade:
            continue
        current = chosen.get(trade)
        if current is None or (quote.get("created") or "") >= (current.get("created") or ""):
            chosen[trade] = quote
    used = []
    for trade, quote in chosen.items():
        group = [line for line in lines if canon(line.get("trade") or line.get("code") or "") == trade and not line.get("excluded")]
        if not group:
            continue
        originals = []
        for line in group:
            if line.get("direct_cents") is not None:
                originals.append(int(line["direct_cents"]))
            elif line.get("amount_cents") is not None:
                originals.append(int(line["amount_cents"]))
            else:
                originals.append(0)
        winner = max(range(len(group)), key=lambda index: originals[index])
        label = quote_label(quote)
        for index, line in enumerate(group):
            line["pre_quote_cents"] = originals[index]
            line["quote_replaced"] = True
            line["price_label"] = label
            line["quote_source"] = {
                "id": quote.get("id"),
                "sub_name": quote.get("sub_name") or "",
                "quote_date": quote.get("quote_date") or "",
                "label": label,
            }
            if index == winner:
                line["direct_cents"] = int(quote["total_cents"])
                if line.get("lump"):
                    line["amount_cents"] = int(quote["total_cents"])
            else:
                line["direct_cents"] = 0
                if line.get("lump"):
                    line["amount_cents"] = 0
                line["quote_note"] = "Included in the sub quote on the other line for this trade."
            line["unpriced"] = False
        used.append(trade)
    return used


def replaced_import_cents(raw: dict, enriched_by_code: dict) -> int:
    hit = enriched_by_code.get(raw.get("code"))
    if hit and hit.get("quote_replaced"):
        return int(hit.get("direct_cents") or 0)
    return int(raw.get("amount_cents") or 0)


def form_from_post(form) -> tuple[dict | None, str]:
    name = str(form.get("sub_name") or "").strip()
    trade = canon(str(form.get("trade") or ""))
    quote_date = parse_iso_date(str(form.get("quote_date") or ""))
    if str(form.get("quote_date") or "").strip() and not quote_date:
        return None, "Enter the quote date as YYYY-MM-DD."
    total, ok = parse_amount(str(form.get("total") or ""))
    if not ok:
        return None, "Enter the quote total as a number."
    if not name:
        return None, "Enter the subcontractor's name."
    if not trade:
        return None, "Enter the trade."
    if total is None:
        return None, "Enter the quote total. It was not filled in from the file."
    items = []
    descriptions = form.getlist("item_desc")
    qtys = form.getlist("item_qty")
    units = form.getlist("item_unit")
    amounts = form.getlist("item_amount")
    for index, desc in enumerate(descriptions):
        desc = str(desc).strip()
        qty_text = str(qtys[index] if index < len(qtys) else "")
        unit = str(units[index] if index < len(units) else "").strip()
        amount_text = str(amounts[index] if index < len(amounts) else "")
        if not desc and not amount_text.strip():
            continue
        qty, qty_ok = parse_qty(qty_text)
        cents, money_ok = parse_amount(amount_text)
        if not qty_ok or not money_ok:
            return None, "Line item quantities and amounts have to be numbers."
        if not desc or cents is None:
            return None, "Each line item needs a description and an amount."
        items.append({"description": desc, "qty": qty, "unit": unit, "amount_cents": cents})
    inclusions = _split_lines(str(form.get("inclusions") or ""))
    exclusions = _split_lines(str(form.get("exclusions") or ""))
    return {
        "sub_name": name,
        "trade": trade,
        "quote_date": quote_date,
        "total_cents": total,
        "line_items": items,
        "inclusions": inclusions,
        "exclusions": exclusions,
        "status": "confirmed",
    }, ""


def _split_lines(text: str) -> list[str]:
    rows = []
    for line in text.splitlines():
        item = line.strip().lstrip("-*• ").strip()
        if item:
            rows.append(item)
    return rows


def read_upload(path) -> dict:
    found = read_text(path)
    parsed = parse_quote(found["text"])
    parsed["read_method"] = found["method"]
    parsed["raw_text"] = found["text"]
    return parsed


def insert_quote(conn, row: dict):
    conn.execute(
        """INSERT INTO sub_quotes (
            id, company_id, job_id, status, selected, sub_name, trade, quote_date, total_cents,
            line_items_json, inclusions_json, exclusions_json, source_file, read_method, created
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            row["id"], row["company_id"], row["job_id"], row.get("status") or "draft", int(row.get("selected") or 0),
            row.get("sub_name") or "", row.get("trade") or "", row.get("quote_date") or "", row.get("total_cents"),
            json.dumps(row.get("line_items") or []), json.dumps(row.get("inclusions") or []), json.dumps(row.get("exclusions") or []),
            row.get("source_file") or "", row.get("read_method") or "", row.get("created") or "",
        ),
    )
    conn.commit()


def update_quote(conn, quote_id: str, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(f"UPDATE sub_quotes SET {cols} WHERE id = ?", [*fields.values(), quote_id])
    conn.commit()


def get_quote(conn, quote_id: str):
    row = conn.execute("SELECT * FROM sub_quotes WHERE id = ?", (quote_id,)).fetchone()
    return _hydrate(row) if row else None


def list_quotes(conn, company_id: int, job_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM sub_quotes WHERE company_id = ? AND job_id = ? ORDER BY created",
        (company_id, job_id),
    ).fetchall()
    return [_hydrate(row) for row in rows]


def _hydrate(row) -> dict:
    return {
        "id": row["id"],
        "company_id": row["company_id"],
        "job_id": row["job_id"],
        "status": row["status"],
        "selected": bool(row["selected"]),
        "sub_name": row["sub_name"] or "",
        "trade": row["trade"] or "",
        "quote_date": row["quote_date"] or "",
        "total_cents": row["total_cents"],
        "line_items": json.loads(row["line_items_json"] or "[]"),
        "inclusions": json.loads(row["inclusions_json"] or "[]"),
        "exclusions": json.loads(row["exclusions_json"] or "[]"),
        "source_file": row["source_file"] or "",
        "read_method": row["read_method"] or "",
        "created": row["created"] or "",
    }


def select_quote(conn, company_id: int, job_id: str, quote_id: str):
    quote = get_quote(conn, quote_id)
    if not quote or quote["company_id"] != company_id or quote["job_id"] != job_id:
        return False
    if quote["status"] != "confirmed":
        return False
    conn.execute(
        "UPDATE sub_quotes SET selected = 0 WHERE company_id = ? AND job_id = ? AND trade = ?",
        (company_id, job_id, quote["trade"]),
    )
    conn.execute("UPDATE sub_quotes SET selected = 1 WHERE id = ?", (quote_id,))
    conn.commit()
    return True


def quote_panel(quotes: list[dict], line_trades: set[str], today: date) -> dict:
    drafts = [quote for quote in quotes if quote["status"] != "confirmed"]
    confirmed = [quote for quote in quotes if quote["status"] == "confirmed"]
    groups = {}
    for quote in confirmed:
        trade = canon(quote["trade"]) or "unset"
        others = {canon(name) for name in line_trades} | {canon(item["trade"]) for item in confirmed}
        others.discard(trade)
        shown = dict(quote)
        shown["flags"] = quote_flags(quote, others, today)
        shown["label"] = quote_label(quote)
        shown["trade_label"] = trade_label(trade)
        shown["on_lines"] = trade in {canon(name) for name in line_trades if name}
        groups.setdefault(trade, []).append(shown)
    return {"drafts": drafts, "groups": groups, "confirmed": confirmed}
