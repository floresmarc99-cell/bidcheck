"""Cited round-2 cost book.

Every dollar comes from data/r2. A blank, NOT FOUND, or "needs a quote" cell
stays an input. Nothing in here fills a gap with a guessed number.
"""

from __future__ import annotations

import csv
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "r2"
BASELINES = ROOT / "samples" / "fixtures" / "phoenix_v4_baselines.json"

# NAHB remodeler gross margin is on revenue. Price = direct / (1 - margin).
# Contingency stays out of that price unless the user adds it.


def D(value) -> Decimal | None:
    if value is None or isinstance(value, Decimal):
        return value if value is not None else None
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    if not text:
        return None
    low = text.lower()
    if low.startswith("not") or "needs a quote" in low or low.startswith("needs "):
        return None
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        return None
    return Decimal(text)


def money_qty(value: Decimal | None) -> str:
    if value is None:
        return ""
    cents = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def _rows(rel: str) -> list[dict]:
    path = DATA / rel
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


@lru_cache(maxsize=1)
def tables() -> dict[str, list[dict]]:
    found = {}
    for path in sorted(DATA.rglob("*.csv")):
        rel = str(path.relative_to(DATA))
        found[rel] = _rows(rel)
    return found


def dataset_summary() -> dict:
    loaded = tables()
    return {
        "files": len(loaded),
        "rows": sum(len(rows) for rows in loaded.values()),
        "names": sorted(loaded),
    }


