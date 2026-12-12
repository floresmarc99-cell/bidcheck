"""Cited labor, tax, waste, PPI, and code rules. No estimated numbers."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABOR = ROOT / "data" / "labor"
COST = ROOT / "data" / "costfactors"
TRENDS = ROOT / "data" / "trends_code"
PPI_NOTE = "national producer prices, direction not LA levels"
NEXT_PPI_RELEASE = "2026-12-15"
PPI_SCHEDULE = "https://www.bls.gov/schedule/news_release/ppi.htm"

# Takeoff line -> waste category in waste_factors.csv
WASTE_LINE = {
    "exterior_wall_lf": "Lumber framing",
    "exterior_studs_ea": "Lumber framing",
    "exterior_plates_lf": "Lumber framing",
    "exterior_sheathing_sf": "Sheathing (OSB/plywood)",
    "drywall_walls_sf": "Drywall",
    "drywall_ceiling_sf": "Drywall",
    "slab_cy": "Concrete",
    "footing_cy": "Concrete",
}

# Takeoff line -> cited hours task (exact start) and the OEWS occupation used only as a reference rate.
HOURS_LINE = {
    "exterior_sheathing_sf": ("Wall sheathing", "Carpenters"),
    "drywall_walls_sf": ("Drywall – hang ½", "Drywall and Ceiling Tile Installers"),
    "drywall_ceiling_sf": ("Drywall – hang ½\" gypsum wallboard on ceiling", "Drywall and Ceiling Tile Installers"),
    "slab_cy": ("Place concrete – slab on grade, direct from chute", "Cement Masons and Concrete Finishers"),
}

# Display pairs that exist in the CSVs. Residential DIR classification, else general craft.
WAGE_PAIRS = [
    ("Carpenter", "Carpenters", "Residential Framer & Finisher", "CARPENTER"),
    ("Drywall installer", "Drywall and Ceiling Tile Installers", "Drywall Installer", "DRYWALL"),
    ("Drywall finisher", "Tapers", "Drywall Finisher – ANTELOPE VALLEY rate", "DRYWALL FINISHER"),
    ("Laborer", "Construction Laborers", "Laborer", "LABORER"),
    ("Cement mason", "Cement Masons and Concrete Finishers", "", "CEMENT"),
    ("Electrician", "Electricians", "Inside Wireman", "ELECTRIC"),
    ("Plumber", "Plumbers, Pipefitters, and Steamfitters", "Plumber", "PLUMBER"),
    ("HVAC / sheet metal", "Sheet Metal Workers", "", "SHEET METAL"),
    ("Roofer", "Roofers", "", "ROOFER"),
    ("Painter", "Painters, Construction and Maintenance", "Painter; Painter, Lead Abatement – ANTELOPE VALLEY rate", "PAINTER"),
    ("Tile", "Tile and Stone Setters", "", "TILE"),
    ("Plasterer", "Plasterers and Stucco Masons", "", "PLASTER"),
]


def _rows(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _dec(text: str) -> Decimal | None:
    text = (text or "").strip().replace("%", "")
    if not text or text.upper().startswith("NOT"):
        return None
    try:
        return Decimal(text)
    except Exception:
        return None


def sales_tax(place: str) -> dict | None:
    """CDTFA rate for an LA County city, or unincorporated (Pearblossom)."""
    raw = (place or "").strip()
    key = raw.lower()
    rows = _rows(COST / "sales_tax_la.csv")
    if key in ("", "unincorporated", "pearblossom", "los angeles county"):
        for row in rows:
            if row["location"] == "Los Angeles County (unincorporated)":
                return _tax_row(row)
        return None
    for row in rows:
        if row["location"].lower() == key:
            return _tax_row(row)
    return None


def _tax_row(row: dict) -> dict:
    return {
        "location": row["location"],
        "rate_percent": Decimal(row["rate_percent"]),
        "effective": row["cdtfa_data_last_updated"],
        "source": row["source"],
        "url": row["url"],
    }


def waste_range(category: str) -> dict | None:
    lows, highs, sources = [], [], []
    for row in _rows(COST / "waste_factors.csv"):
        if row["category"] != category:
            continue
        low, high = _dec(row["waste_pct_low"]), _dec(row["waste_pct_high"])
        if low is None or high is None:
            continue
        lows.append(low)
        highs.append(high)
        sources.append({"source": row["source"], "url": row["url"], "condition": row["condition"]})
    if not lows:
        return None
    low, high = min(lows), max(highs)
    return {
        "category": category,
        "low": low,
        "high": high,
        "midpoint": (low + high) / 2,
        "sources": sources,
    }


def waste_percent(category: str, override=None) -> Decimal | None:
    if override not in (None, ""):
        return Decimal(str(override))
    found = waste_range(category)
    return None if found is None else found["midpoint"]


def ppi_flagged(change_3mo, flag: str = "") -> bool:
    if (flag or "").strip().upper().startswith("FLAG"):
        return True
    number = _dec(str(change_3mo) if change_3mo is not None else "")
    if number is None:
        return False
    return abs(number) >= 5


def ppi_summary() -> list[dict]:
    rows = []
    for row in _rows(TRENDS / "ppi_summary.csv"):
        rows.append({
            **row,
            "flagged": ppi_flagged(row.get("chg_3mo_pct"), row.get("flag_3mo_5pct") or ""),
            "stand_in": (row.get("role") or "").lower().startswith("proxy"),
        })
    return rows


def load_code_rules() -> list[dict]:
    return _rows(TRENDS / "code_triggers.csv")


def code_status(row: dict, *, sf: int, climate_zone: int, bedrooms: bool, sprinklers: bool, fuel_or_garage: bool, hvac: str) -> str:
    """applies, exempt, not_triggered, or confirm. Reads the rule text. Parcel items stay confirm."""
    when = (row.get("applies_when") or "").lower()
    published = (row.get("status_for_880sf_cz14") or "").lower()
    text = when + " " + published + " " + (row.get("requirement") or "").lower()

    if "newly constructed" in when:
        return "not_triggered"
    if "new 1-2 family" in when or published.startswith("not triggered for a single-family"):
        return "not_triggered"
    if "sleeping" in when or "bedrooms added" in published:
        return "applies" if bedrooms else "not_triggered"
    if "fuel appliance" in text or "attached garage" in published:
        return "applies" if fuel_or_garage else "not_triggered"
    if "without sprinklers" in when or "unsprinklered" in published:
        return "applies" if sprinklers else "not_triggered"
    if any(token in text for token in ("fire access", "fire hazard", "fhsz", "steeper than", "site-specific", "special wind", "wind speed", "appendix adopted", "drainage path")):
        return "confirm"
    if published.startswith(("gap", "indicative", "depends", "only if", "check")) or "confirm" in published:
        return "confirm"
    if "new or replacement space-conditioning" in when or "new/replacement system" in when:
        if hvac == "new":
            return "applies"
        if hvac == "extended":
            return "not_triggered"
        return "confirm"
    if any(token in when for token in ("ducts extended", "water heater", "fixtures", "bathroom")):
        return "confirm"
    if "cz 14" in when and climate_zone != 14:
        return "not_triggered"
    if ">300" in when or "greater than 300" in when:
        return "applies" if sf > 300 else "not_triggered"
    if "greater than 700" in when or ">700" in when:
        return "applies" if sf > 700 else "not_triggered"
    if "1,000" in when and ("<=" in when or "less than or equal" in when):
        return "exempt" if sf <= 1000 else "applies"
    if published.startswith("exempt"):
        return "exempt"
    if published.startswith("not triggered"):
        return "not_triggered"
    if " if " in published:
        return "confirm"
    if published.startswith("applies"):
        return "applies"
    return "confirm"


def filter_code(**kwargs) -> list[dict]:
    out = []
    for row in load_code_rules():
        status = code_status(row, **kwargs)
        out.append({**row, "result": status, "confirm": status == "confirm"})
    return out


def _oews(occupation: str) -> dict | None:
    for row in _rows(LABOR / "oews_wages.csv"):
        if row["area_code"] == "31080" and row["data_year"] == "May 2025" and row["occupation"] == occupation:
            return row
    return None


def _dir_rate(classification: str, craft_token: str) -> dict | None:
    rows = _rows(LABOR / "labor_rates.csv")
    residential = [row for row in rows if "Residential" in row["determination_type"]]
    general = [row for row in rows if "Residential" not in row["determination_type"]]
    if classification:
        for group in (residential, general):
            for row in group:
                if classification.lower() in row["classification"].lower():
                    return row
    for group in (residential, general):
        for row in group:
            if craft_token in row["craft"].upper():
                return row
    return None


def wage_table() -> list[dict]:
    table = []
    for label, occupation, classification, craft in WAGE_PAIRS:
        oews = _oews(occupation)
        prevailing = _dir_rate(classification, craft)
        if not oews and not prevailing:
            continue
        table.append({
            "trade": label,
            "oews": oews,
            "prevailing": prevailing,
            "ceiling": "public works ceiling" if prevailing else "",
        })
    return table


def burden_rows() -> list[dict]:
    return _rows(LABOR / "labor_burden.csv")


def hour_rows() -> list[dict]:
    rows = []
    for row in _rows(LABOR / "labor_hours.csv"):
        year = _dec((row.get("source_date") or "")[:4])
        older = year is not None and year < 2010
        status = row.get("status") or ""
        rows.append({
            **row,
            "older_benchmark": older and status == "cited",
            "not_found": status.startswith("not found"),
            "paid_source": "paid source" in status,
        })
    return rows


def labor_reference(line: dict, crew: dict | None = None) -> dict | None:
    """Hours times a cited or company rate. Display only."""
    spec = HOURS_LINE.get(line.get("code") or "")
    if not spec:
        return None
    prefix, occupation = spec
    match = None
    for row in hour_rows():
        if row["task"].startswith(prefix) and row.get("status") == "cited":
            match = row
            break
    if not match:
        return None
    hours = _dec(match["hours_per_unit"])
    if hours is None:
        return None
    your = (crew or {}).get(occupation) or (crew or {}).get(match.get("trade") or "")
    if your not in (None, ""):
        rate = Decimal(str(your))
        label = "your rate"
    else:
        oews = _oews(occupation)
        if not oews or not oews.get("hourly_median"):
            return {
                "task": match["task"],
                "hours": hours,
                "unit": match["unit"],
                "rate": None,
                "label": "",
                "source": match["source"],
                "year": (match.get("source_date") or "")[:4],
                "older_benchmark": match["older_benchmark"],
                "url": match["source_url"],
            }
        rate = Decimal(oews["hourly_median"])
        label = "OEWS median, not filled in"
    return {
        "task": match["task"],
        "hours": hours,
        "unit": match["unit"],
        "rate": rate,
        "extended": hours * rate,
        "label": label,
        "source": match["source"],
        "year": (match.get("source_date") or "")[:4],
        "older_benchmark": match["older_benchmark"],
        "url": match["source_url"],
    }


def ppi_warnings(lines: list[dict]) -> list[dict]:
    """Flagged PPI series that match this job's materials. National direction only."""
    by_name = {row["series"]: row for row in ppi_summary()}
    hits = []
    seen = set()

    def add(series: str):
        row = by_name.get(series)
        if not row or not row["flagged"] or series in seen:
            return
        seen.add(series)
        hits.append(row)

    for line in lines:
        ref = line.get("material_ref") or {}
        blob = " ".join([
            line.get("code") or "",
            line.get("item") or "",
            ref.get("item") or "",
            ref.get("category") or "",
        ]).lower()
        if any(token in blob for token in ("stud", "plate", "framing lumber", "lumber")):
            add("Softwood lumber")
        if any(token in blob for token in ("sheathing", "plywood", "osb")):
            add("Plywood")
            add("Softwood plywood")
            add("OSB (proxy: reconstituted wood products)")
        if "rebar" in blob:
            add("Rebar (proxy: bar joists + concrete reinforcing bars)")
            add("Rebar (proxy, industry basis)")
        if "copper" in blob:
            add("Copper wire and cable")
        if "steel" in blob and "stud" not in blob:
            add("Steel mill products")
    return hits


