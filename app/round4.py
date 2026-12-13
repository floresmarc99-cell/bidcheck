"""Round-4 cited rates. A blank cell stays blank. 5645 and 5651 are not California class codes."""

from __future__ import annotations

import csv
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from app.costbook import D, citation, make_line

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "r2"

# Residential default is the low-wage class. High-wage codes are the pair, not the default.
TRADE_CLASS = {
    "framing": "5403",
    "carpenter": "5403",
    "laborer": "5403",
    "electrical": "5190",
    "electrician": "5190",
    "plumbing": "5183",
    "plumber": "5183",
    "hvac": "5538",
    "roofing": "5552",
    "roofer": "5552",
    "painting": "5474",
    "painter": "5474",
    "drywall": "5446",
    "concrete": "5201",
    "excavation": "6220",
    "grading": "6220",
    "stucco": "5484",
    "plaster": "5484",
}


def _rows(rel: str) -> list[dict]:
    path = DATA / rel
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def wc_table() -> list[dict]:
    detail = {row["class_code"]: row for row in _rows("wc_rates/wc_rates_detail.csv")}
    out = []
    for row in _rows("wc_rates/wc_rates.csv"):
        extra = detail.get(row["class_code"], {})
        pure = D(row.get("pure_premium_per_100"))
        charged = D(extra.get("est_charged_midpoint_after_avg_credits"))
        low, high = D(row.get("est_rate_low")), D(row.get("est_rate_high"))
        notes = extra.get("notes") or ""
        not_ca = row["class_code"] in {"5645", "5651"} or "not a wcirb" in notes.lower() or "not in the wcirb" in notes.lower()
        out.append({
            "class_code": row["class_code"],
            "description": row.get("description") or extra.get("description") or "",
            "pure_premium": pure,
            "charged_mid": None if not_ca else charged,
            "manual_low": None if not_ca else low,
            "manual_high": None if not_ca else high,
            "not_ca": not_ca,
            "citation": citation(row),
            "notes": notes,
        })
    return out


def wc_for_code(class_code: str) -> dict | None:
    for row in wc_table():
        if row["class_code"] == str(class_code):
            return row
    return None


def wc_for_trade(trade: str) -> dict | None:
    code = TRADE_CLASS.get((trade or "").strip().lower())
    if not code:
        return None
    return wc_for_code(code)


def wc_cost(payroll, trade: str = "framing", rate=None, experience_mod=None, already_in_burden: bool = False, class_code: str | None = None) -> dict:
    """Charged midpoint for the trade. Dollars need a payroll figure.

    The carpenter and laborer burden already contains the pure premium times 1.01.
    When that burden is on the job, the dollars are only the step-up to the charged midpoint
    (or to a typed policy rate). 5645 and 5651 have no California rate, so the amount stays blank.
    """
    pay = D(payroll)
    found = wc_for_code(class_code) if class_code else (wc_for_trade(trade) or wc_for_code("5403"))
    if found is None or found["not_ca"] or found["charged_mid"] is None:
        return make_line(
            category="insurance",
            item=f"Workers' comp {found['class_code'] if found else ''}".strip(),
            amount=None,
            row=None,
            status="needs_quote",
            allowance=True,
            assumption="5645 and 5651 are not California class codes. California carpentry is 5403 or 5432. Not entered as zero.",
        )
    used = D(rate) if rate not in (None, "") else found["charged_mid"]
    mod = D(experience_mod) if experience_mod not in (None, "") else None
    factor = mod if mod is not None else Decimal(1)
    embedded = (found["pure_premium"] * Decimal("1.01")) if found["pure_premium"] is not None else None
    charge = used * factor if used is not None else None
    amount = None
    if pay is not None and charge is not None:
        if already_in_burden and embedded is not None:
            amount = pay * (charge - embedded) / Decimal(100)
        else:
            amount = pay * charge / Decimal(100)
    how = "your policy rate" if rate not in (None, "") else "estimated charged midpoint"
    if mod is not None:
        how += f", experience mod {mod}"
    else:
        how += ", no experience mod entered"
    if already_in_burden and amount is not None:
        how += "; step-up above the pure premium already in the crew burden"
    return make_line(
        category="insurance",
        item=f"Workers' comp class {found['class_code']} ({trade or 'framing'})",
        amount=amount,
        row=None,
        quantity=pay,
        unit="$ per $100 payroll",
        unit_price_value=used,
        how=how,
        status="priced" if amount is not None else "needs_quote",
        allowance=amount is None,
        assumption=(
            f"Pure premium ${found['pure_premium']} per $100. Filed manual about "
            f"${found['manual_low']}–${found['manual_high']}. Default is the estimated charged midpoint "
            f"${found['charged_mid']}, not the company policy. 5645 and 5651 are not California codes."
        ),
    )


