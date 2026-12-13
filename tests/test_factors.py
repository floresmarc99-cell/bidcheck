from decimal import Decimal

from app.estimate import build_client, client_html
from app.factors import filter_code, labor_reference, ppi_flagged, ppi_summary, ppi_warnings, sales_tax, waste_percent, waste_range


def test_sales_tax_pearblossom_and_palmdale():
    pear = sales_tax("Pearblossom")
    blank = sales_tax("")
    palm = sales_tax("Palmdale")
    assert pear["rate_percent"] == Decimal("10.250")
    assert blank["rate_percent"] == Decimal("10.250")
    assert pear["location"].startswith("Los Angeles County (unincorporated)")
    assert palm["rate_percent"] == Decimal("11.750")
    assert pear["effective"] == "2026-10-01"
    assert "cdtfa.ca.gov" in pear["url"]


def test_waste_default_and_override():
    lumber = waste_range("Lumber framing")
    assert lumber["low"] == Decimal("5")
    assert lumber["high"] == Decimal("15")
    assert waste_percent("Lumber framing") == Decimal("10")
    assert waste_percent("Lumber framing", "12") == Decimal("12")
    assert waste_percent("Lumber framing", Decimal("8")) == Decimal("8")


def test_code_filter_880_cz14_no_bedroom():
    """880 sf, climate zone 14, no bedroom, unsprinklered, no fuel or garage, existing HVAC extended."""
    results = filter_code(sf=880, climate_zone=14, bedrooms=False, sprinklers=False, fuel_or_garage=False, hvac="extended")
    assert len(results) == 42
    by_rule = {row["rule"]: row["result"] for row in results}
    assert by_rule["Energy: addition size threshold >700 sf"] == "applies"
    assert by_rule["Energy: windows"] == "applies"
    assert by_rule["Energy: cool roof"] == "applies"
    assert by_rule["Energy: QII"] == "applies"
    assert by_rule["Energy: whole-house fan"] == "exempt"
    assert by_rule["Energy: whole-dwelling ventilation"] == "exempt"
    assert by_rule["Energy: solar PV"] == "exempt"
    assert by_rule["Energy: battery-ready (BESS)"] == "not_triggered"
    assert by_rule["Energy: space heating type (heat pump)"] == "not_triggered"
    assert by_rule["Energy: ducts"] == "confirm"
    assert by_rule["Energy: ducts in conditioned space"] == "not_triggered"
    assert by_rule["CALGreen: EV readiness"] == "not_triggered"
    assert by_rule["CRC: emergency escape"] == "not_triggered"
    assert by_rule["CRC: CO alarms"] == "not_triggered"
    assert by_rule["CRC: fire sprinklers"] == "not_triggered"
    assert by_rule["CRC: sprinklers, other triggers"] == "confirm"
    assert by_rule["LA County: WUI/FHSZ"] == "confirm"
    assert by_rule["LA County: hillside"] == "confirm"
    assert by_rule["Seismic: design values"] == "confirm"
    assert by_rule["Wind: special wind region"] == "confirm"
    flipped = filter_code(sf=880, climate_zone=14, bedrooms=True, sprinklers=True, fuel_or_garage=True, hvac="new")
    flipped_by = {row["rule"]: row["result"] for row in flipped}
    assert flipped_by["CRC: emergency escape"] == "applies"
    assert flipped_by["CRC: CO alarms"] == "applies"
    assert flipped_by["CRC: fire sprinklers"] == "applies"
    assert flipped_by["Energy: space heating type (heat pump)"] == "applies"
    small = filter_code(sf=400, climate_zone=14, bedrooms=False, sprinklers=False, fuel_or_garage=False, hvac="extended")
    small_by = {row["rule"]: row["result"] for row in small}
    assert small_by["Energy: addition size threshold >700 sf"] == "not_triggered"
    assert small_by["Energy: cool roof"] == "applies"
    other_zone = filter_code(sf=880, climate_zone=8, bedrooms=False, sprinklers=False, fuel_or_garage=False, hvac="extended")
    assert {row["rule"]: row["result"] for row in other_zone}["Energy: cool roof"] == "not_triggered"


def test_ppi_flag_logic():
    assert ppi_flagged("-7.63", "FLAG")
    assert ppi_flagged("5.00", "")
    assert ppi_flagged("-5", "")
    assert not ppi_flagged("-0.03", "")
    assert not ppi_flagged("4.99", "")
    rows = ppi_summary()
    flagged = [row["series"] for row in rows if row["flagged"]]
    assert "Softwood lumber" in flagged
    assert "Ready-mix concrete" not in flagged
    assert any(row["stand_in"] and row["flagged"] for row in rows if row["series"].startswith("OSB"))
    flags = ppi_warnings([{"code": "exterior_studs_ea", "item": "Exterior studs"}])
    assert any(row["series"] == "Softwood lumber" for row in flags)
    assert ppi_warnings([{"code": "slab_cy", "item": "Slab"}]) == []


def test_labor_reference_stays_unfilled_and_uses_your_rate():
    public = labor_reference({"code": "exterior_sheathing_sf"}, {})
    assert public["hours"] == Decimal("0.025")
    assert public["rate"] == Decimal("36.41")
    assert public["label"].startswith("OEWS")
    assert public["older_benchmark"] is True
    yours = labor_reference({"code": "exterior_sheathing_sf"}, {"Carpenters": "55"})
    assert yours["label"] == "your rate"
    assert yours["rate"] == Decimal("55")
    assert yours["extended"] == Decimal("1.375")


def test_client_proposal_omits_labor_tax_and_benchmarks():
    line = {
        "item": "Wall sheathing",
        "direct_cents": 1000,
        "labor_ref": {"source": "https://www.bls.gov/oes/", "label": "OEWS median"},
        "waste_factor": {"category": "Sheathing (OSB/plywood)"},
    }
    model = build_client([line], 1000, {"company": "Phoenix General Construction", "license_no": ""}, "2027-01-09", [])
    html = client_html(model).lower()
    assert "wall sheathing" in html
    for banned in ("oews", "https", "bls.gov", "cdtfa", "sheathing (osb", "prevailing", "markup", "waste"):
        assert banned not in html
