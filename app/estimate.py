"""Join quantities to cited prices, and build the client proposal."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, timedelta

from app.checklist import applicable, exclusion_lines
from app.money import apportion, cents_of, money, protected_bid, sanity, waterfall
from app.pricing import find_benchmark, group_records, history_range, is_stale, validity_warnings

INTERNAL = re.compile(r"^\s*(contingency|overhead|profit|markup)\b", re.I)
LABOR = {
    "carpenter": "dir-carpenter-2026-2",
    "drywall_installer": "dir-drywall-installer-2026-2",
    "drywall_finisher": "dir-drywall-finisher-la-2026-2",
    "cement_mason": "dir-cement-mason-2026-2",
    "floor_layer": "dir-resilient-tile-2026-2",
}


def parse_import(text: str) -> tuple[dict, list[dict]]:
    rows = list(csv.DictReader(io.StringIO(text)))
    meta, lines = {}, []
    for row in rows:
        if (row.get("kind") or "").strip() == "meta":
            meta[(row.get("key") or "").strip()] = (row.get("value") or "").strip()
        elif (row.get("kind") or "").strip() == "line":
            amount = float(row.get("amount") or 0)
            lines.append(
                {
                    "code": (row.get("key") or "").strip(),
                    "trade": (row.get("key") or "").strip(),
                    "item": (row.get("value") or "").strip(),
                    "quantity": None,
                    "unit": "",
                    "amount_cents": cents_of(amount),
                    "lump": True,
                    "kind": "lump",
                    "bucket": "lump",
                    "reason": "Imported as a lump sum. No quantity, no unit price, and no material or labor split.",
                    "derivation": "Imported lump sum.",
                    "sheet": "",
                    "page": None,
                    "price_hint": None,
                    "labor_hint": None,
                }
            )
    return meta, lines


def review_import(lines: list[dict], stated_total: int, sqft, benchmark, roof_note: bool) -> dict:
    total = sum(line["amount_cents"] for line in lines)
    stated_cents = cents_of(stated_total)
    flags = []
    if total != stated_cents:
        flags.append(
            {
                "kind": "arithmetic",
                "detail": f"The lines add to {money(total)}. The stated total is {money(stated_cents)}. The difference is {money(abs(total - stated_cents))}.",
            }
        )
    for line in lines:
        if line.get("quantity") is None:
            flags.append({"kind": "no_quantity", "line": line["item"], "detail": f"{line['item']} has no quantity behind the lump sum."})
        flags.append({"kind": "no_split", "line": line["item"], "detail": f"{line['item']} is not split into material, labor, equipment, and sub."})
    names = " ".join(line["item"].lower() for line in lines)
    if "overhead" not in names:
        flags.append({"kind": "missing_overhead", "detail": "No overhead line. A buried overhead number would not show up here either."})
    if "profit" not in names and "markup" not in names:
        flags.append({"kind": "missing_profit", "detail": "No profit or markup line."})
    if roof_note or any("existing" in line["item"].lower() and "roof" in line["item"].lower() for line in lines):
        flags.append(
            {
                "kind": "scope_inflates_sf",
                "detail": "A roof line covers the existing house and the addition. Dividing that dollars by the addition's area makes the addition look more expensive per square foot. The existing house area is not in this file, so the figure is flagged and not rewritten.",
            }
        )
    return {"line_total_cents": total, "stated_cents": stated_cents, "difference_cents": total - stated_cents, "flags": flags, "sqft": sqft, "benchmark": benchmark}


def enrich(lines: list[dict], catalog: dict, choices: dict, production: dict, waste: dict, wage_basis: str, labor_excluded: set, excluded: set) -> list[dict]:
    out = []
    for line in lines:
        row = dict(line)
        row["excluded"] = line["code"] in excluded
        row["material_cents"] = None
        row["labor_cents"] = None
        row["labor_hours"] = None
        row["equipment"] = "Not in this line"
        row["sub"] = "Not in this line"
        row["direct_cents"] = None
        row["price_label"] = ""
        row["price_record"] = None
        row["alternates"] = []
        row["labor_record"] = None
        row["labor_note"] = ""
        if line.get("lump"):
            row["direct_cents"] = 0 if row["excluded"] else line["amount_cents"]
            row["material_note"] = "Not split. Imported lump sum."
            row["labor_note"] = "Not split. Imported lump sum."
            out.append(row)
            continue
        hint = line.get("price_hint")
        if hint:
            alts = group_records(catalog, hint)
            row["alternates"] = alts
            chosen_id = choices.get(line["code"])
            record = catalog["by_id"].get(chosen_id) if chosen_id else None
            override = choices.get(line["code"] + ":your_price")
            if override is not None and override != "":
                record = {
                    "id": "your-price",
                    "item": "your price",
                    "price": float(override),
                    "unit": line.get("unit") or "",
                    "source_name": "your price",
                    "source_url": "",
                    "date_retrieved": "",
                    "price_date": None,
                    "price_type": "your_price",
                    "your_price": True,
                }
            if record and line.get("quantity") is not None and not row["excluded"]:
                qty = float(line["quantity"])
                waste_pct = waste.get(line["code"])
                if waste_pct not in (None, ""):
                    qty = qty * (1 + float(waste_pct) / 100)
                    row["waste_note"] = f"Your waste {waste_pct}% is included."
                else:
                    row["waste_note"] = "Waste % is not entered, so it is not included."
                row["material_cents"] = cents_of(qty * float(record["price"]))
                row["price_record"] = record
                row["price_label"] = "your price" if record.get("your_price") else record["source_name"]
            elif not row["excluded"]:
                row["price_label"] = "needs a mix choice" if alts else "needs price"
        elif line.get("kind") == "assembly" and not row["excluded"]:
            row["price_label"] = "needs price"
        if line.get("labor_hint") and not row["excluded"]:
            rate_id = LABOR.get(line["labor_hint"])
            rate = catalog["by_id"].get(rate_id) if wage_basis == "public" else None
            row["labor_record"] = rate
            per_hour = production.get(line["code"])
            if line["code"] in labor_excluded:
                row["labor_note"] = "You left labor out of this bid."
            elif wage_basis != "public":
                row["labor_note"] = "Private-job BLS wage was not retrieved (the wage file was blocked). The public-works DIR rate is not applied unless you select public works. Or enter your own hourly rate."
                own = production.get(line["code"] + ":wage")
                if own not in (None, "") and per_hour not in (None, "") and line.get("quantity"):
                    hours = float(line["quantity"]) / float(per_hour)
                    row["labor_hours"] = hours
                    row["labor_cents"] = cents_of(hours * float(own))
                    row["labor_note"] = "Hours use your production rate. The hourly rate is your price, wage only, with no burden added."
                    row["labor_record"] = {"item": "your wage", "price": float(own), "source_name": "your price", "source_url": "", "your_price": True, "price_type": "your_price", "date_retrieved": "", "price_date": None}
            elif per_hour in (None, ""):
                row["labor_note"] = "DIR rate is on the line. Hours need your production rate. No rate was estimated, so labor dollars are not in the total."
            elif line.get("quantity") and rate:
                hours = float(line["quantity"]) / float(per_hour)
                row["labor_hours"] = hours
                row["labor_cents"] = cents_of(hours * float(rate["price"]))
                row["labor_note"] = "Hours times the DIR total straight-time rate. That rate includes the published employer payments. It is a public-works rate, not a private billed rate. No extra burden was added."
        parts = [row["material_cents"], row["labor_cents"]]
        if row["excluded"]:
            row["direct_cents"] = 0
        elif line.get("kind") == "measurement":
            row["direct_cents"] = None
        elif any(part is not None for part in parts):
            row["direct_cents"] = sum(part or 0 for part in parts)
            if line.get("kind") == "assembly" and row["material_cents"] is None and line.get("price_hint"):
                row["unpriced"] = True
            if line.get("labor_hint") and row["labor_cents"] is None and line["code"] not in labor_excluded:
                row["unpriced"] = True
        elif line.get("kind") in ("assembly", "unknown_scope"):
            row["direct_cents"] = None
            row["unpriced"] = True
        out.append(row)
    return out


def direct_of(lines: list[dict], high: bool = False) -> int:
    total = 0
    for line in lines:
        if line.get("lump"):
            total += line.get("direct_cents") or 0
            continue
        if line.get("kind") == "measurement" or line.get("excluded"):
            continue
        if high and line.get("price_record") and line.get("qty_high") and line.get("quantity"):
            ratio = float(line["qty_high"]) / float(line["quantity"]) if line["quantity"] else 1
            material = int(round((line.get("material_cents") or 0) * ratio))
            labor = line.get("labor_cents") or 0
            total += material + labor
        else:
            if line.get("direct_cents"):
                total += line["direct_cents"]
    return total


def unpriced(lines: list[dict]) -> list[dict]:
    rows = []
    for line in lines:
        if line.get("excluded") or line.get("kind") == "measurement" or line.get("lump"):
            continue
        if line.get("unpriced") or (line.get("kind") in ("assembly", "unknown_scope") and not line.get("direct_cents")):
            rows.append(line)
    return rows


def build_client(lines, bid_cents, company, valid_through, exclusions) -> dict:
    scope = []
    for line in lines:
        if line.get("excluded"):
            continue
        if line.get("lump") and INTERNAL.search(line.get("item") or ""):
            continue
        if line.get("kind") == "measurement":
            continue
        weight = line.get("direct_cents") or line.get("amount_cents") or 0
        if weight <= 0:
            continue
        scope.append(line)
    weights = [line.get("direct_cents") or line.get("amount_cents") or 0 for line in scope]
    prices = apportion(bid_cents, weights) if scope else []
    rows = [{"item": line["item"], "cents": price} for line, price in zip(scope, prices)]
    return {
        "company": company.get("company") or "Contractor",
        "license": company.get("license_no") or "",
        "phone": company.get("phone") or "",
        "address": company.get("address") or "",
        "logo_url": company.get("logo_url") or "",
        "logo_path": company.get("logo_path") or "",
        "valid_through": valid_through,
        "rows": rows,
        "total_cents": sum(row["cents"] for row in rows),
        "exclusions": exclusions,
        "allowances": [],
    }


def _client_identity(model: dict) -> str:
    bits = []
    logo = model.get("logo_url") or ""
    if logo.startswith("/") and "http" not in logo.lower():
        bits.append(f"<img src=\"{_esc(logo)}\" alt=\"Logo\">")
    address = model.get("address") or ""
    phone = model.get("phone") or ""
    if address:
        bits.append(f"<p>{_esc(address)}</p>")
    if phone:
        bits.append(f"<p>{_esc(phone)}</p>")
    return "\n".join(bits)


def client_html(model: dict) -> str:
    rows = "\n".join(
        f"<tr><td>{_esc(row['item'])}</td><td class='num'>{money(row['cents'])}</td></tr>" for row in model["rows"]
    )
    exclusions = "\n".join(f"<li>{_esc(item)}</li>" for item in model["exclusions"]) or "<li>Work not listed above is not included.</li>"
    allowance_rows = model.get("allowances") or []
    if allowance_rows:
        allowance_html = "\n".join(
            f"<li>{_esc(row.get('name') or 'Allowance')}: ${ _esc(row.get('amount') or '') }. {_esc(row.get('overage') or '')}</li>"
            for row in allowance_rows
        )
        allowance_block = f"<h2>Allowances</h2>\n<ul>{allowance_html}</ul>"
    else:
        allowance_block = "<p>Allowances: none stated.</p>"
    license_line = _esc(model["license"]) if model["license"] else "______________"
    identity = _client_identity(model)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Proposal</title>
<style>
body {{ font-family: Georgia, serif; color: #1b1916; padding: 2rem; }}
table {{ width: 100%; border-collapse: collapse; }}
td {{ border-bottom: 1px solid #d9d2c5; padding: 0.4rem 0; vertical-align: top; }}
.num {{ text-align: right; white-space: nowrap; }}
h1 {{ font-size: 1.4rem; }}
.sig {{ padding-top: 2rem; }}
img {{ max-height: 64px; }}
</style></head><body>
<p>{_esc(model['company'])}</p>
{identity}
<p>License no. {license_line}</p>
<h1>Proposal</h1>
<p>Price valid through {_esc(model['valid_through'])}.</p>
<table>{rows}
<tr><td>Total</td><td class="num">{money(model['total_cents'])}</td></tr>
</table>
<h2>Not included</h2>
<ul>{exclusions}</ul>
{allowance_block}
<p>Payment terms: to be written here before this proposal is sent.</p>
<div class="sig">
<p>Contractor signature ______________________ Date __________</p>
<p>Client signature ______________________ Date __________</p>
</div>
</body></html>"""


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def default_valid_through(today: date, days: int = 30) -> str:
    return (today + timedelta(days=days)).isoformat()


def cited_for_warnings(lines, benchmark) -> list[dict]:
    found = []
    for line in lines:
        if line.get("price_record") and line["price_record"].get("price_type") != "your_price":
            found.append(line["price_record"])
        if line.get("labor_record") and not line["labor_record"].get("your_price"):
            found.append(line["labor_record"])
    if benchmark and benchmark.get("source") != "your_history":
        found.append(benchmark)
    return found


def top_verify(lines: list[dict]) -> list[dict]:
    ranked = []
    for line in lines:
        if line.get("kind") == "measurement":
            continue
        swing = None
        if line.get("material_cents") and line.get("quantity") and line.get("qty_high") is not None and line.get("qty_low") is not None:
            swing = abs(float(line["qty_high"]) - float(line["qty_low"])) / float(line["quantity"]) * line["material_cents"] if line["quantity"] else 0
        if line.get("alternates") and line.get("quantity") and not line.get("price_record"):
            prices = [float(alt["price"]) for alt in line["alternates"]]
            swing = cents_of((max(prices) - min(prices)) * float(line["quantity"]))
        ranked.append((swing if swing is not None else -1, line))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [line for _, line in ranked[:3]]
