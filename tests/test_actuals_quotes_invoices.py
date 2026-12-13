"""Variance, calibration, sub quotes, invoice prices, and the client proposal."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from app.actuals import (
    accuracy_report,
    calibration_factors,
    cost_total,
    job_actuals_view,
    variance_row,
)
from app.invoices import apply_invoice_prices, parse_invoice, pick_latest
from app.quotes import parse_quote, quote_flags

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "ada@example.com"
PASSWORD = "correct-horse"

QUOTE_TEXT = """SUBCONTRACTOR QUOTE
Subcontractor: Rivera Electric
Trade: Electrical
Date: 2026-10-01
Total: $25,400.00

Line items:
Panel upgrade | 1 | ea | $4,200.00
Rough wiring | 1 | ea | $21,200.00

Inclusions:
- Permit for the electrical work
- Devices and cover plates

Exclusions:
- Drywall patching
- Painting
"""

INVOICE_TEXT = """Supplier: Home Depot
Date: 2026-11-20
SKU 100123456 | 2x4x8 lumber | 20 | lf | 0.62
SKU 555019 | 2x4x8 DF lumber studs | 10 | lf | 0.70
"""


def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("BIDCHECK_DATA", str(tmp_path))
    import app.main as main
    main.DATA = tmp_path
    main.DB_PATH = tmp_path / "bidcheck.db"
    return TestClient(main.app)


def signup(client, email=EMAIL):
    response = client.post(
        "/signup",
        data={"name": "Ada Owner", "email": email, "password": PASSWORD, "company": "Northwind Builders"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return response


def write_pdf(path: Path, text: str):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(48, 48, 560, 760), text, fontsize=12, fontname="helv")
    doc.save(path)
    doc.close()


def write_image(path: Path, text: str):
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1400)
    page.insert_textbox(pymupdf.Rect(40, 40, 960, 1360), text, fontsize=22, fontname="helv")
    page.get_pixmap(dpi=180).save(path)
    doc.close()


def lump(code, item, cents):
    return {
        "code": code,
        "trade": code,
        "item": item,
        "quantity": None,
        "unit": "",
        "amount_cents": cents,
        "lump": True,
        "kind": "lump",
        "bucket": "lump",
        "reason": "Synthetic fixture line.",
        "derivation": "Synthetic fixture.",
        "sheet": "",
        "page": None,
        "price_hint": None,
        "labor_hint": None,
    }


def add_job(email, *, name, lines, kind="import", trade="", sqft=1000):
    import app.main as main
    from app.db import get_user_by_email

    conn = main.db()
    user = get_user_by_email(conn, email)
    job = main.blank_job(
        user["id"], user["company_id"], name=name, kind=kind, trade=trade, sqft=sqft,
        project_type="addition", status="won", acknowledge=1, validity_days=30,
    )
    job["result_json"] = json.dumps({"lines": lines, "meta": {}, "conflicts": [], "notes": []})
    main.save_job(conn, job)
    return job["id"]


def actuals_body(dollars, *, calibrate=False, contract="20000"):
    body = {
        "mode": "by_trade",
        "complete": "1",
        "contract": contract,
        "trades": "framing",
        "materials:framing": dollars,
    }
    if calibrate:
        body["use_calibration"] = "1"
    return body


def test_variance_percent_dollars_and_per_square_foot():
    row = variance_row("framing", 1_000_000, 1_100_000, 1000, None, False)
    assert row["variance_cents"] == 100_000
    assert row["variance_pct"] == Decimal("10.0")
    assert row["variance_text"] == "$1,000.00"
    assert row["variance_pct_text"] == "+10.0%"
    assert row["estimate_psf"] == Decimal("10.00")
    assert row["actual_psf"] == Decimal("11.00")
    assert row["estimate_psf_text"] == "$10.00"
    assert row["actual_psf_text"] == "$11.00"
    missing = variance_row("electrical", None, 500, 1000, None, False)
    assert missing["variance_pct"] is None
    assert missing["variance_text"] == "—"
    assert cost_total({"materials_cents": 100, "labor_cents": 40, "subs_cents": 10, "fees_cents": 5, "other_cents": 1, "labor_hours": 3}) == 156


def _history(pairs):
    rows = []
    for estimate, actual in pairs:
        rows.append({
            "id": str(len(rows)),
            "sqft": 1000,
            "estimates": {"framing": estimate},
            "saved": {
                "mode": "by_trade",
                "complete": True,
                "contract_cents": None,
                "total": None,
                "trades": {"framing": {"materials_cents": actual, "labor_cents": 0, "subs_cents": 0, "fees_cents": 0, "other_cents": 0, "labor_hours": None}},
            },
        })
    return rows


def test_accuracy_median_and_calibration_needs_three_jobs():
    two = _history([(1_000_000, 1_100_000), (1_000_000, 800_000)])
    assert calibration_factors(two) == {}
    report = accuracy_report(two)
    assert report["jobs"] == 2
    assert report["overall_pct"] == Decimal("15.0")
    three = _history([(1_000_000, 1_100_000), (1_000_000, 800_000), (1_000_000, 1_300_000)])
    report = accuracy_report(three)
    assert report["jobs"] == 3
    assert report["overall_pct"] == Decimal("20.0")
    framing = report["by_trade"][0]
    assert framing["trade"] == "framing"
    assert framing["abs_pct"] == Decimal("20.0")
    assert framing["signed_pct"] == Decimal("10.0")
    assert framing["direction"] == "low"
    assert report["runs_low"] == ["Framing"]
    assert report["runs_high"] == []
    factor = calibration_factors(three)["framing"]
    assert factor["n"] == 3
    assert factor["factor"] == Decimal("1.10")
    assert factor["label"] == "from your past jobs (n=3)"
    hidden = job_actuals_view({"mode": "by_trade", "complete": True, "trades": {}}, {"framing": 1_000_000}, 1000, three, False, True, [])
    assert hidden["rows"][0]["calibrated_cents"] is None
    shown = job_actuals_view({"mode": "by_trade", "complete": True, "trades": {"framing": {"materials_cents": 1_300_000, "labor_cents": 0, "subs_cents": 0, "fees_cents": 0, "other_cents": 0}}}, {"framing": 1_000_000}, 1000, three, True, True, [])
    assert shown["rows"][0]["calibrated_cents"] == 1_100_000
    assert shown["rows"][0]["calibration_label"] == "from your past jobs (n=3)"
    assert job_actuals_view({}, {"framing": 1_000_000}, 1000, three, True, False, [])["factors"] == []
    high = _history([(1_000_000, 900_000), (1_000_000, 800_000), (1_000_000, 700_000)])
    assert accuracy_report(high)["runs_high"] == ["Framing"]
    assert accuracy_report(high)["runs_low"] == []


def test_quote_flags_stale_and_trade_overlap():
    flags = quote_flags(
        {"trade": "electrical", "quote_date": "2026-10-01", "exclusions": ["Drywall patching", "Painting"]},
        {"drywall", "painting"},
        date(2026, 12, 11),
    )
    assert any(flag["kind"] == "stale" and "older than 30 days" in flag["detail"] for flag in flags)
    assert any(flag["kind"] == "overlap" and "Drywall" in flag["detail"] and "on this job" in flag["detail"] for flag in flags)
    assert any(flag["kind"] == "overlap" and "Painting" in flag["detail"] for flag in flags)
    fresh = quote_flags({"trade": "electrical", "quote_date": "2026-12-01", "exclusions": ["Own electrical permit"]}, set(), date(2026, 12, 11))
    assert not any(flag["kind"] in {"stale", "overlap"} for flag in fresh)


def test_quote_parser_reads_printed_fields_only():
    parsed = parse_quote(QUOTE_TEXT)
    assert parsed["sub_name"] == "Rivera Electric"
    assert parsed["trade"] == "electrical"
    assert parsed["quote_date"] == "2026-10-01"
    assert parsed["total_cents"] == 2_540_000
    assert parsed["line_items"][0]["description"] == "Panel upgrade"
    assert parsed["line_items"][0]["amount_cents"] == 420_000
    assert "Permit for the electrical work" in parsed["inclusions"]
    assert "Drywall patching" in parsed["exclusions"]
    assert parse_quote("No amounts on this page.")["total_cents"] is None


def test_invoice_parser_and_latest_price_beats_public():
    parsed = parse_invoice(INVOICE_TEXT)
    assert parsed["supplier"] == "Home Depot"
    assert parsed["invoice_date"] == "2026-11-20"
    assert parsed["lines"][0]["sku"] == "100123456"
    assert parsed["lines"][0]["description"] == "2x4x8 lumber"
    assert parsed["lines"][0]["qty"] == 20
    assert parsed["lines"][0]["unit"] == "lf"
    assert parsed["lines"][0]["unit_price_cents"] == 62
    chosen = pick_latest([
        {"match_item": "2x4x8 lumber", "unit_price_cents": 40, "unit": "lf", "supplier": "Yard A", "invoice_date": "2026-10-01", "created": "2026-10-02"},
        {"match_item": "2x4x8 lumber", "unit_price_cents": 62, "unit": "lf", "supplier": "Home Depot", "invoice_date": "2026-11-20", "created": "2026-11-21"},
    ])
    assert chosen["2x4x8 lumber"]["unit_price_cents"] == 62
    line = {
        "item": "2x4x8 lumber",
        "code": "studs",
        "trade": "framing",
        "quantity": 100,
        "unit": "lf",
        "kind": "assembly",
        "material_cents": None,
        "labor_cents": None,
        "direct_cents": None,
        "price_label": "needs price",
        "price_record": None,
        "material_ref": {"item": "2x4x8 lumber", "avg": "0.483", "unit": "$/lf", "no_price": False},
    }
    apply_invoice_prices([line], chosen, date(2026, 12, 11))
    assert line["material_cents"] == 6_200
    assert line["price_label"] == "your invoice, Home Depot, 2026-11-20"
    assert line["invoice_price"]["public_price"] == "0.483"
    assert line["invoice_price"]["used"] is True
    assert line["invoice_price"]["age_label"] == "21 days old"
    typed = dict(line)
    typed["price_record"] = {"your_price": True, "price": 9, "price_type": "your_price"}
    typed["material_cents"] = 90_000
    apply_invoice_prices([typed], chosen, date(2026, 12, 11))
    assert typed["material_cents"] == 90_000
    assert typed["invoice_price"]["used"] is False


def test_actuals_page_variance_accuracy_and_calibration_threshold(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    signup(client)
    ids = []
    for index, dollars in enumerate(("11000", "8000"), start=1):
        job_id = add_job(EMAIL, name=f"Sample addition {index}", lines=[lump("framing", "Wood framing", 1_000_000)])
        ids.append(job_id)
        saved = client.post(f"/jobs/{job_id}/actuals", data=actuals_body(dollars), follow_redirects=True)
        assert saved.status_code == 200
    early = client.get(f"/jobs/{ids[0]}#actuals")
    assert "from your past jobs" not in early.text
    assert "+10.0%" in early.text
    assert "$1,000.00" in early.text
    assert "$10.00" in early.text
    assert "$11.00" in early.text
    third = add_job(EMAIL, name="Sample addition 3", lines=[lump("framing", "Wood framing", 1_000_000), lump("electrical", "Electrical", 1_000_000)])
    client.post(f"/jobs/{third}/actuals", data=actuals_body("13000"), follow_redirects=True)
    page = client.get(f"/jobs/{third}#actuals")
    assert "from your past jobs (n=3)" in page.text
    assert "Apply calibration on this job" in page.text
    assert 'name="use_calibration"' in page.text
    assert "$11,000.00" not in page.text
    applied = client.post(f"/jobs/{third}/actuals", data=actuals_body("13000", calibrate=True), follow_redirects=True)
    assert "from your past jobs (n=3)" in applied.text
    assert "$11,000.00" in applied.text
    assert "+30.0%" in applied.text
    home = client.get("/")
    assert 'id="accuracy"' in home.text
    assert "20.0%" in home.text
    assert "3 completed jobs" in home.text
    assert "runs low" in home.text
    assert "Framing" in home.text
    client.post(
        "/settings/defaults",
        data={"overhead": "10", "contingency": "5", "profit": "10", "validity_days": "30", "wage_basis": ""},
        follow_redirects=True,
    )
    hidden = client.get(f"/jobs/{third}#actuals")
    assert "from your past jobs" not in hidden.text
    assert "Calibration is turned off" in hidden.text


def test_sub_quote_pdf_and_image_and_side_by_side(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    signup(client)
    job_id = add_job(
        EMAIL,
        name="Quote job",
        lines=[lump("electrical", "Electrical", 1_000_000), lump("drywall", "Drywall", 500_000)],
    )
    pdf = tmp_path / "rivera.pdf"
    write_pdf(pdf, QUOTE_TEXT)
    uploaded = client.post(
        f"/jobs/{job_id}/quotes",
        files={"file": ("rivera.pdf", pdf.read_bytes(), "application/pdf")},
        follow_redirects=False,
    )
    assert uploaded.status_code == 303
    confirm = client.get(uploaded.headers["location"])
    assert confirm.status_code == 200
    assert "Rivera Electric" in confirm.text
    assert "25400.00" in confirm.text
    assert "Panel upgrade" in confirm.text
    assert "Drywall patching" in confirm.text
    assert "Read from the PDF text" in confirm.text
    assert "older than 30 days" in confirm.text
    assert "overlaps Drywall" in confirm.text
    saved = client.post(
        uploaded.headers["location"],
        data={
            "sub_name": "Rivera Electric",
            "trade": "electrical",
            "quote_date": "2026-10-01",
            "total": "25400.00",
            "use_on_job": "1",
            "item_desc": ["Panel upgrade", "Rough wiring"],
            "item_qty": ["1", "1"],
            "item_unit": ["ea", "ea"],
            "item_amount": ["4200.00", "21200.00"],
            "inclusions": "Permit for the electrical work\nDevices and cover plates",
            "exclusions": "Drywall patching\nPainting",
        },
        follow_redirects=True,
    )
    assert "sub quote: Rivera Electric, 2026-10-01" in saved.text
    assert "$25,400.00" in saved.text
    image = tmp_path / "beacon.png"
    write_image(image, QUOTE_TEXT.replace("Rivera Electric", "Beacon Electric").replace("2026-10-01", "2026-12-01").replace("$25,400.00", "$24,000.00").replace("$4,200.00", "$4,000.00").replace("$21,200.00", "$20,000.00"))
    second = client.post(
        f"/jobs/{job_id}/quotes",
        files={"file": ("beacon.png", image.read_bytes(), "image/png")},
        follow_redirects=False,
    )
    image_page = client.get(second.headers["location"])
    assert "Read with OCR" in image_page.text
    assert "Beacon Electric" in image_page.text
    assert "electrical" in image_page.text
    assert "2026-12-01" in image_page.text
    assert "24000.00" in image_page.text
    client.post(
        second.headers["location"],
        data={
            "sub_name": "Beacon Electric",
            "trade": "electrical",
            "quote_date": "2026-12-01",
            "total": "24000.00",
            "inclusions": "Devices",
            "exclusions": "Drywall patching",
        },
        follow_redirects=True,
    )
    board = client.get(f"/jobs/{job_id}#quotes")
    assert "Rivera Electric" in board.text
    assert "Beacon Electric" in board.text
    assert board.text.index("Rivera Electric") != board.text.index("Beacon Electric")
    assert "Used on this job" in board.text
    assert "sub quote: Rivera Electric, 2026-10-01" in board.text


def test_invoice_price_priority_and_private_proposal(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    signup(client)
    job_id = add_job(
        EMAIL,
        name="Lumber job",
        kind="takeoff",
        trade="",
        lines=[{
            "code": "studs",
            "trade": "framing",
            "item": "2x4x8 lumber",
            "quantity": 100,
            "unit": "lf",
            "kind": "assembly",
            "bucket": "accept",
            "reason": "",
            "derivation": "Synthetic line for the invoice test.",
            "sheet": "",
            "page": None,
            "price_hint": None,
            "labor_hint": None,
        }, lump("electrical", "Electrical", 1_000_000)],
    )
    pdf = tmp_path / "invoice.pdf"
    write_pdf(pdf, INVOICE_TEXT)
    uploaded = client.post("/prices/mine", files={"file": ("invoice.pdf", pdf.read_bytes(), "application/pdf")}, follow_redirects=False)
    confirm = client.get(uploaded.headers["location"])
    assert "Home Depot" in confirm.text
    assert "2x4x8 lumber" in confirm.text
    assert "100123456" in confirm.text
    assert "0.62" in confirm.text
    client.post(
        uploaded.headers["location"],
        data={
            "supplier": "Home Depot",
            "invoice_date": "2026-11-20",
            "description": ["2x4x8 lumber", "2x4x8 DF lumber studs"],
            "sku": ["100123456", "555019"],
            "qty": ["20", "10"],
            "unit": ["lf", "lf"],
            "unit_price": ["0.62", "0.55"],
            "match_item": ["2x4x8 lumber", ""],
        },
        follow_redirects=True,
    )
    older = tmp_path / "older.pdf"
    write_pdf(older, "Supplier: Yard A\nDate: 2026-10-01\nSKU 1 | 2x4x8 lumber | 5 | lf | 0.40\n")
    older_up = client.post("/prices/mine", files={"file": ("older.pdf", older.read_bytes(), "application/pdf")}, follow_redirects=False)
    client.post(
        older_up.headers["location"],
        data={
            "supplier": "Yard A",
            "invoice_date": "2026-10-01",
            "description": "2x4x8 lumber",
            "sku": "1",
            "qty": "5",
            "unit": "lf",
            "unit_price": "0.40",
            "match_item": "2x4x8 lumber",
        },
        follow_redirects=True,
    )
    mine = client.get("/prices/mine")
    assert "My prices" in mine.text
    assert "your invoice, Home Depot, 2026-11-20" in mine.text
    assert "0.483" in mine.text
    assert "used on jobs" in mine.text
    assert "this company account" in mine.text
    job = client.get(f"/jobs/{job_id}#pricing")
    assert "your invoice, Home Depot, 2026-11-20" in job.text
    assert "$62.00" in job.text
    assert "0.483" in job.text
    assert "Yard A" not in job.text
    quote_pdf = tmp_path / "quote.pdf"
    write_pdf(quote_pdf, QUOTE_TEXT)
    quote_up = client.post(f"/jobs/{job_id}/quotes", files={"file": ("quote.pdf", quote_pdf.read_bytes(), "application/pdf")}, follow_redirects=False)
    client.post(
        quote_up.headers["location"],
        data={
            "sub_name": "Rivera Electric",
            "trade": "electrical",
            "quote_date": "2026-10-01",
            "total": "25400",
            "use_on_job": "1",
            "exclusions": "Drywall patching",
        },
        follow_redirects=True,
    )
    client.post(f"/jobs/{job_id}/actuals", data=actuals_body("11000"), follow_redirects=True)
    # Two more completed jobs so the factor is on the company, then open the proposal.
    for index, dollars in enumerate(("8000", "13000"), start=2):
        other = add_job(EMAIL, name=f"History {index}", lines=[lump("framing", "Wood framing", 1_000_000)])
        client.post(f"/jobs/{other}/actuals", data=actuals_body(dollars, calibrate=True), follow_redirects=True)
    contractor = client.get(f"/jobs/{job_id}")
    assert "sub quote: Rivera Electric, 2026-10-01" in contractor.text
    assert "your invoice, Home Depot, 2026-11-20" in contractor.text
    proposal = client.get(f"/jobs/{job_id}/proposal")
    pdf = client.get(f"/jobs/{job_id}/proposal.pdf")
    assert pdf.status_code == 200
    pdf_text = "\n".join(page.get_text("text") for page in pymupdf.open(stream=pdf.content, filetype="pdf"))
    for body in (proposal.text, pdf_text):
        low = body.lower()
        assert "rivera electric" not in low
        assert "sub quote" not in low
        assert "your invoice" not in low
        assert "home depot" not in low
        assert "from your past jobs" not in low
        assert "calibration" not in low
        assert "variance" not in low
        assert "0.483" not in body
        assert "drywall patching" not in low
    other = client_for(tmp_path, monkeypatch)
    signup(other, "bea@example.com")
    assert "Home Depot" not in other.get("/prices/mine").text
    assert other.get(f"/jobs/{job_id}").status_code == 404
    assert other.get(f"/jobs/{job_id}/proposal").status_code == 404
