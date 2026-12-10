"""Bid-check report. Run from the repo root: uvicorn app.main:app"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.checklist import applicable, exclusion_lines
from app.db import connect, ensure_user, get_job, list_jobs, loads, save_job, update_job, update_user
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
from app.money import money, protected_bid, sanity, score_lines, waterfall
from app.pricing import PRICE_PATH, find_benchmark, history_range, is_stale, load_catalog, validity_warnings

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("BIDCHECK_DATA", ROOT / "data"))
DB_PATH = DATA / "bidcheck.db"
app = FastAPI(title="Bid-check")
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")
TODAY = date.today


def db():
    return connect(DB_PATH)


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


def blank_job(user_id: int, **extra):
    today = TODAY()
    days = extra.pop("validity_days", 30)
    base = {
        "id": new_id(),
        "user_id": user_id,
        "name": "",
        "kind": "takeoff",
        "trade": "framing",
        "project_type": "",
        "area_tier": "",
        "sqft": None,
        "fire_zone": 0,
        "status": "pending",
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
    }
    base.update(extra)
    return base


def all_jobs(conn):
    rows = []
    for row in list_jobs(conn):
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
    today = TODAY()
    valid = datetime.strptime(row["valid_through"], "%Y-%m-%d").date() if row["valid_through"] else today
    created = datetime.fromisoformat(row["created"]).date() if row["created"] else today
    window = max((valid - created).days, 1)
    history = history_range(all_jobs(conn), row["project_type"])
    published = find_benchmark(catalog, row["project_type"], row["area_tier"]) if row["project_type"] and row["area_tier"] else None
    benchmark = history or published
    oh, cont, profit = pct(user["overhead"]), pct(user["contingency"]), pct(user["profit"])
    percents_set = None not in (oh, cont, profit)
    waterfall_active = False
    if row["kind"] == "import":
        scope_direct = sum(line["amount_cents"] for line in lines if line.get("code") != "contingency")
        full_direct = sum(line["amount_cents"] for line in lines)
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
    actual_total = sum(int(value) for value in actuals.values()) if actuals else None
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
        "realized": realized,
        "title": row["name"],
        "percents_set": percents_set,
        "is_stale": is_stale,
        "today": today,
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


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    conn = db()
    user = ensure_user(conn)
    jobs = list_jobs(conn)
    return templates.TemplateResponse(request, "home.html", {"user": user, "jobs": jobs, "catalog": load_catalog()})


@app.post("/settings")
def settings(company: str = Form(""), license_no: str = Form(""), overhead: str = Form(""), contingency: str = Form(""), profit: str = Form(""), wage_basis: str = Form(""), validity_days: int = Form(30)):
    conn = db()
    ensure_user(conn)
    update_user(conn, {"company": company, "license_no": license_no, "overhead": overhead, "contingency": contingency, "profit": profit, "wage_basis": wage_basis, "validity_days": validity_days})
    return RedirectResponse("/", status_code=303)


@app.post("/jobs/sample")
def sample(trade: str = Form("framing")):
    conn = db()
    user = ensure_user(conn)
    src = ROOT / "samples" / "plans" / "oakland-adu-studio.pdf"
    job = blank_job(user["id"], name="Oakland studio ADU", kind="takeoff", trade=trade, validity_days=user["validity_days"] or 30)
    folder = job_dir(job["id"])
    dest = folder / "plan.pdf"
    shutil.copy(src, dest)
    result = analyze_pdf(dest, folder / "crops")
    result["plan_name"] = "City of Oakland pre-approved studio ADU"
    job["result_json"] = json.dumps(result)
    job["sqft"] = result.get("footprint_sf")
    job["project_type"] = "adu"
    job["area_tier"] = "yd_adu"
    _relativize(result, job["id"])
    job["result_json"] = json.dumps(result)
    save_job(conn, job)
    return RedirectResponse(f"/jobs/{job['id']}", status_code=303)


@app.post("/jobs/upload")
async def upload(trade: str = Form("framing"), plan: UploadFile = File(...), spec: UploadFile | None = File(None)):
    conn = db()
    user = ensure_user(conn)
    job = blank_job(user["id"], name=plan.filename or "Plan set", kind="takeoff", trade=trade, validity_days=user["validity_days"] or 30)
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


def _relativize(result, job_id: str):
    for line in result.get("lines") or []:
        if line.get("crop"):
            line["crop"] = f"/jobs/{job_id}/file/{Path(line['crop']).name}"
    for conflict in result.get("conflicts") or []:
        for src in conflict.get("sources") or []:
            if src.get("crop"):
                src["crop"] = f"/jobs/{job_id}/file/{Path(src['crop']).name}"


@app.get("/jobs/{job_id}/file/{name}")
def crop(job_id: str, name: str):
    path = job_dir(job_id) / "crops" / name
    if not path.exists():
        return Response(status_code=404)
    return Response(path.read_bytes(), media_type="image/png")


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def report(request: Request, job_id: str):
    conn = db()
    user = ensure_user(conn)
    row = get_job(conn, job_id)
    if not row:
        return HTMLResponse("Missing job", status_code=404)
    view = compose(conn, row, user)
    view["request"] = request
    return templates.TemplateResponse(request, "report.html", view)


@app.post("/jobs/{job_id}/settings")
def job_settings(job_id: str, trade: str = Form(""), project_type: str = Form(""), area_tier: str = Form(""), sqft: str = Form(""), fire_zone: str = Form(""), valid_through: str = Form(""), status: str = Form("pending"), acknowledge: str = Form(""), use_waterfall: str = Form("")):
    fields = {"status": status or "pending", "acknowledge": 1 if acknowledge else 0, "use_waterfall": 1 if use_waterfall else 0, "fire_zone": 1 if fire_zone else 0}
    if trade:
        fields["trade"] = trade
    if project_type:
        fields["project_type"] = project_type
    if area_tier:
        fields["area_tier"] = area_tier
    if sqft.strip():
        fields["sqft"] = float(sqft)
    if valid_through:
        fields["valid_through"] = valid_through
    update_job(db(), job_id, fields)
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/price")
def choose_price(job_id: str, code: str = Form(...), record_id: str = Form(""), your_price: str = Form(""), production: str = Form(""), wage: str = Form(""), waste: str = Form(""), exclude: str = Form(""), labor_out: str = Form("")):
    conn = db()
    row = get_job(conn, job_id)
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
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/checklist")
def checklist(job_id: str, item_id: str = Form(...), state: str = Form("open")):
    conn = db()
    row = get_job(conn, job_id)
    states = loads(row, "checklist_json", {})
    states[item_id] = state
    update_job(conn, job_id, {"checklist_json": json.dumps(states)})
    return RedirectResponse(f"/jobs/{job_id}#checklist", status_code=303)


@app.post("/jobs/{job_id}/actuals")
def actuals(job_id: str, trade: str = Form(...), amount: str = Form(...)):
    conn = db()
    row = get_job(conn, job_id)
    data = loads(row, "actuals_json", {})
    data[trade] = int(round(float(amount) * 100))
    update_job(conn, job_id, {"actuals_json": json.dumps(data)})
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


def cents_of(amount: str) -> int:
    return int(round(float(amount) * 100))


@app.post("/jobs/{job_id}/reference")
def load_reference(job_id: str):
    payload = json.loads((ROOT / "samples" / "references" / "oakland-studio-author.json").read_text())
    update_job(db(), job_id, {"reference_json": json.dumps(payload)})
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/baseline")
def baseline(job_id: str):
    key = os.environ.get("BIDCHECK_LLM_API_KEY", "")
    model = os.environ.get("BIDCHECK_LLM_MODEL", "")
    if not key or not model:
        update_job(db(), job_id, {"baseline_json": json.dumps({"ok": False, "error": "No model API key is set. Nothing was estimated."})})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)
    conn = db()
    row = get_job(conn, job_id)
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
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@app.get("/jobs/{job_id}.csv")
def csv_out(job_id: str):
    conn = db()
    view = compose(conn, get_job(conn, job_id), ensure_user(conn))
    return Response(job_csv(view), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{job_id}.csv"'})


@app.get("/jobs/{job_id}/contractor.pdf")
def contractor_pdf(job_id: str):
    conn = db()
    view = compose(conn, get_job(conn, job_id), ensure_user(conn))
    dest = job_dir(job_id) / "contractor.pdf"
    write_contractor_pdf(view, dest)
    return Response(dest.read_bytes(), media_type="application/pdf")


def _proposal_model(conn, row, user):
    view = compose(conn, row, user)
    if view["bid_cents"] is None:
        return None, "Bid is not calculated. Unpriced lines are still in the total, or overhead, contingency, and profit are blank."
    if row["kind"] == "import" and not row["acknowledge"]:
        return None, "The stated total does not match the lines. Acknowledge the recomputed total before a client proposal."
    model = build_client(
        view["lines"],
        view["bid_cents"],
        {"company": user["company"], "license_no": user["license_no"]},
        row["valid_through"],
        view["exclusions"] or ["Work not listed above is not included."],
    )
    return model, ""


@app.get("/jobs/{job_id}/proposal", response_class=HTMLResponse)
def proposal(job_id: str):
    conn = db()
    user = ensure_user(conn)
    row = get_job(conn, job_id)
    model, reason = _proposal_model(conn, row, user)
    if model is None:
        return HTMLResponse(f"<p>{reason}</p><p><a href='/jobs/{job_id}'>Back</a></p>")
    return HTMLResponse(client_html(model))


@app.get("/jobs/{job_id}/proposal.pdf")
def proposal_pdf(job_id: str):
    conn = db()
    user = ensure_user(conn)
    row = get_job(conn, job_id)
    model, reason = _proposal_model(conn, row, user)
    if model is None:
        return HTMLResponse(reason, status_code=400)
    dest = job_dir(job_id) / "proposal.pdf"
    write_client_pdf(model, dest)
    return Response(dest.read_bytes(), media_type="application/pdf")


@app.get("/jobs/{job_id}/compare", response_class=HTMLResponse)
def compare(request: Request, job_id: str):
    conn = db()
    user = ensure_user(conn)
    row = get_job(conn, job_id)
    view = compose(conn, row, user)
    model, reason = _proposal_model(conn, row, user)
    view["proposal_html"] = client_html(model) if model else ""
    view["proposal_block"] = reason
    view["request"] = request
    return templates.TemplateResponse(request, "compare.html", view)


@app.get("/prices", response_class=HTMLResponse)
def prices(request: Request):
    conn = db()
    user = ensure_user(conn)
    catalog = load_catalog()
    log = json.loads((DATA / "fetch_log.json").read_text()) if (DATA / "fetch_log.json").exists() else json.loads((ROOT / "data" / "fetch_log.json").read_text())
    today = TODAY()
    return templates.TemplateResponse(request, "prices.html", {"request": request, "catalog": catalog, "log": log, "user": user, "today": today, "is_stale": is_stale})


@app.get("/metrics", response_class=HTMLResponse)
def metrics(request: Request):
    conn = db()
    user = ensure_user(conn)
    cards = []
    for row in list_jobs(conn):
        ref = loads(row, "reference_json", None)
        if not ref:
            continue
        view = compose(conn, row, user)
        cards.append({"job": row, "score": score_lines(view["lines"], ref.get("lines") or []), "label": ref.get("label"), "baseline": loads(row, "baseline_json", None)})
    return templates.TemplateResponse(request, "metrics.html", {"request": request, "cards": cards})


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    conn = db()
    user = ensure_user(conn)
    jobs = all_jobs(conn)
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
        summary.append({
            "type": key,
            "won": sum(1 for job in rows if job["status"] == "won"),
            "lost": sum(1 for job in rows if job["status"] == "lost"),
            "pending": sum(1 for job in rows if job["status"] == "pending"),
            "history": {"low": min(psf), "high": max(psf), "demo": bool(use and use[0]["demo"]), "n": len(use)} if len(use) >= 3 else None,
        })
    return templates.TemplateResponse(request, "dashboard.html", {"request": request, "jobs": list_jobs(conn), "summary": summary})


@app.post("/dashboard/demo")
def demo_rows():
    conn = db()
    user = ensure_user(conn)
    samples = [
        ("DEMO — fictional addition, not a real job", 880, 30000000, {"framing": 8000000, "concrete": 4000000, "drywall": 3000000, "other": 12000000}),
        ("DEMO — fictional addition 2, not a real job", 1000, 40000000, {"framing": 10000000, "concrete": 6000000, "drywall": 4000000, "other": 16000000}),
        ("DEMO — fictional addition 3, not a real job", 600, 21000000, {"framing": 6000000, "concrete": 3000000, "drywall": 2000000, "other": 9000000}),
    ]
    for name, sqft, bid, actuals in samples:
        job = blank_job(user["id"], name=name, kind="import", trade="", project_type="addition", area_tier="green_addition", sqft=sqft, status="won", demo=1, bid_cents=bid, result_json=json.dumps({"lines": [], "meta": {"demo": True}}), actuals_json=json.dumps(actuals))
        save_job(conn, job)
    return RedirectResponse("/dashboard", status_code=303)


@app.get("/import", response_class=HTMLResponse)
def import_form(request: Request):
    return templates.TemplateResponse(request, "import.html", {"request": request})


@app.post("/import")
async def import_post(file: UploadFile | None = File(None), pasted: str = Form("")):
    text = pasted
    if file and file.filename:
        text = (await file.read()).decode("utf-8", "replace")
    if not text.strip():
        sample = ROOT / "samples" / "fixtures" / "880sf-addition-la-wui.csv"
        text = sample.read_text()
    meta, lines = parse_import(text)
    conn = db()
    user = ensure_user(conn)
    job = blank_job(
        user["id"],
        name=meta.get("project") or "Imported estimate",
        kind="import",
        trade="",
        project_type=meta.get("project_type") or "addition",
        area_tier=meta.get("area_tier") or "green_addition",
        sqft=float(meta["sqft"]) if meta.get("sqft") else None,
        fire_zone=1 if "wui" in (meta.get("project") or "").lower() else 0,
        validity_days=user["validity_days"] or 30,
    )
    job["result_json"] = json.dumps({"lines": lines, "meta": meta, "conflicts": [], "notes": [meta.get("anonymized") or ""]})
    save_job(conn, job)
    return RedirectResponse(f"/jobs/{job['id']}", status_code=303)