def gl_default_rate_per_1000() -> dict:
    """Midpoint of the derived $9–$18 per $1,000 of revenue. Editable."""
    for row in _rows("gl_rates/gl_rates.csv"):
        if "per $1,000 revenue" in (row.get("item") or ""):
            low, high = D(row.get("low")), D(row.get("high"))
            mid = (low + high) / 2 if low is not None and high is not None else None
            annual = next((r for r in _rows("gl_rates/gl_rates.csv") if "California general contractors" in r["item"] and "average" in r["item"].lower()), None)
            return {
                "per_1000": mid,
                "low": low,
                "high": high,
                "annual": D(annual["typical"]) if annual else None,
                "citation": citation(row),
                "annual_citation": citation(annual) if annual else {},
                "note": "Derived from published premiums, not a filed GL rate. The other cited default is the California GC average annual premium.",
            }
    return {"per_1000": None, "low": None, "high": None, "annual": None, "citation": {}, "note": "NOT FOUND"}


def gl_amount(direct, override=None) -> dict:
    """Override is a job dollar amount. Blank uses the cited per-$1,000 midpoint."""
    info = gl_default_rate_per_1000()
    typed = D(override)
    base = D(direct) or Decimal(0)
    if typed is not None:
        return make_line(
            category="insurance",
            item="General liability on this job",
            amount=typed,
            row=None,
            how="your premium",
            assumption="Entered amount replaces the cited default.",
        )
    if info["per_1000"] is None or base <= 0:
        return make_line(
            category="insurance",
            item="General liability on this job",
            amount=None,
            row=None,
            status="needs_quote",
            allowance=True,
            assumption=info["note"],
        )
    amount = base * info["per_1000"] / Decimal(1000)
    annual = info["annual"]
    return make_line(
        category="insurance",
        item="General liability on this job",
        amount=amount,
        row={"item": "GL rate base", **{k: info["citation"].get(k, "") for k in ("publisher", "source_url", "source", "quote", "data_date", "accessed")}},
        quantity=base,
        unit="$ per $1,000 direct",
        unit_price_value=info["per_1000"],
        how=f"midpoint of ${info['low']}–${info['high']} per $1,000",
        assumption=(
            f"{info['note']} California GC average annual premium "
            f"${annual} is the other cited default; type a job amount to use that or the policy instead."
        ),
    )


def school_v3(district: str) -> dict | None:
    needle = (district or "").lower().replace(" usd", "").strip()
    if not needle:
        return None
    for row in _rows("school_fees/school_fees_v3.csv"):
        item = row["item"].lower()
        if needle in item and "not found" not in (row.get("notes") or "").lower()[:12]:
            if D(row.get("typical")) is None and "not found" in (row.get("notes") or "").lower():
                return row
            if D(row.get("typical")) is not None and "exemption" not in item and "state maximum" not in item and "planning value" not in item:
                return row
            if "not found" in (row.get("notes") or "").lower() and needle in item:
                return row
    # explicit not-found districts
    for row in _rows("school_fees/school_fees_v3.csv"):
        if needle in row["item"].lower():
            return row
    return None


def _browser_rows(city: str) -> list[dict]:
    out = []
    for row in _rows("city_permits/city_permit_fees_browser.csv"):
        if (row.get("city") or "").strip().lower() != city:
            continue
        copied = dict(row)
        copied["item"] = f"{row['city']} {row['fee_item']}"
        copied["accessed"] = row.get("access_date") or ""
        copied["source_name"] = f"{row['city']} master fee schedule"
        copied["notes"] = row.get("notes") or ""
        out.append(copied)
    return out


def _browser_fee(row: dict) -> Decimal | None:
    return D(row.get("base_fee"))


_CUDAHY_STALE = (
    "FY2015-16 master fee schedule, possibly stale. No newer schedule was found online. "
    "Res. 99-34's 10% County reduction is ambiguous, so the printed table amount is used and the 10% is not applied. "
    "The table is an LA County lookup in $1,000 steps, not a base-plus-per-thousand formula. "
    "Only the $75,000 and $200,000 standard-column rows were extracted. Other valuations are not interpolated."
)


