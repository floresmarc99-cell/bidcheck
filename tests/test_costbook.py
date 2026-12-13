"""Round-2 and round-3 cost book. Missing numbers stay blank."""

from decimal import Decimal

from app.costbook import (
    city_permit_lines,
    finish_catalog,
    homedepot_prices,
    long_beach_building_permit,
    reprice_samples,
    school_fee,
    published_waterfall,
)


def _published(name, category):
    rows = [row for row in published_waterfall() if row["job"] == name and row["category"] == category]
    return rows[-1]


def test_sample_jobs_land_on_the_waterfall():
    jobs = {job["name"]: job for job in reprice_samples()}
    addition = jobs["545 sf addition"]
    duplex = jobs["2,726 sf duplex"]
    assert abs(addition["before_psf"] - Decimal("243.90")) < Decimal("0.02")
    assert abs(duplex["before_psf"] - Decimal("231.72")) < Decimal("0.02")
    add_target = _published("545 sf addition", "markup")["running_usd_per_sf"]
    dup_target = _published("2,726 sf duplex", "markup")["running_usd_per_sf"]
    assert abs(addition["after_psf"] - add_target) < Decimal("0.05")
    assert abs(duplex["after_psf"] - dup_target) < Decimal("0.05")
    assert any(line["assumed"] and line["in_total"] for line in addition["lines"])
    assert all(line["citation"]["source_url"] or line["category"] == "crew_rates" for line in addition["lines"] if line["in_total"])


def test_long_beach_bracket_and_blank_gaps():
    fee = long_beach_building_permit(200000)
    assert fee["amount"] == Decimal(1864)
    assert fee["status"] == "priced"
    assert "dpw.lacounty" not in (fee["citation"]["source_url"] or "")
    assert fee["citation"]["source_url"].startswith("http")
    assert long_beach_building_permit(None)["amount"] is None
    gap = city_permit_lines("Bell Gardens")[0]
    assert gap["amount"] is None
    assert gap["status"] == "needs_quote"
    huntington = city_permit_lines("Huntington Park", 100000)[0]
    assert huntington["amount"] is None
    assert "2377" in huntington["assumption"] or "3061" in huntington["assumption"]


def test_school_fee_uses_the_new_rate_and_does_not_zero_a_gap():
    full = school_fee("Norwalk-La Mirada USD", 600)
    assert full["amount"] == Decimal("4.08") * 600
    exempt = school_fee("Norwalk-La Mirada USD", 500)
    assert exempt["amount"] == 0
    assert exempt["how"] == "exempt"
    missing = school_fee("Montebello USD", 600)
    assert missing["amount"] is None
    downey = school_fee("Downey USD", 600)
    assert downey["amount"] == Decimal("5.17") * 600
    assert "stale" in (downey.get("assumption") or "").lower()
    assert school_fee("Downey USD", 400)["how"] == "exempt"
    assert school_fee("Paramount USD", 600)["amount"] == Decimal("5.38") * 600
    lausd = school_fee("Los Angeles USD", 600)
    assert lausd["amount"] == Decimal("5.38") * 600


def test_high_finish_is_an_allowance_and_vanity_is_priced():
    high = finish_catalog("high")
    vanity = next(row for row in high if "vanity" in row["item"].lower())
    assert vanity["allowance"] is True
    assert vanity["unit_price"] is not None
    basic = finish_catalog("basic")
    hardware = next(row for row in basic if "lever" in row["item"].lower() or "hardware" in row["category"].lower())
    assert hardware["status"] == "priced"
    assert homedepot_prices()
    assert any(row["status"] == "needs_quote" for row in homedepot_prices())
