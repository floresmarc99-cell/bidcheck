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
    expected = ((lowes_bag + lowes_roll) / 2 + (ace_bag + ace_roll) / 2) / 2
    assert row["unit"] == "$/sf"
    assert row["stores"] == 2
    assert Decimal(row["avg"]) == expected.quantize(Decimal("0.01"))
    stores = {listing["store"] for listing in row["listings"]}
    assert stores == {"Lowe's", "Ace Hardware"}
    assert all(listing["url"].startswith("http") and listing["date"] for listing in row["listings"])


def test_osb_uses_both_stores_and_leaves_the_national_average():
    sheet = (Decimal("15.98") + Decimal("15.18")) / 2 / Decimal(32)
    row = _item("OSB 7/16 4x8")
    assert row["stores"] == 2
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
    assert nails["stores"] == 1
    assert nails["store_means"].keys() == {"Lowe's"}
    assert any(row["store"] == "Ace Hardware" and row["package_unit"] == "1 lb" for row in nails["listings"])
    missing = _item("AdvanTech 23/32 4x8 T&G")
    assert missing["priced"] is False
    assert missing["avg"] == ""
    assert all(row["missing"] for row in missing["listings"])


def test_tyvek_roll_is_per_square_foot_and_the_generic_wrap_stays_separate():
    tyvek = _item("Tyvek HomeWrap")
    assert tyvek["unit"] == "$/sf"
    assert tyvek["stores"] == 3
    generic = _item("generic house wrap")
    assert generic["stores"] == 1
    assert "not tyvek" in generic["listings"][0]["product"].lower()
    tape = _item("Tyvek tape")
    assert tape["stores"] == 3
    assert tape["unit"] == "$/roll"
    assert Decimal(tape["avg"]) == ((Decimal("15.72") + Decimal("14.97") + Decimal("25.99")) / 3).quantize(Decimal("0.01"))
