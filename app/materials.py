"""Whole-house material listings. Averages use only rows that could be normalized."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "prices_raw.csv"
SUMMARY_PATH = ROOT / "data" / "pricebook_summary.csv"
HISTORY_PATH = ROOT / "data" / "material_price_history.csv"
CHECKED = "2026-12-11"
CHECKED_LABEL = "Prices checked Dec 11, 2026"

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
            "listings": listings.get(key, []),
            "change": change_since_previous(history, row["item"]),
        })
    categories = []
    for item in items:
        if not categories or categories[-1]["name"] != item["category"]:
            categories.append({"name": item["category"], "entries": []})
        categories[-1]["entries"].append(item)
    by_name = {item["item"]: item for item in items}
    return {
        "checked": CHECKED,
        "checked_label": CHECKED_LABEL,
        "price_count": len(raw),
        "item_count": len(items),
        "categories": categories,
        "items": items,
        "by_name": by_name,
        "history": history,
    }


def match_line(line: dict, book: dict | None = None) -> dict | None:
    """Reference only. Does not choose a price for the line."""
    book = book or load_materials()
    name = LINE_ITEMS.get(line.get("code") or "")
    if not name and line.get("item") in book["by_name"]:
        name = line["item"]
    if not name:
        return None
    item = book["by_name"].get(name)
    if not item:
        return None
    return {
        "item": item["item"],
        "spec": item["spec"],
        "avg": item["avg"],
        "low": item["low"],
        "high": item["high"],
        "unit": item["unit"],
        "n": item["n"],
        "sources_count": item["sources_count"],
        "no_price": item["no_price"],
        "single_source": item["single_source"],
        "checked_label": book["checked_label"],
    }