def city_permit_browser(city: str, valuation=None, sqft=None, project_type: str = "addition") -> list[dict] | None:
    """Browser-checked schedules. A blank cell stays blank."""
    name = (city or "").lower()
    if "bell gardens" in name and "school" not in name and "usd" not in name:
        return _bell_gardens_permit()
    if "cudahy" in name:
        return _cudahy_permit(valuation)
    if "south gate" in name:
        return _south_gate_printed()
    return None


def _bell_gardens_permit() -> list[dict]:
    rows = _browser_rows("bell gardens")
    cite = rows[0] if rows else {}
    return [make_line(
        category="city_permits",
        item="Bell Gardens building permit",
        amount=None,
        row=cite,
        status="needs_quote",
        allowance=True,
        assumption="No fee schedule is online. Call 562-806-7740. Not entered as zero.",
    )]


def _cudahy_match(rows: list[dict], fragment: str, valuation: Decimal | None) -> dict | None:
    for row in rows:
        if fragment not in (row.get("fee_item") or "").lower():
            continue
        low, high = D(row.get("valuation_low")), D(row.get("valuation_high"))
        if valuation is None or low is None:
            continue
        if low == valuation and (high is None or high == valuation):
            return row
    return None


def _cudahy_permit(valuation) -> list[dict]:
    rows = _browser_rows("cudahy")
    amount = D(valuation)
    permit_row = _cudahy_match(rows, "building permit fee", amount)
    plan_row = _cudahy_match(rows, "plan check fee", amount)
    smip_row = _cudahy_match(rows, "smip fee", amount)
    green_row = _cudahy_match(rows, "green fee", amount)
    issuance = next((row for row in rows if "issuance" in (row.get("fee_item") or "").lower()), {})
    permit_fee = _browser_fee(permit_row) if permit_row else None
    lines = [make_line(
        category="city_permits",
        item="Cudahy building permit, standard column",
        amount=permit_fee,
        row=permit_row or (rows[-1] if rows else {}),
        quantity=amount,
        unit="valuation",
        unit_price_value=permit_fee,
        how="table lookup" if permit_fee is not None else "",
        status="priced" if permit_fee is not None else "needs_quote",
        allowance=True,
        assumption=_CUDAHY_STALE + " Plan check, issuance, SMIP, and the green fee are separate lines. Disabled-access and energy columns are not used.",
    )]
    plan_fee = _browser_fee(plan_row) if plan_row else None
    lines.append(make_line(
        category="city_permits",
        item="Cudahy plan check, standard column",
        amount=plan_fee,
        row=plan_row or {},
        status="priced" if plan_fee is not None else "needs_quote",
        allowance=True,
        assumption="Separate column from the permit fee. " + _CUDAHY_STALE,
    ))
    issue_fee = _browser_fee(issuance)
    lines.append(make_line(
        category="city_permits",
        item="Cudahy permit issuance",
        amount=issue_fee,
        row=issuance,
        unit_price_value=issue_fee,
        how="per permit",
        allowance=True,
        assumption="Flat issuance fee, not included in the valuation table. " + _CUDAHY_STALE,
    ))
    smip_fee = _browser_fee(smip_row) if smip_row else None
    lines.append(make_line(
        category="city_permits",
        item="Cudahy SMIP, residential",
        amount=smip_fee,
        row=smip_row or {},
        status="priced" if smip_fee is not None else "needs_quote",
        allowance=True,
        assumption="Residential occupancy column. Other occupancies are a higher printed amount and are not used. " + _CUDAHY_STALE,
    ))
    green_fee = _browser_fee(green_row) if green_row else None
    lines.append(make_line(
        category="city_permits",
        item="Cudahy green fee",
        amount=green_fee,
        row=green_row or {},
        status="priced" if green_fee is not None else "needs_quote",
        allowance=True,
        assumption="GREEN FEES column at this valuation. " + _CUDAHY_STALE,
    ))
    return lines


