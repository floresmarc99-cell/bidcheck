from pathlib import Path

import pymupdf

from app.contract import (
    contract_text,
    down_payment_cap_cents,
    evaluate,
    pdf_font_issues,
    progress_problems,
    rules_7159_apply,
    write_contract_pdf,
)


def _context(**extra):
    base = {
        "price_cents": 2_000_000,
        "price_display": "20000.00",
        "down_cents": 100_000,
        "down_display": "1000.00",
        "payments": [{"phase": "Foundation", "amount": "4000.00", "work_value": "5000.00"}],
        "license_no": "000000",
        "company": "Sample Construction",
        "address": "100 Main Street",
        "start_date": "2026-06-01",
        "completion_date": "2026-08-01",
        "senior": False,
        "service_repair": False,
        "buyer_initiated": False,
        "payment_before_done": False,
        "salesperson_applicable": False,
    }
    base.update(extra)
    base["contract_text"] = extra.get("contract_text") or contract_text(base)
    return base


def _status(results, rule_id):
    return next(row for row in results if row["rule_id"] == rule_id)


def test_down_payment_cap_at_both_thresholds():
    assert down_payment_cap_cents(2_000_000) == 100_000
    assert down_payment_cap_cents(500_000) == 50_000
    high = evaluate(_context(price_cents=2_000_000, down_cents=100_001))
    assert _status(high, "CR-032")["status"] == "fail"
    ok_high = evaluate(_context(price_cents=2_000_000, down_cents=100_000))
    assert _status(ok_high, "CR-032")["status"] == "pass"
    low = evaluate(_context(price_cents=500_000, price_display="5000.00", down_cents=50_001, down_display="500.01"))
    assert _status(low, "CR-032")["status"] == "fail"
    ok_low = evaluate(_context(price_cents=500_000, price_display="5000.00", down_cents=50_000, down_display="500.00"))
    assert _status(ok_low, "CR-032")["status"] == "pass"


def test_progress_payment_front_load_and_cents():
    problems = progress_problems(
        [{"phase": "Frame", "amount": "3000.00", "work_value": "2000.00"}],
        1_000_000,
        0,
    )
    assert any("more than the value" in item for item in problems)
    clean = progress_problems(
        [{"phase": "Frame", "amount": "2000.00", "work_value": "2500.00"}],
        1_000_000,
        0,
    )
    assert clean == []
    missing_cents = progress_problems(
        [{"phase": "Frame", "amount": "2000", "work_value": "2500.00"}],
        1_000_000,
        0,
    )
    assert any("dollars and cents" in item for item in missing_cents)
    results = evaluate(_context(payments=[{"phase": "Frame", "amount": "9000.00", "work_value": "1000.00"}]))
    assert _status(results, "CR-033")["status"] == "fail"


def test_senior_toggle_and_missing_license():
    senior = evaluate(_context(senior=True))
    assert _status(senior, "CR-054")["status"] == "pass"
    assert "Five-Day Right to Cancel" in senior[0]["fix"] or "Five-Day" in contract_text(_context(senior=True))
    stripped = _context(senior=True)
    stripped["contract_text"] = contract_text(_context(senior=False))
    failed = evaluate(stripped)
    assert _status(failed, "CR-054")["status"] == "fail"
    unlicensed = evaluate(_context(license_no=""))
    assert _status(unlicensed, "CR-021")["status"] == "fail"
    assert rules_7159_apply(50_000) is False
    assert rules_7159_apply(50_001) is True


def test_pdf_font_sizes(tmp_path: Path):
    dest = tmp_path / "contract.pdf"
    write_contract_pdf(dest, _context())
    assert pdf_font_issues(dest) == []
    bad = tmp_path / "small.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 720), "THE DOWNPAYMENT MAY NOT EXCEED $1,000 OR 10 PERCENT OF THE CONTRACT PRICE, WHICHEVER IS LESS.", fontsize=8)
    doc.save(bad)
    doc.close()
    issues = pdf_font_issues(bad)
    assert any("under 10" in item or "under 12" in item for item in issues)
