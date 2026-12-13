"""LA store prices lead. National averages stay on the book as the fallback."""

from decimal import Decimal

from app.materials import load_materials, match_line
from app.storeprices import store_book


def _item(name):
    return store_book()["by_name"][name]


def test_batt_bags_average_per_square_foot_across_stores():
    row = _item("R-13 kraft insulation")
    lowes_bag = Decimal("99.48") / Decimal("106.56")
    lowes_roll = Decimal("28.97") / Decimal("40")
    ace_bag = Decimal("109.99") / Decimal("125.94")
    ace_roll = Decimal("41.99") / Decimal("40")
    lowes_mean = (lowes_bag + lowes_roll) / 2
    ace_mean = (ace_bag + ace_roll) / 2
    # Pico Rivera and Norwalk stock the same bags. Each store is averaged, then the three stores.
    expected = (lowes_mean + lowes_mean + ace_mean) / 3
    assert row["unit"] == "$/sf"
    assert row["stores"] == 3
    assert Decimal(row["avg"]) == expected.quantize(Decimal("0.01"))
    assert set(row["store_means"]) == {"Lowe's Pico Rivera", "Lowe's Norwalk", "Ace Hardware Maywood"}
    priced = [listing for listing in row["listings"] if not listing["missing"]]
    assert priced
    assert all(listing["url"].startswith("http") and listing["date"] for listing in priced)


def test_osb_uses_both_stores_and_leaves_the_national_average():
    sheet = (Decimal("15.98") + Decimal("15.18") + Decimal("15.18")) / 3 / Decimal(32)
    row = _item("OSB 7/16 4x8")
    assert row["stores"] == 3
    assert set(row["store_means"]) == {"Home Depot Huntington Park", "Lowe's Pico Rivera", "Lowe's Norwalk"}
    assert Decimal(row["avg"]) == sheet.quantize(Decimal("0.01"))
    assert _item("OSB 7/16 ForceField")["stores"] == 1
    book = load_materials()
    national = book["by_name"]["OSB 7/16 4x8"]
    assert national["avg"] == "0.459"
    assert national["store"]["unit"] == "$/sf"
    ref = match_line({"item": "OSB 7/16 4x8"}, book)
    assert ref["basis"] == "LA store average"
    assert ref["avg"] == national["store"]["avg"]
    assert ref["national_avg"] == "0.459"
    # Ready-mix is not on a store shelf. The national figure stays the reference.
    slab = match_line({"code": "slab_cy", "item": "Slab"}, book)
    assert slab["avg"] == "128.7"
    assert slab["basis"] == "national"


def test_incompatible_nail_units_are_not_blended_and_gaps_are_blank():
    nails = _item("8d framing nails")
    assert nails["stores"] == 2
    assert set(nails["store_means"]) == {"Lowe's Pico Rivera", "Lowe's Norwalk"}
    assert any(row["store"] == "Ace Hardware Maywood" and row["package_unit"] == "1 lb" for row in nails["listings"])
    missing = _item("AdvanTech 23/32 4x8 T&G")
    assert missing["priced"] is False
    assert missing["avg"] == ""
    assert all(row["missing"] for row in missing["listings"])


def test_tyvek_roll_is_per_square_foot_and_the_generic_wrap_stays_separate():
    tyvek = _item("Tyvek HomeWrap")
    assert tyvek["unit"] == "$/sf"
    assert tyvek["stores"] == 4
    generic = _item("generic house wrap")
    assert generic["stores"] == 1
    assert "not tyvek" in generic["listings"][0]["product"].lower()
    tape = _item("Tyvek tape")
    assert tape["stores"] == 3
    assert tape["unit"] == "$/roll"
    assert Decimal(tape["avg"]) == ((Decimal("15.72") + Decimal("14.97") + Decimal("25.99")) / 3).quantize(Decimal("0.01"))


def test_norwalk_item_numbers_follow_the_product_not_the_pico_list():
    """Norwalk item 6 is a shingle and item 9 is 7/16 OSB. Those numbers mean other products in Pico Rivera."""
    shingles = _item("architectural shingles")
    assert any("Duration COOL" in row["product"] and row["store"] == "Lowe's Norwalk" for row in shingles["listings"])
    underlayment = _item("synthetic roof underlayment")
    assert not any("Duration" in row["product"] or "shingle" in row["product"].lower() and "underlayment" not in row["product"].lower() for row in underlayment["listings"])
    osb = _item("OSB 7/16 4x8")
    assert any(row["store"] == "Lowe's Norwalk" and "7/16" in row["product"] for row in osb["listings"])
    stud = _item("2x6x8")
    assert stud["stores"] == 2
    assert Decimal(stud["avg"]) == Decimal("10.23")
    plywood = _item("15/32 plywood sheathing")
    assert plywood["stores"] == 1
    assert plywood["listings"][0]["store"] == "Lowe's Norwalk"
    assert "CDX plywood 1/2 4x8" not in store_book()["by_name"] or store_book()["by_name"]["CDX plywood 1/2 4x8"]["stores"] == 1