def _south_gate_printed() -> list[dict]:
    rows = _browser_rows("south gate")
    building = next((row for row in rows if (row.get("fee_item") or "").startswith("BUILDING")), {})
    issuance = next((row for row in rows if (row.get("fee_item") or "") == "building permit issuance"), {})
    plan = next((row for row in rows if (row.get("fee_item") or "") == "plan check - building"), {})
    mep = next((row for row in rows if "electrical/mechanical/plumbing" in (row.get("fee_item") or "")), {})
    green = next((row for row in rows if (row.get("fee_item") or "") == "green building verification"), {})
    issue_fee = _browser_fee(issuance)
    return [
        make_line(
            category="city_permits",
            item="South Gate building permit by valuation",
            amount=None,
            row=building or _south_gate_blank(),
            status="needs_quote",
            allowance=True,
            assumption="Valuation brackets are blank. Call the city. The printed BUILDING / S.F. VALUATION figure is not interpreted and is not used as the permit. Not entered as zero.",
        ),
        make_line(
            category="city_permits",
            item="South Gate building permit issuance",
            amount=issue_fee,
            row=issuance,
            unit_price_value=issue_fee,
            how="printed issuance fee",
            allowance=True,
            assumption="Printed issuance fee. It is not the building permit. The valuation brackets stay blank.",
        ),
        make_line(
            category="city_permits",
            item="South Gate plan check minimum",
            amount=Decimal("50"),
            row=plan,
            unit_price_value=Decimal("50"),
            how="printed minimum",
            allowance=True,
            assumption="The percentage cell is blank. This is the printed $50 minimum only, not the full plan check. Energy plan check shows the same $50 minimum and is not added again.",
        ),
        make_line(
            category="city_permits",
            item="South Gate MEP plan check",
            amount=None,
            row=mep,
            unit="$ per hour",
            unit_price_value=_browser_fee(mep),
            status="needs_quote",
            allowance=True,
            assumption="Printed rate $161 per hour. Hours are not known, so no job total is entered. The mobile-home rate of $290 per hour is not used.",
        ),
        make_line(
            category="city_permits",
            item="South Gate green building verification",
            amount=None,
            row=green,
            status="needs_quote",
            allowance=True,
            assumption="Printed as 10% of plan check and permit. Those bases are blank, so the 10% is not applied to the issuance fee or the $50 minimum. Not entered as zero.",
        ),
    ]


def city_permit_v3(city: str, valuation=None, sqft=None, project_type: str = "addition") -> dict | None:
    name = (city or "").lower()
    if "downey" in name:
        return _downey_permit(valuation)
    if "whittier" in name and "union" not in name and "school" not in name:
        return _flat_bracket("Whittier", valuation)
    if "bellflower" in name and "school" not in name and "usd" not in name:
        return _bellflower_permit(sqft, project_type)
    return None


def _south_gate_blank() -> dict:
    for row in _rows("city_permits/city_permit_fees_v3.csv"):
        if row["item"].startswith("South Gate building permit fee by valuation"):
            return row
    return {}


def _downey_permit(valuation) -> dict:
    amount = D(valuation)
    rows = [row for row in _rows("city_permits/city_permit_fees_v3.csv") if row["item"].startswith("Downey building permit bracket")]
    cite = rows[-1] if rows else {}
    if amount is None:
        return make_line(
            category="city_permits",
            item="Downey building permit",
            amount=None,
            row=cite,
            status="needs_quote",
            allowance=True,
            assumption="Third-party transcription of the city schedule, not the official PDF. Enter a valuation. Not entered as zero.",
        )
    for row in rows:
        nums = [D(part.replace(",", "")) for part in re.findall(r"\$?([0-9,]+\.?\d*)", row["item"]) if D(part.replace(",", "")) is not None]
        # item contains the dollar bounds
        bounds = [value for value in (D(b.replace(",", "")) for b in re.findall(r"([0-9][0-9,]*)", row["item"])) if value is not None]
        if len(bounds) >= 2 and bounds[0] <= amount <= bounds[1]:
            return _apply_first_plus(row, amount, "Downey building permit")
        if "over" in row["item"].lower() and bounds and amount > bounds[-1]:
            return _apply_first_plus(row, amount, "Downey building permit")
    return make_line(
        category="city_permits",
        item="Downey building permit",
        amount=None,
        row=cite,
        status="needs_quote",
        allowance=True,
        assumption="Third-party transcription. No bracket matched this valuation.",
    )


