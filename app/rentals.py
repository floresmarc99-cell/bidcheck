"""Equipment rentals sit outside the construction direct.

A contractor may own the machine. Owned items cost $0 rental. No operating
rate for owned equipment was published, so none is added.
"""

from __future__ import annotations

from decimal import Decimal

from app.costbook import D, make_line, tables

# What the old combined line priced, and the other machines a job can rent.
# Days are filled only for the pair the estimate already counted.
CATALOG = (
    {"key": "mini_excavator", "label": "Mini excavator", "match": "Mini excavator - day rate", "summary": "Mini excavator", "uses_job_days": True},
    {"key": "plate_compactor", "label": "Plate compactor", "match": "Plate compactor - day rate", "summary": "Plate compactor", "uses_job_days": True},
    {"key": "skid_steer", "label": "Skid steer", "match": "Skid steer - day rate", "summary": "Skid steer / CTL", "uses_job_days": False},
    {"key": "scissor_lift", "label": "Scissor lift", "match": "", "summary": "Scissor lift", "uses_job_days": False},
    {"key": "boom_lift", "label": "Boom lift", "match": "", "summary": "Boom lift", "uses_job_days": False},
    {"key": "scaffolding", "label": "Scaffolding", "match": "", "summary": "Scaffolding", "uses_job_days": False},
    {"key": "concrete_pump", "label": "Concrete pump", "match": "", "summary": "", "uses_job_days": False},
    {"key": "dumpster", "label": "Roll-off dumpster", "match": "Roll-off dumpster 20 yd", "summary": "", "uses_job_days": False},
)


def catalog() -> list[dict]:
    return list(CATALOG)


def _rate(item: dict) -> tuple[Decimal | None, dict | None, str]:
    if item["match"]:
        for row in tables()["site_work/existing_temp_facilities_summary.csv"]:
            if row["item"] == item["match"]:
                rate = D(row.get("median"))
                if rate is not None:
                    return rate, row, "median day rate"
    if item["summary"]:
        for row in tables()["equipment/equipment_rates_summary_v2.csv"]:
            if row["equipment"].lower() == item["summary"].lower():
                rate = D(row.get("avg_day"))
                if rate is None:
                    return None, None, ""
                detail = next((line for line in tables()["equipment/equipment_rates_la_v2.csv"] if item["summary"].split()[0].lower() in (line.get("equipment") or "").lower() and line.get("url")), None)
                carrier = {
                    "item": item["label"],
                    "publisher": "LA rental yards",
                    "source_url": (detail or {}).get("url") or "",
                    "data_date": (detail or {}).get("data_date") or "",
                    "accessed": (detail or {}).get("accessed") or "",
                    "quote": f"Average day rate {rate}.",
                }
                return rate, carrier, "LA yard average day rate"
    return None, None, ""


def rental_lines(days, owned: set[str] | None = None, day_overrides: dict | None = None) -> list[dict]:
    """One line per machine. Owned is $0. A machine with no days and no rate stays blank."""
    owned = owned or set()
    day_overrides = day_overrides or {}
    job_days = D(days)
    lines = []
    for item in CATALOG:
        rate, row, how = _rate(item)
        count = D(day_overrides.get(item["key"])) if item["key"] in day_overrides else (job_days if item["uses_job_days"] else None)
        mine = item["key"] in owned
        if mine:
            lines.append(make_line(
                category="equipment_rental",
                item=item["label"],
                amount=Decimal(0),
                row=row,
                quantity=count,
                unit="day",
                unit_price_value=Decimal(0),
                how="I own this",
                status="priced",
                allowance=False,
                assumption="Rental is $0 because this machine is owned. No cited owned-equipment operating rate was published, so none is added.",
            ))
            lines[-1]["in_total"] = False
            lines[-1]["rental_key"] = item["key"]
            lines[-1]["owned"] = True
            continue
        if rate is None or count is None:
            lines.append(make_line(
                category="equipment_rental",
                item=item["label"],
                amount=None,
                row=row,
                quantity=count,
                unit="day",
                unit_price_value=rate,
                status="needs_quote",
                allowance=True,
                assumption="No day count, or no cited rate. Not entered as zero. Concrete pump has no LA rental row." if item["key"] == "concrete_pump" and rate is None else "Enter days to rent this. It is not in the construction direct.",
            ))
            lines[-1]["in_total"] = False
            lines[-1]["rental_key"] = item["key"]
            lines[-1]["owned"] = False
            continue
        lines.append(make_line(
            category="equipment_rental",
            item=item["label"],
            amount=rate * count,
            row=row,
            quantity=count,
            unit="day",
            unit_price_value=rate,
            how=how,
            assumed=True,
            assumption="Rental, not owned. Kept out of the construction direct. Days are the equipment days on the job, not a count from the plans.",
        ))
        lines[-1]["in_total"] = False
        lines[-1]["rental_key"] = item["key"]
        lines[-1]["owned"] = False
    return lines


def rental_total(lines: list[dict]) -> Decimal:
    total = Decimal(0)
    for line in lines:
        if line.get("category") != "equipment_rental" or line.get("owned"):
            continue
        if line.get("amount") is not None:
            total += line["amount"]
    return total
