"""LA store shelf prices. Primary when a store covers the item; national book is the fallback.

Home Depot Huntington Park is dated 2026-12-12. Lowe's Pico Rivera and Ace Maywood
are dated 2026-12-13. A later file with the same columns is picked up automatically.
Package prices are converted (a batt bag becomes $/sf) before stores are averaged.
A NOT FOUND or NOT RETRIEVED row is left blank. It is not entered as zero.
Listings that do not share a unit are not blended.
"""

from __future__ import annotations

import csv
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATERIALS = ROOT / "data" / "r2" / "materials"
SHEET_SF = Decimal(32)

# Price-book item → (store key, unit the book already uses).
BOOK_LINKS = {
    "OSB 7/16 4x8": ("OSB 7/16 4x8", "$/sf"),
    "OSB 23/32 T&G 4x8": ("OSB 23/32 4x8 T&G", "$/sf"),
    "CDX plywood 1/2 4x8": ("CDX plywood 1/2 4x8", "$/sf"),
    "Drywall 1/2 4x8": ("1/2 in 4x8 drywall", "$/sf"),
    "R-13 batts": ("R-13 kraft insulation", "$/sf"),
    "R-19 batts": ("R-19 kraft insulation", "$/sf"),
    "2x4x8 lumber": ("2x4x8 stud", "$/lf"),
    "Bagged concrete 80 lb": ("80 lb concrete mix", "$/bag"),
    "Simpson H2.5A hurricane tie": ("Simpson H2.5A", "$/each"),
    "Tyvek HomeWrap 9x150": ("Tyvek HomeWrap", "$/sf"),
    "Architectural shingles - GAF Timberline HDZ": ("architectural shingles", "$/square"),
    "Architectural shingles - Owens Corning Duration": ("architectural shingles", "$/square"),
}

# Lowe's / Ace search numbers in la_store_prices.csv.
SEARCH_KEYS = {
    "1": "8d framing nails",
    "2": "16d framing nails",
    "3": "R-13 kraft insulation",
    "4": "R-19 kraft insulation",
    "5": "architectural shingles",
    "6": "synthetic roof underlayment",
    "7": "OSB 23/32 4x8 T&G",
    "8": "Tyvek HomeWrap",
    "9": "80 lb concrete mix",
    "10": "Tyvek tape",
    "11": "OSB 7/16 4x8",
    "12": "2x4x8 stud",
    "13": "1/2 in 4x8 drywall",
}


def _dec(value) -> Decimal | None:
    text = str(value or "").strip().replace(",", "").replace("$", "")
    if not text or not re.fullmatch(r"-?\d+(\.\d+)?", text):
        return None
    return Decimal(text)


def _money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):f}"


def _no_price(product: str, price) -> bool:
    """A parenthetical '3 in not found' still has a shelf price. An empty price does not."""
    return price is None


def _sf_from_text(text: str) -> Decimal | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:sq\.?\s*)?sf\b", text, re.I)
    if not match:
        match = re.search(r"(\d+(?:\.\d+)?)\s*sq\.?\s*ft\b", text, re.I)
    if match:
        return Decimal(match.group(1))
    # "10 sq" is a roofing square. "sq ft" was already handled.
    squares = re.search(r"(\d+(?:\.\d+)?)\s*sq\b(?!\s*\.?\s*ft)", text, re.I)
    if squares:
        return Decimal(squares.group(1)) * Decimal(100)
    feet = re.search(r"(\d+(?:\.\d+)?)\s*ft\s*x\s*(\d+(?:\.\d+)?)\s*ft", text, re.I)
    if feet:
        return Decimal(feet.group(1)) * Decimal(feet.group(2))
    return None


