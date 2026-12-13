"""LA County unincorporated permit fees. Every dollar is a cited figure or a blank."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEE_PATH = ROOT / "data" / "permit_fees.json"
TABLE_PATH = ROOT / "data" / "permit_valuation_table.json"

DAPTS = "Table is for reference only. For actual fees input the valuation into DAPTS."


def _cents(amount: Decimal) -> int:
    return int((amount * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def _dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


@lru_cache(maxsize=1)
def load_fees() -> dict:
    return json.loads(FEE_PATH.read_text())


@lru_cache(maxsize=1)
def load_table() -> dict:
    return json.loads(TABLE_PATH.read_text())


def fee_named(name: str) -> dict:
    for row in load_fees()["fees"]:
        if row["fee_name"] == name:
            return row
    raise KeyError(name)


def _line(fee: dict, formula: str, cents: int | None, *, part: str, in_total: bool, note: str = "") -> dict:
    return {
        "name": fee["fee_name"],
        "formula": formula,
        "amount_cents": cents,
        "amount": _money(cents) if cents is not None else "",
        "in_total": in_total and cents not in (None, 0) or (in_total and cents == 0 and part == "part1"),
        "part": part,
        "jurisdiction": fee.get("jurisdiction") or "",
        "effective_date": fee.get("effective_date") or "",
        "source_url": fee.get("source_url") or "",
        "source_title": fee.get("source_title") or "",
        "quote": fee.get("quote") or "",
        "note": note,
    }


def lookup_valuation(valuation: Decimal) -> dict | None:
    """Smallest published 'Not Over' row that covers the valuation."""
    table = load_table()
    chosen = None
    for row in table["rows"]:
        if Decimal(row[0]) >= valuation:
            chosen = row
            break
    if not chosen:
        return None
    return {
        "not_over": Decimal(chosen[0]),
        "pc_energy_da": _cents(Decimal(chosen[1])),
        "permit_r_energy_da": _cents(Decimal(chosen[2])),
        "permit_other_energy_da": _cents(Decimal(chosen[3])),
        "pc_energy": _cents(Decimal(chosen[4])),
        "permit_r_energy": _cents(Decimal(chosen[5])),
        "permit_other_energy": _cents(Decimal(chosen[6])),
        "source_url": table["source_url"],
        "source_title": table["source_title"],
        "effective_date": table["effective_date"],
        "note": table["note"],
    }


def _circuit_cents(count: int) -> int:
    first = min(count, 10)
    mid = min(max(count - 10, 0), 30)
    rest = max(count - 40, 0)
    dollars = Decimal("25.96") * first + Decimal("21.59") * mid + Decimal("19.30") * rest
    return _cents(dollars)


def _percent_cents(base_cents: int, rate: Decimal, minimum_cents: int) -> int:
    raw = int((Decimal(base_cents) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return max(raw, minimum_cents)


def compute_permits(
    valuation=None,
    column: str = "energy_da",
    sqft=None,
    circuits=None,
    fixtures=None,
    registers=None,
    conditioned_sf=None,
    existing_sf=None,
    toggles: dict | None = None,
) -> dict:
    toggles = toggles or {}
    column = column if column in {"energy_da", "energy"} else "energy_da"
    fees = load_fees()
    lines: list[dict] = []
    valuation_dec = _dec(valuation)
    area = _dec(sqft)
    row = lookup_valuation(valuation_dec) if valuation_dec and valuation_dec > 0 else None

    issuance = fee_named("Permit issuance fee (building)")
    plan_fee = fee_named("Building plan check fee")
    smip = fee_named("SMIP strong motion fee - Category 1 (1-3 story residential)")
    cbsc = fee_named("CA Building Standards Commission fee (SB 1473)")
    maintenance = fee_named("Plan maintenance fee")

    if row is None:
        lines.append({
            "name": "Building permit fee",
            "formula": "County valuation table, R-Occupancy column. No 'Not Over' row covers this valuation." if valuation_dec else "Enter a permit valuation. It defaults to this job's bid.",
            "amount_cents": None,
            "amount": "",
            "in_total": False,
            "part": "part1",
            "jurisdiction": issuance["jurisdiction"],
            "effective_date": plan_fee["effective_date"],
            "source_url": load_table()["source_url"],
            "source_title": load_table()["source_title"],
            "quote": plan_fee["quote"],
            "note": DAPTS,
        })
        part1 = {"energy_da": None, "energy": None}
        selected_part1 = None
    else:
        label = f"Not Over ${_money_plain(row['not_over'])}"
        permit_cents = row["permit_r_energy_da"] if column == "energy_da" else row["permit_r_energy"]
        pc_cents = row["pc_energy_da"] if column == "energy_da" else row["pc_energy"]
        column_name = "Energy & Disabled Access Check" if column == "energy_da" else "Energy Check Only"
        lines.append({
            "name": "Building permit fee",
            "formula": f"County lookup table, row {label}, R-Occupancy permit fee, {column_name}. Includes the SMIP surcharge.",
            "amount_cents": permit_cents,
            "amount": _money(permit_cents),
            "in_total": True,
            "part": "part1",
            "jurisdiction": issuance["jurisdiction"],
            "effective_date": load_table()["effective_date"],
            "source_url": row["source_url"],
            "source_title": row["source_title"],
            "quote": "R-Occupancy column of the 2026-27 valuation fee table.",
            "note": row["note"],
        })
        lines.append(_line(
            issuance,
            "Flat fee added to all building permit fees.",
            _cents(Decimal(str(issuance["amount"]))),
            part="part1",
            in_total=True,
        ))
        lines.append({
            "name": "Building plan check fee",
            "formula": f"County lookup table, row {label}, P.C. Fee column, {column_name}.",
            "amount_cents": pc_cents,
            "amount": _money(pc_cents),
            "in_total": True,
            "part": "part1",
            "jurisdiction": plan_fee["jurisdiction"],
            "effective_date": load_table()["effective_date"],
            "source_url": row["source_url"],
            "source_title": row["source_title"],
            "quote": plan_fee["quote"],
            "note": row["note"],
        })
        smip_cents = _cents(valuation_dec * Decimal("0.00013"))
        if smip_cents < 50:
            smip_cents = 50
        lines.append(_line(
            smip,
            f"Valuation x 0.00013 = {_money(smip_cents)}. Already inside the R-Occupancy permit fee. Not added again.",
            smip_cents,
            part="part1",
            in_total=False,
            note="Included in the building permit fee above.",
        ))
        cbsc_cents = _cents((valuation_dec / Decimal(100000)) * Decimal(4))
        if cbsc_cents < 100:
            cbsc_cents = 100
        lines.append(_line(
            cbsc,
            "$4 per $100,000 of valuation, with fractions, minimum $1.",
            cbsc_cents,
            part="part1",
            in_total=True,
        ))
        lines.append(_line(
            maintenance,
            "Exempt: single or multiple dwellings not more than two stories and basement.",
            0,
            part="part1",
            in_total=True,
            note="Shown as $0. A taller building is not this exemption.",
        ))
        part1 = {
            "energy_da": row["permit_r_energy_da"] + _cents(Decimal(str(issuance["amount"]))) + row["pc_energy_da"] + cbsc_cents,
            "energy": row["permit_r_energy"] + _cents(Decimal(str(issuance["amount"]))) + row["pc_energy"] + cbsc_cents,
        }
        selected_part1 = part1[column]

    # Trade permits. Blank counts are not guessed.
    trade_cents = 0
    elec_issue = fee_named("Electrical permit issuance")
    elec_branch = fee_named("Branch circuits (120V 15/20A lighting/receptacle)")
    elec_pc = fee_named("Electrical plan check")
    plum_issue = fee_named("Plumbing permit issuance")
    plum_fix = fee_named("Plumbing fixture / trap")
    plum_pc = fee_named("Plumbing plan check")
    mech_issue = fee_named("Mechanical permit issuance")
    mech_eq = fee_named("Mechanical equipment and registers")
    mech_pc = fee_named("Mechanical plan check")
    circuit_n = _count(circuits)
    fixture_n = _count(fixtures)
    register_n = _count(registers)
    conditioned = _dec(conditioned_sf)

    if circuit_n:
        unit = _circuit_cents(circuit_n)
        issue = _cents(Decimal(str(elec_issue["amount"])))
        permit = unit + issue
        check = _percent_cents(permit, Decimal("0.70"), 16402)
        lines.append(_line(elec_branch, f"{circuit_n} branch circuits. First 10 at $25.96, 11-40 at $21.59, over 40 at $19.30.", unit, part="trade", in_total=True))
        lines.append(_line(elec_issue, "Flat issuance fee on a separate electrical permit.", issue, part="trade", in_total=True))
        lines.append(_line(elec_pc, "70% of the electrical permit fee, minimum $164.02.", check, part="trade", in_total=True))
        trade_cents += unit + issue + check
    if fixture_n:
        unit = _cents(Decimal(str(plum_fix["amount"])) * fixture_n)
        issue = _cents(Decimal(str(plum_issue["amount"])))
        permit = unit + issue
        check = _percent_cents(permit, Decimal("0.40"), 16402)
        lines.append(_line(plum_fix, f"{fixture_n} fixtures or traps at $24.47.", unit, part="trade", in_total=True))
        lines.append(_line(plum_issue, "Flat issuance fee on a separate plumbing permit.", issue, part="trade", in_total=True))
        lines.append(_line(plum_pc, "40% of the plumbing permit fee, minimum $164.02.", check, part="trade", in_total=True))
        trade_cents += unit + issue + check
    if register_n or (conditioned and conditioned > 0):
        issue = _cents(Decimal(str(mech_issue["amount"])))
        if register_n:
            unit = _cents(Decimal("6.32") * register_n)
            formula = f"{register_n} air inlets or outlets at $6.32."
        else:
            blocks = int((conditioned / Decimal(1000)).to_integral_value(rounding=ROUND_CEILING))
            unit = _cents(Decimal("55.71") * blocks)
            formula = f"Register count not entered. {blocks} x $55.71 per 1,000 sf of conditioned area, or fraction."
        permit = unit + issue
        check = _percent_cents(permit, Decimal("0.50"), 16402)
        lines.append(_line(mech_eq, formula, unit, part="trade", in_total=True))
        lines.append(_line(mech_issue, "Flat issuance fee on a separate mechanical permit.", issue, part="trade", in_total=True))
        lines.append(_line(mech_pc, "50% of the mechanical permit fee, minimum $164.02.", check, part="trade", in_total=True))
        trade_cents += unit + issue + check

    optional_cents = 0
    optional_cents += _optional_school(lines, area, bool(toggles.get("school")))
    optional_cents += _optional_fire(lines, bool(toggles.get("fire")))
    optional_cents += _optional_developer(lines, area, bool(toggles.get("fire_developer")))
    optional_cents += _optional_fuel(lines, area, _dec(existing_sf), bool(toggles.get("fuel_mod")))
    optional_cents += _optional_planning(lines, "Zoning Conformance Review, Ministerial", bool(toggles.get("planning_zcr")))
    optional_cents += _optional_planning(lines, "Site Plan Review, Ministerial, Residential Site Plans (where no other SPR fee applies)", bool(toggles.get("planning_spr")))

    for item in fees["not_found"]:
        lines.append({
            "name": item["item"],
            "formula": "not found",
            "amount_cents": None,
            "amount": "not found",
            "in_total": False,
            "part": "not_found",
            "jurisdiction": "",
            "effective_date": "",
            "source_url": "",
            "source_title": "",
            "quote": "",
            "note": item.get("tried") or "",
        })

    part1_selected = selected_part1
    total = None
    if part1_selected is not None:
        total = part1_selected + trade_cents + optional_cents
    band = None
    if part1["energy"] is not None and part1["energy_da"] is not None:
        band = {"low_cents": part1["energy"], "high_cents": part1["energy_da"]}
    return {
        "lines": lines,
        "column": column,
        "valuation": valuation_dec,
        "row_not_over": row["not_over"] if row else None,
        "part1_cents": part1_selected,
        "part1_energy_da_cents": part1["energy_da"],
        "part1_energy_cents": part1["energy"],
        "trade_cents": trade_cents,
        "optional_cents": optional_cents,
        "total_cents": total,
        "band": band,
        "dapts": DAPTS,
        "table_note": load_table()["note"],
    }


def _money_plain(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def _count(value) -> int:
    if value is None or value == "":
        return 0
    number = int(value)
    return number if number > 0 else 0


def _optional_school(lines, area: Decimal | None, on: bool) -> int:
    fee = fee_named("AVUHSD Level 1 residential fee")
    rule = fee_named("Residential additions: fee applies only if the increase exceeds 500 sf")
    if not on:
        lines.append(_line(fee, "Off. Confirm it applies to this parcel before turning it on. Additions over 500 sf are charged on the whole square footage.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    if area is None:
        lines.append(_line(fee, "On, but this job has no square feet, so the fee is not priced.", None, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    if area <= 500:
        lines.append(_line(rule, "The addition is 500 sf or less, so the residential school fee does not apply.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    cents = _cents(Decimal(str(fee["amount"])) * area)
    lines.append(_line(fee, f"${fee['amount']} x {area} sf. The increase exceeds 500 sf, so the fee applies to the whole area.", cents, part="optional", in_total=True, note="Confirm it applies to this parcel. The high-school district was not verified."))
    return cents


def _optional_fire(lines, on: bool) -> int:
    review = fee_named("Fire plan review - building, dwelling one- and two-family")
    inspection = fee_named("Fire field inspection - new construction, dwelling one- and two-family")
    if not on:
        lines.append(_line(review, "Off. Confirm it applies to this parcel. Whether an addition is charged was not confirmed.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        lines.append(_line(inspection, "Off. The table is titled new construction.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    review_cents = _cents(Decimal(str(review["amount"])))
    inspect_cents = _cents(Decimal(str(inspection["amount"])))
    lines.append(_line(review, "Flat dwelling one- and two-family plan review.", review_cents, part="optional", in_total=True, note="Confirm it applies to this parcel."))
    lines.append(_line(inspection, "Flat dwelling one- and two-family field inspection. Table is new construction.", inspect_cents, part="optional", in_total=True, note="Confirm it applies to this parcel."))
    return review_cents + inspect_cents


def _optional_developer(lines, area: Decimal | None, on: bool) -> int:
    fee = fee_named("Consolidated Fire Protection District Developer Fee - Antelope Valley")
    if not on:
        lines.append(_line(fee, "Off. The rate is for new developments. Additions are not addressed. Confirm it applies to this parcel.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    if area is None:
        lines.append(_line(fee, "On, but this job has no square feet.", None, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    cents = _cents(Decimal("1.2010") * area)
    lines.append(_line(fee, f"$1.2010 x {area} sf. Antelope Valley area of benefit.", cents, part="optional", in_total=True, note="Confirm it applies to this parcel. The documents say new developments, not additions."))
    return cents


def _optional_fuel(lines, area: Decimal | None, existing: Decimal | None, on: bool) -> int:
    fee = fee_named("Fuel modification plan review & inspection - addition >=50% increase, <2,500 sf total")
    if not on:
        lines.append(_line(fee, "Off. Charged only when the addition is 50% or more of the existing structure, and the site is in a Fire Hazard Severity Zone. Confirm it applies to this parcel.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    if area is None or existing is None or existing <= 0:
        lines.append(_line(fee, "On, but the existing structure size is missing, so the 50% test cannot be made.", None, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    if area < existing * Decimal("0.5"):
        lines.append(_line(fee, f"The addition ({area} sf) is under half of the existing structure ({existing} sf), so this fee does not apply.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    amount = Decimal("723") if area < 2500 else Decimal("845")
    cents = _cents(amount)
    lines.append(_line(fee, f"Addition is at least half the existing structure. Fee is ${amount} because the addition is {'under' if area < 2500 else 'at least'} 2,500 sf.", cents, part="optional", in_total=True, note="Confirm it applies to this parcel."))
    return cents


def _optional_planning(lines, name: str, on: bool) -> int:
    fee = fee_named(name)
    if not on:
        lines.append(_line(fee, "Off. Confirm it applies to this parcel.", 0, part="optional", in_total=False, note="Confirm it applies to this parcel."))
        return 0
    cents = _cents(Decimal(str(fee["amount"])))
    lines.append(_line(fee, "Flat Regional Planning review fee.", cents, part="optional", in_total=True, note="Confirm it applies to this parcel."))
    return cents


def permit_direct_line(sheet: dict) -> dict | None:
    cents = sheet.get("total_cents")
    if not cents:
        return None
    return {
        "code": "permits_fees",
        "item": "Permits & fees",
        "trade": "permits",
        "kind": "lump",
        "lump": True,
        "bucket": "",
        "quantity": None,
        "unit": "",
        "reason": "",
        "derivation": "LA County cited schedules. DAPTS gives the official fee.",
        "sheet": "",
        "page": None,
        "crop": None,
        "price_label": "Cited county schedules. See the Permits tab.",
        "price_record": None,
        "alternates": [],
        "material_cents": None,
        "labor_cents": None,
        "labor_note": "",
        "equipment": "",
        "sub": "",
        "direct_cents": cents,
        "amount_cents": cents,
        "excluded": False,
    }
