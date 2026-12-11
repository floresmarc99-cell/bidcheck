"""Private supplier invoices. A confirmed line is the company's price, not a public one."""

from __future__ import annotations

import json
import re
import uuid
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from app.docread import parse_amount, parse_iso_date, parse_qty, read_text
from app.materials import load_materials
from app.money import money
from app.pricing import age_days

UNIT_ALIASES = {
    "lf": "lf", "linft": "lf", "lnft": "lf", "linearft": "lf", "linearfoot": "lf", "linearfeet": "lf", "ft": "lf", "foot": "lf", "feet": "lf",
    "sf": "sf", "sqft": "sf", "squarefoot": "sf", "squarefeet": "sf",
    "ea": "ea", "each": "ea", "pc": "ea", "piece": "ea",
    "cy": "cy", "cuyd": "cy", "cubicyard": "cy", "cubicyards": "cy",
    "sheet": "sheet", "sh": "sheet",
    "lb": "lb", "pound": "lb", "lbs": "lb",
    "gal": "gal", "gallon": "gal",
}


def new_invoice_id() -> str:
    return uuid.uuid4().hex[:12]


def unit_key(unit: str) -> str:
    text = (unit or "").lower().replace("$/", "").replace("per ", "").replace(" ", "").replace(".", "")
    return UNIT_ALIASES.get(text, text)


def units_compatible(left: str, right: str) -> bool:
    a, b = unit_key(left), unit_key(right)
    return bool(a) and a == b


def parse_invoice(text: str) -> dict:
    supplier = ""
    invoice_date = ""
    lines = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        if low.startswith("supplier") or low.startswith("vendor") or low.startswith("store") or low.startswith("sold by"):
            supplier = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
            continue
        if low.startswith("date"):
            invoice_date = parse_iso_date(stripped) or invoice_date
            continue
        item = _invoice_line(stripped)
        if item:
            lines.append(item)
    if not invoice_date:
        invoice_date = parse_iso_date(text or "")
    return {"supplier": supplier, "invoice_date": invoice_date, "lines": lines}


def _invoice_line(line: str) -> dict | None:
    if line.count("|") < 3:
        return None
    parts = [part.strip() for part in line.split("|")]
    sku = ""
    if len(parts) >= 5:
        sku = re.sub(r"(?i)^sku\s*", "", parts[0]).strip()
        desc, qty_text, unit, price_text = parts[1], parts[2], parts[3], parts[4]
    elif len(parts) == 4:
        desc, qty_text, unit, price_text = parts
    else:
        return None
    if not desc or desc.lower() in {"description", "item"}:
        return None
    qty, qty_ok = parse_qty(qty_text)
    cents, money_ok = parse_amount(price_text)
    if not qty_ok or not money_ok or cents is None:
        return None
    return {
        "description": desc,
        "sku": sku,
        "qty": qty,
        "unit": unit,
        "unit_price_cents": cents,
    }


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def match_score(description: str, item: str, spec: str = "") -> float:
    query = (description or "").strip().lower()
    name = (item or "").strip().lower()
    if not query or not name:
        return 0.0
    if query == name or name in query:
        return 0.95
    name_tokens = _tokens(name)
    query_tokens = _tokens(query)
    if name_tokens and name_tokens <= query_tokens:
        return 0.9
    blob_tokens = _tokens(f"{item} {spec}")
    if not query_tokens or not blob_tokens:
        return 0.0
    overlap = len(query_tokens & name_tokens) / len(name_tokens) if name_tokens else 0
    ratio = SequenceMatcher(None, query, name).ratio()
    # A short shared word such as "drywall" is not a match by itself.
    if overlap < 0.6 or ratio < 0.45:
        return 0.0
    return (0.6 * overlap) + (0.4 * ratio)


def rank_matches(description: str, items: list[dict], limit: int = 5) -> list[dict]:
    scored = []
    for item in items:
        score = match_score(description, item.get("item") or "", item.get("spec") or "")
        if score >= 0.72:
            scored.append({
                "item": item["item"],
                "spec": item.get("spec") or "",
                "unit": item.get("unit") or "",
                "score": round(score, 3),
            })
    scored.sort(key=lambda row: (-row["score"], len(row["item"])))
    return scored[:limit]