def _apply_first_plus(row: dict, valuation: Decimal, title: str) -> dict:
    detail = row.get("detail") or ""
    match = re.search(
        r"\$([0-9,]+\.?\d*)\s+for first\s+\$([0-9,]+)\s+\+\s+\$([0-9.]+)\s+per additional\s+\$([0-9,]+)",
        detail,
        re.I,
    )
    label = "Third-party transcription (buildingpermitcost.com), not an official city calculation."
    if not match:
        flat = D(row.get("typical")) or D(row.get("low"))
        return make_line(
            category="city_permits",
            item=title,
            amount=flat,
            row=row,
            quantity=valuation,
            how="flat amount transcribed for this bracket",
            status="priced" if flat is not None else "needs_quote",
            allowance=True,
            assumption=label + " Whittier-style brackets are one number per band, with no per-$1,000 step shown.",
        )
    base = D(match.group(1))
    first = D(match.group(2))
    rate = D(match.group(3))
    step = D(match.group(4))
    extra = valuation - first
    units = Decimal(0) if extra <= 0 else (extra / step).to_integral_value(rounding="ROUND_CEILING")
    # fraction thereof
    if extra > 0:
        units = (extra / step).to_integral_value(rounding="ROUND_CEILING")
    fee = base + rate * units
    return make_line(
        category="city_permits",
        item=title,
        amount=fee,
        row=row,
        quantity=valuation,
        unit="valuation",
        unit_price_value=fee,
        how=f"${base} for the first ${first} plus ${rate} per additional ${step}",
        allowance=True,
        assumption=label,
    )


def _flat_bracket(city: str, valuation) -> dict:
    amount = D(valuation)
    rows = [row for row in _rows("city_permits/city_permit_fees_v3.csv") if row["item"].startswith(f"{city} building permit")]
    cite = rows[0] if rows else {}
    if amount is None:
        return make_line(
            category="city_permits",
            item=f"{city} building permit",
            amount=None,
            row=cite,
            status="needs_quote",
            allowance=True,
            assumption="Third-party transcription. Brackets are one flat number, not a per-$1,000 formula. Enter a valuation.",
        )
    for row in rows:
        bounds = [value for value in (D(b.replace(",", "")) for b in re.findall(r"([0-9][0-9,]*)", row["item"])) if value is not None]
        if "over" in row["item"].lower() and bounds and amount > bounds[-1]:
            fee = D(row.get("typical")) or D(row.get("low"))
            return make_line(category="city_permits", item=f"{city} building permit", amount=fee, row=row, allowance=True, how="flat transcribed bracket", assumption="Third-party transcription. No per-$1,000 increment was shown.", status="priced" if fee is not None else "needs_quote")
        if len(bounds) >= 2 and bounds[0] <= amount <= bounds[1]:
            fee = D(row.get("typical")) or D(row.get("low")) or D(row.get("high"))
            return make_line(category="city_permits", item=f"{city} building permit", amount=fee, row=row, allowance=True, how="flat transcribed bracket", assumption="Third-party transcription. The bracket is one number, which looks coarse. Confirm before you rely on it.", status="priced" if fee is not None else "needs_quote")
    return make_line(category="city_permits", item=f"{city} building permit", amount=None, row=cite, status="needs_quote", allowance=True, assumption="Third-party transcription. No bracket matched.")


def _bellflower_permit(sqft, project_type: str) -> dict:
    area = D(sqft)
    kind = "ADDITION"
    if project_type in {"new", "new_build", "duplex"}:
        kind = "NEW"
    elif project_type == "remodel":
        kind = "REMODEL"
    rows = [row for row in _rows("city_permits/city_permit_fees_v3.csv") if f"Bellflower building permit, {kind}" in row["item"]]
    cite = rows[0] if rows else {}
    if area is None:
        return make_line(category="city_permits", item="Bellflower building permit", amount=None, row=cite, status="needs_quote", allowance=True, assumption="Third-party transcription. Enter square footage. The full plan-check table was not published.")
    for row in rows:
        if "over" in row["item"].lower():
            threshold = D(re.findall(r"([0-9,]+)", row["item"])[-1].replace(",", ""))
            if area > threshold:
                fee = D(row.get("typical")) or D(row.get("low"))
                return make_line(category="city_permits", item="Bellflower building permit", amount=fee, row=row, allowance=True, how="third-party sf band", assumption="Third-party transcription. Plan-check table was not shown, so it is not included.", status="priced" if fee is not None else "needs_quote")
            continue
        nums = [D(n.replace(",", "")) for n in re.findall(r"([0-9,]+\.?\d*)", row["item"])]
        if len(nums) >= 2 and nums[-2] <= area <= nums[-1]:
            fee = D(row.get("typical")) or D(row.get("low"))
            return make_line(category="city_permits", item="Bellflower building permit", amount=fee, row=row, allowance=True, how="third-party sf band", assumption="Third-party transcription (buildingpermitcost.com). Not the official resolution text.", status="priced" if fee is not None else "needs_quote")
    return make_line(category="city_permits", item="Bellflower building permit", amount=None, row=cite, status="needs_quote", allowance=True, assumption="Third-party transcription. No sf band matched.")


