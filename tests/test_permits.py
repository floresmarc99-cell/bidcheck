"""LA County unincorporated permit fees, checked against the Pearblossom example."""

from decimal import Decimal

from app.estimate import build_client, client_html
from app.permits import compute_permits, load_fees, permit_direct_line


def _cents(sheet, name):
    return next(line["amount_cents"] for line in sheet["lines"] if line["name"] == name)


def test_pearblossom_part1_matches_the_county_table():
    energy_da = compute_permits(valuation=Decimal("400207.50"), column="energy_da", sqft=880)
    energy = compute_permits(valuation=Decimal("400207.50"), column="energy", sqft=880)
    assert energy_da["row_not_over"] == Decimal("401000")
    assert _cents(energy_da, "Building permit fee") == 573_143
    assert _cents(energy_da, "Permit issuance fee (building)") == 4_135
    assert _cents(energy_da, "Building plan check fee") == 482_740
    assert _cents(energy_da, "CA Building Standards Commission fee (SB 1473)") == 1_601
    assert _cents(energy_da, "Plan maintenance fee") == 0
    assert _cents(energy_da, "SMIP strong motion fee - Category 1 (1-3 story residential)") == 5_203
    assert energy_da["part1_cents"] == 1_061_619
    assert energy_da["part1_energy_da_cents"] == 1_061_619
    assert energy["part1_cents"] == 1_015_938
    assert energy["part1_energy_cents"] == 1_015_938
    assert energy_da["total_cents"] == 1_061_619
    assert energy["total_cents"] == 1_015_938
    # SMIP is cited and is not added on top of the R-Occupancy column.
    assert energy_da["part1_cents"] == 573_143 + 4_135 + 482_740 + 1_601
    assert "DAPTS" in energy_da["dapts"]
    assert energy_da["band"]["low_cents"] == 1_015_938
    assert energy_da["band"]["high_cents"] == 1_061_619


def test_other_published_rows_and_optional_lines():
    row_b = compute_permits("325000", column="energy_da", sqft=880)
    assert row_b["part1_cents"] == 898_757
    row_c = compute_permits("156314.40", column="energy")
    assert row_c["row_not_over"] == Decimal("157000")
    assert row_c["part1_cents"] == 515_607
    school = compute_permits("400207.50", sqft=880, toggles={"school": True, "fire": True, "fire_developer": True})
    assert _cents(school, "AVUHSD Level 1 residential fee") == 117_920
    assert _cents(school, "Fire plan review - building, dwelling one- and two-family") == 56_500
    assert _cents(school, "Fire field inspection - new construction, dwelling one- and two-family") == 39_000
    assert _cents(school, "Consolidated Fire Protection District Developer Fee - Antelope Valley") == 105_688
    assert school["optional_cents"] == 319_108
    assert school["total_cents"] == 1_061_619 + 319_108
    small = compute_permits("100000", sqft=400, toggles={"school": True})
    assert _cents(small, "Residential additions: fee applies only if the increase exceeds 500 sf") == 0
    fuel = compute_permits("400207.50", sqft=880, existing_sf=1000, toggles={"fuel_mod": True})
    assert _cents(fuel, "Fuel modification plan review & inspection - addition >=50% increase, <2,500 sf total") == 72_300
    too_small = compute_permits("400207.50", sqft=200, existing_sf=1000, toggles={"fuel_mod": True})
    assert _cents(too_small, "Fuel modification plan review & inspection - addition >=50% increase, <2,500 sf total") == 0


def test_trade_minimums_and_not_found_and_client_line():
    traded = compute_permits("400207.50", circuits=1, fixtures=2, conditioned_sf=880)
    electrical = _cents(traded, "Electrical plan check")
    assert electrical == 16_402
    assert _cents(traded, "Plumbing plan check") == 16_402
    assert traded["trade_cents"] > 0
    names = [line["name"] for line in traded["lines"] if line["part"] == "not_found"]
    assert any("Keppel" in name for name in names)
    assert any(line["amount"] == "not found" for line in traded["lines"])
    sheet = compute_permits("400207.50", column="energy_da")
    line = permit_direct_line(sheet)
    model = build_client([line], line["direct_cents"], {"company": "Phoenix General Construction", "license_no": ""}, "2027-01-09", ["Work not listed above is not included."])
    html = client_html(model).lower()
    assert model["rows"] == [{"item": "Permits & fees", "cents": sheet["total_cents"]}]
    assert "permits &amp; fees" in html
    assert "dpw.lacounty" not in html
    assert "formula" not in html
    assert "0.00013" not in html
    assert len(load_fees()["fees"]) == 37
    assert len(load_fees()["not_found"]) == 11