def price_book_items() -> list[dict]:
    book = load_materials()
    items = list(book.get("items") or [])
    for group in (book.get("la_concrete") or {}).get("categories") or []:
        for entry in group.get("entries") or []:
            items.append(entry)
    return items


def suggest_lines(lines: list[dict], book_items: list[dict] | None = None) -> list[dict]:
    catalog = book_items if book_items is not None else price_book_items()
    out = []
    for line in lines:
        ranked = rank_matches(line.get("description") or "", catalog)
        suggestion = ranked[0] if ranked else None
        out.append({
            **line,
            "suggestions": ranked,
            "suggested_item": suggestion["item"] if suggestion else "",
            "suggested_score": suggestion["score"] if suggestion else 0,
        })
    return out


def read_upload(path) -> dict:
    found = read_text(path)
    parsed = parse_invoice(found["text"])
    parsed["lines"] = suggest_lines(parsed["lines"])
    parsed["read_method"] = found["method"]
    parsed["raw_text"] = found["text"]
    return parsed


def age_label(invoice_date: str, today: date) -> str:
    age = age_days(invoice_date, today)
    if age is None:
        return "no date on the invoice"
    if age < 0:
        return invoice_date
    if age == 0:
        return "today"
    if age == 1:
        return "1 day old"
    return f"{age} days old"


def invoice_label(supplier: str, invoice_date: str) -> str:
    who = (supplier or "").strip() or "supplier"
    when = (invoice_date or "").strip()
    if when:
        return f"your invoice, {who}, {when}"
    return f"your invoice, {who}"


def pick_latest(rows: list[dict]) -> dict[str, dict]:
    """Most recent confirmed invoice price for each matched price-book item."""
    chosen: dict[str, dict] = {}
    for row in rows:
        item = (row.get("match_item") or "").strip()
        if not item or row.get("unit_price_cents") is None:
            continue
        current = chosen.get(item)
        key = (row.get("invoice_date") or "", row.get("created") or "")
        if current is None or key >= (current.get("invoice_date") or "", current.get("created") or ""):
            chosen[item] = row
    return chosen


def public_alongside(line: dict) -> dict | None:
    record = line.get("price_record") or {}
    if record and not record.get("your_price") and record.get("price_type") != "your_invoice" and record.get("price") is not None:
        return {
            "price": record.get("price"),
            "unit": record.get("unit") or "",
            "label": record.get("source_name") or "public price",
        }
    ref = line.get("material_ref") or {}
    if ref and not ref.get("no_price") and ref.get("avg"):
        return {"price": ref.get("avg"), "unit": ref.get("unit") or "", "label": "public price book"}
    return None


def line_match_name(line: dict) -> str:
    ref = line.get("material_ref") or {}
    if ref.get("item"):
        return ref["item"]
    return ""


def apply_invoice_prices(lines: list[dict], prices: dict[str, dict], today: date):
    """Use the company's latest invoice unit price ahead of a public price.

    A price typed on the line stays. A lump with no quantity is not rewritten.
    """
    for line in lines:
        if line.get("quote_replaced"):
            continue
        record = line.get("price_record") or {}
        name = line_match_name(line)
        if not name and (line.get("item") or "") in prices:
            name = line["item"]
        hit = prices.get(name)
        if not hit:
            continue
        public = public_alongside(line)
        label = invoice_label(hit.get("supplier") or "", hit.get("invoice_date") or "")
        info = {
            "label": label,
            "unit_price_cents": int(hit["unit_price_cents"]),
            "unit": hit.get("unit") or "",
            "supplier": hit.get("supplier") or "",
            "date": hit.get("invoice_date") or "",
            "age_days": age_days(hit.get("invoice_date") or "", today),
            "age_label": age_label(hit.get("invoice_date") or "", today),
            "public_price": None if not public else public["price"],
            "public_unit": "" if not public else public["unit"],
            "public_label": "" if not public else public["label"],
            "used": False,
        }
        manual = bool(record.get("your_price"))
        qty = line.get("quantity")
        same_unit = units_compatible(line.get("unit") or "", hit.get("unit") or "")
        if not manual and qty is not None and same_unit and line.get("kind") != "measurement" and not line.get("lump"):
            quantity = Decimal(str(qty))
            factor = line.get("waste_factor") or {}
            if factor.get("saved") and factor.get("percent") not in (None, ""):
                quantity = quantity * (Decimal(1) + Decimal(str(factor["percent"])) / Decimal(100))
                line["waste_note"] = f"Your waste {factor['percent']}% is included."
            line["material_cents"] = int((quantity * Decimal(int(hit["unit_price_cents"]))).quantize(Decimal("1")))
            line["price_label"] = label
            line["price_record"] = {
                "id": "invoice",
                "item": label,
                "price": int(hit["unit_price_cents"]) / 100,
                "unit": hit.get("unit") or "",
                "source_name": label,
                "source_url": "",
                "date_retrieved": hit.get("invoice_date") or "",
                "price_date": hit.get("invoice_date") or None,
                "price_type": "your_invoice",
                "your_price": False,
            }
            _retotal(line)
            info["used"] = True
        line["invoice_price"] = info


