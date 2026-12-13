"""Turn a job into a cost-book waterfall.

Cited defaults fill the bid. A percent or rate the company typed replaces that default.
A row with no cited number stays a needs-a-quote allowance. It is not entered as zero.
"""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP

from app.costbook import (
    D,
    build_sheet,
    citation,
    cited_bid,
    crew_table,
    find_row,
    insurance_assumption,
    load_baselines,
    make_line,
    money_qty,
    nahb_markup,
    present_sheet,
    roofing_estimate,
    tables,
    unit_price,
    waterfall_from_margin,
)

# One cited $/sf (or similar) line per trade. The first priced row wins.
SUB_TRADES = ("Electrical", "Framing", "Drywall", "Insulation", "Painting", "plumbing", "HVAC", "Roofing")


def cents_of(amount: Decimal | None) -> int:
    if amount is None:
        return 0
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def markup_mode(user: dict | None) -> str:
    mode = (user or {}).get("markup_mode") or "cited"
    return mode if mode in {"cited", "custom"} else "cited"


def cited_defaults() -> dict:
    """Editable numbers the settings form shows. A saved custom percent overrides them."""
    markup = nahb_markup()
    crew = crew_table("typical")
    carpenter = next(row for row in crew if row["trade"].startswith("Carpenter"))
    wc = carpenter["wc_pure_premium_per_100"] * carpenter["charged_to_pure_ratio"]
    return {
        "markup": markup,
        "overhead_pct": (markup["overhead_of_revenue"] * 100).quantize(Decimal("0.1")),
        "profit_pct": (markup["profit_of_revenue"] * 100).quantize(Decimal("0.1")),
        "crew": crew,
        "wc_per_100": wc.quantize(Decimal("0.001")),
        "wc_label": (
            f"Placeholder ${wc.quantize(Decimal('0.01'))} per $100 of payroll "
            f"(WCIRB class {carpenter['wcirb_class']} pure premium {carpenter['wc_pure_premium_per_100']} "
            f"times charged-to-pure {carpenter['charged_to_pure_ratio']}). Not the company policy."
        ),
        "gl_label": insurance_assumption()["gl_label"],
    }


def apply_markup(direct: Decimal, user: dict | None) -> dict:
    """Cited NAHB margin, unless the company saved its own percents."""
    mode = markup_mode(user)
    if mode == "custom":
        from app.money import waterfall
        oh = (user or {}).get("overhead")
        cont = (user or {}).get("contingency")
        profit = (user or {}).get("profit")
        if oh in (None, "") or cont in (None, "") or profit in (None, ""):
            return {"mode": "custom", "bid": None, "flow": None, "direct": direct}
        flow = waterfall(cents_of(direct), Decimal(str(oh)) / 100, Decimal(str(cont)) / 100, Decimal(str(profit)) / 100)
        return {"mode": "custom", "bid": Decimal(flow["bid_cents"]) / 100, "flow": flow, "direct": direct}
    flow = waterfall_from_margin(cents_of(direct))
    return {"mode": "cited", "bid": Decimal(flow["bid_cents"]) / 100, "flow": flow, "direct": direct, "label": nahb_markup()["label"]}


def _sub_qty(sqft, saved: dict) -> dict:
    saved_qty = dict(saved.get("sub_qty") or {})
    if saved.get("include_subs") is False or sqft in (None, ""):
        return saved_qty
    from app.costbook import sub_rates
    area = str(sqft)
    have = {name.lower() for name in saved_qty}
    for row in sub_rates():
        trade = row["trade"]
        if trade.lower() in have or row["status"] != "priced":
            continue
        if "$/sf" not in (row["unit"] or "").lower():
            continue
        if trade not in SUB_TRADES and trade.lower() not in {name.lower() for name in SUB_TRADES}:
            continue
        if trade.lower() in have:
            continue
        saved_qty[trade] = area
        have.add(trade.lower())
    return saved_qty


def _finish_qty(sqft, tier: str, saved: dict) -> dict:
    qty = dict(saved.get("finish_qty") or {})
    if sqft in (None, "") or qty:
        return qty
    # Floor area stands in for finish area. The line is flagged assumed.
    qty["Flooring"] = str(sqft)
    qty["Paint"] = str(sqft)
    if tier == "high":
        qty["Tile"] = str(sqft)
    return qty


