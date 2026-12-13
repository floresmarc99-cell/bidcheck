"""Estimate versus final cost. Percents are arithmetic on entered numbers."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP

from app.docread import parse_amount
from app.estimate import enrich
from app.money import money
from app.pricing import load_catalog
from app.trades import SKIP_ESTIMATE, canon, trade_label

MONEY_FIELDS = ("materials_cents", "labor_cents", "subs_cents", "fees_cents", "other_cents")
FORM_MONEY = {
    "materials": "materials_cents",
    "labor": "labor_cents",
    "subs": "subs_cents",
    "fees": "fees_cents",
    "other": "other_cents",
}
MIN_FACTOR_JOBS = 3


def median_decimal(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    count = len(ordered)
    mid = count // 2
    if count % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / Decimal(2)


def _q(value: Decimal, places: str) -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def cost_total(entry: dict | None) -> int | None:
    if not entry:
        return None
    numbers = [entry.get(key) for key in MONEY_FIELDS]
    if all(value is None for value in numbers):
        return None
    return sum(int(value or 0) for value in numbers)


def _entry_template():
    return {key: None for key in MONEY_FIELDS} | {"labor_hours": None}


def _optional_int(value) -> int | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    return None


def normalize_saved(raw) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    mode = raw.get("mode") if raw.get("mode") in ("total", "by_trade") else ""
    trades = {}
    for name, entry in (raw.get("trades") or {}).items():
        key = canon(str(name))
        cleaned = _clean_entry(entry)
        if key and cleaned:
            trades[key] = cleaned
    total = _clean_entry(raw.get("total")) if mode == "total" else None
    return {
        "mode": mode,
        "complete": bool(raw.get("complete")),
        "contract_cents": _optional_int(raw.get("contract_cents")),
        "total": total,
        "trades": trades,
    }


def _clean_entry(entry) -> dict | None:
    if not isinstance(entry, dict):
        return None
    cleaned = _entry_template()
    any_money = False
    for key in MONEY_FIELDS:
        value = entry.get(key)
        if value is None or value == "":
            continue
        cleaned[key] = int(value)
        any_money = True
    hours = entry.get("labor_hours")
    if hours not in (None, ""):
        cleaned["labor_hours"] = float(hours)
    if not any_money and cleaned["labor_hours"] is None:
        return None
    for key in MONEY_FIELDS:
        if cleaned[key] is None:
            cleaned[key] = 0
    return cleaned


def parse_actuals_form(form) -> tuple[dict | None, str]:
    """Read the Actuals form. An empty trade is skipped. A non-number is rejected."""
    mode = str(form.get("mode") or "total")
    if mode not in ("total", "by_trade"):
        mode = "total"
    contract, ok = parse_amount(str(form.get("contract") or ""))
    if not ok:
        return None, "Enter the contract price as a number."
    total = None
    trades = {}
    if mode == "total":
        total, error = _read_entry(form, "")
        if error:
            return None, error
    else:
        listed = []
        for item in form.getlist("trades"):
            name = canon(str(item))
            if name and name not in listed:
                listed.append(name)
        for name in listed:
            entry, error = _read_entry(form, name)
            if error:
                return None, error
            if entry:
                trades[name] = entry
        extra = canon(str(form.get("add_trade") or ""))
        if extra and extra not in trades:
            entry, error = _read_entry(form, "__add")
            if error:
                return None, error
            if entry:
                trades[extra] = entry
    return {
        "mode": mode,
        "complete": str(form.get("complete") or "") == "1",
        "contract_cents": contract,
        "total": total,
        "trades": trades,
    }, ""


def _read_entry(form, suffix: str) -> tuple[dict | None, str]:
    def key(name: str) -> str:
        return name if not suffix else f"{name}:{suffix}"

    entry = _entry_template()
    any_value = False
    for form_name, field in FORM_MONEY.items():
        cents, ok = parse_amount(str(form.get(key(form_name)) or ""))
        if not ok:
            return None, "Enter costs as numbers. A blank field is skipped, not guessed."
        if cents is not None:
            entry[field] = cents
            any_value = True
    hours_raw = str(form.get(key("labor_hours")) or "").strip().replace(",", "")
    if hours_raw:
        try:
            hours = float(hours_raw)
        except ValueError:
            return None, "Enter labor hours as a number."
        if hours < 0:
            return None, "Labor hours cannot be negative."
        entry["labor_hours"] = hours
    if entry["labor_hours"] is not None and not any_value:
        return None, "Enter the labor cost with the hours."
    if not any_value:
        return None, ""
    for field in MONEY_FIELDS:
        if entry[field] is None:
            entry[field] = 0
    return entry, ""


def dollars_input(cents) -> str:
    if cents is None:
        return ""
    return f"{Decimal(int(cents)) / Decimal(100):.2f}"


def hours_input(value) -> str:
    if value is None:
        return ""
    text = f"{Decimal(str(value)).normalize():f}"
    return text


def estimate_by_trade(job, user: dict) -> dict[str, int | None]:
    """Bidcheck's own trade totals, before a sub quote or an invoice replaces them.

    A trade with an unpriced line stays missing. A missing price is not treated as zero.
    """
    result = json.loads(job["result_json"] or "{}")
    lines = list(result.get("lines") or [])
    kind = job["kind"]
    focus = canon(job["trade"] or "")
    if kind == "takeoff" and focus:
        lines = [line for line in lines if canon(line.get("trade") or "") == focus or (line.get("trade") or "") == (job["trade"] or "")]
    groups: dict[str, list] = {}
    for line in lines:
        trade = canon(line.get("trade") or line.get("code") or "")
        if not trade or trade in SKIP_ESTIMATE:
            continue
        groups.setdefault(trade, []).append(line)
    totals: dict[str, int | None] = {}
    measured = [line for line in lines if not line.get("lump") and line.get("amount_cents") is None]
    enriched = {}
    if measured and kind != "import":
        choices = json.loads(job["choices_json"] or "{}")
        production = json.loads(job["production_json"] or "{}")
        waste = json.loads(job["waste_json"] or "{}")
        labor_ex = set(json.loads(job["labor_excluded_json"] or "[]"))
        excluded = set(json.loads(job["excluded_json"] or "[]"))
        wage = ""
        if isinstance(user, dict):
            wage = user.get("wage_basis") or ""
        else:
            wage = user["wage_basis"] or ""
        for line in enrich(measured, load_catalog(), choices, production, waste, wage, labor_ex, excluded):
            enriched[line.get("code")] = line
    for trade, group in groups.items():
        missing = False
        total = 0
        counted = False
        for line in group:
            if line.get("kind") == "measurement":
                continue
            if line.get("lump") or (kind == "import" and line.get("amount_cents") is not None):
                total += int(line.get("amount_cents") or 0)
                counted = True
                continue
            hit = enriched.get(line.get("code"))
            if not hit or hit.get("excluded"):
                continue
            if hit.get("direct_cents") is None or hit.get("unpriced"):
                missing = True
                continue
            total += int(hit["direct_cents"])
            counted = True
        if missing or not counted:
            totals[trade] = None
        else:
            totals[trade] = total
    return totals


def _psf(cents, sqft) -> Decimal | None:
    if cents is None or not sqft:
        return None
    return _q(Decimal(int(cents)) / Decimal(100) / Decimal(str(sqft)), "0.01")


def _pct(numerator: int, denominator: int) -> Decimal | None:
    if not denominator:
        return None
    return _q(Decimal(numerator) / Decimal(denominator) * Decimal(100), "0.1")


def variance_row(trade: str, estimate, actual, sqft, factor: dict | None, apply_factor: bool) -> dict:
    var_cents = None if estimate is None or actual is None else actual - estimate
    var_pct = None if estimate in (None, 0) or actual is None else _pct(actual - estimate, estimate)
    calibrated = None
    label = ""
    if apply_factor and factor and estimate is not None:
        calibrated = int(_q(Decimal(estimate) * factor["factor"], "1"))
        label = factor["label"]
    return {
        "trade": trade,
        "label": "Job total" if trade == "_total" else trade_label(trade),
        "estimate_cents": estimate,
        "actual_cents": actual,
        "variance_cents": var_cents,
        "variance_pct": var_pct,
        "estimate_psf": _psf(estimate, sqft),
        "actual_psf": _psf(actual, sqft),
        "calibrated_cents": calibrated,
        "calibration_label": label,
        "estimate_text": money(estimate) if estimate is not None else "No estimate",
        "actual_text": money(actual) if actual is not None else "—",
        "variance_text": money(var_cents) if var_cents is not None else "—",
        "variance_pct_text": _pct_text(var_pct),
        "estimate_psf_text": _psf_text(_psf(estimate, sqft)),
        "actual_psf_text": _psf_text(_psf(actual, sqft)),
        "calibrated_text": money(calibrated) if calibrated is not None else "",
    }


def _pct_text(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:+.1f}%"


def _psf_text(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"${value:.2f}"


def calibration_factors(history: list[dict]) -> dict[str, dict]:
    """Median actual/estimate by trade. Absent until 3 completed per-trade jobs."""
    ratios: dict[str, list[Decimal]] = {}
    for entry in history:
        saved = entry["saved"]
        if saved.get("mode") != "by_trade":
            continue
        for trade, costs in (saved.get("trades") or {}).items():
            estimate = (entry.get("estimates") or {}).get(trade)
            actual = cost_total(costs)
            if estimate in (None, 0) or actual is None:
                continue
            ratios.setdefault(trade, []).append(Decimal(actual) / Decimal(estimate))
    factors = {}
    for trade, values in ratios.items():
        if len(values) < MIN_FACTOR_JOBS:
            continue
        factor = median_decimal(values)
        count = len(values)
        factors[trade] = {
            "trade": trade,
            "label_name": trade_label(trade),
            "factor": _q(factor, "0.01"),
            "n": count,
            "label": f"from your past jobs (n={count})",
        }
    return factors


def _signed_pct(actual: int, estimate: int) -> Decimal:
    return (Decimal(actual) - Decimal(estimate)) / Decimal(estimate) * Decimal(100)


def overall_abs_pct(entry: dict) -> Decimal | None:
    saved = entry["saved"]
    estimates = entry.get("estimates") or {}
    if saved.get("mode") == "by_trade":
        estimate = 0
        actual = 0
        used = False
        for trade, costs in (saved.get("trades") or {}).items():
            est = estimates.get(trade)
            act = cost_total(costs)
            if act is None:
                continue
            if est in (None, 0):
                return None
            estimate += est
            actual += act
            used = True
        if not used:
            return None
        return abs(_signed_pct(actual, estimate))
    actual = cost_total(saved.get("total"))
    known = [value for value in estimates.values() if value is not None]
    if actual is None or not known or any(value is None for value in estimates.values()):
        return None
    estimate = sum(known)
    if not estimate:
        return None
    return abs(_signed_pct(actual, estimate))


def accuracy_report(history: list[dict]) -> dict:
    overall = []
    by_trade: dict[str, list[Decimal]] = {}
    for entry in history:
        pct = overall_abs_pct(entry)
        if pct is not None:
            overall.append(pct)
        saved = entry["saved"]
        if saved.get("mode") != "by_trade":
            continue
        for trade, costs in (saved.get("trades") or {}).items():
            estimate = (entry.get("estimates") or {}).get(trade)
            actual = cost_total(costs)
            if estimate in (None, 0) or actual is None:
                continue
            by_trade.setdefault(trade, []).append(_signed_pct(actual, estimate))
    rows = []
    runs_low = []
    runs_high = []
    for trade in sorted(by_trade):
        signed_values = by_trade[trade]
        signed = median_decimal(signed_values)
        absolute = median_decimal([abs(value) for value in signed_values])
        if signed > 0:
            direction = "low"
            runs_low.append(trade_label(trade))
        elif signed < 0:
            direction = "high"
            runs_high.append(trade_label(trade))
        else:
            direction = "even"
        rows.append({
            "trade": trade,
            "label": trade_label(trade),
            "jobs": len(signed_values),
            "abs_pct": _q(absolute, "0.1"),
            "signed_pct": _q(signed, "0.1"),
            "direction": direction,
            "abs_text": f"{_q(absolute, '0.1'):.1f}%",
        })
    overall_pct = _q(median_decimal(overall), "0.1") if overall else None
    return {
        "jobs": len(overall),
        "completed": len(history),
        "overall_pct": overall_pct,
        "overall_text": f"{overall_pct:.1f}%" if overall_pct is not None else "",
        "by_trade": rows,
        "runs_low": runs_low,
        "runs_high": runs_high,
    }


def per_trade_complete_count(history: list[dict]) -> int:
    return sum(1 for entry in history if entry["saved"].get("mode") == "by_trade" and entry["saved"].get("trades"))


def job_actuals_view(saved_raw, estimates: dict, sqft, history: list[dict], use_calibration: bool, offer: bool, quote_trades: list[str]) -> dict:
    saved = normalize_saved(saved_raw)
    factors = calibration_factors(history) if offer else {}
    apply = bool(use_calibration) and bool(factors) and offer
    mode = saved["mode"]
    rows = []
    if mode == "by_trade":
        names = sorted(set(estimates) | set(saved["trades"]), key=trade_label)
        for trade in names:
            rows.append(variance_row(
                trade,
                estimates.get(trade),
                cost_total(saved["trades"].get(trade)),
                sqft,
                factors.get(trade),
                apply,
            ))
            rows[-1]["labor_hours"] = (saved["trades"].get(trade) or {}).get("labor_hours")
            rows[-1]["categories"] = saved["trades"].get(trade)
    elif mode == "total":
        estimate = None
        if estimates and all(value is not None for value in estimates.values()):
            estimate = sum(estimates.values())
        row = variance_row("_total", estimate, cost_total(saved.get("total")), sqft, None, False)
        row["labor_hours"] = (saved.get("total") or {}).get("labor_hours")
        row["categories"] = saved.get("total")
        rows.append(row)
    cost = None
    if mode == "by_trade":
        parts = [cost_total(entry) for entry in saved["trades"].values()]
        if parts and all(part is not None for part in parts):
            cost = sum(parts)
    elif mode == "total":
        cost = cost_total(saved.get("total"))
    contract = saved["contract_cents"]
    difference = None if contract is None or cost is None else contract - cost
    form_trades = sorted(set(estimates) | set(saved["trades"]), key=trade_label)
    return {
        "saved": saved,
        "mode": mode,
        "complete": saved["complete"],
        "contract_cents": contract,
        "contract_text": money(contract) if contract is not None else "",
        "rows": rows,
        "cost_cents": cost,
        "cost_text": money(cost) if cost is not None else "",
        "difference_cents": difference,
        "difference_text": money(difference) if difference is not None else "",
        "factors": [factors[key] for key in sorted(factors)],
        "factor_map": factors,
        "offer_calibration": offer,
        "use_calibration": apply,
        "calibration_checked": bool(use_calibration),
        "calibration_ready": bool(factors),
        "per_trade_jobs": per_trade_complete_count(history),
        "form_trades": form_trades,
        "estimates": estimates,
        "quote_trades": quote_trades,
        "sqft": sqft,
    }


def history_for_company(jobs, user: dict) -> list[dict]:
    rows = []
    for job in jobs:
        raw = job["cost_actuals_json"] if "cost_actuals_json" in job.keys() else "{}"
        try:
            saved = normalize_saved(json.loads(raw or "{}"))
        except json.JSONDecodeError:
            continue
        if not saved["complete"]:
            continue
        if saved["mode"] == "by_trade" and not saved["trades"]:
            continue
        if saved["mode"] == "total" and not saved["total"]:
            continue
        if saved["mode"] not in ("total", "by_trade"):
            continue
        rows.append({
            "id": job["id"],
            "saved": saved,
            "estimates": estimate_by_trade(job, user),
            "sqft": job["sqft"],
        })
    return rows
