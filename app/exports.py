"""CSV and PDF. The client PDF is the same words as the client HTML."""

from __future__ import annotations

import csv
import io

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as pdfcanvas

from app.estimate import client_html
from app.money import money


def latin(text) -> str:
    return (
        str(text)
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def job_csv(view: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["section", "item", "quantity", "unit", "bucket", "reason", "derivation", "sheet", "page",
                     "material", "labor", "equipment", "sub", "direct", "price_source", "price_url", "price_date",
                     "qty_low", "qty_high"])
    for line in view["lines"]:
        record = line.get("price_record") or {}
        writer.writerow([
            "line", line.get("item"), line.get("quantity"), line.get("unit"), line.get("bucket"), line.get("reason"),
            line.get("derivation"), line.get("sheet"), line.get("page"),
            money(line.get("material_cents")) or line.get("price_label"),
            money(line.get("labor_cents")) or line.get("labor_note"),
            line.get("equipment"), line.get("sub"),
            money(line.get("direct_cents")) if line.get("direct_cents") else "",
            record.get("source_name", ""), record.get("source_url", ""), record.get("price_date") or record.get("date_retrieved") or "",
            line.get("qty_low"), line.get("qty_high"),
        ])
    for conflict in view.get("conflicts", []):
        cites = " | ".join(f"{src.get('sheet')}: {src.get('quote')}" for src in conflict.get("sources", []))
        writer.writerow(["conflict", conflict["kind"], conflict["summary"], cites, conflict["rfi"]])
    wf = view.get("waterfall")
    if wf:
        writer.writerow(["waterfall", "direct", money(wf["direct_cents"])])
        writer.writerow(["waterfall", "overhead", money(wf["overhead_cents"])])
        writer.writerow(["waterfall", "contingency", money(wf["contingency_cents"])])
        writer.writerow(["waterfall", "profit", money(wf["profit_cents"])])
        writer.writerow(["waterfall", "bid", money(wf["bid_cents"])])
        writer.writerow(["waterfall", "breakeven", money(wf["breakeven_cents"])])
        writer.writerow(["waterfall", "gross_profit", money(wf["gross_profit_cents"])])
        writer.writerow(["waterfall", "margin", f"{float(wf['margin']) * 100:.2f}%" if wf.get("margin") is not None else ""])
    san = view.get("sanity") or {}
    writer.writerow(["sanity", san.get("flag"), san.get("psf"), san.get("reason")])
    for item in view.get("checklist", []):
        writer.writerow(["checklist", item["label"], item.get("state") or "open", item["detail"]])
    for warning in view.get("warnings", []):
        writer.writerow(["validity", warning])
    return buf.getvalue()


def _wrap(pdf, text, x, y, width, size=9, leading=12):
    pdf.setFont("Times-Roman", size)
    words = latin(text).split()
    line = ""
    for word in words:
        trial = (line + " " + word).strip()
        if pdf.stringWidth(trial, "Times-Roman", size) > width:
            pdf.drawString(x, y, line)
            y -= leading
            line = word
            if y < 0.7 * inch:
                pdf.showPage()
                pdf.setFont("Times-Roman", size)
                y = 10 * inch
        else:
            line = trial
    if line:
        pdf.drawString(x, y, line)
        y -= leading
    return y


def write_client_pdf(model: dict, dest):
    from pathlib import Path

    pdf = pdfcanvas.Canvas(str(dest), pagesize=letter)
    y = 10.2 * inch
    logo = model.get("logo_path") or ""
    if logo and Path(logo).is_file():
        try:
            pdf.drawImage(logo, inch, y - 0.55 * inch, width=0.7 * inch, height=0.55 * inch, preserveAspectRatio=True, mask="auto", anchor="sw")
            y -= 0.7 * inch
        except Exception:
            pass
    y = _wrap(pdf, model["company"], inch, y, 6.5 * inch, 14, 18)
    if model.get("address"):
        y = _wrap(pdf, model["address"], inch, y, 6.5 * inch)
    if model.get("phone"):
        y = _wrap(pdf, model["phone"], inch, y, 6.5 * inch)
    y = _wrap(pdf, f"License no. {model['license'] or '______________'}", inch, y, 6.5 * inch)
    y = _wrap(pdf, "Proposal", inch, y, 6.5 * inch, 16, 20)
    y = _wrap(pdf, f"Price valid through {model['valid_through']}.", inch, y, 6.5 * inch)
    for row in model["rows"]:
        y = _wrap(pdf, f"{row['item']}    {money(row['cents'])}", inch, y, 6.5 * inch)
    y = _wrap(pdf, f"Total    {money(model['total_cents'])}", inch, y, 6.5 * inch, 12, 16)
    y = _wrap(pdf, "Not included", inch, y, 6.5 * inch, 12, 16)
    for item in model["exclusions"] or ["Work not listed above is not included."]:
        y = _wrap(pdf, item, inch, y, 6.5 * inch)
    y = _wrap(pdf, "Allowances: none stated.", inch, y, 6.5 * inch)
    y = _wrap(pdf, "Payment terms: to be written here before this proposal is sent.", inch, y, 6.5 * inch)
    y = _wrap(pdf, "Contractor signature ______________________ Date __________", inch, y, 6.5 * inch)
    _wrap(pdf, "Client signature ______________________ Date __________", inch, y, 6.5 * inch)
    pdf.save()
    return client_html(model)


def write_contractor_pdf(view: dict, dest):
    pdf = pdfcanvas.Canvas(str(dest), pagesize=letter)
    y = 10.2 * inch
    y = _wrap(pdf, view.get("title") or "Bid-check report", inch, y, 6.5 * inch, 14, 18)
    y = _wrap(pdf, "Contractor view. Citations, buckets, and rates stay on this copy.", inch, y, 6.5 * inch)
    card = view.get("card") or {}
    for key, label in (("priced", "Priced direct"), ("bid", "Bid"), ("profit", "Gross profit"), ("risk", "Dollars at risk")):
        if card.get(key):
            y = _wrap(pdf, f"{label}: {card[key]}", inch, y, 6.5 * inch)
    for warning in view.get("warnings") or []:
        y = _wrap(pdf, "Validity: " + warning, inch, y, 6.5 * inch)
    san = view.get("sanity") or {}
    if san.get("psf") is not None:
        y = _wrap(pdf, f"Per square foot: {san['psf']:.2f}. {san.get('flag')}. {san.get('reason')}", inch, y, 6.5 * inch)
    wf = view.get("waterfall")
    if wf:
        y = _wrap(pdf, f"Waterfall direct {money(wf['direct_cents'])}, overhead {money(wf['overhead_cents'])}, contingency {money(wf['contingency_cents'])}, profit {money(wf['profit_cents'])}, bid {money(wf['bid_cents'])}.", inch, y, 6.5 * inch)
        y = _wrap(pdf, f"Break-even {money(wf['breakeven_cents'])}. Gross profit {money(wf['gross_profit_cents'])}.", inch, y, 6.5 * inch)
    for line in view["lines"]:
        qty = "" if line.get("quantity") is None else f"{line['quantity']:.2f} {line.get('unit')}"
        y = _wrap(pdf, f"{line.get('bucket', '').upper()} {line['item']} {qty} {money(line.get('direct_cents'))} {line.get('price_label', '')}", inch, y, 6.5 * inch)
        if line.get("reason"):
            y = _wrap(pdf, line["reason"], inch, y, 6.5 * inch, 8, 10)
        record = line.get("price_record") or {}
        if record.get("source_url"):
            y = _wrap(pdf, f"{record.get('source_name')} {record.get('source_url')} {record.get('price_date') or record.get('date_retrieved')}", inch, y, 6.5 * inch, 8, 10)
    for conflict in view.get("conflicts") or []:
        y = _wrap(pdf, "Conflict: " + conflict["summary"], inch, y, 6.5 * inch)
        y = _wrap(pdf, "RFI: " + conflict["rfi"], inch, y, 6.5 * inch, 8, 10)
    pdf.save()