def sewer_water(city: str, project_type: str, district: str = "") -> list[dict]:
    """Per new unit on an ADU or duplex. An unknown district stays needs a quote."""
    kind = (project_type or "").lower()
    if kind not in {"adu", "duplex"}:
        return []
    units = 2 if kind == "duplex" else 1
    lines = []
    name = (city or "").lower()
    if "south gate" in name:
        row = next(r for r in _rows("water_sewer/water_sewer_hookup.csv") if "3/4" in r["item"] and "South Gate water" in r["item"])
        fee = D(row.get("typical"))
        lines.append(make_line(
            category="utility_fees",
            item="South Gate water impact fee, 3/4 in meter",
            amount=fee * units if fee is not None else None,
            row=row,
            quantity=Decimal(units),
            unit="per new unit",
            unit_price_value=fee,
            how=f"{units} new unit(s)",
        ))
    code = (district or "").strip()
    if kind == "adu":
        lines.append(make_line(
            category="utility_fees",
            item="LACSD connection fee, ADU",
            amount=None,
            row=next((r for r in _rows("water_sewer/water_sewer_hookup.csv") if r["item"].endswith("ADU")), None),
            status="needs_quote",
            allowance=True,
            assumption="No ADU-specific LACSD rate was published. Not entered as zero.",
        ))
    elif code:
        want = "multi-unit" if kind == "duplex" else "single-family"
        match = None
        for row in _rows("water_sewer/water_sewer_hookup.csv"):
            if f"No. {code}" in row["item"] and want in row["item"].lower() and "LACSD" in row["item"]:
                match = row
                break
        if match is None:
            lines.append(make_line(category="utility_fees", item=f"LACSD district {code}", amount=None, row=None, status="needs_quote", allowance=True, assumption="That district is not in the table. Not entered as zero."))
        else:
            fee = D(match.get("typical"))
            multiplier = Decimal(2) if kind == "duplex" else Decimal(1)
            lines.append(make_line(
                category="utility_fees",
                item=match["item"],
                amount=fee * multiplier if fee is not None else None,
                row=match,
                quantity=multiplier,
                unit_price_value=fee,
                how="2 x the multi-unit rate, derived in the source note" if kind == "duplex" else "one single-family connection",
                assumption="A city can sit in more than one district. This uses the district you selected.",
            ))
    else:
        lines.append(make_line(
            category="utility_fees",
            item="LACSD connection fee",
            amount=None,
            row=None,
            status="needs_quote",
            allowance=True,
            assumption="A city can fall in more than one sanitation district. Pick the district. The published single-family fees run $1,781–$1,813. Not entered as zero.",
        ))
    if not name:
        return lines
    if "south gate" not in name and not code and not any("NOT FOUND" in (line.get("assumption") or "") or line["status"] == "needs_quote" for line in lines):
        return lines
    return lines


def allowance_table() -> list[dict]:
    out = []
    for row in _rows("allowance_defaults/allowance_defaults.csv"):
        notes = row.get("notes") or ""
        out.append({
            "item": row["item"],
            "low": D(row.get("low")),
            "mid": D(row.get("mid")),
            "high": D(row.get("high")),
            "unit": row.get("unit") or "",
            "not_la": any(token in notes.lower() for token in ("not found", "not california", "maryland", "bay area", "not la")),
            "percent": (row.get("unit") or "").strip().startswith("%"),
            "citation": citation(row),
            "notes": notes,
        })
    return out


