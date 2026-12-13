"""Bid-check report. Run from the repo root: uvicorn app.main:app"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.actuals import (
    accuracy_report,
    calibration_factors,
    cost_total,
    dollars_input,
    estimate_by_trade,
    history_for_company,
    hours_input,
    job_actuals_view,
    normalize_saved,
    parse_actuals_form,
)
from app.auth import COOKIE, DEMO_EMAIL, DEMO_PASSWORD, actor_from, hash_password, verify_password
from app.checklist import applicable, exclusion_lines
from app.db import (
    add_invite,
    connect,
    create_session,
    delete_draft,
    delete_job,
    delete_session,
    get_company,
    get_draft,
    get_job,
    get_user_by_email,
    insert_company,
    insert_user,
    list_company_users,
    list_invites,
    list_jobs,
    loads,
    save_draft,
    save_job,
    seed_demo,
    session_user,
    update_company,
    update_draft,
    update_job,
    update_user,
)
from app.engine import analyze_pdf
from app.estimate import (
    build_client,
    cited_for_warnings,
    client_html,
    default_valid_through,
    direct_of,
    enrich,
    parse_import,
    review_import,
    top_verify,
    unpriced,
)
from app.exports import job_csv, write_client_pdf, write_contractor_pdf
from app.contract import contract_text, evaluate, write_contract_pdf
from app.gapfill import (
    default_allowances,
    default_exclusions,
    duration_weeks,
    general_conditions,
    la_penalty_line,
    labor_extras,
    norwalk_view,
    price_age_days,
    price_is_stale,
    reprice_lines,
    school_amount,
    school_fees,
)
from app.costbook import nahb_markup, reprice_samples
from app.jobcost import cited_defaults, estimate_job, markup_mode, present_job, sample_job_waterfall
from app.rentals import catalog as rental_catalog
from app.round4 import wc_table
from app.factors import (
    NEXT_PPI_RELEASE,
    PPI_NOTE,
    PPI_SCHEDULE,
    WASTE_LINE,
    burden_rows,
    filter_code,
    hour_rows,
    labor_reference,
    ppi_summary,
    ppi_warnings,
    sales_tax,
    utility_options,
    wage_table,
    waste_percent,
    waste_range,
)
from app.invoices import (
    age_label,
    apply_invoice_prices,
    book_names,
    confirmed_prices,
    form_from_post as invoice_form,
    get_invoice,
    insert_invoice,
    invoice_label,
    list_invoices,
    new_invoice_id,
    price_book_items,
    rank_matches,
    read_upload as read_invoice_upload,
    replace_lines,
)
from app.materials import load_materials, match_line
from app.money import money, protected_bid, sanity, score_lines, waterfall
from app.permits import compute_permits, load_fees, permit_direct_line
from app.pricing import age_days, find_benchmark, history_range, is_stale, load_catalog, validity_warnings
from app.quotes import (
    apply_selected_quotes,
    form_from_post as quote_form,
    get_quote,
    insert_quote,
    list_quotes,
    new_quote_id,
    quote_flags,
    quote_panel,
    read_upload as read_quote_upload,
    replaced_import_cents,
    select_quote,
    update_quote,
)
from app.trades import canon, known_trades, trade_label

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("BIDCHECK_DATA", ROOT / "data"))
DB_PATH = DATA / "bidcheck.db"
app = FastAPI(title="Bid-check")
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")
TODAY = date.today


def db():
    conn = connect(DB_PATH)
    seed_demo(conn)
    return conn


def status_label(value: str) -> str:
    return {"draft": "Draft", "pending": "Draft", "sent": "Sent", "won": "Won", "lost": "Lost"}.get(value or "draft", (value or "Draft").title())


templates.env.globals["status_label"] = status_label
templates.env.globals["demo_email"] = DEMO_EMAIL
templates.env.globals["demo_password"] = DEMO_PASSWORD
templates.env.globals["dollars_input"] = dollars_input
templates.env.globals["hours_input"] = hours_input
templates.env.globals["trade_label"] = trade_label
templates.env.globals["known_trades"] = known_trades


def pct(value):
    if value is None or str(value).strip() == "":
        return None
    return Decimal(str(value)) / Decimal(100)


def job_dir(job_id: str) -> Path:
    path = DATA / "jobs" / job_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def blank_job(user_id: int, company_id: int, **extra):
    today = TODAY()
    days = extra.pop("validity_days", 30)
    base = {
        "id": new_id(),
        "user_id": user_id,
        "company_id": company_id,
        "name": "",
        "kind": "takeoff",
        "trade": "framing",
        "project_type": "",
        "area_tier": "",
        "sqft": None,
        "fire_zone": 0,
        "status": "draft",
        "demo": 0,
        "bid_cents": None,
        "valid_through": default_valid_through(today, days),
        "created": datetime.utcnow().isoformat(timespec="seconds"),
        "result_json": "{}",
        "choices_json": "{}",
        "checklist_json": "{}",
        "actuals_json": "{}",
        "reference_json": None,
        "baseline_json": None,
        "acknowledge": 0,
        "use_waterfall": 0,
        "labor_excluded_json": "[]",
        "excluded_json": "[]",
        "production_json": "{}",
        "waste_json": "{}",
        "permits_json": "{}",
        "city": "",
        "code_json": "{}",
        "extras_json": "{}",
        "cost_actuals_json": "{}",
        "use_calibration": 0,
    }
    base.update(extra)
    return base


def all_jobs(conn, company_id=None):
    rows = []
    for row in list_jobs(conn, company_id):
        rows.append(
            {
                "id": row["id"],
                "name": row["name"],
                "project_type": row["project_type"],
                "status": row["status"],
                "demo": row["demo"],
                "sqft": row["sqft"],
                "bid_cents": row["bid_cents"],
                "kind": row["kind"],
            }
        )
    return rows


def _crew(user) -> dict:
    raw = user.get("crew_json") if isinstance(user, dict) else "{}"
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _annotate_lines(lines, waste, user):
    crew = _crew(user)
    burden = (user.get("burden_pct") or "").strip() if isinstance(user, dict) else ""
    for line in lines:
        category = WASTE_LINE.get(line.get("code") or "")
        span = waste_range(category) if category else None
        if span:
            saved = waste.get(line["code"])
            line["waste_factor"] = {
                "category": category,
                "low": span["low"],
                "high": span["high"],
                "midpoint": span["midpoint"],
                "percent": waste_percent(category, saved if saved not in (None, "") else None),
                "saved": saved not in (None, ""),
                "sources": span["sources"],
            }
        ref = labor_reference(line, crew)
        if ref and burden:
            ref["burden_pct"] = burden
            ref["burden_label"] = "your rate"
        if ref:
            line["labor_ref"] = ref


def _sales_tax_view(row, lines) -> dict | None:
    tax = sales_tax(row["city"] if row["city"] else "")
    if not tax:
        return None
    material = sum(line.get("material_cents") or 0 for line in lines if line.get("code") != "permits_fees")
    cents = int((Decimal(material) * tax["rate_percent"] / Decimal(100)).quantize(Decimal("1")))
    return {**tax, "material_cents": material, "tax_cents": cents}


def _code_view(row) -> dict:
    saved = loads(row, "code_json", {}) or {}
    inputs = {
        "sf": saved.get("sf") if saved.get("sf") not in (None, "") else ("" if row["sqft"] is None else int(row["sqft"]) if float(row["sqft"]) == int(row["sqft"]) else row["sqft"]),
        "climate_zone": saved.get("climate_zone") or "",
        "bedrooms": saved.get("bedrooms") or "",
        "sprinklers": saved.get("sprinklers") or "",
        "fuel_or_garage": saved.get("fuel_or_garage") or "",
        "hvac": saved.get("hvac") or "",
    }
    ready = inputs["sf"] not in ("", None) and str(inputs["climate_zone"]) != "" and inputs["bedrooms"] in {"yes", "no"} and inputs["sprinklers"] in {"yes", "no"} and inputs["fuel_or_garage"] in {"yes", "no"} and inputs["hvac"] in {"new", "extended"}
    rules = []
    if ready:
        rules = filter_code(
            sf=int(float(inputs["sf"])),
            climate_zone=int(inputs["climate_zone"]),
            bedrooms=inputs["bedrooms"] == "yes",
            sprinklers=inputs["sprinklers"] == "yes",
            fuel_or_garage=inputs["fuel_or_garage"] == "yes",
            hvac=inputs["hvac"],
        )
    return {"inputs": inputs, "ready": ready, "rules": rules}


def _apply_utilities(sheet, toggles):
    extra = 0
    for option in utility_options():
        on = bool(toggles.get(option["key"]))
        if not on:
            continue
        if option["fixed"]:
            cents = int((Decimal(option["amount"]) * 100).quantize(Decimal("1")))
            extra += cents
            amount = option["amount"]
        else:
            cents = 0
            amount = option["amount"]
        sheet["lines"].append({
            "name": f"{option['utility']}: {option['item']}",
            "formula": option["quote"] or option["item"],
            "amount": amount,
            "quote": option["quote"],
            "source_url": option["url"],
            "source_title": option["utility"],
            "effective_date": option["effective"],
            "jurisdiction": option["utility"],
            "part": "utility",
            "note": option["note"],
        })
    if extra and sheet.get("total_cents"):
        sheet["total_cents"] += extra
    elif extra:
        sheet["total_cents"] = extra
    return sheet


def _permit_sheet(row, bid_cents):
    saved = loads(row, "permits_json", {}) or {}
    toggles = saved.get("toggles") or {}
    override = saved.get("valuation")
    valuation = override if override not in (None, "") else (None if bid_cents is None else Decimal(bid_cents) / Decimal(100))
    return compute_permits(
        valuation=valuation,
        column=saved.get("column") or "energy_da",
        sqft=row["sqft"],
        circuits=saved.get("circuits"),
        fixtures=saved.get("fixtures"),
        registers=saved.get("registers"),
        conditioned_sf=saved.get("conditioned_sf"),
        existing_sf=saved.get("existing_sf"),
        toggles=toggles,
    )


def _job_extras(row) -> dict:
    saved = loads(row, "extras_json", {}) or {}
    saved["benefits"] = bool(saved.get("benefits"))
    saved["gl"] = bool(saved.get("gl"))
    saved["crew_size"] = saved.get("crew_size") or 3
    saved["gc"] = saved.get("gc") or {}
    saved["exclusions"] = saved.get("exclusions") or default_exclusions()
    saved["allowances"] = saved.get("allowances") or default_allowances()
    saved["reprice_history"] = saved.get("reprice_history") or []
    saved["contract"] = saved.get("contract") or {}
    return saved


def _contract_context(row, user, bid, extras) -> dict:
    saved = extras.get("contract") or {}
    price_cents = bid if bid is not None else None
    if saved.get("price"):
        from app.contract import dollars_to_cents
        typed = dollars_to_cents(saved.get("price") or "")
        if typed is not None:
            price_cents = typed
    down = None
    from app.contract import dollars_to_cents as cents_of
    if saved.get("down_payment"):
        down = cents_of(saved.get("down_payment") or "")
    price_display = f"{price_cents / 100:.2f}" if price_cents is not None else ""
    context = {
        "price_cents": price_cents,
        "price_display": price_display,
        "down_cents": down,
        "down_display": saved.get("down_payment") or "",
        "payments": saved.get("payments") or [],
        "license_no": (user.get("license_no") if isinstance(user, dict) else "") or "",
        "company": (user.get("company") if isinstance(user, dict) else "") or "",
        "address": (user.get("address") if isinstance(user, dict) else "") or "",
        "start_date": saved.get("start_date") or "",
        "completion_date": saved.get("completion_date") or "",
        "senior": bool(saved.get("senior")),
        "service_repair": bool(saved.get("service_repair")),
        "buyer_initiated": bool(saved.get("buyer_initiated")),
        "payment_before_done": bool(saved.get("payment_before_done")),
        "salesperson_applicable": bool(saved.get("salesperson_applicable")),
        "salesperson_name": saved.get("salesperson_name") or "",
        "salesperson_registration": saved.get("salesperson_registration") or "",
    }
    context["contract_text"] = contract_text(context)
    return context


def _job_extras_view(row, lines, user=None, bid=None) -> dict:
    extras = _job_extras(row)
    today = TODAY()
    for line in lines:
        ref = line.get("material_ref") or {}
        checked = ref.get("date_checked") or ""
        if ref:
            ref["age_days"] = price_age_days(checked, today)
            ref["stale"] = price_is_stale(checked, today)
    duration = duration_weeks(lines, extras["crew_size"])
    return {
        "extras": extras,
        "duration": duration,
        "general_conditions": general_conditions(duration.get("weeks"), extras["gc"]),
        "labor_extras": labor_extras(),
        "reprice": extras["reprice_history"][-1] if extras["reprice_history"] else None,
        "schools": school_fees(),
        "contract": _contract_context(row, user or {}, bid, extras),
        "contract_results": evaluate(
            _contract_context(row, user or {}, bid, extras),
            (extras.get("contract") or {}).get("manual") or {},
        ),
    }


def _cost_spec(row, direct_dollars, saved: dict) -> dict:
    saved = saved or {}
    trade = (row["trade"] or "") if "trade" in row.keys() else ""
    flags = list(saved.get("conditions") or [])
    if row["fire_zone"] and "fire" not in flags:
        flags.append("fire")
    return {
        "project_type": row["project_type"] or saved.get("project_type") or "addition",
        "sqft": row["sqft"],
        "base_direct": direct_dollars,
        "finish": saved.get("finish") or "mid",
        "estimate_missing": str(saved.get("estimate_missing", "1")) not in {"0", "false", "False"},
        "include_subs": str(saved.get("include_subs", "1")) not in {"0", "false", "False"},
        "include_roof": trade == "roofing" or str(saved.get("include_roof") or "") in {"1", "true", "True"},
        "include_finish": str(saved.get("include_finish", "1")) not in {"0", "false", "False"},
        "include_energy": True,
        "list_allowances": True,
        "conditions": flags,
        "fire_level": saved.get("fire_level") or "",
        "demolition": "demolition" in flags or "hazmat" in flags,
        "city": saved.get("city") or (row["city"] or ""),
        "district": saved.get("district") or "",
        "lacsd_district": saved.get("lacsd_district") or "",
        "valuation": saved.get("valuation") or "",
        "permit_choice": saved.get("permit_choice") or "",
        "footprint_l": saved.get("footprint_l") or "",
        "footprint_w": saved.get("footprint_w") or "",
        "roof_pitch": saved.get("roof_pitch") or "4/12",
        "roof_tearoff": str(saved.get("roof_tearoff", "1")) not in {"0", "false", "False"},
        "roof_plan_sf": saved.get("roof_plan_sf") or "",
        "mobilization": str(saved.get("mobilization", "1")) not in {"0", "false", "False"},
        "finish_qty": saved.get("finish_qty") or {},
        "sub_qty": saved.get("sub_qty") or {},
        "plans_already_drawn": saved.get("plans_already_drawn", ""),
        "equipment_owned": saved.get("equipment_owned"),
        "scope_sprinklers": saved.get("scope_sprinklers") or "",
        "scope_structural": saved.get("scope_structural") or "",
        "scope_survey": saved.get("scope_survey") or "",
        "scope_soils": saved.get("scope_soils") or "",
        "scope_demolition": saved.get("scope_demolition") or "",
    }


def compose(conn, row, user):
    catalog = load_catalog()
    result = loads(row, "result_json", {})
    choices = loads(row, "choices_json", {})
    production = loads(row, "production_json", {})
    waste = loads(row, "waste_json", {})
    labor_ex = set(loads(row, "labor_excluded_json", []))
    excluded = set(loads(row, "excluded_json", []))
    lines = result.get("lines") or []
    if row["kind"] == "takeoff" and row["trade"]:
        shown = [line for line in lines if line.get("trade") == row["trade"]]
    else:
        shown = lines
    enriched = enrich(shown, catalog, choices, production, waste, user["wage_basis"] or "", labor_ex, excluded)
    material_book = load_materials()
    for line in enriched:
        ref = match_line(line, material_book)
        if ref:
            line["material_ref"] = ref
    _annotate_lines(enriched, waste, user)
    today = TODAY()
    company_id = user.get("company_id") if isinstance(user, dict) else user["company_id"]
    invoice_prices = confirmed_prices(conn, company_id) if company_id else {}
    apply_invoice_prices(enriched, invoice_prices, today)
    job_quotes = list_quotes(conn, company_id, row["id"]) if company_id else []
    quote_trades = apply_selected_quotes(enriched, job_quotes)
    line_trades = {canon(line.get("trade") or "") for line in enriched}
    panel = quote_panel(job_quotes, line_trades, today)
    valid = datetime.strptime(row["valid_through"], "%Y-%m-%d").date() if row["valid_through"] else today
    created = datetime.fromisoformat(row["created"]).date() if row["created"] else today
    window = max((valid - created).days, 1)
    history = history_range(all_jobs(conn, user.get("company_id") if isinstance(user, dict) else None), row["project_type"])
    published = find_benchmark(catalog, row["project_type"], row["area_tier"]) if row["project_type"] and row["area_tier"] else None
    benchmark = history or published
    oh, cont, profit = pct(user["overhead"]), pct(user["contingency"]), pct(user["profit"])
    mode = markup_mode(user if isinstance(user, dict) else {})
    percents_set = mode == "cited" or None not in (oh, cont, profit)
    waterfall_active = False
    enriched_by_code = {line.get("code"): line for line in enriched}
    if row["kind"] == "import":
        scope_direct = sum(replaced_import_cents(line, enriched_by_code) for line in lines if line.get("code") != "contingency")
        full_direct = sum(replaced_import_cents(line, enriched_by_code) for line in lines)
        blockers = []
        if row["use_waterfall"] and percents_set:
            direct = scope_direct
            high_direct = direct
            wf = waterfall(direct, oh, cont, profit)
            bid = wf["bid_cents"]
            waterfall_active = True
        else:
            direct = full_direct
            high_direct = direct
            wf = waterfall(scope_direct, oh, cont, profit) if percents_set else None
            bid = full_direct
    else:
        direct = direct_of(enriched)
        high_direct = direct_of(enriched, high=True)
        blockers = unpriced(enriched)
        wf = waterfall(direct, oh, cont, profit) if percents_set else None
        bid = wf["bid_cents"] if wf and not blockers else None
        waterfall_active = bid is not None
    permit_inputs_early = loads(row, "permits_json", {}) or {}
    permit_toggles = permit_inputs_early.get("toggles") or {}
    if permit_inputs_early.get("permit_city") == "norwalk":
        permit_sheet = norwalk_view(permit_inputs_early.get("valuation"), permit_toggles)
    else:
        permit_sheet = _apply_utilities(_permit_sheet(row, bid), permit_toggles)
        if permit_toggles.get("la_penalty") and permit_sheet.get("total_cents"):
            penalty = la_penalty_line(permit_sheet["total_cents"])
            permit_sheet["lines"].append(penalty)
            permit_sheet["total_cents"] += penalty["amount_cents"]
    district = permit_inputs_early.get("school_district") or ""
    if district:
        school = school_amount(district, row["sqft"])
        if school:
            cents = None if school.get("amount") is None else int((school["amount"] * Decimal(100)).quantize(Decimal("1")))
            permit_sheet["lines"].append({
                "name": school["item"],
                "formula": school.get("reason") or "",
                "amount": "" if cents is None else f"${cents // 100:,}.{cents % 100:02d}",
                "amount_cents": cents,
                "quote": school.get("date") or "",
                "source_url": school.get("url") or "",
                "source_title": school["district"],
                "effective_date": school.get("retrieved") or "",
                "jurisdiction": school["district"],
                "note": "confirm",
                "part": "school",
            })
            if cents:
                permit_sheet["total_cents"] = (permit_sheet.get("total_cents") or 0) + cents
    permit_cents = permit_sheet.get("total_cents") or 0
    if permit_cents:
        direct += permit_cents
        high_direct += permit_cents
        if row["kind"] == "import" and row["use_waterfall"] and percents_set:
            wf = waterfall(direct, oh, cont, profit)
            bid = wf["bid_cents"]
            waterfall_active = True
        elif row["kind"] == "import":
            bid = direct
            wf = waterfall(scope_direct + permit_cents, oh, cont, profit) if percents_set else None
        else:
            wf = waterfall(direct, oh, cont, profit) if percents_set else None
            bid = wf["bid_cents"] if wf and not blockers else None
            waterfall_active = bid is not None
        permit_line = permit_direct_line(permit_sheet)
        if permit_line:
            enriched.append(permit_line)
    saved_cost = (loads(row, "extras_json", {}) or {}).get("costbook") or {}
    cost_spec = _cost_spec(row, Decimal(direct) / Decimal(100), saved_cost)
    plan_path = job_dir(row["id"]) / "plan.pdf"
    if plan_path.exists():
        from app.planscope import detect_pdf
        cost_spec["plan_scope"] = detect_pdf(plan_path)
        if cost_spec.get("plans_already_drawn") in (None, ""):
            cost_spec["plans_already_drawn"] = "1"
    if cost_spec.get("equipment_owned") is None and isinstance(user, dict):
        try:
            owned_map = json.loads(user.get("equipment_json") or "{}")
        except json.JSONDecodeError:
            owned_map = {}
        cost_spec["equipment_owned"] = [key for key, value in owned_map.items() if value]
    job_sheet = estimate_job(cost_spec, user if isinstance(user, dict) else {})
    if row["kind"] != "import" and job_sheet.get("flow"):
        direct = job_sheet["flow"]["direct_cents"]
        high_direct = direct
        wf = job_sheet["flow"]
        bid = wf["bid_cents"]
        waterfall_active = True
    if bid is not None:
        update_job(conn, row["id"], {"bid_cents": bid})
    comparable = row["kind"] == "import"
    san = sanity(bid, row["sqft"], benchmark, comparable)
    if benchmark and benchmark.get("source") == "your_history":
        san["history"] = benchmark
    warnings = validity_warnings(cited_for_warnings(enriched, published), valid_through=valid, window_days=window, today=today)
    if published and is_stale(published, today):
        if not any(published.get("label", "") in item for item in warnings):
            warnings.append(
                f"{published['publisher']} {published['label']} was published {published['published_date']}, more than 30 days ago."
            )
    checks = applicable(row["project_type"] or "addition", row["trade"] or "framing", row["kind"], bool(row["fire_zone"]))
    states = loads(row, "checklist_json", {})
    for item in checks:
        item["state"] = states.get(item["id"], "open")
    exclusions = exclusion_lines(checks, states)
    for line in enriched:
        if line["code"] in labor_ex:
            exclusions.append(f"Excluded: labor for {line['item']}.")
    card = {
        "priced": money(direct) if direct else "No priced lines yet",
        "bid": money(bid) if bid is not None else "Bid not calculated",
        "profit": money(wf["gross_profit_cents"]) if waterfall_active and wf else ("Unpriced lines are still outside the bid" if blockers else ("Enter your overhead, contingency, and profit" if row["kind"] != "import" else "Imported lump sums do not state profit")),
        "margin": f"{float(wf['margin']) * 100:.1f}%" if waterfall_active and wf and wf.get("margin") is not None else "",
        "risk": _risk_text(enriched, blockers),
        "top": top_verify(enriched),
    }
    guard = None
    if wf and high_direct != direct and not blockers and bid is not None:
        guard = protected_bid(direct, high_direct, oh, cont, profit)
    review = None
    if row["kind"] == "import":
        stated = int((result.get("meta") or {}).get("stated_total") or 0)
        review = review_import(lines, stated, row["sqft"], benchmark, True)
        review["sanity"] = sanity(review["line_total_cents"], row["sqft"], benchmark, True)
    actuals = loads(row, "actuals_json", {})
    cost_saved = normalize_saved(loads(row, "cost_actuals_json", {}))
    if cost_saved["complete"] and cost_saved["mode"] == "by_trade" and cost_saved["trades"]:
        actual_total = sum(cost_total(entry) or 0 for entry in cost_saved["trades"].values())
    elif cost_saved["complete"] and cost_saved["mode"] == "total":
        actual_total = cost_total(cost_saved.get("total"))
    elif actuals:
        try:
            actual_total = sum(int(value) for value in actuals.values())
        except (TypeError, ValueError):
            actual_total = None
    else:
        actual_total = None
    realized = None
    if row["status"] == "won" and bid and actual_total is not None:
        realized = {"actual_cents": actual_total, "margin": (bid - actual_total) / bid}
    return {
        "job": row,
        "user": user,
        "lines": enriched,
        "conflicts": result.get("conflicts") or [],
        "notes": result.get("notes") or [],
        "pages": result.get("pages") or [],
        "waterfall": wf,
        "bid_cents": bid,
        "sanity": san,
        "warnings": warnings,
        "checklist": checks,
        "card": card,
        "guard": guard,
        "review": review,
        "blockers": blockers,
        "benchmark": benchmark,
        "published": published,
        "catalog": catalog,
        "exclusions": exclusions,
        "money": money,
        "actuals": actuals,
        "actuals_view": job_actuals_view(
            loads(row, "cost_actuals_json", {}),
            estimate_by_trade(row, user),
            row["sqft"],
            history_for_company(list_jobs(conn, company_id), user) if company_id else [],
            bool(int(row["use_calibration"] or 0)),
            bool(user.get("offer_calibration", 1)) if isinstance(user, dict) else True,
            [trade_label(name) for name in quote_trades],
        ),
        "quote_panel": panel,
        "realized": realized,
        "title": row["name"],
        "percents_set": percents_set,
        "markup_mode": mode,
        "job_cost": present_job(job_sheet),
        "cost_saved": saved_cost,
        "cited_defaults": cited_defaults(),
        "is_stale": is_stale,
        "today": today,
        "permits": permit_sheet,
        "permit_inputs": loads(row, "permits_json", {}) or {},
        "utilities": utility_options(),
        "sales_tax": _sales_tax_view(row, enriched),
        "price_flags": ppi_warnings(enriched),
        "code": _code_view(row),
        "ppi_note": PPI_NOTE,
        "scope": result.get("scope") or {},
        "plan_pages": result.get("pages") or [],
        **_job_extras_view(row, enriched, user, bid),
    }


def _risk_text(lines, blockers) -> str:
    if not blockers:
        swings = []
        for line in lines:
            if line.get("qty_low") is not None and line.get("qty_high") is not None and line.get("material_cents") and line.get("quantity"):
                low = line["material_cents"] * float(line["qty_low"]) / float(line["quantity"])
                high = line["material_cents"] * float(line["qty_high"]) / float(line["quantity"])
                swings.append(abs(high - low))
        if swings:
            return f"Priced quantity swing about {money(int(sum(swings)))}. Unpriced lines: 0."
        return "No unpriced lines on this view."
    return f"{len(blockers)} lines have no price in the total. Dollar impact is unknown until a cited price or your price is chosen."


import sqlite3


def open_actor(request: Request):
    conn = db()
    row = session_user(conn, request.cookies.get(COOKIE))
    if not row:
        return None, conn
    company = get_company(conn, row["company_id"])
    if not company:
        return None, conn
    return actor_from(row, company), conn


def gate(request: Request):
    actor, conn = open_actor(request)
    if not actor:
        return None, conn, RedirectResponse("/signin", status_code=303)
    return actor, conn, None


def render(request: Request, template: str, title: str, actor: dict, status_code: int = 200, **extra):
    page_name = extra.pop("page", "")
    extra.update({
        "request": request,
        "user": actor,
        "title": title,
        "toast": request.query_params.get("toast", ""),
        "page": page_name,
    })
    return templates.TemplateResponse(request, template, extra, status_code=status_code)


def with_session(response, token: str):
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=14 * 24 * 3600, path="/")
    return response


def clean_email(value: str) -> str:
    email = (value or "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1] or " " in email:
        return ""
    return email


def owned_job(conn, actor, job_id: str):
    row = get_job(conn, job_id)
    if not row or row["company_id"] != actor["company_id"]:
        return None
    return row


def job_cards(conn, actor):
    cards = []
    for row in list_jobs(conn, actor["company_id"]):
        view = compose(conn, row, actor)
        fresh = get_job(conn, row["id"])
        sqft = fresh["sqft"]
        bid = view["bid_cents"]
        cards.append({
            "id": fresh["id"],
            "name": fresh["name"],
            "status": fresh["status"],
            "demo": fresh["demo"],
            "kind": fresh["kind"],
            "trade": fresh["trade"],
            "sqft": sqft,
            "bid_cents": bid,
            "psf": (bid / 100 / sqft) if bid and sqft else None,
            "created": (fresh["created"] or "")[:10],
            "project_type": fresh["project_type"],
        })
    return cards


def status_counts(rows):
    def n(status):
        if status == "draft":
            return sum(1 for row in rows if row["status"] in ("draft", "pending"))
        return sum(1 for row in rows if row["status"] == status)
    return {"draft": n("draft"), "sent": n("sent"), "won": n("won"), "lost": n("lost")}


def missing(request, actor, message="That job is not on this account."):
    return render(request, "error.html", "Not found", actor, status_code=404, page="jobs", message=message)


def _relativize(result, job_id: str):
    for line in result.get("lines") or []:
        if line.get("crop"):
            line["crop"] = f"/jobs/{job_id}/file/{Path(line['crop']).name}"
    for conflict in result.get("conflicts") or []:
        for src in conflict.get("sources") or []:
            if src.get("crop"):
                src["crop"] = f"/jobs/{job_id}/file/{Path(src['crop']).name}"


def ingest_estimate(path: Path, filename: str) -> dict:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        meta, lines = parse_import(path.read_text(errors="replace"))
        return {"lines": lines, "meta": meta, "conflicts": [], "notes": [meta.get("anonymized") or "Imported estimate."]}
    import pymupdf
    doc = pymupdf.open(path)
    text = "\n".join(page.get_text("text") for page in doc)
    doc.close()
    if "kind" in text and "stated_total" in text:
        meta, lines = parse_import(text)
        return {"lines": lines, "meta": meta, "conflicts": [], "notes": [meta.get("anonymized") or "Imported estimate."]}
    return {
        "lines": [],
        "meta": {},
        "conflicts": [],
        "notes": ["This estimate PDF had no line table Bidcheck can read. No prices were added."],
    }


def draft_summary(result: dict) -> dict:
    lines = result.get("lines") or []
    return {
        "lines": len(lines),
        "accept": sum(1 for line in lines if line.get("bucket") == "accept"),
        "check": sum(1 for line in lines if line.get("bucket") == "check"),
        "unknown": sum(1 for line in lines if line.get("bucket") == "unknown"),
        "conflicts": len(result.get("conflicts") or []),
        "notes": [note for note in (result.get("notes") or []) if note],
        "line_items": [line.get("item") for line in lines[:8] if line.get("item")],
    }


def company_for_client(user: dict) -> dict:
    return {
        "company": user["company"],
        "license_no": user["license_no"],
        "phone": user.get("phone", ""),
        "address": user.get("address", ""),
        "logo_url": user.get("logo_url", ""),
        "logo_path": user.get("logo_path", ""),
    }


@app.get("/signin", response_class=HTMLResponse)
def signin_form(request: Request):
    actor, _conn = open_actor(request)
    if actor:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "signin.html", {"request": request, "error": "", "email": ""})


@app.post("/signin")
def signin(request: Request, email: str = Form(""), password: str = Form("")):
    conn = db()
    user = get_user_by_email(conn, email)
    if not user or not verify_password(password, user["password_hash"] or ""):
        return templates.TemplateResponse(
            request, "signin.html",
            {"request": request, "error": "Email or password does not match.", "email": email},
            status_code=400,
        )
    token = create_session(conn, user["id"])
    return with_session(RedirectResponse("/", status_code=303), token)


@app.get("/signup", response_class=HTMLResponse)
def signup_form(request: Request):
    return templates.TemplateResponse(request, "signup.html", {"request": request, "error": "", "name": "", "email": "", "company": ""})


@app.post("/signup")
def signup(request: Request, name: str = Form(""), email: str = Form(""), password: str = Form(""), company: str = Form("")):
    cleaned = clean_email(email)
    context = {"request": request, "name": name, "email": email, "company": company}
    if not cleaned or not name.strip() or not company.strip():
        context["error"] = "Name, email, and company are required."
        return templates.TemplateResponse(request, "signup.html", context, status_code=400)
    if len(password) < 8:
        context["error"] = "Use at least 8 characters for the password."
        return templates.TemplateResponse(request, "signup.html", context, status_code=400)
    conn = db()
    if get_user_by_email(conn, cleaned):
        context["error"] = "That email already has an account."
        return templates.TemplateResponse(request, "signup.html", context, status_code=400)
    try:
        company_id = insert_company(conn, company.strip())
        user_id = insert_user(conn, company_id, name.strip(), cleaned, hash_password(password))
    except sqlite3.IntegrityError:
        context["error"] = "That email already has an account."
        return templates.TemplateResponse(request, "signup.html", context, status_code=400)
    return with_session(RedirectResponse("/?toast=Account+created", status_code=303), create_session(conn, user_id))


@app.post("/signout")
def signout(request: Request):
    conn = db()
    delete_session(conn, request.cookies.get(COOKIE))
    response = RedirectResponse("/signin", status_code=303)
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    cards = job_cards(conn, actor)
    trends = ppi_summary()
    accuracy = accuracy_report(history_for_company(list_jobs(conn, actor["company_id"]), actor))
    return render(
        request, "dashboard.html", "Dashboard", actor, page="dashboard", jobs=cards, summary=status_counts(cards), money=money,
        accuracy=accuracy,
        trends=trends, ppi_note=PPI_NOTE, ppi_next=NEXT_PPI_RELEASE, ppi_schedule=PPI_SCHEDULE,
        ppi_month=trends[0]["latest_month"] if trends else "",
        ppi_preliminary=trends[0].get("latest_preliminary") if trends else "",
    )


@app.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    return render(request, "jobs.html", "Jobs", actor, page="jobs", jobs=job_cards(conn, actor), money=money)


@app.get("/jobs/new", response_class=HTMLResponse)
def wizard_start(request: Request):
    actor, _conn, denied = gate(request)
    if denied:
        return denied
    return render(request, "wizard.html", "New Bid Check", actor, page="new", step=1, error="")


@app.post("/jobs/new/start")
def wizard_choose(request: Request, kind: str = Form("plan")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if kind not in ("plan", "estimate"):
        kind = "plan"
    draft_id = new_id()
    save_draft(conn, {
        "id": draft_id,
        "user_id": actor["id"],
        "company_id": actor["company_id"],
        "kind": kind,
        "name": "",
        "trade": "framing" if kind == "plan" else "",
        "project_type": "",
        "result_json": "",
        "created": datetime.utcnow().isoformat(timespec="seconds"),
    })
    return RedirectResponse(f"/jobs/new/{draft_id}", status_code=303)


@app.get("/jobs/new/{draft_id}", response_class=HTMLResponse)
def wizard_draft(request: Request, draft_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    draft = get_draft(conn, draft_id, actor["id"])
    if not draft:
        return missing(request, actor, "That bid check draft is gone.")
    if draft["result_json"]:
        result = json.loads(draft["result_json"])
        return render(request, "wizard.html", "Review bid check", actor, page="new", step=3, draft=draft, summary=draft_summary(result), error="")
    return render(request, "wizard.html", "Upload", actor, page="new", step=2, draft=draft, error=request.query_params.get("error", ""))


@app.post("/jobs/new/{draft_id}/file")
async def wizard_file(request: Request, draft_id: str, name: str = Form(""), trade: str = Form(""), project_type: str = Form(""), file: UploadFile = File(...), spec: UploadFile | None = File(None)):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    draft = get_draft(conn, draft_id, actor["id"])
    if not draft:
        return missing(request, actor, "That bid check draft is gone.")
    folder = DATA / "drafts" / draft_id
    folder.mkdir(parents=True, exist_ok=True)
    raw = await file.read()
    if not raw:
        return render(request, "wizard.html", "Upload", actor, page="new", step=2, draft=draft, error="Choose a file first.", status_code=400)
    try:
        if draft["kind"] == "plan":
            dest = folder / "plan.pdf"
            dest.write_bytes(raw)
            spec_path = None
            if spec and spec.filename:
                spec_path = folder / "spec.pdf"
                spec_path.write_bytes(await spec.read())
            result = analyze_pdf(dest, folder / "crops", spec_path)
            result["plan_name"] = file.filename
        else:
            dest = folder / (Path(file.filename or "estimate").name or "estimate")
            dest.write_bytes(raw)
            result = ingest_estimate(dest, file.filename or dest.name)
    except Exception as exc:
        return render(request, "wizard.html", "Upload", actor, page="new", step=2, draft=draft, error=f"Could not read that file. {exc}", status_code=400)
    update_draft(conn, draft_id, {
        "name": name.strip() or file.filename or "Bid check",
        "trade": trade if draft["kind"] == "plan" else "",
        "project_type": project_type,
        "result_json": json.dumps(result),
    })
    return RedirectResponse(f"/jobs/new/{draft_id}", status_code=303)


@app.post("/jobs/new/{draft_id}/save")
def wizard_save(request: Request, draft_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    draft = get_draft(conn, draft_id, actor["id"])
    if not draft or not draft["result_json"]:
        return missing(request, actor, "Nothing to save yet.")
    result = json.loads(draft["result_json"])
    meta = result.get("meta") or {}
    kind = "import" if draft["kind"] == "estimate" else "takeoff"
    job = blank_job(
        actor["id"],
        actor["company_id"],
        name=draft["name"] or meta.get("project") or "Bid check",
        kind=kind,
        trade=draft["trade"] or ("" if kind == "import" else "framing"),
        project_type=draft["project_type"] or meta.get("project_type") or "",
        area_tier=meta.get("area_tier") or "",
        validity_days=actor["validity_days"] or 30,
    )
    if meta.get("sqft"):
        job["sqft"] = float(meta["sqft"])
    elif result.get("footprint_sf"):
        job["sqft"] = result.get("footprint_sf")
    if "wui" in (meta.get("project") or job["name"] or "").lower():
        job["fire_zone"] = 1
    src = DATA / "drafts" / draft_id
    dest = job_dir(job["id"])
    if src.exists():
        for item in list(src.iterdir()):
            shutil.move(str(item), str(dest / item.name))
        src.rmdir()
    _relativize(result, job["id"])
    job["result_json"] = json.dumps(result)
    save_job(conn, job)
    delete_draft(conn, draft_id)
    return RedirectResponse(f"/jobs/{job['id']}?toast=Job+saved", status_code=303)


@app.post("/jobs/sample")
def sample(request: Request, trade: str = Form("framing")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    src = ROOT / "samples" / "plans" / "oakland-adu-studio.pdf"
    job = blank_job(actor["id"], actor["company_id"], name="Oakland studio ADU", kind="takeoff", trade=trade, validity_days=actor["validity_days"] or 30)
    folder = job_dir(job["id"])
    dest = folder / "plan.pdf"
    shutil.copy(src, dest)
    result = analyze_pdf(dest, folder / "crops")
    result["plan_name"] = "City of Oakland pre-approved studio ADU"
    job["sqft"] = result.get("footprint_sf")
    job["project_type"] = "adu"
    job["area_tier"] = "yd_adu"
    _relativize(result, job["id"])
    job["result_json"] = json.dumps(result)
    save_job(conn, job)
    return RedirectResponse(f"/jobs/{job['id']}", status_code=303)


@app.post("/jobs/upload")
async def upload(request: Request, trade: str = Form("framing"), plan: UploadFile = File(...), spec: UploadFile | None = File(None)):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    job = blank_job(actor["id"], actor["company_id"], name=plan.filename or "Plan set", kind="takeoff", trade=trade, validity_days=actor["validity_days"] or 30)
    folder = job_dir(job["id"])
    dest = folder / "plan.pdf"
    dest.write_bytes(await plan.read())
    spec_path = None
    if spec and spec.filename:
        spec_path = folder / "spec.pdf"
        spec_path.write_bytes(await spec.read())
    result = analyze_pdf(dest, folder / "crops", spec_path)
    result["plan_name"] = plan.filename
    job["sqft"] = result.get("footprint_sf")
    _relativize(result, job["id"])
    job["result_json"] = json.dumps(result)
    save_job(conn, job)
    return RedirectResponse(f"/jobs/{job['id']}", status_code=303)


@app.get("/jobs/{job_id}/file/{name}")
def crop(request: Request, job_id: str, name: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return Response(status_code=404)
    path = job_dir(job_id) / "crops" / name
    if not path.exists() or not path.is_file():
        return Response(status_code=404)
    return Response(path.read_bytes(), media_type="image/png")


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def report(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    view = compose(conn, row, actor)
    model, reason = _proposal_model(conn, row, actor)
    view["proposal"] = model
    view["proposal_block"] = reason
    view.pop("title", None)
    return render(request, "report.html", row["name"] or "Job", actor, page="jobs", **view)


@app.post("/jobs/{job_id}/settings")
def job_settings(request: Request, job_id: str, name: str = Form(""), trade: str = Form(""), project_type: str = Form(""), area_tier: str = Form(""), sqft: str = Form(""), city: str = Form(""), fire_zone: str = Form(""), valid_through: str = Form(""), status: str = Form("draft"), acknowledge: str = Form(""), use_waterfall: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    fields = {
        "status": status if status in ("draft", "sent", "won", "lost", "pending") else "draft",
        "acknowledge": 1 if acknowledge else 0,
        "use_waterfall": 1 if use_waterfall else 0,
        "fire_zone": 1 if fire_zone else 0,
        "trade": trade,
        "project_type": project_type,
        "area_tier": area_tier,
        "city": city.strip(),
    }
    if name.strip():
        fields["name"] = name.strip()
    if sqft.strip():
        fields["sqft"] = float(sqft)
    if valid_through:
        fields["valid_through"] = valid_through
    update_job(conn, job_id, fields)
    return RedirectResponse(f"/jobs/{job_id}?toast=Job+updated#overview", status_code=303)


@app.post("/jobs/{job_id}/scope")
def save_scope(
    request: Request,
    job_id: str,
    occupancy: str = Form(""),
    construction_type: str = Form(""),
    climate_zone: str = Form(""),
    items: str = Form(""),
):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    result = loads(row, "result_json", {}) or {}
    scope = result.get("scope") or {}
    parsed = []
    for line in items.splitlines():
        text = line.strip()
        if not text:
            continue
        kind, area, description = (text.split("|", 2) + ["", ""])[:3] if "|" in text else ("stated", "", text)
        area_text = area.strip()
        try:
            area_value = float(area_text) if area_text else None
        except ValueError:
            area_value = None
        parsed.append({
            "kind": kind.strip() or "stated",
            "area": area_value,
            "description": description.strip() or text,
        })
    scope["occupancy"] = occupancy.strip()
    scope["construction_type"] = construction_type.strip()
    scope["climate_zone"] = climate_zone.strip()
    scope["items"] = parsed
    scope["as_built"] = any(item["kind"] == "legalize" for item in parsed)
    result["scope"] = scope
    update_job(conn, job_id, {"result_json": json.dumps(result)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Scope+saved#overview", status_code=303)


@app.post("/jobs/{job_id}/permits")
def save_permits(
    request: Request,
    job_id: str,
    valuation: str = Form(""),
    column: str = Form("energy_da"),
    circuits: str = Form(""),
    fixtures: str = Form(""),
    registers: str = Form(""),
    conditioned_sf: str = Form(""),
    existing_sf: str = Form(""),
    school: str = Form(""),
    fire: str = Form(""),
    fire_developer: str = Form(""),
    fuel_mod: str = Form(""),
    planning_zcr: str = Form(""),
    planning_spr: str = Form(""),
    water_meter: str = Form(""),
    septic: str = Form(""),
    sce: str = Form(""),
    gas: str = Form(""),
    permit_city: str = Form("la_county"),
    school_district: str = Form(""),
    norwalk_mep: str = Form(""),
    norwalk_penalty: str = Form(""),
    la_penalty: str = Form(""),
):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    def optional_number(raw: str):
        raw = (raw or "").strip().replace(",", "")
        return raw if raw else None
    payload = {
        "valuation": optional_number(valuation),
        "column": column if column in {"energy_da", "energy"} else "energy_da",
        "circuits": optional_number(circuits),
        "fixtures": optional_number(fixtures),
        "registers": optional_number(registers),
        "conditioned_sf": optional_number(conditioned_sf),
        "existing_sf": optional_number(existing_sf),
        "toggles": {
            "school": bool(school),
            "fire": bool(fire),
            "fire_developer": bool(fire_developer),
            "fuel_mod": bool(fuel_mod),
            "planning_zcr": bool(planning_zcr),
            "planning_spr": bool(planning_spr),
            "water_meter": bool(water_meter),
            "septic": bool(septic),
            "sce": bool(sce),
            "gas": bool(gas),
            "norwalk_mep": bool(norwalk_mep),
            "norwalk_penalty": bool(norwalk_penalty),
            "la_penalty": bool(la_penalty),
        },
        "permit_city": permit_city if permit_city in {"la_county", "norwalk"} else "la_county",
        "school_district": school_district if school_district in {"", "Norwalk-La Mirada USD", "LAUSD"} else "",
    }
    update_job(conn, job_id, {"permits_json": json.dumps(payload)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Permit+fees+saved#permits", status_code=303)


@app.post("/jobs/{job_id}/conditions")
def save_conditions(
    request: Request,
    job_id: str,
    crew_size: str = Form("3"),
    potty: str = Form(""),
    dumpster_swaps: str = Form(""),
    fence_ft: str = Form(""),
    supervision_rate: str = Form(""),
    benefits: str = Form(""),
    gl: str = Form(""),
):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    extras = _job_extras(row)
    try:
        crew = int(crew_size)
    except ValueError:
        crew = 3
    extras["crew_size"] = crew if crew > 0 else 3
    extras["gc"] = {
        "potty": bool(potty),
        "dumpster_swaps": dumpster_swaps.strip(),
        "fence_ft": fence_ft.strip(),
        "supervision_rate": supervision_rate.strip(),
    }
    extras["benefits"] = bool(benefits)
    extras["gl"] = bool(gl)
    update_job(conn, job_id, {"extras_json": json.dumps(extras)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Duration+saved#duration", status_code=303)


@app.post("/jobs/{job_id}/costbook")
async def save_costbook(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    form = await request.form()
    conditions = []
    for field, name in (
        ("condition_fire", "fire"),
        ("condition_liquefaction", "liquefaction"),
        ("condition_hillside", "hillside"),
        ("condition_flood", "flood"),
        ("condition_demolition", "demolition"),
    ):
        if form.get(field):
            conditions.append(name)
    extras = _job_extras(row)
    extras["costbook"] = {
        "finish": str(form.get("finish") or "mid"),
        "city": str(form.get("city") or "").strip(),
        "district": str(form.get("district") or "").strip(),
        "lacsd_district": str(form.get("lacsd_district") or "").strip(),
        "valuation": str(form.get("valuation") or "").strip(),
        "estimate_missing": "1" if form.get("estimate_missing") else "0",
        "include_subs": "1" if form.get("include_subs") else "0",
        "include_roof": "1" if form.get("include_roof") else "0",
        "conditions": conditions,
        "fire_level": str(form.get("fire_level") or ""),
        "plans_already_drawn": "1" if form.get("plans_already_drawn") else "0",
        "equipment_owned": [item["key"] for item in rental_catalog() if form.get(f"own:{item['key']}")],
        "scope_sprinklers": str(form.get("scope_sprinklers") or ""),
        "scope_structural": str(form.get("scope_structural") or ""),
        "scope_survey": str(form.get("scope_survey") or ""),
        "scope_soils": str(form.get("scope_soils") or ""),
        "scope_demolition": str(form.get("scope_demolition") or ""),
    }
    update_job(conn, job_id, {"extras_json": json.dumps(extras), "city": str(form.get("city") or row["city"] or "")})
    if "fire" in conditions:
        update_job(conn, job_id, {"fire_zone": 1})
    return RedirectResponse(f"/jobs/{job_id}?toast=Cost+book+saved#costbook", status_code=303)


@app.post("/jobs/{job_id}/exclusions")
def save_exclusions(request: Request, job_id: str, exclusions: str = Form(""), allowances: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    extras = _job_extras(row)
    extras["exclusions"] = [{"text": line.strip(), "on": True} for line in exclusions.splitlines() if line.strip()]
    parsed = []
    defaults = {item["name"]: item["overage"] for item in default_allowances()}
    for line in allowances.splitlines():
        if not line.strip():
            continue
        name, amount = (line.split("|", 1) + [""])[:2]
        parsed.append({"name": name.strip(), "amount": amount.strip(), "overage": defaults.get(name.strip(), "")})
    if parsed:
        extras["allowances"] = parsed
    update_job(conn, job_id, {"extras_json": json.dumps(extras)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Proposal+text+saved#proposal", status_code=303)


@app.post("/jobs/{job_id}/reprice")
def reprice(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    view = compose(conn, row, actor)
    compared = reprice_lines(view["lines"])
    compared["at"] = TODAY().isoformat()
    extras = _job_extras(row)
    history = list(extras.get("reprice_history") or [])
    history.append(compared)
    extras["reprice_history"] = history
    update_job(conn, job_id, {"extras_json": json.dumps(extras)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Reprice+saved#reprice", status_code=303)


@app.post("/jobs/{job_id}/contract")
def save_contract(
    request: Request,
    job_id: str,
    price: str = Form(""),
    down_payment: str = Form(""),
    schedule: str = Form(""),
    start_date: str = Form(""),
    completion_date: str = Form(""),
    senior: str = Form(""),
    service_repair: str = Form(""),
    buyer_initiated: str = Form(""),
    payment_before_done: str = Form(""),
    salesperson_applicable: str = Form(""),
    salesperson_name: str = Form(""),
    salesperson_registration: str = Form(""),
    manual: list[str] = Form(default=[]),
):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    payments = []
    for line in schedule.splitlines():
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        while len(parts) < 3:
            parts.append("")
        payments.append({"phase": parts[0], "amount": parts[1], "work_value": parts[2]})
    extras = _job_extras(row)
    extras["contract"] = {
        "price": price.strip(),
        "down_payment": down_payment.strip(),
        "payments": payments,
        "start_date": start_date.strip(),
        "completion_date": completion_date.strip(),
        "senior": bool(senior),
        "service_repair": bool(service_repair),
        "buyer_initiated": bool(buyer_initiated),
        "payment_before_done": bool(payment_before_done),
        "salesperson_applicable": bool(salesperson_applicable),
        "salesperson_name": salesperson_name.strip(),
        "salesperson_registration": salesperson_registration.strip(),
        "manual": {item: True for item in manual},
    }
    update_job(conn, job_id, {"extras_json": json.dumps(extras)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Contract+check+saved#contract", status_code=303)


@app.get("/jobs/{job_id}/contract.pdf")
def contract_pdf(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return Response(status_code=404)
    view = compose(conn, row, actor)
    dest = job_dir(job_id) / "ca-contract.pdf"
    write_contract_pdf(dest, view["contract"])
    return Response(dest.read_bytes(), media_type="application/pdf")


@app.post("/jobs/{job_id}/code")
def save_code(
    request: Request,
    job_id: str,
    sf: str = Form(""),
    climate_zone: str = Form(""),
    bedrooms: str = Form(""),
    sprinklers: str = Form(""),
    fuel_or_garage: str = Form(""),
    hvac: str = Form(""),
):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    payload = {
        "sf": sf.strip(),
        "climate_zone": climate_zone.strip(),
        "bedrooms": bedrooms if bedrooms in {"yes", "no"} else "",
        "sprinklers": sprinklers if sprinklers in {"yes", "no"} else "",
        "fuel_or_garage": fuel_or_garage if fuel_or_garage in {"yes", "no"} else "",
        "hvac": hvac if hvac in {"new", "extended"} else "",
    }
    update_job(conn, job_id, {"code_json": json.dumps(payload)})
    return RedirectResponse(f"/jobs/{job_id}?toast=Code+checklist+updated#code", status_code=303)


@app.post("/jobs/{job_id}/delete")
def remove_job(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    delete_job(conn, job_id)
    conn.execute("DELETE FROM sub_quotes WHERE company_id = ? AND job_id = ?", (actor["company_id"], job_id))
    conn.commit()
    folder = DATA / "jobs" / job_id
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    return RedirectResponse("/jobs?toast=Job+deleted", status_code=303)


@app.post("/jobs/{job_id}/price")
def choose_price(request: Request, job_id: str, code: str = Form(...), record_id: str = Form(""), your_price: str = Form(""), production: str = Form(""), wage: str = Form(""), waste: str = Form(""), exclude: str = Form(""), labor_out: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    choices = loads(row, "choices_json", {})
    production_map = loads(row, "production_json", {})
    waste_map = loads(row, "waste_json", {})
    excluded = set(loads(row, "excluded_json", []))
    labor_ex = set(loads(row, "labor_excluded_json", []))
    if record_id:
        choices[code] = record_id
    if your_price.strip():
        choices[code + ":your_price"] = your_price.strip()
    if production.strip():
        production_map[code] = production.strip()
    if wage.strip():
        production_map[code + ":wage"] = wage.strip()
    if waste.strip():
        waste_map[code] = waste.strip()
    if exclude == "1":
        excluded.add(code)
    else:
        excluded.discard(code)
    if labor_out == "1":
        labor_ex.add(code)
    else:
        labor_ex.discard(code)
    update_job(conn, job_id, {
        "choices_json": json.dumps(choices),
        "production_json": json.dumps(production_map),
        "waste_json": json.dumps(waste_map),
        "excluded_json": json.dumps(sorted(excluded)),
        "labor_excluded_json": json.dumps(sorted(labor_ex)),
    })
    return RedirectResponse(f"/jobs/{job_id}#takeoff", status_code=303)


@app.post("/jobs/{job_id}/waste")
def save_waste(request: Request, job_id: str, code: str = Form(...), waste: str = Form(""), back: str = Form("takeoff")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    waste_map = loads(row, "waste_json", {}) or {}
    if waste.strip():
        waste_map[code] = waste.strip()
    else:
        waste_map.pop(code, None)
    update_job(conn, job_id, {"waste_json": json.dumps(waste_map)})
    anchor = "pricing" if back == "pricing" else "takeoff"
    return RedirectResponse(f"/jobs/{job_id}#{anchor}", status_code=303)


@app.post("/jobs/{job_id}/checklist")
def checklist(request: Request, job_id: str, item_id: str = Form(...), state: str = Form("open")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    states = loads(row, "checklist_json", {})
    states[item_id] = state
    update_job(conn, job_id, {"checklist_json": json.dumps(states)})
    return RedirectResponse(f"/jobs/{job_id}#checklist", status_code=303)


@app.post("/jobs/{job_id}/actuals")
async def save_cost_actuals(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    form = await request.form()
    payload, error = parse_actuals_form(form)
    if error:
        return RedirectResponse(f"/jobs/{job_id}?toast={_toast(error)}#actuals", status_code=303)
    history = history_for_company(list_jobs(conn, actor["company_id"]), actor)
    ready = bool(actor.get("offer_calibration", 1)) and bool(calibration_factors(history))
    if ready:
        use_calibration = 1 if str(form.get("use_calibration") or "") == "1" else 0
    else:
        use_calibration = int(row["use_calibration"] or 0)
    update_job(conn, job_id, {"cost_actuals_json": json.dumps(payload), "use_calibration": use_calibration})
    return RedirectResponse(f"/jobs/{job_id}?toast=Actuals+saved#actuals", status_code=303)


UPLOAD_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff"}
READ_NOTE = {
    "text": "Read from the PDF text. Check every field before saving.",
    "ocr": "Read with OCR. Check every field before saving.",
    "none": "No text was read from this file. The fields are blank. Nothing was guessed.",
}


def _toast(text: str) -> str:
    from urllib.parse import quote
    return quote(text)


def _store_upload(company_id: int, kind: str, stem: str, filename: str, raw: bytes):
    suffix = Path(filename or "").suffix.lower()
    if suffix not in UPLOAD_SUFFIXES:
        return None, "Upload a PDF or an image."
    if not raw:
        return None, "That file was empty."
    if len(raw) > 15_000_000:
        return None, "That file is larger than 15 MB."
    folder = DATA / "companies" / str(company_id) / kind
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{stem}{suffix}"
    dest.write_bytes(raw)
    return dest, ""


def _safe_file(stored: str) -> Path | None:
    if not stored:
        return None
    path = Path(stored).resolve()
    root = DATA.resolve()
    if root not in path.parents or not path.is_file():
        return None
    return path


def _media(path: Path) -> str:
    return {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(path.suffix.lower(), "application/octet-stream")


def _present_quote(quote: dict) -> dict:
    shown = dict(quote)
    shown["total_input"] = dollars_input(quote.get("total_cents"))
    items = []
    for item in quote.get("line_items") or []:
        qty = item.get("qty")
        items.append({
            **item,
            "amount_input": dollars_input(item.get("amount_cents")),
            "qty_input": "" if qty is None else f"{qty:g}",
        })
    shown["line_items"] = items
    shown["inclusions_text"] = "\n".join(quote.get("inclusions") or [])
    shown["exclusions_text"] = "\n".join(quote.get("exclusions") or [])
    return shown


def _quote_page(request, actor, conn, row, quote, error=""):
    result = loads(row, "result_json", {})
    line_trades = {canon(line.get("trade") or "") for line in (result.get("lines") or [])}
    others = [
        item for item in list_quotes(conn, actor["company_id"], row["id"])
        if item["status"] == "confirmed" and canon(item["trade"]) == canon(quote.get("trade") or "") and item["selected"] and item["id"] != quote["id"]
    ]
    use_on_job = bool(quote.get("selected")) or (quote.get("status") != "confirmed" and not others)
    image = _safe_file(quote.get("source_file") or "")
    return render(
        request, "quote_confirm.html", "Confirm sub quote", actor, page="jobs",
        job=row, quote=_present_quote(quote), error=error,
        flags=quote_flags(quote, line_trades, TODAY()),
        read_note=READ_NOTE.get(quote.get("read_method") or "", READ_NOTE["none"]),
        use_on_job=use_on_job,
        image_url=f"/jobs/{row['id']}/quotes/{quote['id']}/file" if image and image.suffix.lower() != ".pdf" else "",
        file_url=f"/jobs/{row['id']}/quotes/{quote['id']}/file" if image else "",
    )


@app.post("/jobs/{job_id}/quotes")
async def upload_quote(request: Request, job_id: str, file: UploadFile = File(...)):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    quote_id = new_quote_id()
    raw = await file.read()
    dest, error = _store_upload(actor["company_id"], "quotes", quote_id, file.filename or "", raw)
    if error:
        return RedirectResponse(f"/jobs/{job_id}?toast={_toast(error)}#quotes", status_code=303)
    parsed = read_quote_upload(dest)
    insert_quote(conn, {
        "id": quote_id,
        "company_id": actor["company_id"],
        "job_id": job_id,
        "status": "draft",
        "selected": 0,
        "sub_name": parsed["sub_name"],
        "trade": parsed["trade"],
        "quote_date": parsed["quote_date"],
        "total_cents": parsed["total_cents"],
        "line_items": parsed["line_items"],
        "inclusions": parsed["inclusions"],
        "exclusions": parsed["exclusions"],
        "source_file": str(dest),
        "read_method": parsed["read_method"],
        "created": datetime.utcnow().isoformat(timespec="seconds"),
    })
    return RedirectResponse(f"/jobs/{job_id}/quotes/{quote_id}", status_code=303)


@app.get("/jobs/{job_id}/quotes/{quote_id}", response_class=HTMLResponse)
def quote_confirm(request: Request, job_id: str, quote_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    quote = get_quote(conn, quote_id)
    if not row or not quote or quote["company_id"] != actor["company_id"] or quote["job_id"] != job_id:
        return missing(request, actor)
    return _quote_page(request, actor, conn, row, quote)


@app.post("/jobs/{job_id}/quotes/{quote_id}")
async def save_quote(request: Request, job_id: str, quote_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    quote = get_quote(conn, quote_id)
    if not row or not quote or quote["company_id"] != actor["company_id"] or quote["job_id"] != job_id:
        return missing(request, actor)
    form = await request.form()
    parsed, error = quote_form(form)
    if error:
        draft = dict(quote)
        draft.update(parsed or {})
        if not parsed:
            draft["sub_name"] = str(form.get("sub_name") or "")
            draft["trade"] = str(form.get("trade") or "")
            draft["quote_date"] = str(form.get("quote_date") or "")
        return _quote_page(request, actor, conn, row, draft, error)
    selected = 1 if form.get("use_on_job") else 0
    update_quote(conn, quote_id, {
        "status": "confirmed",
        "selected": 0,
        "sub_name": parsed["sub_name"],
        "trade": parsed["trade"],
        "quote_date": parsed["quote_date"],
        "total_cents": parsed["total_cents"],
        "line_items_json": json.dumps(parsed["line_items"]),
        "inclusions_json": json.dumps(parsed["inclusions"]),
        "exclusions_json": json.dumps(parsed["exclusions"]),
    })
    if selected:
        select_quote(conn, actor["company_id"], job_id, quote_id)
    return RedirectResponse(f"/jobs/{job_id}?toast=Quote+saved#quotes", status_code=303)


@app.post("/jobs/{job_id}/quotes/{quote_id}/use")
def use_quote(request: Request, job_id: str, quote_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    if not select_quote(conn, actor["company_id"], job_id, quote_id):
        return missing(request, actor)
    return RedirectResponse(f"/jobs/{job_id}?toast=Quote+used+on+this+job#quotes", status_code=303)


@app.get("/jobs/{job_id}/quotes/{quote_id}/file")
def quote_file(request: Request, job_id: str, quote_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    quote = get_quote(conn, quote_id)
    if not row or not quote or quote["company_id"] != actor["company_id"] or quote["job_id"] != job_id:
        return Response(status_code=404)
    path = _safe_file(quote.get("source_file") or "")
    if not path:
        return Response(status_code=404)
    return Response(path.read_bytes(), media_type=_media(path))


@app.post("/jobs/{job_id}/reference")
def load_reference(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not owned_job(conn, actor, job_id):
        return missing(request, actor)
    payload = json.loads((ROOT / "samples" / "references" / "oakland-studio-author.json").read_text())
    update_job(conn, job_id, {"reference_json": json.dumps(payload)})
    return RedirectResponse(f"/jobs/{job_id}#overview", status_code=303)


@app.post("/jobs/{job_id}/baseline")
def baseline(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    key = os.environ.get("BIDCHECK_LLM_API_KEY", "")
    model = os.environ.get("BIDCHECK_LLM_MODEL", "")
    if not key or not model:
        update_job(conn, job_id, {"baseline_json": json.dumps({"ok": False, "error": "No model API key is set. Nothing was estimated."})})
        return RedirectResponse(f"/jobs/{job_id}#overview", status_code=303)
    plan = job_dir(job_id) / "plan.pdf"
    import pymupdf
    doc = pymupdf.open(plan)
    text = "\n".join(page.get_text("text") for page in doc)[:50000]
    doc.close()
    prompt = (
        "You are reading a construction plan set. Return JSON only, an array of objects with item, quantity, unit "
        f"for the {row['trade']} trade. Do not explain.\n\n{text}"
    )
    base = os.environ.get("BIDCHECK_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    response = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0},
        timeout=120,
    )
    update_job(conn, job_id, {"baseline_json": json.dumps({"ok": response.status_code == 200, "body": response.text[:20000]})})
    return RedirectResponse(f"/jobs/{job_id}#overview", status_code=303)


@app.get("/jobs/{job_id}.csv")
def csv_out(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return Response(status_code=404)
    view = compose(conn, row, actor)
    return Response(job_csv(view), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{job_id}.csv"'})


@app.get("/jobs/{job_id}/contractor.pdf")
def contractor_pdf(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return Response(status_code=404)
    view = compose(conn, row, actor)
    dest = job_dir(job_id) / "contractor.pdf"
    write_contractor_pdf(view, dest)
    return Response(dest.read_bytes(), media_type="application/pdf")


def _proposal_model(conn, row, user):
    view = compose(conn, row, user)
    if view["bid_cents"] is None:
        return None, "Bid is not calculated. Unpriced lines are still in the total, or overhead, contingency, and profit are blank."
    if row["kind"] == "import" and not row["acknowledge"]:
        return None, "The stated total does not match the lines. Acknowledge the recomputed total before a client proposal."
    library = [item["text"] for item in (view.get("extras") or {}).get("exclusions") or [] if item.get("on") and item.get("text")]
    exclusions = list(view["exclusions"] or []) + library
    model = build_client(
        view["lines"],
        view["bid_cents"],
        company_for_client(user) if isinstance(user, dict) else {"company": user["company"], "license_no": user["license_no"]},
        row["valid_through"],
        exclusions or ["Work not listed above is not included."],
    )
    model["allowances"] = [
        item for item in (view.get("extras") or {}).get("allowances") or []
        if str(item.get("amount") or "").strip()
    ]
    return model, ""


@app.get("/jobs/{job_id}/proposal", response_class=HTMLResponse)
def proposal(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return HTMLResponse("Missing job", status_code=404)
    model, reason = _proposal_model(conn, row, actor)
    if model is None:
        return HTMLResponse(f"<p>{reason}</p><p><a href='/jobs/{job_id}'>Back</a></p>")
    return HTMLResponse(client_html(model))


@app.get("/jobs/{job_id}/proposal.pdf")
def proposal_pdf(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return HTMLResponse("Missing job", status_code=404)
    model, reason = _proposal_model(conn, row, actor)
    if model is None:
        return HTMLResponse(reason, status_code=400)
    dest = job_dir(job_id) / "proposal.pdf"
    write_client_pdf(model, dest)
    return Response(dest.read_bytes(), media_type="application/pdf")


@app.get("/jobs/{job_id}/compare", response_class=HTMLResponse)
def compare(request: Request, job_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = owned_job(conn, actor, job_id)
    if not row:
        return missing(request, actor)
    view = compose(conn, row, actor)
    model, reason = _proposal_model(conn, row, actor)
    view["proposal_html"] = client_html(model) if model else ""
    view["proposal_block"] = reason
    view.pop("title", None)
    return render(request, "compare.html", "Both views", actor, page="jobs", **view)


@app.get("/account/logo")
def account_logo(request: Request):
    actor, _conn, denied = gate(request)
    if denied:
        return denied
    path = Path(actor["logo_path"] or "")
    if not path.is_file():
        return Response(status_code=404)
    media = "image/png"
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        media = "image/jpeg"
    elif path.suffix.lower() == ".webp":
        media = "image/webp"
    return Response(path.read_bytes(), media_type=media)


@app.get("/prices", response_class=HTMLResponse)
def prices(request: Request):
    actor, _conn, denied = gate(request)
    if denied:
        return denied
    catalog = load_catalog()
    log_path = DATA / "fetch_log.json"
    if not log_path.exists():
        log_path = ROOT / "data" / "fetch_log.json"
    log = json.loads(log_path.read_text())
    trends = ppi_summary()
    return render(
        request, "prices.html", "Price Book", actor, page="prices", catalog=catalog, log=log, today=TODAY(),
        is_stale=is_stale, permit_fees=load_fees(), materials=load_materials(), labor_extras=labor_extras(),
        wages=wage_table(), burden=burden_rows(), hours=hour_rows(), trends=trends,
        ppi_note=PPI_NOTE, ppi_next=NEXT_PPI_RELEASE, ppi_schedule=PPI_SCHEDULE,
        ppi_month=trends[0]["latest_month"] if trends else "",
        ppi_preliminary=trends[0].get("latest_preliminary") if trends else "",
        nahb=nahb_markup(),
        sample_jobs=sample_job_waterfall(),
        research_jobs=reprice_samples(),
    )


def _present_invoice(invoice: dict) -> dict:
    shown = dict(invoice)
    items = price_book_items()
    lines = []
    for line in invoice.get("lines") or []:
        suggestions = rank_matches(line.get("description") or "", items)
        chosen = line.get("match_item") or line.get("suggested_item") or ""
        if chosen and not any(item["item"] == chosen for item in suggestions):
            suggestions.insert(0, {"item": chosen, "spec": "", "unit": "", "score": line.get("suggested_score") or 0})
        qty = line.get("qty")
        lines.append({
            **line,
            "suggestions": suggestions,
            "chosen": chosen,
            "price_input": dollars_input(line.get("unit_price_cents")),
            "qty_input": "" if qty is None else f"{qty:g}",
        })
    shown["lines"] = lines
    return shown


def _invoice_rows(conn, company_id: int, today: date):
    book = {item["item"]: item for item in price_book_items() if item.get("item")}
    chosen = confirmed_prices(conn, company_id)
    drafts = []
    rows = []
    for invoice in list_invoices(conn, company_id):
        if invoice["status"] != "confirmed":
            drafts.append(invoice)
            continue
        for line in invoice["lines"]:
            public = book.get(line["match_item"]) if line["match_confirmed"] else None
            hit = chosen.get(line["match_item"]) if line["match_confirmed"] else None
            in_use = bool(
                hit
                and hit.get("unit_price_cents") == line["unit_price_cents"]
                and hit.get("invoice_date") == invoice["invoice_date"]
                and hit.get("supplier") == invoice["supplier"]
            )
            rows.append({
                "description": line["description"],
                "sku": line["sku"],
                "qty": line["qty"],
                "unit": line["unit"],
                "unit_price_cents": line["unit_price_cents"],
                "label": invoice_label(invoice["supplier"], invoice["invoice_date"]),
                "age_label": age_label(invoice["invoice_date"], today),
                "age_days": age_days(invoice["invoice_date"], today),
                "public_price": None if not public or public.get("no_price") or not public.get("avg") else public.get("avg"),
                "public_unit": "" if not public else public.get("unit") or "",
                "match_item": line["match_item"] if line["match_confirmed"] else "",
                "in_use": in_use,
            })
    return drafts, rows


@app.get("/prices/mine", response_class=HTMLResponse)
def my_prices(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    drafts, rows = _invoice_rows(conn, actor["company_id"], TODAY())
    return render(request, "my_prices.html", "My prices", actor, page="prices", drafts=drafts, rows=rows, money=money)


@app.post("/prices/mine")
async def upload_invoice(request: Request, file: UploadFile = File(...)):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    invoice_id = new_invoice_id()
    raw = await file.read()
    dest, error = _store_upload(actor["company_id"], "invoices", invoice_id, file.filename or "", raw)
    if error:
        return RedirectResponse(f"/prices/mine?toast={_toast(error)}", status_code=303)
    parsed = read_invoice_upload(dest)
    insert_invoice(conn, {
        "id": invoice_id,
        "company_id": actor["company_id"],
        "status": "draft",
        "supplier": parsed["supplier"],
        "invoice_date": parsed["invoice_date"],
        "source_file": str(dest),
        "read_method": parsed["read_method"],
        "created": datetime.utcnow().isoformat(timespec="seconds"),
        "lines": [
            {
                "description": line["description"],
                "sku": line.get("sku") or "",
                "qty": line.get("qty"),
                "unit": line.get("unit") or "",
                "unit_price_cents": line.get("unit_price_cents"),
                "match_item": "",
                "match_confirmed": 0,
                "suggested_item": line.get("suggested_item") or "",
                "suggested_score": line.get("suggested_score") or 0,
            }
            for line in parsed["lines"]
        ],
    })
    return RedirectResponse(f"/prices/mine/{invoice_id}", status_code=303)


@app.get("/prices/mine/{invoice_id}", response_class=HTMLResponse)
def invoice_confirm(request: Request, invoice_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    invoice = get_invoice(conn, invoice_id)
    if not invoice or invoice["company_id"] != actor["company_id"]:
        return missing(request, actor, "That invoice is not on this account.")
    image = _safe_file(invoice.get("source_file") or "")
    return render(
        request, "invoice_confirm.html", "Confirm invoice", actor, page="prices",
        invoice=_present_invoice(invoice), error="",
        read_note=READ_NOTE.get(invoice.get("read_method") or "", READ_NOTE["none"]),
        image_url=f"/prices/mine/{invoice_id}/file" if image and image.suffix.lower() != ".pdf" else "",
        file_url=f"/prices/mine/{invoice_id}/file" if image else "",
    )


@app.post("/prices/mine/{invoice_id}")
async def save_invoice(request: Request, invoice_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    invoice = get_invoice(conn, invoice_id)
    if not invoice or invoice["company_id"] != actor["company_id"]:
        return missing(request, actor, "That invoice is not on this account.")
    form = await request.form()
    parsed, error = invoice_form(form, book_names())
    if error:
        shown = _present_invoice(invoice)
        shown["supplier"] = str(form.get("supplier") or invoice["supplier"])
        shown["invoice_date"] = str(form.get("invoice_date") or invoice["invoice_date"])
        image = _safe_file(invoice.get("source_file") or "")
        return render(
            request, "invoice_confirm.html", "Confirm invoice", actor, page="prices",
            invoice=shown, error=error,
            read_note=READ_NOTE.get(invoice.get("read_method") or "", READ_NOTE["none"]),
            image_url=f"/prices/mine/{invoice_id}/file" if image and image.suffix.lower() != ".pdf" else "",
            file_url=f"/prices/mine/{invoice_id}/file" if image else "",
        )
    replace_lines(conn, invoice_id, actor["company_id"], parsed, parsed["lines"])
    return RedirectResponse("/prices/mine?toast=Invoice+saved", status_code=303)


@app.get("/prices/mine/{invoice_id}/file")
def invoice_file(request: Request, invoice_id: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    invoice = get_invoice(conn, invoice_id)
    if not invoice or invoice["company_id"] != actor["company_id"]:
        return Response(status_code=404)
    path = _safe_file(invoice.get("source_file") or "")
    if not path:
        return Response(status_code=404)
    return Response(path.read_bytes(), media_type=_media(path))


@app.get("/metrics", response_class=HTMLResponse)
def metrics(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    cards = []
    for row in list_jobs(conn, actor["company_id"]):
        ref = loads(row, "reference_json", None)
        if not ref:
            continue
        view = compose(conn, row, actor)
        cards.append({"job": row, "score": score_lines(view["lines"], ref.get("lines") or []), "label": ref.get("label"), "baseline": loads(row, "baseline_json", None)})
    return render(request, "metrics.html", "Metrics", actor, page="winloss", cards=cards)


@app.get("/winloss", response_class=HTMLResponse)
def winloss(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    job_cards(conn, actor)
    jobs = all_jobs(conn, actor["company_id"])
    groups = {}
    for job in jobs:
        key = job["project_type"] or "unset"
        groups.setdefault(key, []).append(job)
    summary = []
    for key, rows in groups.items():
        won = [job for job in rows if job["status"] == "won"]
        real = [job for job in won if not job["demo"] and job["sqft"] and job["bid_cents"]]
        demo = [job for job in won if job["demo"] and job["sqft"] and job["bid_cents"]]
        use = real if len(real) >= 3 else demo if len(demo) >= 3 else []
        psf = [job["bid_cents"] / 100 / job["sqft"] for job in use]
        counts = status_counts(rows)
        summary.append({
            "type": key,
            "won": counts["won"],
            "lost": counts["lost"],
            "sent": counts["sent"],
            "draft": counts["draft"],
            "history": {"low": min(psf), "high": max(psf), "demo": bool(use and use[0]["demo"]), "n": len(use)} if len(use) >= 3 else None,
        })
    return render(request, "winloss.html", "Win / Loss", actor, page="winloss", summary=summary)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_alias():
    return RedirectResponse("/", status_code=303)


@app.post("/dashboard/demo")
def demo_rows(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    samples = [
        ("DEMO — fictional addition, not a real job", 880, 30000000, {"framing": 8000000, "concrete": 4000000, "drywall": 3000000, "other": 12000000}),
        ("DEMO — fictional addition 2, not a real job", 1000, 40000000, {"framing": 10000000, "concrete": 6000000, "drywall": 4000000, "other": 16000000}),
        ("DEMO — fictional addition 3, not a real job", 600, 21000000, {"framing": 6000000, "concrete": 3000000, "drywall": 2000000, "other": 9000000}),
    ]
    for name, sqft, bid, actuals_map in samples:
        job = blank_job(
            actor["id"], actor["company_id"], name=name, kind="import", trade="", project_type="addition",
            area_tier="green_addition", sqft=sqft, status="won", demo=1, bid_cents=bid,
            result_json=json.dumps({"lines": [], "meta": {"demo": True}}), actuals_json=json.dumps(actuals_map),
        )
        save_job(conn, job)
    return RedirectResponse("/winloss?toast=DEMO+rows+added", status_code=303)


@app.get("/import")
def import_form():
    return RedirectResponse("/jobs/new", status_code=303)


@app.post("/import")
async def import_post(request: Request, file: UploadFile | None = File(None), pasted: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    text = pasted
    if file and file.filename:
        text = (await file.read()).decode("utf-8", "replace")
    if not text.strip():
        text = (ROOT / "samples" / "fixtures" / "880sf-addition-la-wui.csv").read_text()
    meta, lines = parse_import(text)
    job = blank_job(
        actor["id"],
        actor["company_id"],
        name=meta.get("project") or "Imported estimate",
        kind="import",
        trade="",
        project_type=meta.get("project_type") or "addition",
        area_tier=meta.get("area_tier") or "green_addition",
        sqft=float(meta["sqft"]) if meta.get("sqft") else None,
        fire_zone=1 if "wui" in (meta.get("project") or "").lower() else 0,
        validity_days=actor["validity_days"] or 30,
    )
    job["result_json"] = json.dumps({"lines": lines, "meta": meta, "conflicts": [], "notes": [meta.get("anonymized") or ""]})
    save_job(conn, job)
    return RedirectResponse(f"/jobs/{job['id']}", status_code=303)


def _owned_equipment(actor) -> set[str]:
    if not isinstance(actor, dict):
        return set()
    try:
        raw = json.loads(actor.get("equipment_json") or "{}")
    except json.JSONDecodeError:
        return set()
    return {key for key, value in raw.items() if value}


def _insurance(actor) -> dict:
    raw = actor.get("insurance_json") if isinstance(actor, dict) else "{}"
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _crew_trades(actor) -> list[dict]:
    crew = _crew(actor)
    trades = []
    seen = set()
    for row in wage_table():
        occupation = (row.get("oews") or {}).get("occupation") or ""
        if not occupation or occupation in seen:
            continue
        seen.add(occupation)
        trades.append({"occupation": occupation, "label": row["trade"], "rate": crew.get(occupation, "")})
    return trades


def _settings_page(request, actor, conn, tab, error="", status_code=200):
    return render(
        request, "settings.html", "Settings", actor, status_code=status_code, page="settings", tab=tab, error=error,
        people=list_company_users(conn, actor["company_id"]),
        invites=list_invites(conn, actor["company_id"]),
        crew_trades=_crew_trades(actor),
        cited=cited_defaults(),
        insurance=_insurance(actor),
        wc_rates=wc_table(),
        rentals=rental_catalog(),
        owned_equipment=_owned_equipment(actor),
    )


@app.get("/settings")
def settings_root():
    return RedirectResponse("/settings/profile", status_code=303)


@app.get("/settings/{tab}", response_class=HTMLResponse)
def settings_tab(request: Request, tab: str):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if tab not in {"profile", "company", "defaults", "team", "security"}:
        return RedirectResponse("/settings/profile", status_code=303)
    return _settings_page(request, actor, conn, tab)


@app.post("/settings/profile")
def save_profile(request: Request, name: str = Form(""), email: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    cleaned = clean_email(email)
    if not name.strip() or not cleaned:
        return _settings_page(request, actor, conn, "profile", "Name and a valid email are required.", 400)
    other = get_user_by_email(conn, cleaned)
    if other and other["id"] != actor["id"]:
        return _settings_page(request, actor, conn, "profile", "That email already has an account.", 400)
    update_user(conn, actor["id"], {"name": name.strip(), "email": cleaned})
    return RedirectResponse("/settings/profile?toast=Profile+saved", status_code=303)


@app.post("/settings/company")
async def save_company(request: Request, company: str = Form(""), license_no: str = Form(""), phone: str = Form(""), address: str = Form(""), logo: UploadFile | None = File(None)):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    if not company.strip():
        return _settings_page(request, actor, conn, "company", "Company name is required.", 400)
    fields = {"name": company.strip(), "license_no": license_no.strip(), "phone": phone.strip(), "address": address.strip()}
    if logo and logo.filename:
        raw = await logo.read()
        suffix = Path(logo.filename).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            return _settings_page(request, actor, conn, "company", "Use a PNG, JPEG, or WebP logo.", 400)
        if len(raw) > 2_000_000:
            return _settings_page(request, actor, conn, "company", "Logo must be under 2 MB.", 400)
        folder = DATA / "companies" / str(actor["company_id"])
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"logo{'.jpg' if suffix == '.jpeg' else suffix}"
        dest.write_bytes(raw)
        fields["logo_path"] = str(dest)
    update_company(conn, actor["company_id"], fields)
    return RedirectResponse("/settings/company?toast=Company+saved", status_code=303)


@app.post("/settings/defaults")
async def save_defaults(request: Request):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    form = await request.form()
    wage_basis = str(form.get("wage_basis") or "")
    if wage_basis not in {"", "public", "private"}:
        wage_basis = ""
    try:
        days = int(form.get("validity_days") or 30)
    except ValueError:
        days = 30
    if days <= 0:
        days = 30
    crew = {}
    for key, value in form.items():
        if not str(key).startswith("crew:"):
            continue
        text = str(value).strip()
        if text:
            crew[str(key).split(":", 1)[1]] = text
    update_company(conn, actor["company_id"], {
        "overhead": str(form.get("overhead") or "").strip(),
        "contingency": str(form.get("contingency") or "").strip(),
        "profit": str(form.get("profit") or "").strip(),
        "validity_days": days,
        "wage_basis": wage_basis,
        "burden_pct": str(form.get("burden_pct") or "").strip(),
        "crew_json": json.dumps(crew),
        "offer_calibration": 1 if form.get("offer_calibration") else 0,
        "equipment_json": json.dumps({
            item["key"]: bool(form.get(f"own:{item['key']}"))
            for item in rental_catalog()
        }),
        "markup_mode": "cited" if form.get("use_cited") else "custom",
        "insurance_json": json.dumps({
            "wc_rate_per_100": str(form.get("wc_rate_per_100") or "").strip(),
            "experience_mod": str(form.get("experience_mod") or "").strip(),
            "wc_trade": str(form.get("wc_trade") or "").strip(),
            "payroll": str(form.get("wc_payroll") or "").strip(),
            "gl_on_job": str(form.get("gl_on_job") or "").strip(),
        }),
    })
    return RedirectResponse("/settings/defaults?toast=Bid+defaults+saved", status_code=303)


@app.post("/settings/team")
def save_invite(request: Request, email: str = Form(""), role: str = Form("member")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    cleaned = clean_email(email)
    if not cleaned:
        return _settings_page(request, actor, conn, "team", "Enter an email address.", 400)
    if role not in {"member", "owner"}:
        role = "member"
    add_invite(conn, actor["company_id"], cleaned, role)
    return RedirectResponse("/settings/team?toast=Invitation+recorded.+No+email+was+sent.", status_code=303)


@app.post("/settings/security")
def save_password(request: Request, current: str = Form(""), password: str = Form(""), confirm: str = Form("")):
    actor, conn, denied = gate(request)
    if denied:
        return denied
    row = get_user_by_email(conn, actor["email"])
    if not row or not verify_password(current, row["password_hash"] or ""):
        return _settings_page(request, actor, conn, "security", "Current password does not match.", 400)
    if len(password) < 8 or password != confirm:
        return _settings_page(request, actor, conn, "security", "New password must be at least 8 characters and match the confirmation.", 400)
    update_user(conn, actor["id"], {"password_hash": hash_password(password)})
    return RedirectResponse("/settings/security?toast=Password+changed", status_code=303)