def _conversions(price: Decimal, unit: str, product: str) -> dict[str, Decimal]:
    """Package price expressed in every unit the label supports. No guessed factors."""
    blob = f"{unit} {product}"
    out: dict[str, Decimal] = {}
    unit_l = unit.lower()
    sf = _sf_from_text(blob)
    if "sheet" in unit_l and re.search(r"4\s*(?:ft|')?\s*x\s*8", blob, re.I):
        sf = SHEET_SF
    if sf and sf > 0:
        out["$/sf"] = price / sf
        out["$/square"] = price / sf * Decimal(100)
    if unit_l in {"each", "sheet", "bag", "roll", "box", "bundle"} or unit_l.startswith("box") or unit_l.startswith("bag") or unit_l.startswith("roll") or "80 lb" in unit_l:
        label = "each"
        if "80 lb" in unit_l or unit_l == "bag":
            label = "bag"
        elif "sheet" in unit_l:
            label = "sheet"
        elif "roll" in unit_l:
            label = "roll"
        elif "box" in unit_l or "1 lb" in unit_l:
            label = "box" if "box" in unit_l else "lb"
        elif "bundle" in unit_l:
            label = "bundle"
        out[f"$/{label}"] = price
    if re.search(r"\b2x4x8\b|x 96 in|x 8 ft", blob, re.I) and "$/each" in out:
        out["$/lf"] = price / Decimal(8)
    count = re.search(r"(\d+)\s*/\s*box|box of (\d+)", blob, re.I)
    if count:
        pieces = Decimal(count.group(1) or count.group(2))
        if pieces:
            out["$/each"] = price / pieces
    return out


def _canonical(item: str, product: str) -> tuple[str, bool]:
    """Return (key, include_in_average). A stand-in product is not blended into the named item."""
    name = (item or "").strip()
    product_l = (product or "").lower()
    if name.isdigit():
        key = SEARCH_KEYS.get(name, name)
    else:
        key = {
            "OSB 7/16 4x8 sheathing": "OSB 7/16 4x8",
            "OSB 23/32 4x8 T&G subfloor (generic)": "OSB 23/32 4x8 T&G",
            "OSB 23/32 4x8 T&G (alt)": "OSB 23/32 LP Premium",
            "Tyvek HomeWrap 9x150": "Tyvek HomeWrap",
            "Tyvek tape 3 in": "Tyvek tape",
            "80 lb Quikrete concrete mix": "80 lb concrete mix",
        }.get(name, name)
    include = True
    if "(alt)" in name.lower() and "forcefield" in product_l:
        key = "OSB 7/16 ForceField"
    elif "not tyvek" in product_l:
        key = "generic house wrap"
    elif name == "Tyvek HomeWrap 9x100" and product.lower().startswith("not found"):
        key = "generic house wrap 9x100"
    elif "advantech not confirmed" in product_l:
        key = "OSB 23/32 4x8 T&G"
    return key, include


def _read_hd(path: Path) -> list[dict]:
    rows = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            product = row.get("product") or ""
            rows.append({
                "key_raw": row.get("item") or "",
                "store": "Home Depot",
                "location": f"{row.get('store_name') or 'Huntington Park'} #{row.get('store_number') or ''}".strip(),
                "product": product,
                "brand": row.get("brand") or "",
                "sku": row.get("hd_item_number") or "",
                "price": _dec(row.get("price")),
                "unit": row.get("unit") or "",
                "stock": row.get("in_stock") or "",
                "url": row.get("url") or "",
                "date": row.get("accessed_date") or "",
                "missing": _no_price(product, _dec(row.get("price"))),
            })
    return rows


def _read_la(path: Path) -> list[dict]:
    rows = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            product = row.get("product_name") or ""
            rows.append({
                "key_raw": row.get("item") or "",
                "store": row.get("store_chain") or "",
                "location": row.get("store_location") or "",
                "product": product,
                "brand": row.get("brand") or "",
                "sku": row.get("sku") or "",
                "price": _dec(row.get("price")),
                "unit": row.get("unit") or "",
                "stock": row.get("stock_status") or "",
                "url": row.get("url") or "",
                "date": row.get("access_date") or "",
                "missing": _no_price(product, _dec(row.get("price"))),
            })
    return rows


def _listings() -> list[dict]:
    found = []
    hd = MATERIALS / "homedepot_local_prices.csv"
    la = MATERIALS / "la_store_prices.csv"
    if hd.exists():
        found.extend(_read_hd(hd))
    if la.exists():
        found.extend(_read_la(la))
    for path in sorted(MATERIALS.glob("*_store_prices.csv")):
        if path.name == "la_store_prices.csv":
            continue
        found.extend(_read_la(path) if "store_chain" in path.read_text().splitlines()[0] else _read_hd(path))
    return found


