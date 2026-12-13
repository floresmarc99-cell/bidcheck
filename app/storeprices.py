"""LA store shelf prices. Primary when a store covers the item; national book is the fallback.

Home Depot Huntington Park is dated 2026-12-12. Lowe's Pico Rivera, Lowe's Norwalk,
and Ace Maywood are dated 2026-12-13. Lowe's item numbers are not a shared list, so a
row is matched on the product text. A later file with the same columns is picked up automatically.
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

def _store_label(chain: str, location: str) -> str:
    """One shelf location is one store. Two Lowe's buildings are not averaged together first."""
    loc = (location or "").lower()
    chain_l = (chain or "").lower()
    if any(token in loc for token in ("online", "no store", "not an la store", "no la store", "anderson")) or "online" in chain_l:
        return "Online, no store selected"
    if chain == "Home Depot" and not loc.strip():
        return "Online, no store selected"
    if "norwalk" in loc:
        return "Lowe's Norwalk"
    if "pico" in loc:
        return "Lowe's Pico Rivera"
    if "maywood" in loc or "ace" in (chain or "").lower():
        return "Ace Hardware Maywood"
    if "huntington" in loc or chain == "Home Depot":
        return "Home Depot Huntington Park"
    return f"{chain} {location}".strip()


def _key_from_text(text: str) -> str:
    """Classify a shelf row from the product words. Item numbers differ by store list."""
    p = (text or "").lower()
    if re.search(r"\b8d\b", p):
        return "8d framing nails"
    if re.search(r"\b16d\b", p):
        return "16d framing nails"
    if "r-13" in p or "r13" in p:
        return "R-13 kraft insulation"
    if "r-19" in p or "r19" in p:
        return "R-19 kraft insulation"
    if "tape" in p and "tyvek" in p:
        return "Tyvek tape"
    if "not tyvek" in p:
        return "generic house wrap"
    if "tyvek" in p and ("house wrap" in p or "homewrap" in p or "housewrap" in p or "house-wrap" in p):
        return "Tyvek HomeWrap"
    if any(word in p for word in ("underlayment", "feltbuster", "shinglelayment", "proarmor")):
        return "synthetic roof underlayment"
    if any(word in p for word in ("shingle", "timberline", "oakridge", "duration")):
        return "architectural shingles"
    if "23/32" in p and any(word in p for word in ("osb", "tongue", "subfloor")):
        return "OSB 23/32 4x8 T&G"
    if "7/16" in p and "osb" in p:
        return "OSB 7/16 4x8"
    if "5/8" in p and any(word in p for word in ("type x", "fire-shield", "firecode", "fire shield")):
        return "5/8 in 4x8 Type X drywall"
    if ("1/2" in p or "1-2" in p) and "drywall" in p:
        return "1/2 in 4x8 drywall"
    if "15/32" in p and "plywood" in p:
        return "15/32 plywood sheathing"
    if "80 lb" in p or "80-lb" in p:
        return "80 lb concrete mix"
    if re.search(r"2\s*in\s*x\s*4\s*in\s*x\s*96|2x4x8", p):
        return "2x4x8 stud"
    if re.search(r"2\s*in\s*x\s*6\s*in\s*x\s*8|2x6x8", p):
        return "2x6x8"
    return ""


def _category_head(product: str) -> str:
    """The words before the brand dash are the researcher's item name."""
    head = re.split(r"\s+-\s+", product or "", maxsplit=1)[0].strip()
    if not head or head.lower().startswith("not retrieved"):
        return ""
    return head