def apply_allowance_defaults(lines: list[dict], project_type: str, flags: list[str], sqft=None, gates: dict | None = None) -> Decimal:
    """Fill blank lines with the mid default. Returns the dollars added.

    One architect fee matches the project type. Liquefaction, flood, and hillside are filled only when that flag is on.
    Liquefaction and flood stay marked when the source is not LA-specific. Percent rows stay blank.
    A soils line that is already priced is left alone.
    """
    table = {row["item"]: row for row in allowance_table()}
    added = Decimal(0)
    kind = (project_type or "addition").lower()
    architect_row = {
        "adu": "Architect plans: ADU",
        "remodel": "Architect plans: interior remodel",
        "new_build": "Architect plans: custom home",
        "duplex": "Architect plans: custom home",
    }.get(kind, "Architect plans: room addition")
    architect_token = {
        "adu": "adu",
        "remodel": "interior",
        "new_build": "custom",
        "duplex": "custom",
    }.get(kind, "room addition")
    flags_l = {flag.lower() for flag in flags or []}
    gates = gates or {}
    drawn = bool(gates.get("plans_already_drawn"))

    def fill(line: dict, row: dict, extra: str = "", amount: Decimal | None = None) -> None:
        nonlocal added
        if row["mid"] is None or row["percent"]:
            return
        dollars = amount if amount is not None else row["mid"]
        line["amount"] = dollars
        line["unit_price"] = row["mid"]
        line["status"] = "priced"
        line["allowance"] = True
        line["in_total"] = True
        weak = " Not LA-specific." if row["not_la"] else ""
        line["assumption"] = (
            f"Allowance default mid ${row['mid']} (low ${row['low']}, high ${row['high']}). "
            f"Change it on the job.{weak} {extra}{row['notes']}"
        )
        added += dollars

    for line in lines:
        if line.get("amount") is not None:
            continue
        name = (line.get("item") or "").lower()
        if name.startswith("sprinkler system cost") and "small adu" in name:
            if gates.get("sprinklers") != "on":
                if gates.get("sprinklers") == "confirm":
                    line["assumption"] = "Plans are ambiguous on sprinklers. Confirm before pricing. Not entered as zero. " + (line.get("assumption") or "")
                continue
            row = table.get("Fire sprinklers, NFPA 13D, small ADU 400-800 sf")
            if row and kind in {"adu", "duplex", "addition"}:
                fill(line, row, "On because the plans show sprinklers. ")
            continue
        if name.startswith("architect") and architect_token in name:
            if drawn:
                line["amount"] = Decimal(0)
                line["status"] = "priced"
                line["allowance"] = True
                line["in_total"] = True
                line["assumption"] = "Plans already drawn. Design cost is already incurred, so this allowance is $0. Turn the toggle off to price a new design."
                continue
            if gates.get("architect") != "on":
                continue
            row = table.get(architect_row)
            if row:
                fill(line, row)
            continue
        if name.startswith("structural engineer - per project"):
            if gates.get("structural") != "on":
                if gates.get("structural") == "confirm":
                    line["assumption"] = "Plans mention calcs but do not show an engineer stamp or S-sheet. Confirm. Not priced. " + (line.get("assumption") or "")
                continue
            row = table.get("Structural engineering per project")
            if row:
                fill(line, row)
            continue
        if "liquefaction" in name and "liquefaction" in flags_l:
            row = table.get("Liquefaction mitigation (foundation)")
            if row:
                fill(line, row)
            continue
        if "flood" in name and "flood" in flags_l:
            row = table.get("Flood: elevate typical single-family, total job")
            if row:
                fill(line, row)
            continue
        if "hillside" in name and "hillside" in flags_l:
            row = table.get("Hillside premium (custom home)")
            area = D(sqft)
            if row and row["mid"] is not None and area is not None:
                fill(line, row, "Derived per square foot, applied only because hillside is checked. ", row["mid"] * area)
    return added


def allowance_for(name: str) -> dict | None:
    needle = (name or "").lower()
    for row in allowance_table():
        if row["item"].lower() in needle or needle in row["item"].lower():
            return row
    # a few loose matches
    keys = (
        ("sprinkler", "Fire sprinklers, NFPA 13D"),
        ("architect", None),
        ("structural", "Structural engineering"),
        ("geotech", "Geotechnical"),
        ("soils report", "Geotechnical"),
        ("liquefaction", "Liquefaction"),
        ("flood", "Flood: raise"),
        ("hillside", "Hillside premium"),
    )
    for token, item in keys:
        if token in needle:
            if item is None:
                return None
            for row in allowance_table():
                if row["item"].startswith(item):
                    return row
    return None
