"""California home-improvement contract checks. Not legal advice.

Rule text comes from data/ca_contract_rules.csv. A missing fact stays blank.
"""

from __future__ import annotations

import csv
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as pdfcanvas

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "data" / "ca_contract_rules.csv"

NOTICE_12 = ("CR-024", "CR-031", "CR-034", "CR-051", "CR-054")
DISCLAIMER = "Template for review with a lawyer, not legal advice."


def _rows() -> list[dict]:
    with RULES_PATH.open(newline="") as handle:
        return list(csv.DictReader(handle))


def load_rules() -> list[dict]:
    return _rows()


def rule(rule_id: str) -> dict:
    for row in _rows():
        if row["rule_id"] == rule_id:
            return row
    raise KeyError(rule_id)


def exact(rule_id: str) -> str:
    return (rule(rule_id).get("exact_text_or_value") or "").strip()


def _norm(text: str) -> str:
    return (
        (text or "")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .lower()
    )


def dollars_to_cents(text: str) -> int | None:
    raw = (text or "").strip().replace("$", "").replace(",", "")
    if not re.fullmatch(r"\d+\.\d{2}", raw):
        return None
    return int((Decimal(raw) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def down_payment_cap_cents(price_cents: int) -> int:
    """Lesser of $1,000 and 10% of the contract price."""
    ten = int((Decimal(price_cents) * Decimal("0.10")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return min(100_000, ten)


def rules_7159_apply(price_cents: int | None) -> bool:
    return price_cents is not None and price_cents > 50_000


def service_repair_ok(price_cents: int | None, buyer_initiated: bool, payment_before_done: bool) -> tuple[bool, str]:
    if price_cents is None:
        return False, "No contract price, so the $750 service-and-repair test cannot be made."
    if price_cents > 75_000:
        return False, "The price is over $750, so this is not a service and repair contract. The home improvement rules apply if the price is over $500."
    if not buyer_initiated:
        return False, "A service and repair contract requires that the buyer started the contact."
    if payment_before_done:
        return False, "A service and repair contract cannot take payment before the work is done."
    return True, "Price is $750 or less, the buyer started the contact, and no payment is due before the work is done."


def progress_problems(payments: list[dict], price_cents: int | None, down_cents: int | None) -> list[str]:
    problems = []
    running = down_cents or 0
    if not payments:
        problems.append("No progress payments are listed.")
        return problems
    for payment in payments:
        phase = (payment.get("phase") or "").strip()
        amount = payment.get("amount") or ""
        work = payment.get("work_value") or ""
        if not phase:
            problems.append("A progress payment is not tied to a phase of work.")
        cents = dollars_to_cents(amount)
        if cents is None:
            problems.append(f"{phase or 'A payment'} is not written in dollars and cents.")
        else:
            running += cents
            work_cents = dollars_to_cents(work) if work else None
            if work_cents is None:
                problems.append(f"{phase or 'A phase'} has no dollar value of work done.")
            elif cents > work_cents:
                problems.append(f"{phase or 'A phase'} asks for more than the value of work named for that phase.")
    if price_cents is not None and running > price_cents:
        problems.append("Down payment plus progress payments are more than the contract price.")
    return problems


def _result(row: dict, status: str, fix: str) -> dict:
    return {
        "rule_id": row["rule_id"],
        "requirement": row["requirement"],
        "section": row.get("code_section") or "",
        "url": row.get("url") or "",
        "check_type": row.get("check_type") or "",
        "status": status,
        "fix": fix,
    }


def contract_text(context: dict) -> str:
    """The words the contract PDF prints. Blanks stay blank. Notices are the CSV text."""
    senior = bool(context.get("senior"))
    cancel = "Five-Day Right to Cancel" if senior else "Three-Day Right to Cancel"
    lines = [
        DISCLAIMER,
        "Home Improvement",
        exact("CR-024"),
        f"Contract Price: {context.get('price_display') or '________'}",
        f"Contractor: {context.get('company') or '________'}",
        f"Business address: {context.get('address') or '________'}",
        f"License no. {context.get('license_no') or '________'}",
        "Downpayment",
        exact("CR-031"),
        f"Downpayment amount: {context.get('down_display') or '________'}",
        "Schedule of Progress Payments",
        exact("CR-034"),
    ]
    for payment in context.get("payments") or []:
        lines.append(
            f"Phase: {payment.get('phase') or '________'}. "
            f"Payment: {payment.get('amount') or '________'}. "
            f"Value of work and materials: {payment.get('work_value') or '________'}."
        )
    if not context.get("payments"):
        lines.append("Phase: ________. Payment: ________. Value of work and materials: ________.")
    lines.extend([
        "Approximate Start Date",
        context.get("start_date") or "________",
        "Approximate Completion Date",
        context.get("completion_date") or "________",
        "Note About Extra Work and Change Orders",
        exact("CR-043"),
        exact("CR-044"),
        "Insurer: ________  Phone: ________",
        "does not carry commercial general liability insurance.",
        "Workers' Compensation Insurance",
        exact("CR-047"),
        "Insurer: ________  Policy: ________",
        exact("CR-050"),
        exact("CR-051"),
        cancel,
        "Buyer signature ________ Date ________",
        "Notice of Cancellation",
    ])
    if context.get("salesperson_applicable"):
        lines.append(f"Salesperson: {context.get('salesperson_name') or '________'}")
        lines.append(f"Registration no. {context.get('salesperson_registration') or '________'}")
    return "\n".join(lines)


def _has(text: str, needle: str) -> bool:
    return _norm(needle) in _norm(text)


def evaluate(context: dict, manual: dict | None = None) -> list[dict]:
    """Pass, fail, or needs-review for every row in the CSV."""
    manual = manual or {}
    text = context.get("contract_text") or contract_text(context)
    price = context.get("price_cents")
    down = context.get("down_cents")
    out = []
    for row in _rows():
        kind = (row.get("check_type") or "").strip().lower()
        rule_id = row["rule_id"]
        if rule_id.startswith("NF"):
            out.append(_result(row, "needs-review", "This section was not retrieved. Nothing was written as a requirement."))
            continue
        if kind == "manual":
            ticked = bool(manual.get(rule_id))
            out.append(_result(
                row,
                "pass" if ticked else "needs-review",
                "Checked by you." if ticked else "Manual check. Tick it when you have reviewed it with the contract in front of you.",
            ))
            continue
        out.append(_automatic(row, text, context, price, down))
    return out


def _automatic(row: dict, text: str, context: dict, price, down) -> dict:
    rule_id = row["rule_id"]
    if rule_id == "CR-032":
        if price is None or down is None:
            return _result(row, "fail", "Enter the contract price and the down payment in dollars and cents.")
        cap = down_payment_cap_cents(price)
        if down <= cap:
            return _result(row, "pass", f"Down payment is within the cap of ${cap / 100:.2f}.")
        return _result(row, "fail", f"Down payment is over the cap of ${cap / 100:.2f}, the lesser of $1,000 and 10% of the price.")
    if rule_id in {"CR-033", "CR-035"}:
        problems = progress_problems(context.get("payments") or [], price, down)
        if problems:
            return _result(row, "fail", " ".join(problems))
        return _result(row, "pass", "Each progress payment is in dollars and cents and is not above the value named for that phase.")
    if rule_id == "CR-066":
        ok, message = service_repair_ok(price, bool(context.get("buyer_initiated")), bool(context.get("payment_before_done")))
        if not context.get("service_repair"):
            return _result(row, "needs-review", "This job is not marked as a service and repair contract.")
        return _result(row, "pass" if ok else "fail", message)
    if rule_id in {"CR-020", "CR-021"}:
        if (context.get("license_no") or "").strip():
            return _result(row, "pass", "A license number is in company settings.")
        return _result(row, "fail", "Add the CSLB license number in Settings, Company.")
    if rule_id == "CR-022":
        if not context.get("salesperson_applicable"):
            return _result(row, "needs-review", "Turn this on only if a registered salesperson solicited the job. A qualifying owner is often exempt. Confirm with a lawyer.")
        if (context.get("salesperson_name") or "").strip() and (context.get("salesperson_registration") or "").strip():
            return _result(row, "pass", "Salesperson name and registration number are filled in.")
        return _result(row, "fail", "Enter the salesperson name and registration number, or turn off 'salesperson applies'.")
    if rule_id in {"CR-040", "CR-041"}:
        field = "start_date" if rule_id == "CR-040" else "completion_date"
        if (context.get(field) or "").strip():
            return _result(row, "pass", "The date is filled in.")
        label = "start" if field == "start_date" else "completion"
        return _result(row, "fail", f"Enter the approximate {label} date.")
    if rule_id == "CR-054":
        title = "Five-Day Right to Cancel" if context.get("senior") else "Three-Day Right to Cancel"
        if _has(text, title):
            return _result(row, "pass", f"The contract uses {title}.")
        return _result(row, "fail", f"The contract is missing the heading {title}.")
    if not rules_7159_apply(price) and rule_id not in {"CR-021", "CR-066"}:
        return _result(row, "needs-review", "Business and Professions Code 7159 applies when the contract price is over $500. This price is not over $500, or it is blank.")
    needle = exact(rule_id)
    if needle and _has(text, needle[:40]):
        return _result(row, "pass", "The contract text includes this notice.")
    if needle:
        return _result(row, "fail", "Add this notice to the contract. The required words are in the rule file.")
    return _result(row, "needs-review", "No exact text was stored for an automatic comparison.")


def write_contract_pdf(path: Path, context: dict) -> None:
    pdf = pdfcanvas.Canvas(str(path), pagesize=letter)
    y = 10.2 * inch
    width = 7.0 * inch

    def draw(text: str, size: float, bold: bool = False):
        nonlocal y
        font = "Times-Bold" if bold else "Times-Roman"
        pdf.setFont(font, size)
        for block in _wrap(text, 64 if size >= 12 else 88):
            if y < 0.8 * inch:
                pdf.showPage()
                y = 10.2 * inch
                pdf.setFont(font, size)
            pdf.drawString(0.75 * inch, y, block)
            y -= size + 4

    draw(DISCLAIMER, 12, True)
    y -= 6
    body = contract_text(context)
    notices = {
        _norm(exact(item))[:40]
        for item in NOTICE_12
        if exact(item)
    }
    notices.update({
        _norm("Home Improvement"),
        _norm("Three-Day Right to Cancel"),
        _norm("Five-Day Right to Cancel"),
        _norm("Schedule of Progress Payments"),
        _norm("Downpayment"),
    })
    for line in body.split("\n"):
        key = _norm(line)[:40]
        bold12 = any(key.startswith(notice) or notice.startswith(key) for notice in notices if notice and key)
        if line == DISCLAIMER:
            continue
        draw(line, 12 if bold12 else 10, bold12)
    pdf.save()


def _wrap(text: str, limit: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= limit:
            current += " " + word
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def pdf_font_issues(path: Path) -> list[str]:
    """Fail when body text is under 10 points, or a listed notice is under 12."""
    issues = []
    notice_bits = [exact(item)[:24] for item in ("CR-024", "CR-031", "CR-034") if exact(item)]
    notice_bits.append("Three-Day Right to Cancel")
    notice_bits.append("Five-Day Right to Cancel")
    doc = pymupdf.open(path)
    try:
        for page in doc:
            data = page.get_text("dict")
            for block in data.get("blocks") or []:
                for line in block.get("lines") or []:
                    for span in line.get("spans") or []:
                        size = float(span.get("size") or 0)
                        content = span.get("text") or ""
                        if content.strip() and size < 10:
                            issues.append(f"Text under 10 points: {content[:40]}")
                        if any(bit and bit.lower() in content.lower() for bit in notice_bits) and size < 12:
                            issues.append(f"Notice under 12 points: {content[:40]}")
    finally:
        doc.close()
    return issues
