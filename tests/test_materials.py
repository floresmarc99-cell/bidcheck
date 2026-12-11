"""Material price book: cited listings only, excluded rows out of the averages."""

import csv
from decimal import Decimal
from pathlib import Path

from app.estimate import build_client, client_html
from app.materials import (
    CHECKED,
    change_since_previous,
    is_excluded,
    load_materials,
    match_line,
)

ROOT = Path(__file__).resolve().parents[1]


def test_seed_counts_and_summary_averages():
    book = load_materials()
    raw = list(csv.DictReader((ROOT / "data" / "prices_raw.csv").open()))
    summary = list(csv.DictReader((ROOT / "data" / "pricebook_summary.csv").open()))
    assert len(raw) == 858
    assert len(summary) == 130
    assert book["price_count"] == 858
    assert book["item_count"] == 130
    assert len(book["categories"]) == 12
    assert book["checked"] == CHECKED
    included = [row for row in raw if not is_excluded(row)]
    excluded = [row for row in raw if is_excluded(row)]
    assert len(included) + len(excluded) == 858
    by_item = {}
    for row in summary:
        prices = [
            Decimal(raw_row["normalized_price"])
            for raw_row in raw
            if raw_row["item"] == row["item"] and raw_row["category"] == row["category"] and not is_excluded(raw_row)
        ]
        assert len(prices) == int(row["n"])
        assert sum(1 for raw_row in raw if raw_row["item"] == row["item"] and is_excluded(raw_row)) == int(row["unnormalized_listings_excluded"])
        shown = next(item for item in book["items"] if item["item"] == row["item"] and item["category"] == row["category"])
        assert shown["avg"] == row["avg"]
        assert shown["low"] == row["low"]
        assert shown["high"] == row["high"]
        assert shown["sources_count"] == int(row["sources_count"])
        if prices:
            mean = sum(prices) / len(prices)
            assert abs(mean - Decimal(row["avg"])) <= Decimal("0.006")
            assert abs(min(prices) - Decimal(row["low"])) <= Decimal("0.01")
            assert abs(max(prices) - Decimal(row["high"])) <= Decimal("0.01")
        else:
            assert row["avg"] == ""
            assert shown["no_price"] is True
        by_item[row["item"]] = prices
    # Putting an excluded listing into the average would move it.
    nails = [Decimal(row["price"]) for row in raw if row["item"] == "Framing nails 3-1/4 x .131"]
    included_nails = by_item["Framing nails 3-1/4 x .131"]
    assert len(nails) > len(included_nails)
    polluted = sum(nails) / len(nails)
    assert abs(polluted - Decimal("52.45")) > Decimal("0.5")


def test_history_and_reference_does_not_reach_the_client():
    book = load_materials()
    assert len(book["history"]) == 130
    assert {row["date"] for row in book["history"]} == {CHECKED}
    assert change_since_previous(book["history"], "Bagged concrete 80 lb") is None
    moved = change_since_previous(
        [
            {"item": "Bagged concrete 80 lb", "date": "2026-12-04", "average": "9.00", "count": "3"},
            {"item": "Bagged concrete 80 lb", "date": "2026-12-11", "average": "9.45", "count": "3"},
        ],
        "Bagged concrete 80 lb",
    )
    assert moved["delta"] == Decimal("0.45")
    ref = match_line({"code": "slab_cy", "item": "Slab on grade, 4 in, 2,500 PSI"}, book)
    assert ref["item"] == "Ready-mix concrete 2500 PSI"
    assert ref["avg"] == "128.7"
    assert ref["no_price"] is False
    assert match_line({"code": "floor_finish", "item": "Floor finish"}, book) is None
    missing = match_line({"code": "holdown", "item": "Simpson HDU2 holdown"}, book)
    assert missing["no_price"] is True
    assert missing["avg"] == ""
    line = {
        "item": "Slab on grade, 4 in, 2,500 PSI",
        "kind": "assembly",
        "direct_cents": 100000,
        "amount_cents": 100000,
        "material_ref": ref,
    }
    model = build_client([line], 100000, {"company": "Phoenix General Construction", "license_no": ""}, "2027-01-09", [])
    html = client_html(model).lower()
    assert "128.7" not in html
    assert "national online" not in html
    assert "homedepot" not in html
    assert "average" not in html