def _roof_lines(plan_sf, pitch: str, tearoff: bool) -> list[dict]:
    """Shingles, underlayment, labor, and tear-off. Each keeps its own citation."""
    installed = roofing_estimate(plan_sf, pitch or "4/12", False)
    lines = [installed]
    area = D(plan_sf)
    under = find_row("roofing/roofing_materials.csv", "Synthetic underlayment")
    labor = find_row("roofing/roofing_installed_labor_tearoff.csv", "Roofer labor only")
    tear = find_row("roofing/roofing_installed_labor_tearoff.csv", "Tear-off one layer")
    squares = installed.get("quantity")
    if under and area is not None:
        price, how = unit_price(under, "typical")
        lines.append(make_line(
            category="roofing",
            item=under["item"],
            amount=(area * price) if price is not None else None,
            row=under,
            quantity=area,
            unit="$/sf",
            unit_price_value=price,
            how=how or "typical",
            status="priced" if price is not None else "needs_quote",
        ))
    if labor and squares is not None:
        price, how = unit_price(labor, "typical")
        lines.append(make_line(
            category="roofing",
            item=labor["item"],
            amount=(squares * price) if price is not None else None,
            row=labor,
            quantity=squares,
            unit="square",
            unit_price_value=price,
            how=how or "typical",
            assumption="Labor is separate from the installed-shingle range. Do not add both to a sub quote that already includes labor.",
        ))
    if tearoff and tear and squares is not None:
        price, how = unit_price(tear, "auto")
        lines.append(make_line(
            category="roofing",
            item=tear["item"],
            amount=(squares * price) if price is not None else None,
            row=tear,
            quantity=squares,
            unit="square",
            unit_price_value=price,
            how=how,
            status="priced" if price is not None else "needs_quote",
        ))
    return lines


def _folder_lines(rel: str, category: str, selected: set[str] | None) -> list[dict]:
    """One line per row. A blank price stays needs-a-quote. Selecting a range does not invent a midpoint."""
    lines = []
    for row in tables().get(rel, []):
        item = row.get("item") or ""
        if selected is not None and item not in selected and category not in selected:
            continue
        notes = (row.get("notes") or "")
        low, high, typical = D(row.get("low")), D(row.get("high")), D(row.get("typical"))
        missing = notes.lower().startswith("not found") or "needs a quote" in notes.lower()
        single = None
        if not missing and low is not None and high is not None and low == high:
            single = low
        elif not missing and typical is not None and low == high:
            single = typical
        elif not missing and typical is not None and low is None and high is None:
            single = typical
        status = "priced" if single is not None else "needs_quote"
        lines.append(make_line(
            category=category,
            item=item,
            amount=single,
            row=row,
            quantity=Decimal(1) if single is not None else None,
            unit=row.get("unit") or "",
            unit_price_value=single,
            how="single cited amount" if single is not None else "",
            status=status,
            allowance=status != "priced",
            assumption="" if status == "priced" else (notes or "No single cited amount. Not entered as zero."),
        ))
    return lines


def _condition_names(flags: list[str]) -> list[str]:
    wanted = []
    for flag in flags or []:
        key = flag.lower()
        if key in {"fire", "fire zone", "vhfhsz"}:
            wanted.append("fire")
        elif "liquef" in key:
            wanted.append("liquefaction")
        elif "hill" in key:
            wanted.append("hillside")
        elif "flood" in key:
            wanted.append("flood")
    return wanted


def _demo_lines() -> list[dict]:
    return _folder_lines("demolition_hazmat/demolition_hazmat.csv", "demolition_hazmat", None)