def _mep_key(text: str) -> str:
    """One name for a shelf row and the online listing of the same item."""
    p = (text or "").lower()
    if "romex" in p or "nm-b" in p:
        if re.search(r"12\s*/\s*2", p):
            return "Romex 12/2 250 ft"
        if re.search(r"10\s*/\s*2", p):
            return "Romex 10/2 250 ft"
        if re.search(r"14\s*/\s*2", p):
            return "Romex 14/2 250 ft"
    if "elbow" in p and "pex" in p:
        return "PEX 1/2 in crimp elbow"
    if "coupling" in p and "pex" in p:
        return "PEX 1/2 in crimp coupling"
    if "crimp ring" in p:
        return "PEX copper crimp rings"
    if "pex" in p and ("3/4" in p or "3-4" in p):
        return "PEX-B 3/4 in x 100 ft"
    if "pex" in p and "1/2" in p:
        return "PEX-B 1/2 in x 100 ft"
    if "gfci" in p and re.search(r"\b20\s*-?\s*a", p):
        return "20A GFCI outlet"
    if "gfci" in p:
        return "15A GFCI outlet"
    if "load center" in p or ("panel" in p and re.search(r"\b200\s*-?\s*a", p)):
        if re.search(r"\b100\s*-?\s*a", p) and not re.search(r"\b200\s*-?\s*a", p):
            return "100A load center"
        if re.search(r"\b200\s*-?\s*a", p):
            return "200A load center"
        return "Load center"
    if "breaker" in p and re.search(r"\b20\s*-?\s*a", p):
        return "20A single-pole breaker"
    if "breaker" in p and re.search(r"\b15\s*-?\s*a", p):
        return "15A single-pole breaker"
    if ("old work" in p or "old-work" in p) and ("box" in p or "gang" in p):
        return "1-gang electrical box, old work"
    if ("box" in p or "gang" in p) and ("new work" in p or "new-work" in p or "outlet box" in p or "electrical box" in p):
        return "1-gang electrical box, new work"
    if "receptacle" in p or ("outlet" in p and "duplex" in p) or ("15" in p and "outlet" in p and "gfci" not in p):
        if re.search(r"\b20\s*-?\s*a", p):
            return "20A duplex receptacle"
        return "15A duplex receptacle"
    return ""


def _is_round4_material(head: str) -> bool:
    text = (head or "").lower()
    tokens = (
        "romex", "electrical box", "receptacle", "gfci", "toggle", "load center", "breaker",
        "pex", "water heater", "toilet", "faucet", "valve", "led", "mini-split", "flex duct",
        "window", "patio door", "prehung", "baseboard", "casing", "paint",
    )
    return any(token in text for token in tokens)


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
    if not out:
        label = re.sub(r"\s+", " ", unit_l).strip() or "each"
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
    """Return (key, include_in_average). Product text wins over the item number."""
    name = (item or "").strip()
    product_l = (product or "").lower()
    if "(alt)" in name.lower() and "forcefield" in product_l:
        return "OSB 7/16 ForceField", True
    if "not tyvek" in product_l:
        return "generic house wrap", True
    if name == "Tyvek HomeWrap 9x100" and product_l.startswith("not found"):
        return "generic house wrap 9x100", True
    if "advantech not confirmed" in product_l:
        return "OSB 23/32 4x8 T&G", True
    if "(alt)" in name.lower():
        return name, True
    # A bare item number is a store's private list. Read the product instead.
    if (product or "").lower().startswith("not retrieved"):
        return "Not retrieved", False
    if name.isdigit() or not name:
        shared = _mep_key(product)
        if shared:
            return shared, True
        head = _category_head(product)
        if _is_round4_material(head):
            return head, True
        return _key_from_text(product) or name, True
    named = {
        "OSB 7/16 4x8 sheathing": "OSB 7/16 4x8",
        "OSB 23/32 4x8 T&G subfloor (generic)": "OSB 23/32 4x8 T&G",
        "Tyvek HomeWrap 9x150": "Tyvek HomeWrap",
        "Tyvek tape 3 in": "Tyvek tape",
        "80 lb Quikrete concrete mix": "80 lb concrete mix",
        "5/8 in 4x8 Type X drywall": "5/8 in 4x8 Type X drywall",
        "2x6x8": "2x6x8",
        "R-13 batt": "R-13 kraft insulation",
        "R-19 batt": "R-19 kraft insulation",
    }
    return named.get(name, name), True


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
        "store": _store_label(row["store"], row["location"]),
        "chain": row["store"],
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
        if _store_label(row["store"], row["location"]).startswith("Online"):
            key = f"{key} (online)"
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
            "basis": "online, no store selected" if key.endswith("(online)") else ("LA store average" if len(store_means) > 1 else ("LA store" if store_means else "not found")),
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