def _retotal(line: dict):
    if line.get("excluded"):
        line["direct_cents"] = 0
        return
    if line.get("kind") == "measurement":
        return
    material = line.get("material_cents")
    labor = line.get("labor_cents")
    if material is None and labor is None:
        return
    line["direct_cents"] = (material or 0) + (labor or 0)
    labor_open = bool(line.get("labor_hint")) and labor is None and "left labor out" not in (line.get("labor_note") or "")
    if labor_open or (material is None and line.get("price_hint")):
        line["unpriced"] = True
    else:
        line["unpriced"] = False


def price_text(cents) -> str:
    if cents is None:
        return ""
    return money(cents)


def dollars_input(cents) -> str:
    if cents is None:
        return ""
    return f"{Decimal(int(cents)) / Decimal(100):.2f}"


def insert_invoice(conn, row: dict):
    conn.execute(
        """INSERT INTO supplier_invoices (
            id, company_id, status, supplier, invoice_date, source_file, read_method, created
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            row["id"], row["company_id"], row.get("status") or "draft", row.get("supplier") or "",
            row.get("invoice_date") or "", row.get("source_file") or "", row.get("read_method") or "", row.get("created") or "",
        ),
    )
    for line in row.get("lines") or []:
        _insert_line(conn, row["id"], row["company_id"], line)
    conn.commit()


def _insert_line(conn, invoice_id: str, company_id: int, line: dict):
    conn.execute(
        """INSERT INTO supplier_invoice_lines (
            id, invoice_id, company_id, description, sku, qty, unit, unit_price_cents,
            match_item, match_confirmed, suggested_item, suggested_score
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            line.get("id") or uuid.uuid4().hex[:12], invoice_id, company_id, line.get("description") or "",
            line.get("sku") or "", line.get("qty"), line.get("unit") or "", line.get("unit_price_cents"),
            line.get("match_item") or "", 1 if line.get("match_confirmed") else 0,
            line.get("suggested_item") or "", line.get("suggested_score") or 0,
        ),
    )