def _first(row: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        value = (row.get(key) or "").strip()
        if value:
            return value
    return ""


def citation(row: dict) -> dict:
    """Source fields, whatever the CSV called them."""
    url = _first(row, ("source_url", "url", "endpoint_or_url", "cost_url"))
    extra = _first(row, ("sources",))
    if extra and extra not in url:
        url = extra if not url else url
    return {
        "publisher": _first(row, ("publisher", "source_name", "source", "seller", "utility", "data_source")),
        "source_url": url,
        "data_date": _first(row, ("data_date", "date_checked", "data_for", "effective", "retrieved", "wage_data_period", "latest_month")),
        "accessed": _first(row, ("accessed", "accessed_date")),
        "quote": _first(row, ("quote", "quote_or_note", "quote_or_excerpt", "exact_quote", "notes", "cost_impact")),
    }


def _gap_text(row: dict) -> bool:
    blob = " ".join(str(value or "") for value in row.values()).lower()
    return "not found" in blob or "needs a quote" in blob or "needs a source" in blob


def quote_average(row: dict) -> Decimal | None:
    """A single average written in the quote, not a range."""
    text = citation(row)["quote"]
    match = re.search(r"average cost is \$([0-9,]+(?:\.\d+)?)\b", text, re.I)
    if not match:
        return None
    return D(match.group(1))


def unit_price(row: dict, stat: str = "auto") -> tuple[Decimal | None, str]:
    """Pick a cited point. Returns (price, how).

    `typical` is skipped when the notes say that column is a different statistic
    (the boundary-survey typical is the all-survey average). A lone high number
    is not used: several carried rows publish only the top of a range.
    """
    low = D(row.get("low"))
    high = D(row.get("high"))
    typical = D(row.get("typical") or row.get("median") or row.get("avg"))
    notes = (row.get("notes") or "") + " " + (row.get("quote") or "")
    notes_l = notes.lower()
    typical_is_other = "typical = all-survey" in notes_l or "typical column" in notes_l

    if stat == "quote_average":
        found = quote_average(row)
        return (found, "average stated in the quote") if found is not None else (None, "")

    if stat in {"typical", "auto"} and typical is not None and not (stat == "auto" and typical_is_other):
        if stat == "typical" or not typical_is_other:
            return typical, "typical"

    if stat in {"midpoint", "auto"} and low is not None and high is not None:
        return (low + high) / 2, "midpoint of the published range"

    if stat == "auto" and typical is not None:
        return typical, "typical"

    averaged = quote_average(row)
    if stat in {"auto", "quote_average"} and averaged is not None:
        return averaged, "average stated in the quote"
    return None, ""


def find_row(rel: str, match: str) -> dict | None:
    needle = match.lower()
    for row in tables()[rel]:
        item = (row.get("item") or row.get("trade") or "").lower()
        if needle in item:
            return row
    return None


def make_line(
    *,
    category: str,
    item: str,
    amount: Decimal | None,
    row: dict | None,
    quantity: Decimal | None = None,
    unit: str = "",
    unit_price_value: Decimal | None = None,
    how: str = "",
    assumed: bool = False,
    assumption: str = "",
    allowance: bool = False,
    optional: bool = False,
    status: str | None = None,
) -> dict:
    if status is None:
        status = "priced" if amount is not None else "needs_quote"
    cite = citation(row) if row else {"publisher": "", "source_url": "", "data_date": "", "accessed": "", "quote": ""}
    return {
        "category": category,
        "item": item,
        "quantity": quantity,
        "unit": unit or (row.get("unit") if row else "") or "",
        "unit_price": unit_price_value,
        "how": how,
        "amount": amount,
        "assumed": assumed,
        "assumption": assumption,
        "allowance": allowance,
        "optional": optional,
        "status": status,
        "in_total": status == "priced" and amount is not None and not optional,
        "citation": cite,
    }


def priced_span(row: dict, stat: str, quantity: Decimal) -> tuple[Decimal | None, str, str]:
    price, how = unit_price(row, stat)
    if price is None:
        return None, how, "needs_quote"
    return price * quantity, how, "priced"


# --- markup, crew, insurance -------------------------------------------------

def nahb_markup() -> dict:
    rows = tables()["markup/markup_benchmarks.csv"]
    wanted = {
        "gross": "Gross profit margin",
        "overhead": "Operating expense (overhead) ratio",
        "profit": "Net profit margin (pre-tax)",
        "markup": "Total markup on direct cost (derived)",
    }
    picked = {}
    for key, metric in wanted.items():
        for row in rows:
            if row["metric"] == metric and "remodeler" in row["scope"].lower():
                picked[key] = row
                break
    gross = D(picked["gross"]["typical"]) / Decimal(100)
    overhead = D(picked["overhead"]["typical"]) / Decimal(100)
    profit = D(picked["profit"]["typical"]) / Decimal(100)
    markup = D(picked["markup"]["typical"]) / Decimal(100)
    return {
        "gross_margin": gross,
        "overhead_of_revenue": overhead,
        "profit_of_revenue": profit,
        "markup_on_cost": markup,
        "factor": Decimal(1) / (Decimal(1) - gross),
        "citation": citation(picked["gross"]),
        "overhead_citation": citation(picked["overhead"]),
        "profit_citation": citation(picked["profit"]),
        "label": (
            f"NAHB remodelers, {picked['gross']['data_period']}: "
            f"gross margin {picked['gross']['typical']}% of revenue, "
            f"overhead {picked['overhead']['typical']}%, net profit {picked['profit']['typical']}%. "
            "National. No California split was published."
        ),
    }


def cited_bid(direct: Decimal, markup: dict | None = None) -> Decimal:
    markup = markup or nahb_markup()
    return direct * markup["factor"]


def waterfall_from_margin(direct_cents: int, markup: dict | None = None) -> dict:
    """Same keys as app.money.waterfall, built from the cited revenue split.

    Overhead and profit are shares of the bid. Contingency is not inside it.
    """
    markup = markup or nahb_markup()
    direct = Decimal(direct_cents) / Decimal(100)
    bid = cited_bid(direct, markup)
    bid_cents = int((bid * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    overhead_cents = int((Decimal(bid_cents) * markup["overhead_of_revenue"]).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    profit_cents = bid_cents - direct_cents - overhead_cents
    after_oh = direct_cents + overhead_cents
    margin = (Decimal(bid_cents - after_oh) / Decimal(bid_cents)) if bid_cents else None
    return {
        "direct_cents": direct_cents,
        "overhead_cents": overhead_cents,
        "after_overhead_cents": after_oh,
        "contingency_cents": 0,
        "after_contingency_cents": after_oh,
        "profit_cents": profit_cents,
        "bid_cents": bid_cents,
        "breakeven_cents": after_oh,
        "gross_profit_cents": bid_cents - after_oh,
        "margin": margin,
        "cited": True,
        "label": markup["label"],
        "citation": markup["citation"],
    }


def crew_table(scenario: str = "typical") -> list[dict]:
    rows = []
    for row in tables()["crew_rates/la_burdened_crew_rates.csv"]:
        if row.get("scenario") != scenario:
            continue
        base = D(row.get("base_wage"))
        burdened = D(row.get("burdened_rate_usd_per_hr"))
        fraction = (burdened / base - 1) if base and burdened else None
        rows.append({
            "trade": row["trade"],
            "scenario": scenario,
            "base_wage": base,
            "burdened_rate": burdened,
            "burden_fraction": fraction,
            "wcirb_class": row.get("wcirb_class") or "",
            "wc_pure_premium_per_100": D(row.get("wc_pure_premium_per_100")),
            "charged_to_pure_ratio": D(row.get("charged_to_pure_ratio")),
            "citation": citation(row),
            "row": row,
        })
    return rows


def crew_rate(trade: str, scenario: str = "typical", override=None) -> dict | None:
    if override not in (None, ""):
        rate = D(override)
        return {
            "trade": trade,
            "burdened_rate": rate,
            "yours": True,
            "citation": {"publisher": "your rate", "source_url": "", "data_date": "", "accessed": "", "quote": "Entered on Bid Defaults."},
        }
    needle = trade.lower()
    for row in crew_table(scenario):
        if needle in row["trade"].lower():
            row["yours"] = False
            return row
    return None


def self_perform_burden() -> dict:
    """Average of the carpenter and laborer typical burdens, from the published hourly rates."""
    carpenter = crew_rate("Carpenter")
    laborer = crew_rate("Laborer")
    fraction = (carpenter["burden_fraction"] + laborer["burden_fraction"]) / 2
    return {
        "fraction": fraction,
        "carpenter": carpenter,
        "laborer": laborer,
        "label": (
            f"Typical burden {fraction * 100:.1f}% is the average of "
            f"carpenter {carpenter['burdened_rate']}/hr and laborer {laborer['burdened_rate']}/hr "
            "over their OEWS mean wages. Workers' comp inside those rates is the WCIRB pure premium "
            f"times the charged-to-pure ratio {carpenter['charged_to_pure_ratio']}."
        ),
    }


def insurance_assumption() -> dict:
    """What the book can say before Phoenix's policy arrives. GL has no single rate."""
    ratio = None
    for row in tables()["crew_rates/la_burdened_crew_rates.csv"]:
        if row.get("scenario") == "typical" and row.get("trade", "").startswith("Carpenter"):
            ratio = D(row.get("charged_to_pure_ratio"))
            wc_cite = citation(row)
            break
    else:
        wc_cite = {}
    gl_rows = []
    for row in _labor_burden_gl():
        gl_rows.append(row)
    return {
        "wc_label": (
            "Cited assumption: WCIRB advisory pure premium for the class, times the statewide "
            f"charged-to-pure ratio {ratio}. That product is already inside the burdened crew rate. "
            "It is not Phoenix's policy."
        ),
        "wc_ratio": ratio,
        "wc_citation": wc_cite,
        "gl_status": "needs_quote",
        "gl_label": (
            "No public general-liability rate was found. A cost guide puts a California GC at "
            "$15,000–$40,000+ a year, or $800–$4,500 per $1 million of receipts. "
            "That range is not used as the number. Enter the policy premium when you have it. "
            "NAHB overhead is on the bid already, and the crew-rate note puts GL in overhead rather than on the hour."
        ),
        "gl_rows": gl_rows,
    }


def _labor_burden_gl() -> list[dict]:
    path = ROOT / "data" / "labor" / "labor_burden.csv"
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [row for row in rows if "general liability" in (row.get("category") or "").lower() or "general liability" in (row.get("item") or "").lower()]


# --- site, subs, roofing, finishes ------------------------------------------

def site_line(spec: dict) -> dict:
    if spec.get("table") == "cleaning_band":
        return _cleaning_band(spec)
    rel = "sub_rates/la_sub_rates.csv" if spec.get("table") == "sub" else "site_work/site_work_unit_costs.csv"
    row = find_row(rel, spec["match"])
    quantity = D(spec.get("quantity")) or Decimal(0)
    if row is None or quantity is None:
        return make_line(category="site_work", item=spec.get("match") or "Site work", amount=None, row=row, assumed=bool(spec.get("assumed")), assumption=spec.get("note") or "", status="needs_quote")
    amount, how, status = priced_span(row, spec.get("stat") or "auto", quantity)
    return make_line(
        category="site_work",
        item=row.get("item") or spec["match"],
        amount=amount,
        row=row,
        quantity=quantity,
        unit_price_value=unit_price(row, spec.get("stat") or "auto")[0],
        how=how,
        assumed=bool(spec.get("assumed")),
        assumption=spec.get("note") or "",
        status=status,
    )


def _cleaning_band(spec: dict) -> dict:
    rows = [
        row for row in tables()["site_work/site_work_unit_costs.csv"]
        if "post-construction cleaning" in row["item"].lower() and ("2,500" in row["item"] or "3,000" in row["item"])
    ]
    typicals = [D(row.get("typical")) for row in rows]
    typicals = [value for value in typicals if value is not None]
    amount = sum(typicals) / len(typicals) if typicals else None
    return make_line(
        category="site_work",
        item="Final cleaning, between the 2,500 and 3,000 sf Angi rows",
        amount=amount,
        row=rows[0] if rows else None,
        quantity=Decimal(1),
        unit="each",
        unit_price_value=amount,
        how="average of the two cited typicals",
        assumed=True,
        assumption=spec.get("note") or "",
        status="priced" if amount is not None else "needs_quote",
    )


def silt_fence_length(length_ft, width_ft, sqft=None) -> dict:
    """Perimeter of the footprint plus 10 ft of buffer on each side.

    A missing length and width falls back to a square of the floor area.
    That square is an assumption, and the line says so.
    """
    assumed_shape = False
    note = "10 ft buffer on each side, from the site-work quantity rule."
    if length_ft in (None, "") or width_ft in (None, ""):
        area = D(sqft)
        if area is None or area <= 0:
            return {"length": None, "assumed": True, "note": "Footprint length and width are not entered, so the silt-fence length is not estimated."}
        side = area.sqrt()
        length_ft, width_ft = side, side
        assumed_shape = True
        note = f"Assumed a square footprint of {area} sf (side {side:.2f} ft) plus a 10 ft buffer. The plans do not show the disturbed perimeter."
    length = D(length_ft)
    width = D(width_ft)
    perimeter = Decimal(2) * ((length + 20) + (width + 20))
    return {"length": perimeter, "assumed": True, "shape_assumed": assumed_shape, "note": note}


def suggest_site(spec: dict) -> list[dict]:
    """Quantities the plans do not show, only where a cited rule gives the quantity.

    Trench length, a panel upgrade, and a lot size are not invented. Those stay
    inputs until someone types them.
    """
    project = (spec.get("project_type") or "").lower()
    sqft = D(spec.get("sqft"))
    lines = []
    new_unit = project in {"adu", "duplex", "new_build", "new"}
    addition = project in {"addition", "adu"}

    if addition and not new_unit:
        lines.append({"match": "Boundary survey", "table": "site", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Rule: addition or a unit near a setback. Confirm the survey is required."})
    if new_unit:
        lines.append({"match": "Topographic survey", "table": "site", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Rule: new dwelling. Confirm a topo is required."})
        lines.append({"match": "Temporary power pole, turnkey", "table": "site", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Rule: new dwelling unit."})
        lines.append({"match": "Sewer line/lateral, PVC", "table": "site", "quantity": spec.get("sewer_lf") or "50", "stat": "midpoint", "assumed": True, "note": "Rule default is 50 lf when the lateral is not drawn."})
        lines.append({"match": "Sewer line permit", "table": "site", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Cited with the lateral."})
        lines.append({"match": "Main water line replacement, PVC", "table": "site", "quantity": "1", "stat": "typical", "assumed": True, "note": "Rule: new unit with a separate meter. Confirm the meter."})
        lines.append({"match": "SoCalGas new residential service", "table": "site", "quantity": "1", "stat": "quote_average", "assumed": True, "note": "Rule: new gas service. Uses the average written in the SoCalGas quote."})
        if not spec.get("driveway_sf"):
            lines.append({"match": "Concrete driveway, plain broom", "table": "site", "quantity": "600", "stat": "midpoint", "assumed": True, "note": "Rule default is 600 sf when a required driveway is not drawn."})
    if project in {"addition", "adu", "duplex", "new_build", "new", "remodel"}:
        lines.append({"match": "Soils/geotech report, flat lot", "table": "site", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Rule: new foundation. A hillside lot is a different range and is not substituted here."})

    fence = silt_fence_length(spec.get("footprint_l"), spec.get("footprint_w"), sqft)
    if fence["length"] is not None and project != "remodel":
        lines.append({"match": "Silt fence installed", "table": "site", "quantity": str(fence["length"].quantize(Decimal("1"), rounding=ROUND_HALF_UP)), "stat": "typical", "assumed": True, "note": fence["note"]})

    if spec.get("trench_lf") not in (None, ""):
        lines.append({"match": "Joint utility trench", "table": "site", "quantity": str(spec["trench_lf"]), "stat": "midpoint", "assumed": True, "note": "Length entered for this job. It is not read from a plan."})
    if spec.get("panel_upgrade"):
        lines.append({"match": "200A main panel", "table": "sub", "quantity": "1", "stat": "midpoint", "assumed": True, "note": "Marked as a service upgrade on this job."})
    if sqft is not None:
        lines.append(_cleaning_spec(sqft))
    return lines


def _cleaning_spec(sqft: Decimal) -> dict:
    if sqft <= Decimal(750):
        return {"match": "Post-construction cleaning, 500 sf", "table": "site", "quantity": "1", "stat": "typical", "assumed": True, "note": f"Floor area {sqft} sf uses the Angi 500 sf row. The size is assumed."}
    if Decimal(2000) <= sqft <= Decimal(3500):
        return {"match": "cleaning-band", "table": "cleaning_band", "quantity": "1", "stat": "typical", "assumed": True, "note": f"Floor area {sqft} sf is between the Angi 2,500 and 3,000 sf rows."}
    return {"match": "Post-construction cleaning", "table": "site", "quantity": "1", "stat": "typical", "assumed": True, "skip": True, "note": f"No Angi size row covers {sqft} sf. Enter a cleaning allowance."}


def sub_rates() -> list[dict]:
    out = []
    for row in tables()["sub_rates/la_sub_rates.csv"]:
        price, how = unit_price(row, "auto")
        # A carried row that only stored the high end is not a price.
        if D(row.get("low")) is None and D(row.get("typical")) is None and price is not None and how.startswith("midpoint"):
            price, how = None, ""
        status = "needs_quote" if price is None or _unusable_sub(row) else "priced"
        if "not found" in (row.get("item") or "").lower() or (row.get("notes") or "").lower().startswith("not found"):
            status = "needs_quote"
            price = None
        out.append({
            "trade": (row.get("trade") or "").strip(),
            "item": row.get("item") or "",
            "unit": row.get("unit") or "",
            "low": D(row.get("low")),
            "typical": D(row.get("typical")),
            "high": D(row.get("high")),
            "unit_price": price if status == "priced" else None,
            "how": how,
            "status": status,
            "citation": citation(row),
        })
    return out


def _unusable_sub(row: dict) -> bool:
    notes = (row.get("notes") or "").lower()
    if "not found" in (row.get("quote") or "").lower() or "not found" in notes:
        return True
    if D(row.get("low")) is None and D(row.get("typical")) is None:
        return True
    return False


def sub_lines(quantities: dict) -> list[dict]:
    """Extend a sub rate only when this job has a quantity and the row has a price."""
    lines = []
    catalog = sub_rates()
    for trade, raw_qty in (quantities or {}).items():
        qty = D(raw_qty)
        match = None
        for row in catalog:
            if row["trade"].lower() == trade.lower() and row["status"] == "priced" and "$/sf" in row["unit"].lower():
                match = row
                break
        if match is None or qty is None:
            lines.append(make_line(
                category="sub_rates",
                item=f"{trade} sub",
                amount=None,
                row=None,
                quantity=qty,
                status="needs_quote",
                assumption="No cited unit rate with both ends of the range, or no quantity on this job.",
            ))
            continue
        amount = match["unit_price"] * qty
        lines.append(make_line(
            category="sub_rates",
            item=match["item"],
            amount=amount,
            row={"item": match["item"], **_cite_row(match["citation"])},
            quantity=qty,
            unit=match["unit"],
            unit_price_value=match["unit_price"],
            how=match["how"],
        ))
    return lines


def _cite_row(cite: dict) -> dict:
    return {
        "publisher": cite.get("publisher") or "",
        "source_url": cite.get("source_url") or "",
        "source": cite.get("publisher") or "",
        "quote": cite.get("quote") or "",
        "data_date": cite.get("data_date") or "",
        "accessed": cite.get("accessed") or "",
    }


def roofing_estimate(plan_sf, pitch: str = "4/12", tearoff: bool = False, material: str = "Architectural shingle") -> dict:
    """Roof squares from plan area, the pitch multiplier, and a cited waste factor."""
    area = D(plan_sf)
    multipliers = {row["pitch"]: D(row["multiplier"]) for row in tables()["roofing/slope_multipliers.csv"]}
    slope = multipliers.get(pitch or "")
    waste_rows = tables()["roofing/roofing_waste_factors.csv"]
    waste = None
    waste_row = None
    for row in waste_rows:
        if "asphalt" in row["material"].lower() and D(row.get("waste_pct_low")) is not None:
            low, high = D(row["waste_pct_low"]), D(row["waste_pct_high"])
            waste = (low + high) / 2 / Decimal(100)
            waste_row = row
            if low == high:
                break
    install = None
    for row in tables()["roofing/roofing_installed_labor_tearoff.csv"]:
        if material.lower() in row["item"].lower() and "installed" in row["item"].lower():
            install = row
            break
    if install is None:
        install = find_row("roofing/roofing_installed_labor_tearoff.csv", "Architectural shingle")
    cool = tables()["roofing/title24_cool_roof.csv"]
    if area is None or slope is None or waste is None or install is None:
        return make_line(
            category="roofing",
            item="Roofing",
            amount=None,
            row=install,
            status="needs_quote",
            assumption="Enter plan area and a pitch from the multiplier table. No quantity is assumed.",
        )
    squares = area * slope / Decimal(100) * (Decimal(1) + waste)
    price, how = unit_price(install, "auto")
    amount = squares * price if price is not None else None
    line = make_line(
        category="roofing",
        item=install["item"],
        amount=amount,
        row=install,
        quantity=squares,
        unit="square",
        unit_price_value=price,
        how=how,
        assumed=False,
        assumption=f"Plan area {area} sf, pitch {pitch} multiplier {slope}, waste {waste * 100:.0f}% from {waste_row['publisher'] if waste_row else 'the waste table'}.",
    )
    line["waste_citation"] = citation(waste_row) if waste_row else {}
    line["cool_roof"] = [
        {"case": row.get("case"), "zones": row.get("climate_zones"), "citation": citation(row)}
        for row in cool
    ]
    line["cool_roof_premium"] = "needs_quote"
    extras = []
    if tearoff:
        tear = find_row("roofing/roofing_installed_labor_tearoff.csv", "Tear-off one layer")
        t_price, t_how = unit_price(tear, "auto") if tear else (None, "")
        extras.append(make_line(
            category="roofing",
            item=tear["item"] if tear else "Tear-off",
            amount=(squares * t_price) if t_price is not None else None,
            row=tear,
            quantity=squares,
            unit="square",
            unit_price_value=t_price,
            how=t_how,
            status="priced" if t_price is not None else "needs_quote",
        ))
    line["extras"] = extras
    return line


def finish_catalog(tier: str = "mid") -> list[dict]:
    tier = tier if tier in {"basic", "mid", "high"} else "mid"
    low_key, high_key = f"{tier}_low", f"{tier}_high"
    rows = []
    v2_rows = _finish_v2(tier)
    covered = set()
    if any("vanity" in row["item"].lower() for row in v2_rows):
        covered.add("vanity")
    if any("door hardware" in row["category"].lower() or "lever" in row["item"].lower() for row in v2_rows):
        covered.add("hardware")
    for row in tables()["finish_levels/finish_tiers.csv"]:
        item_l = (row.get("item") or "").lower()
        if "vanity" in item_l and "vanity" in covered:
            continue
        if "hardware" in item_l and "hardware" in covered:
            continue
        low, high = D(row.get(low_key)), D(row.get(high_key))
        if low is None and high is None:
            price, status = None, "needs_quote"
        elif low is not None and high is not None:
            price, status = (low + high) / 2, "priced"
        else:
            price, status = None, "needs_quote"
        rows.append({
            "tier": tier,
            "category": row.get("category") or "",
            "item": row.get("item") or "",
            "unit": row.get("unit") or "",
            "low": low,
            "high": high,
            "unit_price": price,
            "status": status,
            "allowance": tier == "high",
            "citation": citation(row),
            "notes": row.get("notes") or "",
        })
    rows.extend(v2_rows)
    return rows


def finish_lines(tier: str, quantities: dict | None) -> list[dict]:
    catalog = {row["item"]: row for row in finish_catalog(tier)}
    lines = []
    for item, raw in (quantities or {}).items():
        match = None
        for key, row in catalog.items():
            blob = f"{row.get('category') or ''} {key}".lower()
            if item.lower() == (row.get("category") or "").lower() or item.lower() in blob or key.lower() in item.lower():
                match = row
                break
        qty = D(raw)
        if match is None or qty is None or match["unit_price"] is None:
            lines.append(make_line(
                category="finish",
                item=item,
                amount=None,
                row=None,
                quantity=qty,
                allowance=tier == "high",
                status="needs_quote",
                assumption="High-end and incomplete ranges stay allowances until a selection is priced." if tier == "high" else "No cited price for this tier.",
            ))
            continue
        lines.append(make_line(
            category="finish",
            item=match["item"],
            amount=match["unit_price"] * qty,
            row=_cite_row(match["citation"]) | {"item": match["item"], "publisher": match["citation"]["publisher"], "source_url": match["citation"]["source_url"], "quote": match["citation"]["quote"], "data_date": match["citation"]["data_date"], "accessed": match["citation"]["accessed"]},
            quantity=qty,
            unit=match["unit"],
            unit_price_value=match["unit_price"],
            how=f"{tier} midpoint",
            allowance=tier == "high",
            assumption="Client selection. Priced as an allowance." if tier == "high" else "",
        ))
    return lines


# --- soft costs --------------------------------------------------------------

def _finish_v2(tier: str) -> list[dict]:
    """Vanity and door hardware from the round-3 tier files. High tier stays an allowance."""
    specs = {
        "basic": [
            ("finish_levels/vanity_tiers_v2.csv", "Bathroom vanity - basic tier", "midpoint"),
            ("finish_levels/door_hardware_tiers_v2.csv", "big-box builder grade", "midpoint"),
        ],
        "mid": [
            ("finish_levels/vanity_tiers_v2.csv", "Bathroom vanity - mid tier", "midpoint"),
            ("finish_levels/door_hardware_tiers_v2.csv", "median of 16 checked", "typical"),
        ],
        "high": [
            ("finish_levels/vanity_tiers_v2.csv", "Bathroom vanity - high tier", "midpoint"),
            ("finish_levels/door_hardware_tiers_v2.csv", "designer solid metal", "midpoint"),
        ],
    }
    out = []
    for rel, needle, stat in specs.get(tier, []):
        row = find_row(rel, needle)
        if row is None:
            continue
        price, how = unit_price(row, stat)
        low, high = D(row.get("low")), D(row.get("high"))
        # An open top ("$8,000+") still has a printed high. Keep it, and mark high tier an allowance.
        status = "priced" if price is not None else "needs_quote"
        cite = citation(row)
        out.append({
            "tier": tier,
            "category": "Vanity" if "vanity" in needle.lower() or "vanity" in row["item"].lower() else "Door hardware",
            "item": row["item"],
            "unit": row.get("unit") or "",
            "low": low,
            "high": high,
            "unit_price": price,
            "status": status,
            "allowance": tier == "high",
            "citation": cite,
            "notes": (row.get("notes") or "") + (f" Priced as the {how}." if how else ""),
        })
    return out


def _v2_school_row(district: str) -> dict | None:
    needle = (district or "").lower().replace(" usd", "").strip()
    if not needle:
        return None
    for row in tables()["school_fees/school_fees_v2.csv"]:
        item = row["item"].lower()
        if "statutory" in item or item.startswith("level 2") or "elementary districts" in item:
            continue
        if needle in item:
            return row
    return None


def school_fee(district: str, added_sf) -> dict:
    """Round-4 district rows win, then round 3, then the first table. A NOT FOUND rate stays blank."""
    area = D(added_sf)
    from app.round4 import school_v3
    v3 = school_v3(district)
    if v3 is not None:
        rate = D(v3.get("typical"))
        stale = "2024" in (v3.get("notes") or "") or "old rate" in (v3.get("notes") or "").lower()
        missing = rate is None or (v3.get("notes") or "").lower().startswith("not found")
        if missing:
            return make_line(category="school_fees", item=v3["item"], amount=None, row=v3, quantity=area, status="needs_quote", assumption=(v3.get("notes") or "Rate was not published.") + " Not entered as zero.")
        if area is None:
            return make_line(category="school_fees", item=v3["item"], amount=None, row=v3, status="needs_quote", assumption="Enter the added square footage.")
        if area <= 500:
            return make_line(category="school_fees", item=v3["item"], amount=Decimal(0), row=v3, quantity=area, unit="sf", how="exempt", assumption="Additions of 500 sf or less are exempt.")
        note = "2024 schedule, possibly stale. " if stale else ""
        return make_line(category="school_fees", item=v3["item"], amount=rate * area, row=v3, quantity=area, unit="sf", unit_price_value=rate, how="round-4 residential rate times added sf", assumption=note + (v3.get("notes") or ""))
    v2 = _v2_school_row(district)
    if v2 is not None:
        rate = D(v2.get("typical"))
        missing = rate is None or (v2.get("notes") or "").lower().startswith("not found")
        if missing:
            return make_line(
                category="school_fees",
                item=v2["item"],
                amount=None,
                row=v2,
                quantity=area,
                status="needs_quote",
                assumption=(v2.get("notes") or "Rate was not published.") + " Not entered as zero.",
            )
        if area is None:
            return make_line(category="school_fees", item=v2["item"], amount=None, row=v2, status="needs_quote", assumption="Enter the added square footage.")
        if area <= 500:
            return make_line(
                category="school_fees",
                item=v2["item"],
                amount=Decimal(0),
                row=v2,
                quantity=area,
                unit="sf",
                unit_price_value=Decimal(0),
                how="exempt",
                assumption=v2.get("notes") or "Additions of 500 sf or less are exempt.",
            )
        return make_line(
            category="school_fees",
            item=v2["item"],
            amount=rate * area,
            row=v2,
            quantity=area,
            unit="sf",
            unit_price_value=rate,
            how="round-3 residential rate times added sf",
        )
    match = None
    for row in tables()["school_fees/school_fees.csv"]:
        if row["district"].lower() == (district or "").strip().lower():
            match = row
            break
    if match is None:
        return make_line(category="school_fees", item=district or "School fee", amount=None, row=None, status="needs_quote", assumption="District is not in the table.")
    rate = D(match.get("residential_per_sf"))
    if area is None:
        return make_line(category="school_fees", item=match["district"], amount=None, row=match, status="needs_quote", assumption="Enter the added square footage.")
    gap = rate is None or "not found" in (match.get("status") or "").lower() or "not shown" in (match.get("status") or "").lower()
    if gap:
        return make_line(category="school_fees", item=match["district"], amount=None, row=match, quantity=area, status="needs_quote", assumption=(match.get("status") or "Rate was not published.") + " Not entered as zero.")
    if area <= 500:
        return make_line(
            category="school_fees",
            item=f"{match['district']} developer fee",
            amount=Decimal(0),
            row=match,
            quantity=area,
            unit="sf",
            unit_price_value=Decimal(0),
            how="exempt",
            assumption=match.get("threshold_note") or "Additions of 500 sf or less are exempt.",
        )
    return make_line(
        category="school_fees",
        item=f"{match['district']} developer fee",
        amount=rate * area,
        row=match,
        quantity=area,
        unit="sf",
        unit_price_value=rate,
        how="residential rate times added sf",
    )


def _ceil_steps(extra: Decimal, step: Decimal) -> Decimal:
    if extra <= 0:
        return Decimal(0)
    return (extra / step).to_integral_value(rounding="ROUND_CEILING")


def long_beach_building_permit(valuation) -> dict:
    """Official 10/1/2026 brackets. $100,001–$1,000,000 is $1,264 for the first $100,000 plus $6 per additional $1,000 or fraction."""
    amount = D(valuation)
    rows = [row for row in tables()["city_permits/city_permit_fees_v2.csv"] if row["item"].startswith("Long Beach")]
    building = [row for row in rows if "bracket" in row["item"].lower() or "building permit bracket" in row["item"].lower()]
    cite_row = next((row for row in building if "100,001" in row["item"]), building[0] if building else None)
    if amount is None:
        return make_line(
            category="city_permits",
            item="Long Beach building permit",
            amount=None,
            row=cite_row,
            status="needs_quote",
            assumption="Enter the valuation. The $100,001 to $1,000,000 bracket is $1,264 for the first $100,000 plus $6 per additional $1,000 or fraction.",
        )
    # (low inclusive, high inclusive or None, base, first dollars, rate, step)
    brackets = [
        (Decimal(0), Decimal(1000), Decimal(116), None, None, None),
        (Decimal("1001"), Decimal(2000), Decimal(116), Decimal(500), Decimal(3), Decimal(100)),
        (Decimal("2001"), Decimal(20000), Decimal(149), Decimal(2000), Decimal(16), Decimal(1000)),
        (Decimal("20001"), Decimal(50000), Decimal(441), Decimal(20000), Decimal(11), Decimal(1000)),
        (Decimal("50001"), Decimal(100000), Decimal(786), Decimal(50000), Decimal(10), Decimal(1000)),
        (Decimal("100001"), Decimal(1000000), Decimal(1264), Decimal(100000), Decimal(6), Decimal(1000)),
        (Decimal("1000001"), None, Decimal(6506), Decimal(1000000), Decimal(6), Decimal(1000)),
    ]
    for low, high, base, first, rate, step in brackets:
        if amount < low:
            continue
        if high is not None and amount > high:
            continue
        if first is None:
            fee = base
            how = f"flat ${base} for a valuation up to $1,000"
        else:
            units = _ceil_steps(amount - first, step)
            fee = base + rate * units
            how = f"${base} for the first ${first} plus ${rate} per additional ${step} or fraction ({units} steps)"
        return make_line(
            category="city_permits",
            item="Long Beach building permit",
            amount=fee,
            row=cite_row,
            quantity=amount,
            unit="valuation",
            unit_price_value=fee,
            how=how,
            assumption="Official schedule revised 10/1/2026. Plan review, the combination permit, and the other Long Beach rows are separate and are not added here.",
        )
    return make_line(category="city_permits", item="Long Beach building permit", amount=None, row=cite_row, status="needs_quote", assumption="Valuation did not match a bracket.")


def huntington_park_permit(valuation, choice: str = "") -> dict:
    """Two official columns. Their order is not confirmed, so the fee is a range until you pick a column."""
    amount = D(valuation)
    rows = [row for row in tables()["city_permits/city_permit_fees_v2.csv"] if row["item"].startswith("Huntington Park building fee")]
    if amount is None:
        return make_line(
            category="city_permits",
            item="Huntington Park building fee",
            amount=None,
            row=rows[0] if rows else None,
            status="needs_quote",
            assumption="Published at $10k, $25k, $50k, $75k, and $100k. Two columns, order unconfirmed. Not interpolated.",
        )
    match = None
    for row in rows:
        if D(row["item"].split("$")[-1].split(" ")[0]) == amount:
            match = row
            break
    if match is None:
        return make_line(
            category="city_permits",
            item="Huntington Park building fee",
            amount=None,
            row=rows[0] if rows else None,
            quantity=amount,
            status="needs_quote",
            assumption="No official row at this valuation. The schedule is published only at $10,000, $25,000, $50,000, $75,000, and $100,000. A value between those points is not interpolated.",
        )
    low, high = D(match.get("low")), D(match.get("high"))
    picked = {"low": low, "high": high}.get(choice)
    if picked is None:
        return make_line(
            category="city_permits",
            item=match["item"],
            amount=None,
            row=match,
            quantity=amount,
            status="needs_quote",
            assumption=f"Printed columns ${low} and ${high}. Order is unconfirmed, so neither is the fee until you pick a column. Not entered as zero.",
        )
    return make_line(
        category="city_permits",
        item=match["item"],
        amount=picked,
        row=match,
        quantity=amount,
        unit="total",
        unit_price_value=picked,
        how=f"you picked the {choice} printed column",
        assumption="Column order on the city PDF is unconfirmed.",
    )


def city_permit_lines(jurisdiction: str, valuation=None, choice: str = "", sqft=None, project_type: str = "addition") -> list[dict]:
    from app.round4 import city_permit_browser, city_permit_v3
    browser = city_permit_browser(jurisdiction, valuation, sqft, project_type)
    if browser is not None:
        return browser
    newer = city_permit_v3(jurisdiction, valuation, sqft, project_type)
    if newer is not None:
        return [newer]
    name = (jurisdiction or "").strip().lower()
    if "long beach" in name and "usd" not in name:
        return [long_beach_building_permit(valuation)]
    if "huntington" in name:
        return [huntington_park_permit(valuation, choice)]
    v2_gap = None
    for row in tables()["city_permits/city_permit_fees_v2.csv"]:
        if name and name in row["item"].lower() and (row.get("notes") or "").lower().startswith("not found"):
            v2_gap = row
            break
    if v2_gap is not None:
        return [make_line(
            category="city_permits",
            item=v2_gap["item"],
            amount=None,
            row=v2_gap,
            status="needs_quote",
            assumption=(v2_gap.get("notes") or "NOT FOUND") + " Not entered as zero. An older third-party figure is not used.",
        )]
    return [city_permit(jurisdiction)]


def city_permit(jurisdiction: str) -> dict:
    match = None
    for row in tables()["city_permits/city_permit_fees.csv"]:
        if row["jurisdiction"].lower() == (jurisdiction or "").strip().lower():
            match = row
            break
    if match is None:
        return make_line(category="city_permits", item=jurisdiction or "City permit", amount=None, row=None, status="needs_quote")
    status_text = (match.get("status") or "").lower()
    formula = match.get("key_formula_or_rates") or ""
    if "not found" in status_text or "needs a quote" in status_text or "not extracted" in formula.lower() or "partial" in status_text or not formula.strip():
        return make_line(
            category="city_permits",
            item=f"{match['jurisdiction']} permit",
            amount=None,
            row=match,
            status="needs_quote",
            assumption=match.get("status") or "Schedule was not extracted. Enter the fee or an allowance.",
        )
    return make_line(
        category="city_permits",
        item=f"{match['jurisdiction']} permit",
        amount=None,
        row=match,
        status="needs_quote",
        assumption=f"Cited formula, not evaluated here: {formula} Plan check: {match.get('plan_check') or 'not stated'}.",
    )


def utility_catalog() -> list[dict]:
    out = []
    for row in tables()["utility_fees/utility_fees_la.csv"]:
        amount = D(row.get("amount"))
        text = (row.get("amount") or "").strip()
        ranged = bool(re.search(r"\d\s*-\s*\d", text))
        status = "priced" if amount is not None and not ranged else "needs_quote"
        out.append({
            "utility": row.get("utility") or "",
            "item": row.get("item") or "",
            "amount": amount if status == "priced" else None,
            "amount_text": text,
            "unit": row.get("unit") or "",
            "status": status,
            "citation": citation(row),
        })
    return out


def site_condition_lines(selected: list[str], fire_level: str = "") -> list[dict]:
    by_name = {}
    for row in tables()["site_conditions/site_conditions.csv"]:
        by_name[row["condition"].lower()] = row
    lines = []
    for name in selected or []:
        row = None
        for key, candidate in by_name.items():
            if name.lower() in key:
                row = candidate
                break
        if row is None:
            lines.append(make_line(category="site_conditions", item=name, amount=None, row=None, status="needs_quote"))
            continue
        if "fire" in name.lower() or "fhsz" in row["condition"].lower() and "fire" in name.lower():
            lines.append(_fire_line(row, fire_level))
            continue
        impact = row.get("cost_impact") or ""
        if "needs a quote" in impact.lower() or not re.search(r"\$\d", impact):
            lines.append(make_line(
                category="site_conditions",
                item=row["condition"],
                amount=None,
                row=row,
                status="needs_quote",
                assumption=impact or "No cited dollar amount.",
            ))
            continue
        lines.append(make_line(
            category="site_conditions",
            item=row["condition"],
            amount=None,
            row=row,
            status="needs_quote",
            assumption=impact,
        ))
    return lines


def _fire_line(row: dict, level: str) -> dict:
    text = row.get("cost_impact") or ""
    enhanced = re.search(r"Enhanced[^$]{0,40}\$([0-9,]+)", text)
    optimum = re.search(r"Optimum[^$]{0,40}\$([0-9,]+)", text)
    amounts = {
        "enhanced": D(enhanced.group(1)) if enhanced else None,
        "optimum": D(optimum.group(1)) if optimum else None,
    }
    chosen = amounts.get(level or "")
    if chosen is None:
        return make_line(
            category="site_conditions",
            item="Wildfire construction (Ch. 7A)",
            amount=None,
            row=row,
            status="needs_quote",
            assumption="Pick Enhanced (+$2,800) or Optimum (+$27,080). Neither is applied until you pick one.",
        )
    return make_line(
        category="site_conditions",
        item=f"Wildfire construction, {level}",
        amount=chosen,
        row=row,
        quantity=Decimal(1),
        unit="package",
        unit_price_value=chosen,
        how=level,
        assumption="Headwaters / IBHS package over a Chapter 7A baseline. Confirm the parcel is in the zone.",
    )


def fuel_cost(workdays) -> dict:
    days = D(workdays)
    params = {row["parameter"]: row for row in tables()["fuel/truck_fuel_method.csv"]}
    mpg_row = next(row for row in params.values() if "fuel economy" in row["parameter"].lower())
    price_row = next(row for row in params.values() if row["parameter"].startswith("CA gasoline"))
    miles_row = next(row for row in params.values() if "miles" in row["parameter"].lower())
    mpg, price, miles = D(mpg_row["value"]), D(price_row["value"]), D(miles_row["value"])
    if days is None or None in (mpg, price, miles):
        return make_line(category="fuel", item="Work-truck fuel", amount=None, row=price_row, status="needs_quote", assumption="Enter workdays. Miles are not taken from the plans.")
    amount = days * miles / mpg * price
    line = make_line(
        category="fuel",
        item="Work-truck fuel",
        amount=amount,
        row=price_row,
        quantity=days,
        unit="workday",
        unit_price_value=miles / mpg * price,
        how=f"{miles} miles / {mpg} mpg x ${price}/gal",
        assumed=True,
        assumption=f"{miles_row['basis']}. One truck. The mile figure is a heuristic, not a measured haul.",
    )
    line["mpg_citation"] = citation(mpg_row)
    yoy = next((row for row in tables()["fuel/fuel_yoy_summary.csv"] if row["series_key"] == "ca_gas_regular_all"), None)
    line["yoy"] = yoy["yoy_pct"] if yoy else ""
    line["yoy_note"] = "The latest EIA price is already the current level. Year-over-year is a note, not a second markup."
    return line


def lumber_adjustment(lumber_direct, season: str = "") -> dict:
    direct = D(lumber_direct)
    latest = None
    for row in tables()["lumber/lumber_ppi_seasonality_yoy.csv"]:
        if row.get("series_id") == "WPU0811":
            if latest is None or int(row["year"]) > int(latest["year"]):
                latest = row
    if direct is None:
        return make_line(
            category="lumber",
            item="Softwood lumber seasonality",
            amount=None,
            row=latest,
            status="needs_quote",
            assumption="Not applied. The takeoff has no lumber subtotal. See seasonal/ppi_winter_vs_summer.csv.",
        )
    if season not in {"summer", "winter"} or latest is None:
        return make_line(
            category="lumber",
            item="Softwood lumber seasonality",
            amount=None,
            row=latest,
            quantity=direct,
            status="needs_quote",
            assumption="Pick summer or winter. The adjustment is not applied until you do.",
        )
    swing = D(latest["summer_vs_winter_pct"]) / Decimal(100)
    if season == "winter":
        amount = Decimal(0)
        how = "winter is the base of the summer-versus-winter comparison"
    else:
        amount = direct * swing
        how = f"{latest['year']} summer versus winter {latest['summer_vs_winter_pct']}%"
    return make_line(
        category="lumber",
        item=f"Softwood lumber, {season} adjustment",
        amount=amount,
        row=latest,
        quantity=direct,
        unit="USD lumber",
        unit_price_value=swing if season == "summer" else Decimal(0),
        how=how,
        assumption="Applied only to the lumber subtotal you entered. National PPI, not an LA cash price.",
    )


def equipment_cost(days, source: str = "median") -> dict:
    day_count = D(days)
    if source == "yard":
        mini = _summary_rate("Mini excavator")
        plate = _summary_rate("Plate compactor")
        how = "average day rate, LA yards, equipment_rates_summary_v2"
    else:
        mini = _median_rate("Mini excavator - day rate")
        plate = _median_rate("Plate compactor - day rate")
        how = "median day rate from the carried LA rental summary"
    if day_count is None or mini is None or plate is None:
        return make_line(category="equipment", item="Mini excavator and plate compactor", amount=None, row=mini["row"] if mini else None, status="needs_quote", assumption="Enter days. Days are not on the plans.")
    per_day = mini["rate"] + plate["rate"]
    return make_line(
        category="equipment",
        item="Mini excavator and plate compactor",
        amount=per_day * day_count,
        row=mini["row"],
        quantity=day_count,
        unit="day",
        unit_price_value=per_day,
        how=how,
        assumed=True,
        assumption="Days are assumed. Delivery, fuel, and a damage waiver are not in the day rate.",
    )


def _median_rate(item: str) -> dict | None:
    for row in tables()["site_work/existing_temp_facilities_summary.csv"]:
        if row["item"] == item:
            rate = D(row.get("median"))
            if rate is None:
                return None
            return {"rate": rate, "row": row}
    return None


def _summary_rate(equipment: str) -> dict | None:
    for row in tables()["equipment/equipment_rates_summary_v2.csv"]:
        if row["equipment"].lower() == equipment.lower():
            rate = D(row.get("avg_day"))
            if rate is None:
                return None
            detail = next((item for item in tables()["equipment/equipment_rates_la_v2.csv"] if equipment.split()[0].lower() in item["equipment"].lower() and item.get("url")), None)
            carrier = {"publisher": "LA rental yards", "source_url": (detail or {}).get("url") or "", "data_date": (detail or {}).get("data_date") or "", "accessed": (detail or {}).get("accessed") or "", "quote": f"Average day rate {rate} from {row.get('n_listings_with_day_rate')} listings.", "item": equipment}
            return {"rate": rate, "row": carrier}
    return None


def mobilization_amount(direct: Decimal, percent=None) -> dict:
    row = tables()["mobilization/mobilization_benchmarks.csv"][0]
    low = D(row.get("low"))
    pct = D(percent) if percent not in (None, "") else low
    if pct is None or direct is None:
        return make_line(category="mobilization", item="Mobilization", amount=None, row=row, status="needs_quote")
    return make_line(
        category="mobilization",
        item="Mobilization",
        amount=direct * pct / Decimal(100),
        row=row,
        quantity=direct,
        unit="direct",
        unit_price_value=pct,
        how=f"{pct}% of direct, the low end of the cited range",
        assumption=row.get("notes") or "May overlap general conditions.",
    )


def _contingency_gap(row: dict) -> dict:
    return make_line(
        category="contingency",
        item=row["project_type"],
        amount=None,
        row=row,
        optional=True,
        status="needs_quote",
        assumption="No cited contingency for this project type. Enter one if you want it. It is not in the bid.",
    )


def contingency_line(project_type: str, direct: Decimal, include: bool = False) -> dict:
    project = (project_type or "").lower()
    rows = tables()["contingency/contingency_benchmarks.csv"]
    if project in {"duplex", "multifamily"}:
        missing = next(row for row in rows if "multifamily" in row["project_type"].lower())
        return _contingency_gap(missing)
    if project in {"new_build", "new"}:
        missing = next(row for row in rows if row["project_type"].lower().startswith("new construction"))
        return _contingency_gap(missing)
    row = next(row for row in rows if "contractor contingency" in row["project_type"].lower())
    high = D(row.get("high_pct"))
    amount = direct * high / Decimal(100) if include and high is not None else None
    return make_line(
        category="contingency",
        item="Contractor contingency",
        amount=amount if include else None,
        row=row,
        optional=True,
        status="priced" if include and amount is not None else "needs_quote",
        how=f"{high}% of direct, high end of the cited contractor range" if include else "",
        assumption="Shown for reference. Not in the bid unless you include it. The owner-reserve ranges are a different line and are not substituted.",
    )


def homedepot_prices() -> list[dict]:
    out = []
    for row in tables()["materials/homedepot_local_prices.csv"]:
        price = D(row.get("price"))
        missing = "not found" in (row.get("product") or "").lower() or price is None
        out.append({
            "item": row.get("item") or "",
            "product": row.get("product") or "",
            "price": None if missing else price,
            "unit": row.get("unit") or "",
            "store": row.get("store_name") or "",
            "store_number": row.get("store_number") or "",
            "status": "needs_quote" if missing else "priced",
            "citation": citation(row),
        })
    return out


def refresh_schedule() -> list[dict]:
    return [
        {"series": row.get("series") or "", "cadence": row.get("cadence") or "", "next_action": row.get("next_action") or "", "endpoint": row.get("endpoint") or "", "publisher": row.get("publisher") or ""}
        for row in tables()["refresh/refresh_series.csv"]
    ]


# --- sheet and the two sample re-runs ----------------------------------------

def _sum_in_total(lines: list[dict]) -> Decimal:
    total = Decimal(0)
    for line in lines:
        if line.get("in_total") and line.get("amount") is not None:
            total += line["amount"]
    return total


def build_sheet(spec: dict) -> dict:
    """Price one job from cited rows. `spec` carries quantities and overrides."""
    lines: list[dict] = []
    site_specs = spec.get("site")
    if site_specs is None and spec.get("estimate_missing"):
        site_specs = suggest_site(spec)
    for item in site_specs or []:
        if item.get("skip"):
            lines.append(make_line(
                category="site_work",
                item=item.get("match") or "Site work",
                amount=None,
                row=None,
                assumed=True,
                assumption=item.get("note") or "",
                status="needs_quote",
            ))
            continue
        if item.get("table") == "cleaning_band" or item.get("match") == "cleaning-band":
            built = _cleaning_band(item)
        else:
            built = site_line(item)
        lines.append(built)

    lines.extend(sub_lines(spec.get("sub_qty") or {}))

    if spec.get("roof_plan_sf") not in (None, ""):
        roof = roofing_estimate(spec.get("roof_plan_sf"), spec.get("roof_pitch") or "4/12", bool(spec.get("roof_tearoff")))
        lines.append(roof)
        lines.extend(roof.get("extras") or [])

    tier = spec.get("finish") or "mid"
    lines.extend(finish_lines(tier, spec.get("finish_qty") or {}))

    if spec.get("district"):
        lines.append(school_fee(spec["district"], spec.get("added_sf") if spec.get("added_sf") not in (None, "") else spec.get("sqft")))
    if spec.get("city"):
        lines.extend(city_permit_lines(spec["city"], spec.get("valuation"), spec.get("permit_choice") or "", spec.get("sqft"), spec.get("project_type") or "addition"))
    for name in spec.get("utilities") or []:
        match = next((row for row in utility_catalog() if name.lower() in row["item"].lower() or name.lower() in row["utility"].lower()), None)
        if match is None or match["amount"] is None:
            lines.append(make_line(category="utility_fees", item=name, amount=None, row=None, status="needs_quote", assumption="No single cited amount. A range stays an allowance."))
        else:
            lines.append(make_line(
                category="utility_fees",
                item=f"{match['utility']}: {match['item']}",
                amount=match["amount"],
                row=_cite_row(match["citation"]) | {"item": match["item"], "publisher": match["citation"]["publisher"], "source_url": match["citation"]["source_url"], "quote": match["citation"]["quote"], "data_date": match["citation"]["data_date"], "accessed": match["citation"]["accessed"]},
                quantity=Decimal(1),
                unit=match["unit"],
                unit_price_value=match["amount"],
            ))

    lines.extend(spec.get("extra_lines") or [])
    lines.extend(site_condition_lines(spec.get("conditions") or [], spec.get("fire_level") or ""))

    if spec.get("workdays") not in (None, ""):
        lines.append(fuel_cost(spec["workdays"]))
    if spec.get("equipment_days") not in (None, ""):
        lines.append(equipment_cost(spec["equipment_days"], spec.get("equipment_source") or "median"))
    if spec.get("lumber_direct") not in (None, "") or spec.get("show_lumber"):
        lines.append(lumber_adjustment(spec.get("lumber_direct"), spec.get("season") or ""))

    burden = self_perform_burden()
    old = D(spec.get("old_burden"))
    labor_base = D(spec.get("labor_base"))
    if labor_base is not None and old is not None:
        delta = (burden["fraction"] - old) * labor_base
        lines.append(make_line(
            category="crew_rates",
            item="Self-performed labor burden, carpenter and laborer typical average",
            amount=delta,
            row=burden["carpenter"]["row"],
            quantity=labor_base,
            unit="USD base labor",
            unit_price_value=burden["fraction"] - old,
            how=burden["label"],
            assumption=f"Replaces a {old * 100:.1f}% burden. Your crew rate overrides the hourly figure when you type one; this delta uses the cited typical rates.",
        ))

    adders = _sum_in_total(lines)
    base = D(spec.get("base_direct")) or Decimal(0)
    direct_before_mob = base + adders
    if spec.get("mobilization", True):
        mob = mobilization_amount(direct_before_mob, spec.get("mobilization_pct"))
        lines.append(mob)
    else:
        mob = None

    direct = base + _sum_in_total([line for line in lines if line["category"] != "contingency"])
    markup = nahb_markup()
    mode = spec.get("markup_mode") or "cited"
    if mode == "custom":
        from app.money import waterfall
        oh = spec.get("overhead")
        cont = spec.get("contingency")
        profit = spec.get("profit")
        if None in (oh, cont, profit) or "" in (oh, cont, profit):
            bid = None
            flow = None
        else:
            flow = waterfall(int((direct * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)), oh, cont, profit)
            bid = Decimal(flow["bid_cents"]) / Decimal(100)
    else:
        bid = cited_bid(direct, markup)
        flow = None

    optional = contingency_line(spec.get("project_type") or "", direct, bool(spec.get("include_contingency")))
    lines.append(optional)

    insurance = insurance_assumption()
    gl_job = D((spec.get("insurance") or {}).get("gl_on_job"))
    if gl_job is not None:
        # Policy dollars are the user's figure. They are not marked up a second time
        # inside mobilization, which was already taken on the construction direct.
        lines.append(make_line(
            category="insurance",
            item="General liability on this job",
            amount=gl_job,
            row=None,
            how="your policy",
            assumption="Entered from the policy. Not a published rate.",
        ))
        direct += gl_job
        if mode == "cited":
            bid = cited_bid(direct, markup)
        elif flow is not None:
            from app.money import waterfall
            flow = waterfall(int((direct * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)), spec.get("overhead"), spec.get("contingency"), spec.get("profit"))
            bid = Decimal(flow["bid_cents"]) / Decimal(100)

    return {
        "lines": lines,
        "tier": tier,
        "direct": direct,
        "base_direct": base,
        "adders": direct - base,
        "bid": bid,
        "flow": flow,
        "markup": markup,
        "markup_mode": mode,
        "burden": burden,
        "insurance": insurance,
        "optional_contingency": optional,
        "mobilization": mob,
    }


def load_baselines() -> list[dict]:
    return json.loads(BASELINES.read_text())["jobs"]


def reprice_sample(job: dict) -> dict:
    """Replay one v4 job: add the cited lines, then replace the old markup chain."""
    sheet = build_sheet({
        "project_type": job["project_type"],
        "sqft": job["sf"],
        "site": job["site"],
        "base_direct": job["v4_direct"],
        "labor_base": job["labor_base"],
        "old_burden": json.loads(BASELINES.read_text())["old_burden"],
        "workdays": job["workdays"],
        "equipment_days": job["equipment_days"],
        "equipment_source": "median",
        "show_lumber": True,
        "mobilization": True,
        "markup_mode": "cited",
        "finish": "mid",
    })
    v4_direct = D(job["v4_direct"])
    v4_bid = D(job["v4_bid"])
    sf = D(job["sf"])
    m0 = v4_bid / v4_direct
    running = v4_bid
    steps = [{"category": "start", "item": "BidCheck v4 with LA sub rates (mid)", "direct": Decimal(0), "bid_change": Decimal(0), "running_bid": running}]
    # Bid impact of each adder under the old chain, then the markup replacement.
    priced = [line for line in sheet["lines"] if line["in_total"] and line["category"] != "mobilization"]
    for line in priced:
        change = line["amount"] * m0
        running += change
        steps.append({"category": line["category"], "item": line["item"], "direct": line["amount"], "bid_change": change, "running_bid": running, "assumed": line["assumed"], "citation": line["citation"]})
    mob = next(line for line in sheet["lines"] if line["category"] == "mobilization")
    running += mob["amount"] * m0
    steps.append({"category": "mobilization", "item": mob["item"], "direct": mob["amount"], "bid_change": mob["amount"] * m0, "running_bid": running, "assumed": False, "citation": mob["citation"]})
    new_bid = sheet["bid"]
    steps.append({
        "category": "markup",
        "item": sheet["markup"]["label"],
        "direct": Decimal(0),
        "bid_change": new_bid - (sheet["direct"] * m0),
        "running_bid": new_bid,
        "citation": sheet["markup"]["citation"],
    })
    actual = D(job["actual_bid"])
    return {
        "id": job["id"],
        "name": job["name"],
        "sf": sf,
        "before": v4_bid,
        "before_psf": v4_bid / sf,
        "after": new_bid,
        "after_psf": new_bid / sf,
        "actual": actual,
        "actual_psf": actual / sf,
        "direct_before": v4_direct,
        "direct_after": sheet["direct"],
        "old_factor": m0,
        "new_factor": sheet["markup"]["factor"],
        "steps": steps,
        "lines": sheet["lines"],
        "optional_contingency": sheet["optional_contingency"],
        "sheet": sheet,
        "difference_note": (
            "About $5, or one cent per square foot, from waterfall.csv. "
            "Fuel uses the labeled workdays (23 and 107) rather than the unrounded months times 21.7 "
            "the offline script multiplied. Burden uses the published hourly rates (burdened rate divided by the wage) "
            "rather than the unrounded burden fractions from that script."
        ),
    }


def reprice_samples() -> list[dict]:
    return [reprice_sample(job) for job in load_baselines()]


def spec_from_saved(saved: dict | None, **job) -> dict:
    """Job form fields plus the takeoff direct the cost book marks up."""
    saved = saved or {}
    mobilization = saved.get("mobilization")
    if mobilization in (None, ""):
        mobilization_on = False
    else:
        mobilization_on = str(mobilization) not in {"0", "false", "False"}
    return {
        "project_type": saved.get("project_type") or job.get("project_type") or "",
        "sqft": job.get("sqft"),
        "estimate_missing": str(saved.get("estimate_missing") or "") in {"1", "true", "True"},
        "footprint_l": saved.get("footprint_l") or "",
        "footprint_w": saved.get("footprint_w") or "",
        "trench_lf": saved.get("trench_lf") or "",
        "panel_upgrade": str(saved.get("panel_upgrade") or "") in {"1", "true", "True"},
        "finish": saved.get("finish") or "mid",
        "finish_qty": saved.get("finish_qty") or {},
        "sub_qty": saved.get("sub_qty") or {},
        "district": saved.get("district") or "",
        "added_sf": saved.get("added_sf") or "",
        "city": saved.get("city") or "",
        "utilities": saved.get("utilities") or [],
        "conditions": saved.get("conditions") or [],
        "fire_level": saved.get("fire_level") or "",
        "roof_plan_sf": saved.get("roof_plan_sf") or "",
        "roof_pitch": saved.get("roof_pitch") or "4/12",
        "roof_tearoff": str(saved.get("roof_tearoff") or "") in {"1", "true", "True"},
        "workdays": saved.get("workdays") or "",
        "equipment_days": saved.get("equipment_days") or "",
        "equipment_source": saved.get("equipment_source") or "yard",
        "lumber_direct": saved.get("lumber_direct") or "",
        "season": saved.get("season") or "",
        "mobilization": mobilization_on,
        "mobilization_pct": saved.get("mobilization_pct") or "",
        "include_contingency": str(saved.get("include_contingency") or "") in {"1", "true", "True"},
        "base_direct": job.get("base_direct") or 0,
        "markup_mode": job.get("markup_mode") or "cited",
        "overhead": job.get("overhead"),
        "contingency": job.get("contingency"),
        "profit": job.get("profit"),
        "insurance": job.get("insurance") or {},
        "show_lumber": True,
    }


def present_line(line: dict) -> dict:
    shown = dict(line)
    shown["amount_text"] = money_qty(line.get("amount")) if line.get("amount") is not None else ""
    price = line.get("unit_price")
    shown["unit_price_text"] = f"{price:.2f}" if isinstance(price, Decimal) else ""
    quote = (line.get("citation") or {}).get("quote") or ""
    shown["quote_short"] = quote[:180]
    return shown


def present_sheet(sheet: dict) -> dict:
    shown = dict(sheet)
    shown["lines"] = [present_line(line) for line in sheet["lines"]]
    shown["bid_text"] = money_qty(sheet["bid"]) if sheet.get("bid") is not None else ""
    shown["direct_text"] = money_qty(sheet["direct"]) if sheet.get("direct") is not None else ""
    shown["adders_text"] = money_qty(sheet["adders"]) if sheet.get("adders") is not None else ""
    return shown


def form_choices() -> dict:
    return {
        "cities": [row["jurisdiction"] for row in tables()["city_permits/city_permit_fees.csv"]],
        "districts": [row["district"] for row in tables()["school_fees/school_fees.csv"]],
        "utilities": utility_catalog(),
        "conditions": [row["condition"] for row in tables()["site_conditions/site_conditions.csv"]],
        "pitches": [row["pitch"] for row in tables()["roofing/slope_multipliers.csv"]],
        "tiers": ["basic", "mid", "high"],
    }


def published_waterfall() -> list[dict]:
    rows = []
    for row in tables()["rerun/waterfall.csv"]:
        rows.append({
            "job": row["job"],
            "category": row["category"],
            "line": row["line"],
            "change_usd": D(row["change_usd"]),
            "running_bid_usd": D(row["running_bid_usd"]),
            "running_usd_per_sf": D(row["running_usd_per_sf"]),
        })
    return rows