def insurance_lines(user: dict | None, direct: Decimal) -> list[dict]:
    """WC stays inside the crew rate unless a policy rate is typed. GL is blank until typed."""
    saved = {}
    raw = (user or {}).get("insurance_json") or "{}"
    if isinstance(raw, str):
        try:
            saved = json.loads(raw or "{}")
        except json.JSONDecodeError:
            saved = {}
    elif isinstance(raw, dict):
        saved = raw
    lines = []
    typed_wc = D(saved.get("wc_rate_per_100"))
    placeholder = cited_defaults()["wc_per_100"]
    lines.append(make_line(
        category="insurance",
        item="Workers' comp rate per $100 payroll",
        amount=None,
        row=None,
        status="needs_quote" if typed_wc is None else "priced",
        allowance=typed_wc is None,
        assumption=(
            cited_defaults()["wc_label"]
            if typed_wc is None
            else f"Your policy rate ${typed_wc} per $100. It replaces the placeholder on labor you mark up with it."
        ),
        unit_price_value=typed_wc if typed_wc is not None else placeholder,
        how="your policy" if typed_wc is not None else "placeholder, not your policy",
    ))
    # The placeholder is not a dollar add. Only a typed rate produces dollars, and only with payroll.
    if typed_wc is not None and D(saved.get("payroll")) is not None:
        lines[-1]["amount"] = D(saved.get("payroll")) * typed_wc / Decimal(100)
        lines[-1]["in_total"] = True
        lines[-1]["allowance"] = False
    gl = D(saved.get("gl_on_job"))
    lines.append(make_line(
        category="insurance",
        item="General liability on this job",
        amount=gl,
        row=None,
        status="priced" if gl is not None else "needs_quote",
        allowance=gl is None,
        how="your policy" if gl is not None else "",
        assumption=cited_defaults()["gl_label"] if gl is None else "Entered from the policy.",
    ))
    risk = find_row("insurance_bonding/insurance_bonding.csv", "Builder risk")
    if risk is not None and direct is not None:
        low, high = D(risk.get("low")), D(risk.get("high"))
        if low is not None and high is not None:
            rate = (low + high) / 2
            lines.append(make_line(
                category="insurance",
                item=risk["item"],
                amount=direct * rate / Decimal(100),
                row=risk,
                quantity=direct,
                unit=risk.get("unit") or "",
                unit_price_value=rate,
                how=f"midpoint of {low}% to {high}%",
                assumption="Percent of this estimate's direct cost. Replace it when the policy is in.",
            ))
    bond = find_row("insurance_bonding/insurance_bonding.csv", "Contract (performance")
    if bond is not None:
        lines.append(make_line(
            category="insurance",
            item=bond["item"],
            amount=None,
            row=bond,
            status="needs_quote",
            allowance=True,
            assumption=(bond.get("notes") or "Only when the contract requires a bond.") + " Not entered as zero.",
        ))
    return lines