def get_invoice(conn, invoice_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM supplier_invoices WHERE id = ?", (invoice_id,)).fetchone()
    if not row:
        return None
    lines = conn.execute(
        "SELECT * FROM supplier_invoice_lines WHERE invoice_id = ? ORDER BY rowid",
        (invoice_id,),
    ).fetchall()
    return _hydrate(row, lines)


def list_invoices(conn, company_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM supplier_invoices WHERE company_id = ? ORDER BY created DESC",
        (company_id,),
    ).fetchall()
    out = []
    for row in rows:
        lines = conn.execute(
            "SELECT * FROM supplier_invoice_lines WHERE invoice_id = ? ORDER BY rowid",
            (row["id"],),
        ).fetchall()
        out.append(_hydrate(row, lines))
    return out


def _hydrate(row, lines) -> dict:
    return {
        "id": row["id"],
        "company_id": row["company_id"],
        "status": row["status"],
        "supplier": row["supplier"] or "",
        "invoice_date": row["invoice_date"] or "",
        "source_file": row["source_file"] or "",
        "read_method": row["read_method"] or "",
        "created": row["created"] or "",
        "lines": [
            {
                "id": line["id"],
                "description": line["description"] or "",
                "sku": line["sku"] or "",
                "qty": line["qty"],
                "unit": line["unit"] or "",
                "unit_price_cents": line["unit_price_cents"],
                "match_item": line["match_item"] or "",
                "match_confirmed": bool(line["match_confirmed"]),
                "suggested_item": line["suggested_item"] or "",
                "suggested_score": line["suggested_score"] or 0,
            }
            for line in lines
        ],
    }


def replace_lines(conn, invoice_id: str, company_id: int, header: dict, lines: list[dict]):
    conn.execute(
        "UPDATE supplier_invoices SET status = ?, supplier = ?, invoice_date = ? WHERE id = ? AND company_id = ?",
        (header["status"], header.get("supplier") or "", header.get("invoice_date") or "", invoice_id, company_id),
    )
    conn.execute("DELETE FROM supplier_invoice_lines WHERE invoice_id = ?", (invoice_id,))
    for line in lines:
        _insert_line(conn, invoice_id, company_id, line)
    conn.commit()


def confirmed_prices(conn, company_id: int) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT l.description, l.sku, l.qty, l.unit, l.unit_price_cents, l.match_item,
                  i.supplier, i.invoice_date, i.created
           FROM supplier_invoice_lines l
           JOIN supplier_invoices i ON i.id = l.invoice_id
           WHERE l.company_id = ? AND i.company_id = ? AND i.status = 'confirmed' AND l.match_confirmed = 1""",
        (company_id, company_id),
    ).fetchall()
    payload = [
        {
            "description": row["description"] or "",
            "sku": row["sku"] or "",
            "unit": row["unit"] or "",
            "unit_price_cents": row["unit_price_cents"],
            "match_item": row["match_item"] or "",
            "supplier": row["supplier"] or "",
            "invoice_date": row["invoice_date"] or "",
            "created": row["created"] or "",
        }
        for row in rows
    ]
    return pick_latest(payload)


def form_from_post(form, book_names: set[str]) -> tuple[dict | None, str]:
    supplier = str(form.get("supplier") or "").strip()
    invoice_date = parse_iso_date(str(form.get("invoice_date") or ""))
    if str(form.get("invoice_date") or "").strip() and not invoice_date:
        return None, "Enter the invoice date as YYYY-MM-DD."
    if not supplier:
        return None, "Enter the supplier."
    descriptions = form.getlist("description")
    skus = form.getlist("sku")
    qtys = form.getlist("qty")
    units = form.getlist("unit")
    prices = form.getlist("unit_price")
    matches = form.getlist("match_item")
    lines = []
    for index, desc in enumerate(descriptions):
        desc = str(desc).strip()
        price_text = str(prices[index] if index < len(prices) else "")
        if not desc and not price_text.strip():
            continue
        qty, qty_ok = parse_qty(str(qtys[index] if index < len(qtys) else ""))
        cents, money_ok = parse_amount(price_text)
        if not qty_ok or not money_ok:
            return None, "Quantities and unit prices have to be numbers."
        if not desc or cents is None:
            return None, "Each line needs a description and a unit price."
        match = str(matches[index] if index < len(matches) else "").strip()
        if match and match not in book_names:
            return None, f"“{match}” is not a price book item. Choose a listed item or No match."
        lines.append({
            "description": desc,
            "sku": str(skus[index] if index < len(skus) else "").strip(),
            "qty": qty,
            "unit": str(units[index] if index < len(units) else "").strip(),
            "unit_price_cents": cents,
            "match_item": match,
            "match_confirmed": bool(match),
            "suggested_item": match,
            "suggested_score": 0,
        })
    if not lines:
        return None, "Enter at least one line with a unit price."
    return {"supplier": supplier, "invoice_date": invoice_date, "status": "confirmed", "lines": lines}, ""


def book_names() -> set[str]:
    return {item["item"] for item in price_book_items() if item.get("item")}
