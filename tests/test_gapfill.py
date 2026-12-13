from datetime import date
from decimal import Decimal

from app.estimate import build_client, client_html
from app.gapfill import (
    cost_guide_label,
    duration_weeks,
    gap_catalog,
    general_conditions,
    labor_extras,
    norwalk_building_fee,
    price_is_stale,
    reprice_lines,
    school_amount,
    school_fees,
)


def test_gap_catalog_labels_cost_guides_and_new_categories():
    book = gap_catalog()
    assert book["count"] == 112 - 13 or book["count"] > 90
    names = [group["name"] for group in book["categories"]]
    for required in ("Systems", "Sub unit rates", "Countertops", "Appliances", "Stucco", "Simpson hardware"):
        assert required in names
    guides = [row for group in book["categories"] for row in group["entries"] if row["source_type"] == "cost guide"]
    assert guides
    assert all(row["source_label"] == "cost guide (not official)" for row in guides)
    assert cost_guide_label("retail listing") == "retail listing"
    systems = next(group for group in book["categories"] if group["name"] == "Systems")
    assert any("2.51" in row["price"] for row in systems["entries"])
    assert any(row["not_found"] and "Granite" in row["item"] for group in book["categories"] for row in group["entries"])


def test_norwalk_fee_uses_only_quoted_bands():
    inside = norwalk_building_fee("75000")
    assert inside["fee"] == Decimal("1140") + Decimal("15.20") * ((Decimal("75000") - Decimal("50001")) // Decimal("1000"))
    upper = norwalk_building_fee("150000")
    assert upper["fee"] == Decimal("1900") + Decimal("9.50") * ((Decimal("150000") - Decimal("100001")) // Decimal("1000"))
    outside = norwalk_building_fee("40000")
    assert outside["fee"] is None


def test_school_fees_by_district():
    small = school_amount("Norwalk-La Mirada USD", 400)
    assert small["amount"] == 0
    assert small["confirm"] is True
    full = school_amount("Norwalk-La Mirada USD", 600)
    assert full["amount"] == Decimal("4.08") * 600
    lausd = school_amount("LAUSD", 100)
    assert lausd["amount"] == Decimal("5.38") * 100
    missing = next(fee for fee in school_fees() if fee["district"] == "Montebello USD")
    assert missing["not_found"] is True


def test_labor_extras_and_duration_and_general_conditions():
    extras = labor_extras()
    assert extras["benefits_pct"] == Decimal("31.6")
    assert extras["gl_low_pct"] == Decimal("0.08")
    assert extras["gl_high_pct"] == Decimal("0.45")
    empty = duration_weeks([{"quantity": 10}], 3)
    assert empty["weeks"] is None
    weeks = duration_weeks([{"quantity": 10, "labor_ref": {"hours": Decimal("4")}}], 3)
    assert weeks["hours"] == Decimal("40")
    assert weeks["weeks"] == Decimal("40") / (Decimal(3) * Decimal(40))
    priced = general_conditions(weeks["weeks"], {"potty": True, "dumpster_swaps": 2, "fence_ft": "100", "supervision_rate": "500"})
    assert any(line["item"].startswith("Porta-potty") and line["amount"] for line in priced["lines"])
    assert any(line["item"].startswith("Dumpster") for line in priced["lines"])
    assert any(line["label"] == "your rate" for line in priced["lines"])
    assert general_conditions(None, {"potty": True})["lines"][0]["amount"] is None


def test_price_age_reprice_and_client_allowance():
    assert price_is_stale("2026-08-01", date(2026, 12, 11)) is True
    assert price_is_stale("2026-12-01", date(2026, 12, 11)) is False
    compared = reprice_lines([{
        "item": "Sheathing",
        "quantity": 10,
        "material_cents": 10000,
        "material_ref": {"avg": "12.00", "no_price": False, "item": "Sheathing"},
    }])
    assert compared["lines"][0]["current_cents"] == 12000
    assert compared["lines"][0]["delta_cents"] == 2000
    assert compared["pct"] == "20.0"
    assert reprice_lines([{"item": "Open", "quantity": 1, "material_cents": 100, "material_ref": {"no_price": True, "avg": ""}}])["lines"] == []
    model = build_client(
        [{"item": "Wall sheathing", "direct_cents": 5000, "kind": "assembly"}],
        5000,
        {"company": "Phoenix General Construction", "license_no": ""},
        "2027-01-09",
        ["Unforeseen conditions behind existing walls"],
    )
    model["allowances"] = [{"name": "Countertops", "amount": "2500", "overage": "If the selection costs more than this allowance, the difference is added to the price."}]
    html = client_html(model).lower()
    assert "unforeseen conditions behind existing walls" in html
    assert "countertops" in html
    assert "allowance" in html
    for banned in ("https", "markup", "overhead", "cost guide", "bls.gov"):
        assert banned not in html