def utility_options() -> list[dict]:
    """Optional permit toggles. Actual-cost notes have no fixed fee."""
    wanted = []
    for row in _rows(COST / "utility_fees.csv"):
        item = row["item"]
        utility = row["utility"]
        if "Meter installation on existing service connection, 3/4 in" in item and "3/4 x" not in item:
            wanted.append(_utility("water_meter", utility, item, row))
        elif item.startswith("Plan check - OWTS (conventional septic)"):
            wanted.append(_utility("septic", utility, item, row))
        elif utility == "SCE" and item.startswith("Actual cost billing"):
            wanted.append(_utility("sce", utility, item, row))
        elif utility == "SoCalGas" and item.startswith("Applicant pays actual cost"):
            wanted.append(_utility("gas", utility, item, row))
    return wanted


def _utility(key: str, utility: str, item: str, row: dict) -> dict:
    amount = (row.get("amount") or "").strip()
    fixed = _dec(amount)
    return {
        "key": key,
        "utility": utility,
        "item": item,
        "amount": amount,
        "fixed": fixed is not None,
        "unit": row.get("unit") or "",
        "url": row.get("url") or "",
        "quote": row.get("exact_quote") or "",
        "effective": row.get("effective_date") or "",
        "note": "confirm for parcel",
    }
