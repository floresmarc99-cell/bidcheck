"""Cited gap-fill prices, Norwalk fees, duration, exclusions, and reprice.

Numbers come from the CSVs. A missing figure stays blank.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAP_PATH = ROOT / "data" / "gap_fill.csv"
LABOR_PATH = ROOT / "data" / "labor_extras.csv"
SITE_PATH = ROOT / "data" / "la_concrete_site.csv"

STALE_DAYS = 90
HOURS_PER_WEEK = Decimal(40)

EXCLUSION_LIBRARY = [
    "Permits and plan-check fees, when the owner pulls the permit",
    "Unforeseen conditions behind existing walls",
    "Hazardous material testing and abatement",
    "Landscaping and irrigation",
    "Utility company fees and charges",
    "Engineering and special inspections beyond what is listed",
    "Furniture and appliances, unless an allowance or a line lists them",
]

ALLOWANCE_NAMES = ["Countertops", "Plumbing fixtures", "Flooring", "Tile", "Appliances", "Lighting"]
OVERAGE_RULE = (
    "If the selection costs more than this allowance, the difference is added to the price. "
    "If it costs less, the difference is credited."
)


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _dec(text: str) -> Decimal | None:
    text = (text or "").strip().replace(",", "").replace("$", "")
    if not text or text.upper().startswith("NOT"):
        return None
    try:
        return Decimal(text)
    except Exception:
        return None


def cost_guide_label(source_type: str) -> str:
    if (source_type or "").strip().lower() == "cost guide":
        return "cost guide (not official)"
    return source_type or ""


def display_category(row: dict) -> str | None:
    category = row.get("category") or ""
    item = (row.get("item") or "").lower()
    if category.startswith("14"):
        return None
    if any(token in item for token in ("hdu", "htt", "sstb", "titen", "simpson")) or item.startswith(("a35", "lus", "msta")):
        return "Simpson hardware"
    if "stucco" in item or "lahabra" in item or "jumbo tex" in item:
        return "Stucco"
    if category.startswith("11"):
        return "Appliances"
    if any(token in item for token in ("counter", "quartz", "laminate", "vanity", "granite", "cultured marble")):
        return "Countertops"
    if category.startswith("13"):
        if any(token in item for token in ("sprinkler", "solar", "battery")):
            return "Systems"
        return "Sub unit rates"
    return category


def gap_catalog() -> dict:
    groups: dict[str, list[dict]] = {}
    count = 0
    for row in _rows(GAP_PATH):
        name = display_category(row)
        if not name:
            continue
        count += 1
        source_type = row.get("source_type") or ""
        groups.setdefault(name, []).append({
            "category": name,
            "item": row.get("item") or "",
            "spec": row.get("spec") or "",
            "seller": row.get("seller") or "",
            "product": row.get("product") or "",
            "price": row.get("price") or "",
            "unit": row.get("unit") or "",
            "normalized_price": row.get("normalized_price") or "",
            "normalized_unit": row.get("normalized_unit") or "",
            "date_checked": row.get("date_checked") or "",
            "url": row.get("url") or "",
            "source_type": source_type,
            "source_label": cost_guide_label(source_type),
            "not_found": source_type.strip().lower() == "not found" or not (row.get("price") or "").strip(),
        })
    order = ["Systems", "Sub unit rates", "Countertops", "Appliances", "Stucco", "Simpson hardware"]
    names = order + [name for name in groups if name not in order]
    return {
        "count": count,
        "categories": [{"name": name, "entries": groups.get(name, [])} for name in names if groups.get(name)],
    }


def _fee_row(needle: str) -> dict | None:
    for row in _rows(GAP_PATH):
        if needle.lower() in (row.get("item") or "").lower():
            return row
    return None


def _bands(spec: str) -> list[dict]:
    found = []
    for match in re.finditer(
        r"\$([0-9,]+)-\$([0-9,]+)\s*=\s*\$([0-9,]+)\s*\+\s*\$([0-9.]+)",
        spec or "",
    ):
        found.append({
            "low": Decimal(match.group(1).replace(",", "")),
            "high": Decimal(match.group(2).replace(",", "")),
            "base": Decimal(match.group(3).replace(",", "")),
            "per_thousand": Decimal(match.group(4)),
        })
    return found


def norwalk_building_fee(valuation) -> dict | None:
    """Permit fee only inside the bands quoted in the gap-fill excerpt."""
    row = _fee_row("Norwalk building permit fee table")
    if row is None or valuation in (None, ""):
        return None
    amount = Decimal(str(valuation))
    for band in _bands(row.get("spec") or ""):
        if band["low"] <= amount <= band["high"]:
            thousands = (amount - band["low"]) // Decimal(1000)
            fee = band["base"] + band["per_thousand"] * thousands
            return {
                "fee": fee,
                "formula": (
                    f"${band['base']} + ${band['per_thousand']} per $1,000 over ${band['low']} "
                    f"({thousands} thousand). Whole thousands. The excerpt does not round a fraction up."
                ),
                "quote": row.get("spec") or "",
                "url": row.get("url") or "",
                "seller": row.get("seller") or "",
                "date": row.get("date_checked") or "",
            }
    return {
        "fee": None,
        "formula": "This valuation is outside the bands quoted in the gap-fill excerpt.",
        "quote": row.get("spec") or "",
        "url": row.get("url") or "",
        "seller": row.get("seller") or "",
        "date": row.get("date_checked") or "",
    }


def _pct_row(needle: str) -> dict | None:
    return _fee_row(needle)


def norwalk_sheet(valuation, toggles: dict | None = None) -> dict:
    toggles = toggles or {}
    building = norwalk_building_fee(valuation)
    lines = []
    base = building["fee"] if building else None
    if building:
        lines.append({**building, "name": "Norwalk building permit", "confirm": False})
    if base is not None:
        plan = _pct_row("Norwalk plan check")
        if plan and _dec(plan.get("price")) is not None:
            rate = _dec(plan["price"])
            lines.append({
                "name": "Norwalk plan check",
                "fee": (base * rate).quantize(Decimal("0.01")),
                "formula": f"{rate} times the building permit fee.",
                "quote": plan.get("spec") or "",
                "url": plan.get("url") or "",
                "date": plan.get("date_checked") or "",
                "confirm": False,
            })
        tech = _pct_row("Norwalk technology")
        if tech and _dec(tech.get("price")) is not None:
            rate = _dec(tech["price"])
            lines.append({
                "name": "Norwalk technology and general plan",
                "fee": (base * rate).quantize(Decimal("0.01")),
                "formula": f"{rate} times the building permit fee (5% + 5%).",
                "quote": tech.get("spec") or "",
                "url": tech.get("url") or "",
                "date": tech.get("date_checked") or "",
                "confirm": False,
            })
        processing = _pct_row("Norwalk permit processing")
        if processing and _dec(processing.get("price")) is not None:
            lines.append({
                "name": "Norwalk permit processing",
                "fee": _dec(processing["price"]),
                "formula": "Flat fee.",
                "quote": processing.get("spec") or "",
                "url": processing.get("url") or "",
                "date": processing.get("date_checked") or "",
                "confirm": False,
            })
        if valuation not in (None, ""):
            smi = _pct_row("Norwalk SMI")
            if smi and _dec(smi.get("price")) is not None:
                raw = (Decimal(str(valuation)) * _dec(smi["price"])).quantize(Decimal("0.01"))
                lines.append({
                    "name": "Norwalk SMI",
                    "fee": max(raw, Decimal("0.50")),
                    "formula": "Valuation times 0.00013, minimum $0.50.",
                    "quote": smi.get("spec") or "",
                    "url": smi.get("url") or "",
                    "date": smi.get("date_checked") or "",
                    "confirm": False,
                })
        if toggles.get("norwalk_mep") and base is not None:
            mep = _pct_row("Norwalk MEP")
            if mep and _dec(mep.get("price")) is not None:
                lines.append({
                    "name": "Norwalk MEP inspection add-ons",
                    "fee": (base * _dec(mep["price"])).quantize(Decimal("0.01")),
                    "formula": "Plumbing, electrical, and mechanical, each 10% of the building permit fee.",
                    "quote": mep.get("spec") or "",
                    "url": mep.get("url") or "",
                    "date": mep.get("date_checked") or "",
                    "confirm": True,
                })
        if toggles.get("norwalk_penalty") and base is not None:
            penalty = _pct_row("Norwalk investigation")
            lines.append({
                "name": "Norwalk work-without-permit investigation",
                "fee": base,
                "formula": "Equal to the building permit fee, in addition to it.",
                "quote": (penalty or {}).get("spec") or "",
                "url": (penalty or {}).get("url") or "",
                "date": (penalty or {}).get("date_checked") or "",
                "confirm": True,
            })
    total = sum((line["fee"] for line in lines if line.get("fee") is not None), Decimal(0))
    return {"lines": lines, "total": total if lines else None, "city": "Norwalk"}


def _money(amount: Decimal | None) -> str:
    if amount is None:
        return ""
    cents = int((amount * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def norwalk_view(valuation, toggles: dict | None = None) -> dict:
    sheet = norwalk_sheet(valuation, toggles)
    lines = []
    for line in sheet["lines"]:
        lines.append({
            "name": line["name"],
            "formula": line["formula"],
            "amount": _money(line.get("fee")),
            "amount_cents": None if line.get("fee") is None else int((line["fee"] * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            "quote": line.get("quote") or "",
            "source_url": line.get("url") or "",
            "source_title": line.get("seller") or "Norwalk",
            "effective_date": line.get("date") or "",
            "jurisdiction": "City of Norwalk",
            "note": "confirm" if line.get("confirm") else "",
            "part": "norwalk",
        })
    total = sheet["total"]
    total_cents = None if total is None else int((total * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {
        "lines": lines,
        "total_cents": total_cents,
        "part1_cents": total_cents or 0,
        "valuation": valuation,
        "column": "norwalk",
        "band": None,
        "dapts": "Norwalk fees use the FY26-27 excerpt in the gap-fill file. Bands that excerpt does not quote are not priced.",
        "table_note": "City of Norwalk building permit schedule, cited rows only.",
        "city": "norwalk",
    }


def la_penalty_line(permit_cents: int) -> dict:
    row = _fee_row("LA County investigation fee")
    minimum = Decimal("504.47")
    if row and _dec(row.get("price")) is not None:
        minimum = _dec(row["price"])
    amount = max(Decimal(permit_cents) / Decimal(100), minimum)
    cents = int((amount * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {
        "name": "LA County work-without-permit investigation",
        "formula": "Equal to the permit fees already calculated, and at least the cited minimum.",
        "amount": _money(amount),
        "amount_cents": cents,
        "quote": (row or {}).get("spec") or "",
        "source_url": (row or {}).get("url") or "",
        "source_title": (row or {}).get("seller") or "LA County",
        "effective_date": (row or {}).get("date_checked") or "",
        "jurisdiction": "LA County",
        "note": "confirm",
        "part": "penalty",
    }


def school_fees() -> list[dict]:
    specs = [
        ("Norwalk-La Mirada USD developer fee", "Norwalk-La Mirada USD", True),
        ("LAUSD developer fee", "LAUSD", False),
        ("Montebello USD developer fee", "Montebello USD", False),
    ]
    found = []
    for needle, district, exempt in specs:
        row = _fee_row(needle)
        if not row:
            continue
        rate = _dec(row.get("price") or "")
        found.append({
            "district": district,
            "item": row.get("item") or needle,
            "rate": rate,
            "unit": row.get("unit") or "sf",
            "exempt_sf": Decimal(500) if exempt and rate is not None else None,
            "date": row.get("spec") or row.get("date_checked") or "",
            "retrieved": row.get("date_checked") or "",
            "url": row.get("url") or "",
            "source_label": cost_guide_label(row.get("source_type") or ""),
            "not_found": (row.get("source_type") or "").lower() == "not found" or rate is None,
            "confirm": True,
        })
    return found


def school_amount(district: str, sqft) -> dict | None:
    for fee in school_fees():
        if fee["district"] != district or fee["not_found"] or fee["rate"] is None:
            continue
        if sqft in (None, ""):
            return {**fee, "amount": None, "reason": "No square feet on the job."}
        area = Decimal(str(sqft))
        if fee["exempt_sf"] is not None and area <= fee["exempt_sf"]:
            return {**fee, "amount": Decimal(0), "reason": f"Added area is {area} sf, at or under the {fee['exempt_sf']} sf exemption."}
        return {**fee, "amount": (fee["rate"] * area).quantize(Decimal("0.01")), "reason": f"${fee['rate']} times {area} sf."}
    return None


def labor_extras() -> dict:
    benefits = None
    gl_low = None
    gl_high = None
    rows = []
    for row in _rows(LABOR_PATH):
        rows.append(row)
        item = row.get("item") or ""
        if item.startswith("Non-legally-required fringe"):
            benefits = _dec(row.get("rate") or "")
        if "per $1M receipts" in item:
            text = row.get("rate") or ""
            parts = re.findall(r"[0-9,]+", text)
            if len(parts) >= 2:
                # $800-$4,500 per $1M is 0.08% to 0.45% as the notes state.
                note = row.get("notes") or ""
                match = re.search(r"([0-9.]+)%-([0-9.]+)%", note)
                if match:
                    gl_low = Decimal(match.group(1))
                    gl_high = Decimal(match.group(2))
    return {"benefits_pct": benefits, "gl_low_pct": gl_low, "gl_high_pct": gl_high, "rows": rows}


def price_age_days(checked: str, today: date) -> int | None:
    text = (checked or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - parsed).days


def price_is_stale(checked: str, today: date, limit: int = STALE_DAYS) -> bool:
    age = price_age_days(checked, today)
    return age is not None and age > limit


def duration_weeks(lines: list[dict], crew_size=3) -> dict:
    crew = Decimal(str(crew_size or 0))
    hours = Decimal(0)
    counted = 0
    for line in lines:
        ref = line.get("labor_ref") or {}
        if ref.get("hours") in (None, "") or line.get("quantity") in (None, ""):
            continue
        hours += Decimal(str(ref["hours"])) * Decimal(str(line["quantity"]))
        counted += 1
    if counted == 0 or crew <= 0:
        return {
            "hours": hours,
            "weeks": None,
            "crew": crew_size,
            "note": "No cited hours on the takeoff, so duration is not estimated.",
        }
    weeks = hours / (crew * HOURS_PER_WEEK)
    return {
        "hours": hours,
        "weeks": weeks,
        "crew": int(crew),
        "note": "Cited hours divided by crew size times 40. An estimate, not a schedule.",
    }


def _site_row(item: str, price: str) -> dict | None:
    for row in _rows(SITE_PATH):
        if row.get("item") == item and (row.get("price") or "") == price:
            return row
    return None


def general_conditions(weeks, settings: dict | None = None) -> dict:
    """Time-based site costs. Rates are single cited listings. Counts come from the job."""
    settings = settings or {}
    months = None if weeks in (None, "") else (Decimal(str(weeks)) / Decimal(4))
    lines = []
    potty = _site_row("Portable toilet - standard, monthly", "168.98")
    dumpster = _site_row("Roll-off dumpster 10 yd", "753")
    fence = _site_row("Temporary construction fence - monthly rental", "4.5")
    if potty and months is not None and settings.get("potty"):
        rate = Decimal(potty["price"])
        lines.append({
            "item": "Porta-potty rental",
            "amount": (rate * months).quantize(Decimal("0.01")),
            "formula": f"${rate} per month times {months} estimated months.",
            "seller": potty.get("seller") or "",
            "url": potty.get("url") or "",
            "label": "one cited listing",
        })
    swaps = settings.get("dumpster_swaps")
    if dumpster and swaps not in (None, "", 0, "0"):
        count = Decimal(str(swaps))
        rate = Decimal(dumpster["price"])
        lines.append({
            "item": "Dumpster swap, 10 yd",
            "amount": (rate * count).quantize(Decimal("0.01")),
            "formula": f"${rate} per 7-day rental times {count} swaps.",
            "seller": dumpster.get("seller") or "",
            "url": dumpster.get("url") or "",
            "label": "one cited listing",
        })
    feet = settings.get("fence_ft")
    if fence and months is not None and feet not in (None, ""):
        rate = Decimal(fence["normalized_price"] or fence["price"])
        length = Decimal(str(feet))
        lines.append({
            "item": "Temporary fence",
            "amount": (rate * length * months).quantize(Decimal("0.01")),
            "formula": f"${rate} per ft per month times {length} ft times {months} estimated months.",
            "seller": fence.get("seller") or "",
            "url": fence.get("url") or "",
            "label": "public bid price",
        })
    rate_text = settings.get("supervision_rate")
    if rate_text not in (None, "") and weeks not in (None, ""):
        rate = Decimal(str(rate_text))
        lines.append({
            "item": "Supervision",
            "amount": (rate * Decimal(str(weeks))).quantize(Decimal("0.01")),
            "formula": f"${rate} per week, your rate, times {weeks} estimated weeks.",
            "seller": "",
            "url": "",
            "label": "your rate",
        })
    elif weeks in (None, ""):
        lines.append({
            "item": "General conditions",
            "amount": None,
            "formula": "Duration is not estimated, so time-based costs are not priced.",
            "seller": "",
            "url": "",
            "label": "",
        })
    total = sum((line["amount"] for line in lines if line.get("amount") is not None), Decimal(0))
    return {"months": months, "lines": lines, "total": total}


def default_exclusions() -> list[dict]:
    return [{"text": text, "on": True} for text in EXCLUSION_LIBRARY]


def default_allowances() -> list[dict]:
    return [{"name": name, "amount": "", "overage": OVERAGE_RULE} for name in ALLOWANCE_NAMES]


def reprice_lines(lines: list[dict]) -> dict:
    """Saved material dollars versus the current price-book average. No average, no comparison."""
    compared = []
    saved = Decimal(0)
    current = Decimal(0)
    for line in lines:
        ref = line.get("material_ref") or {}
        if line.get("material_cents") in (None, "") or line.get("quantity") in (None, ""):
            continue
        if ref.get("no_price") or not (ref.get("avg") or "").strip():
            continue
        quantity = Decimal(str(line["quantity"]))
        if quantity == 0:
            continue
        saved_cents = Decimal(int(line["material_cents"]))
        unit_now = Decimal(str(ref["avg"]))
        now_cents = (quantity * unit_now * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        delta = now_cents - saved_cents
        pct = (delta / saved_cents * Decimal(100)).quantize(Decimal("0.1")) if saved_cents else None
        saved += saved_cents
        current += now_cents
        compared.append({
            "item": line.get("item") or ref.get("item") or "",
            "saved_cents": int(saved_cents),
            "current_cents": int(now_cents),
            "delta_cents": int(delta),
            "pct": None if pct is None else str(pct),
        })
    delta_total = current - saved
    pct_total = (delta_total / saved * Decimal(100)).quantize(Decimal("0.1")) if saved else None
    return {
        "lines": compared,
        "saved_cents": int(saved),
        "current_cents": int(current),
        "delta_cents": int(delta_total),
        "pct": None if pct_total is None else str(pct_total),
    }
