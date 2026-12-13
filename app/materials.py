"""Whole-house material listings. Averages use only rows that could be normalized."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from app.gapfill import gap_catalog
from app.storeprices import attach_store_prices, reference_price

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "prices_raw.csv"
SUMMARY_PATH = ROOT / "data" / "pricebook_summary.csv"
HISTORY_PATH = ROOT / "data" / "material_price_history.csv"
NOT_FOUND_PATH = ROOT / "data" / "not_found_pass2.csv"
LA_PATH = ROOT / "data" / "la_concrete_site.csv"
CHECKED = "2026-12-11"
CHECKED_LABEL = "Prices checked Dec 11, 2026"
LISTING_LABEL = "per listing as sold, see product title"

# Takeoff lines whose wording is the same material as a price-book item.
# Anything else stays unmatched, so a missing price is never filled in.
LINE_ITEMS = {
    "slab_cy": "Ready-mix concrete 2500 PSI",
}


def _rows(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def is_excluded(row: dict) -> bool:
    if not (row.get("normalized_price") or "").strip():
        return True
    conversion = (row.get("conversion") or "").lower()
    return conversion.startswith("not normalized")


def exclusion_reason(row: dict) -> str:
    conversion = (row.get("conversion") or "").strip()
    if conversion.lower().startswith("not normalized"):
        return conversion
    return "Pack size or square feet isn't shown, so this listing stays out of the average."


def is_listing_as_sold(unit: str) -> bool:
    return "listing as sold" in (unit or "").lower()


def badge(local_or_national: str) -> str:
    text = local_or_national or ""
    if "LA-local" in text:
        return "LA-local"
    return "national online"


def _num(text: str) -> Decimal | None:
    text = (text or "").strip()
    if not text:
        return None
    return Decimal(text)


def load_history() -> list[dict]:
    if not HISTORY_PATH.exists():
        return []
    return _rows(HISTORY_PATH)


def change_since_previous(history: list[dict], item: str) -> dict | None:
    """Difference between the latest check and the one before it, for one item."""
    rows = [row for row in history if row["item"] == item and (row.get("average") or "").strip()]
    rows.sort(key=lambda row: row["date"])
    if len(rows) < 2:
        return None
    previous, latest = rows[-2], rows[-1]
    return {
        "previous_date": previous["date"],
        "latest_date": latest["date"],
        "previous": Decimal(previous["average"]),
        "latest": Decimal(latest["average"]),
        "delta": Decimal(latest["average"]) - Decimal(previous["average"]),
    }


def _fmt_avg(amount: Decimal) -> str:
    text = f"{amount.quantize(Decimal('0.01')):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def load_la_concrete() -> dict:
    """LA ready-mix, delivery, pumping, toilets, dumpsters, base, fence, and rental."""
    if not LA_PATH.exists():
        return {"categories": [], "calls": []}
    grouped: dict[str, dict[str, dict]] = {}
    calls = []
    for row in _rows(LA_PATH):
        record = (row.get("record_type") or "").strip()
        in_average = (row.get("in_average") or "").strip().lower() == "yes"
        price_text = (row.get("normalized_price") or row.get("price") or "").strip()
        is_guide = "cost-guide" in record
        is_call = record == "no published price" or record == "note" or not price_text
        phone = (row.get("phone") or "").strip()
        entry = {
            "seller": row.get("seller") or "",
            "product": row.get("product") or "",
            "unit": row.get("unit") or "",
            "price": row.get("price") or "",
            "normalized_unit": row.get("normalized_unit") or "",
            "normalized_price": row.get("normalized_price") or "",
            "conversion": row.get("conversion") or "",
            "badge": "LA-local",
            "url": row.get("url") or "",
            "phone": phone,
            "record_type": record,
            "notes": row.get("notes") or "",
            "in_average": in_average and not is_guide and not is_call,
            "cost_guide": is_guide,
            "call": is_call,
            "excluded": not in_average or is_guide or is_call,
            "reason": record or "Left out of the average.",
        }
        if is_call:
            calls.append({
                "category": row.get("category") or "",
                "item": row.get("item") or "",
                "seller": entry["seller"],
                "phone": phone or "phone not listed",
                "notes": entry["notes"],
                "url": entry["url"],
            })
        key = (row.get("category") or "", row.get("item") or "")
        bucket = grouped.setdefault(key[0], {})
        item = bucket.setdefault(key[1], {
            "category": key[0],
            "item": key[1],
            "spec": row.get("spec") or "",
            "listings": [],
            "calls": [],
        })
        if is_call:
            item["calls"].append(calls[-1])
        else:
            item["listings"].append(entry)
    categories = []
    for name, items in grouped.items():
        entries = []
        for item in items.values():
            priced = [row for row in item["listings"] if row["in_average"]]
            amounts = []
            for row in priced:
                try:
                    amounts.append(Decimal(row["normalized_price"] or row["price"]))
                except Exception:
                    continue
            sellers = {row["seller"] for row in priced if row["seller"]}
            item.update({
                "n": len(amounts),
                "avg": _fmt_avg(sum(amounts) / len(amounts)) if amounts else "",
                "low": _fmt_avg(min(amounts)) if amounts else "",
                "high": _fmt_avg(max(amounts)) if amounts else "",
                "unit": next((row["normalized_unit"] for row in priced if row["normalized_unit"]), ""),
                "sources_count": len(sellers),
                "single_source": len(sellers) == 1 and len(amounts) > 0,
                "no_price": len(amounts) == 0,
                "listing_as_sold": False,
                "has_local": True,
            })
            entries.append(item)
        categories.append({"name": name, "entries": entries})
    return {"categories": categories, "calls": calls}


def load_materials() -> dict:
    raw = _rows(RAW_PATH)
    summary = _rows(SUMMARY_PATH)
    history = load_history()
    listings: dict[tuple[str, str], list[dict]] = {}
    for row in raw:
        key = (row["category"], row["item"])
        excluded = is_excluded(row)
        listings.setdefault(key, []).append({
            "seller": row["seller"],
            "product": row["product"],
            "sku": row["sku"],
            "unit": row["unit"],
            "price": row["price"],
            "normalized_unit": row["normalized_unit"],
            "normalized_price": row["normalized_price"],
            "conversion": row["conversion"],
            "badge": badge(row["local_or_national"]),
            "local_or_national": row["local_or_national"],
            "date_checked": row["date_checked"],
            "url": row["url"],
            "batch": row.get("batch") or "",
            "listing_as_sold": is_listing_as_sold(row.get("normalized_unit") or ""),
            "excluded": excluded,
            "reason": exclusion_reason(row) if excluded else "",
        })
    items = []
    for row in summary:
        key = (row["category"], row["item"])
        count = int(row["sources_count"] or 0)
        n = int(row["n"] or 0)
        items.append({
            "category": row["category"],
            "item": row["item"],
            "spec": row["spec"],
            "n": n,
            "avg": row["avg"],
            "low": row["low"],
            "high": row["high"],
            "unit": row["unit"],
            "sources_count": count,
            "excluded_count": int(row["unnormalized_listings_excluded"] or 0),
            "single_source": count == 1,
            "no_price": n == 0,
            "listing_as_sold": is_listing_as_sold(row["unit"]),
            "has_local": any(listing["badge"] == "LA-local" for listing in listings.get(key, [])),
            "listings": listings.get(key, []),
            "change": change_since_previous(history, row["item"]),
        })
    categories = []
    for item in items:
        if not categories or categories[-1]["name"] != item["category"]:
            categories.append({"name": item["category"], "entries": []})
        categories[-1]["entries"].append(item)
    by_name = {item["item"]: item for item in items}
    book = {
        "checked": CHECKED,
        "checked_label": CHECKED_LABEL,
        "price_count": len(raw),
        "item_count": len(items),
        "categories": categories,
        "items": items,
        "by_name": by_name,
        "history": history,
        "not_found": _rows(NOT_FOUND_PATH) if NOT_FOUND_PATH.exists() else [],
        "la_concrete": load_la_concrete(),
        "gap": gap_catalog(),
    }
    return attach_store_prices(book)


def match_line(line: dict, book: dict | None = None) -> dict | None:
    """Reference only. Does not choose a price for the line."""
    book = book or load_materials()
    name = LINE_ITEMS.get(line.get("code") or "")
    if not name and line.get("item") in book["by_name"]:
        name = line["item"]
    if not name:
        return None
    item = book["by_name"].get(name)
    if not item or item.get("listing_as_sold") or is_listing_as_sold(item.get("unit") or ""):
        return None
    chosen = reference_price(item)
    local = chosen["basis"] != "national"
    return {
        "item": item["item"],
        "category": item.get("category") or "",
        "spec": item["spec"],
        "avg": chosen["avg"],
        "low": chosen["low"],
        "high": chosen["high"],
        "unit": chosen["unit"],
        "n": item["n"],
        "sources_count": chosen["stores"] if local else item["sources_count"],
        "no_price": not chosen["avg"],
        "single_source": (chosen["stores"] == 1) if local else item["single_source"],
        "checked_label": "LA store prices" if local else book["checked_label"],
        "date_checked": chosen["date_checked"] or _latest_checked(item.get("listings") or []),
        "basis": chosen["basis"],
        "national_avg": chosen["national_avg"],
        "national_unit": chosen["national_unit"],
        "store_listings": chosen["listings"],
    }


def _latest_checked(listings: list[dict]) -> str:
    dates = [row.get("date_checked") or "" for row in listings if row.get("date_checked")]
    return max(dates) if dates else ""