def estimate_job(spec: dict, user: dict | None = None) -> dict:
    """Full job sheet. `spec['base_direct']` is takeoff or the v4 starting direct."""
    sqft = spec.get("sqft")
    tier = spec.get("finish") or "mid"
    flags = list(spec.get("conditions") or [])
    if spec.get("demolition"):
        flags.append("demolition")
    extra = []
    extra.extend(_folder_lines(
        "energy_compliance/energy_compliance.csv",
        "energy_compliance",
        {"ECC (HERS) HVAC verification, 1 central system"} if spec.get("include_energy", True) else set(),
    ))
    # The rest of energy, sprinklers, design, and survey stay visible as allowances.
    if spec.get("list_allowances", True):
        for rel, category in (
            ("fire_sprinklers/fire_sprinklers.csv", "fire_sprinklers"),
            ("design_engineering/design_engineering_fees.csv", "design_engineering"),
            ("survey_soils/survey_soils_fees.csv", "survey_soils"),
            ("escalation/escalation.csv", "escalation"),
        ):
            for line in _folder_lines(rel, category, None):
                # A flat cited fee in these folders is not auto-added. The job shows it as an allowance
                # until someone picks it, except the one HERS visit above.
                if line["item"].startswith("ECC (HERS)"):
                    continue
                line["amount"] = None
                line["in_total"] = False
                line["status"] = "needs_quote"
                line["allowance"] = True
                if not line["assumption"]:
                    note = "Cited range or rule. No single job amount is applied."
                    line["assumption"] = note
                extra.append(line)
    if spec.get("demolition"):
        for line in _demo_lines():
            if line["status"] != "priced":
                line["in_total"] = False
            extra.append(line)
    roof_sf = spec.get("roof_plan_sf")
    if spec.get("include_roof") and roof_sf in (None, ""):
        roof_sf = sqft
    built = build_sheet({
        **spec,
        "finish": tier,
        "finish_qty": _finish_qty(sqft, tier, spec) if spec.get("include_finish", True) else spec.get("finish_qty") or {},
        "sub_qty": _sub_qty(sqft, spec) if spec.get("include_subs", True) else spec.get("sub_qty") or {},
        "estimate_missing": spec.get("estimate_missing", True) if spec.get("site") is None else False,
        "site": spec.get("site"),
        "conditions": _condition_names(flags),
        "fire_level": spec.get("fire_level") or "",
        "extra_lines": extra,
        "roof_plan_sf": "" if spec.get("include_roof") else spec.get("roof_plan_sf") or "",
        "markup_mode": markup_mode(user) if user is not None else spec.get("markup_mode") or "cited",
        "overhead": (user or {}).get("overhead", spec.get("overhead")),
        "contingency": (user or {}).get("contingency", spec.get("contingency")),
        "profit": (user or {}).get("profit", spec.get("profit")),
        "mobilization": spec.get("mobilization", True),
    })
    if spec.get("include_roof") and roof_sf not in (None, ""):
        roof_lines = _roof_lines(roof_sf, spec.get("roof_pitch") or "4/12", spec.get("roof_tearoff", True))
        # Rebuild so mobilization and markup see the roof dollars.
        built = build_sheet({
            **spec,
            "finish": tier,
            "finish_qty": _finish_qty(sqft, tier, spec) if spec.get("include_finish", True) else {},
            "sub_qty": _sub_qty(sqft, spec) if spec.get("include_subs", True) else {},
            "estimate_missing": spec.get("estimate_missing", True) if spec.get("site") is None else False,
            "site": spec.get("site"),
            "conditions": _condition_names(flags),
            "fire_level": spec.get("fire_level") or "",
            "extra_lines": extra + roof_lines,
            "roof_plan_sf": "",
            "markup_mode": markup_mode(user) if user is not None else spec.get("markup_mode") or "cited",
            "overhead": (user or {}).get("overhead", spec.get("overhead")),
            "contingency": (user or {}).get("contingency", spec.get("contingency")),
            "profit": (user or {}).get("profit", spec.get("profit")),
            "mobilization": spec.get("mobilization", True),
        })
    direct = built["direct"] or Decimal(0)
    for line in insurance_lines(user, direct):
        built["lines"].append(line)
        if line.get("in_total") and line.get("amount") is not None:
            direct += line["amount"]
    priced = apply_markup(direct, user if user is not None else {"markup_mode": spec.get("markup_mode") or "cited", **{k: spec.get(k) for k in ("overhead", "contingency", "profit")}})
    built["direct"] = direct
    built["bid"] = priced["bid"]
    built["flow"] = priced["flow"]
    built["markup_mode"] = priced["mode"]
    built["adders"] = direct - (D(spec.get("base_direct")) or Decimal(0))
    return built


def sample_job_waterfall() -> list[dict]:
    """The two Phoenix jobs through the same function the job page uses.

    Sub rates and a second roof are not added on top of the v4 direct. That direct
    already used mid sub rates. Finish area, the HERS visit, and builder's risk are
    extra and labeled.
    """
    out = []
    for job in load_baselines():
        sheet = estimate_job({
            "project_type": job["project_type"],
            "sqft": job["sf"],
            "site": job["site"],
            "base_direct": job["v4_direct"],
            "labor_base": job["labor_base"],
            "old_burden": "0.261",
            "workdays": job["workdays"],
            "equipment_days": job["equipment_days"],
            "equipment_source": "median",
            "show_lumber": True,
            "mobilization": True,
            "finish": "mid",
            "include_subs": False,
            "include_roof": False,
            "include_finish": True,
            "include_energy": True,
            "estimate_missing": False,
            "list_allowances": True,
        }, {"markup_mode": "cited"})
        sf = D(job["sf"])
        before = D(job["v4_bid"])
        after = sheet["bid"]
        cited, allowances = [], []
        for line in sheet["lines"]:
            row = {"item": line["item"], "amount": money_qty(line.get("amount")) if line.get("amount") is not None else "", "status": line["status"], "assumed": line.get("assumed")}
            if line.get("allowance") or line["status"] != "priced":
                allowances.append(row)
            elif line.get("in_total"):
                cited.append(row)
        out.append({
            "name": job["name"],
            "sf": sf,
            "before": before,
            "before_psf": before / sf,
            "after": after,
            "after_psf": after / sf if after is not None else None,
            "actual_psf": D(job["actual_bid"]) / sf,
            "cited": cited,
            "allowances": allowances,
            "sheet": sheet,
        })
    return out


def present_job(sheet: dict) -> dict:
    shown = present_sheet(sheet)
    shown["flow"] = sheet.get("flow")
    shown["markup_mode"] = sheet.get("markup_mode")
    return shown