def _pick_unit(usable: list[dict]) -> str:
    """Unit the most stores can express. Coverage units win a tie. Incompatible units stay unblended."""
    order = ("$/sf", "$/lf", "$/bag", "$/each", "$/roll", "$/sheet", "$/square", "$/lb", "$/box", "$/bundle")
    counts: dict[str, set[str]] = {}
    for row in usable:
        for unit in row["converted_dec"]:
            counts.setdefault(unit, set()).add(row["store"])
    if not counts:
        return ""
    return sorted(counts, key=lambda unit: (-len(counts[unit]), order.index(unit) if unit in order else 99))[0]


def _listing_view(row: dict, key: str, include: bool) -> dict:
    price = row["price"]
    converted = _conversions(price, row["unit"], row["product"]) if price is not None else {}
    return {
        "key": key,
        "include": include and not row["missing"],
        "store": row["store"],
        "location": row["location"],
        "product": row["product"],
        "brand": row["brand"],
        "sku": row["sku"],
        "package_price": price,
        "package_unit": row["unit"],
        "stock": row["stock"],
        "url": row["url"],
        "date": row["date"],
        "missing": row["missing"] or price is None,
        "converted": {unit: _money(amount) for unit, amount in converted.items()},
        "converted_dec": converted,
    }


def store_book() -> dict:
    grouped: dict[str, list[dict]] = {}
    for row in _listings():
        key, include = _canonical(row["key_raw"], row["product"])
        if row["missing"]:
            include = False
        grouped.setdefault(key, []).append(_listing_view(row, key, include))
    items = []
    for key, listings in grouped.items():
        usable = [row for row in listings if row["include"] and row["converted_dec"]]
        preferred = _pick_unit(usable)
        by_store: dict[str, list[Decimal]] = {}
        for row in usable:
            amount = row["converted_dec"].get(preferred)
            if amount is None:
                continue
            by_store.setdefault(row["store"], []).append(amount)
        store_means = {store: sum(prices) / len(prices) for store, prices in by_store.items()}
        average = sum(store_means.values()) / len(store_means) if store_means else None
        items.append({
            "item": key,
            "unit": preferred,
            "avg": _money(average) if average is not None else "",
            "low": _money(min(store_means.values())) if store_means else "",
            "high": _money(max(store_means.values())) if store_means else "",
            "stores": len(store_means),
            "store_means": {store: _money(amount) for store, amount in store_means.items()},
            "listings": [{k: v for k, v in row.items() if k != "converted_dec"} for row in listings],
            "priced": average is not None,
            "basis": "LA store average" if len(store_means) > 1 else ("LA store" if store_means else "not found"),
        })
    items.sort(key=lambda row: row["item"])
    by_name = {row["item"]: row for row in items}
    return {"items": items, "by_name": by_name, "links": BOOK_LINKS}


def attach_store_prices(book: dict) -> dict:
    """Mark price-book items the stores cover. The national avg field is left as published."""
    stores = store_book()
    book["store_prices"] = stores
    for item in book.get("items") or []:
        link = BOOK_LINKS.get(item["item"])
        store = stores["by_name"].get(link[0]) if link else None
        if not store or not store["priced"] or link[1] != store["unit"]:
            item["store"] = None
            continue
        item["store"] = {
            "avg": store["avg"],
            "low": store["low"],
            "high": store["high"],
            "unit": store["unit"],
            "stores": store["stores"],
            "basis": store["basis"],
            "national_avg": item["avg"],
            "national_unit": item["unit"],
            "listings": store["listings"],
        }
    return book


def reference_price(item: dict) -> dict:
    """Store average when the units match, otherwise the national book."""
    store = item.get("store")
    if store and store.get("avg"):
        return {
            "avg": store["avg"],
            "low": store["low"],
            "high": store["high"],
            "unit": store["unit"],
            "basis": store["basis"],
            "national_avg": store["national_avg"],
            "national_unit": store["national_unit"],
            "stores": store["stores"],
            "listings": store["listings"],
            "date_checked": max((row.get("date") or "" for row in store["listings"]), default=""),
        }
    return {
        "avg": item.get("avg") or "",
        "low": item.get("low") or "",
        "high": item.get("high") or "",
        "unit": item.get("unit") or "",
        "basis": "national",
        "national_avg": item.get("avg") or "",
        "national_unit": item.get("unit") or "",
        "stores": 0,
        "listings": [],
        "date_checked": "",
    }
