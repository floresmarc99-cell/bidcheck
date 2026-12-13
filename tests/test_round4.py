"""Round-4 fees, workers' comp, and online shelf prices. A missing number stays blank."""

from decimal import Decimal

from app.costbook import city_permit_lines, school_fee
from app.jobcost import estimate_job
from app.round4 import city_permit_v3, sewer_water, wc_cost, wc_for_code
from app.storeprices import store_book


def test_workers_comp_table_and_blank_non_ca_codes():
    framing = wc_for_code("5403")
    assert framing["charged_mid"] == Decimal("15.38")
    assert framing["pure_premium"] == Decimal("12.075")
    assert framing["manual_low"] == Decimal("20.65")
    assert wc_for_code("5432")["charged_mid"] == Decimal("6.74")
    assert wc_for_code("5190")["charged_mid"] == Decimal("4.40")
    assert wc_for_code("5183")["charged_mid"] == Decimal("6.86")
    assert wc_for_code("5552")["charged_mid"] == Decimal("26.19")
    for code in ("5645", "5651"):
        blank = wc_cost(Decimal("10000"), class_code=code)
        assert blank["amount"] is None
        assert "not california" in blank["assumption"].lower()


def test_typed_policy_rate_and_burden_step_up():
    full = wc_cost(Decimal("10000"), rate="15")
    assert full["amount"] == Decimal("1500")
    step = wc_cost(Decimal("10000"), already_in_burden=True)
    embedded = Decimal("12.075") * Decimal("1.01")
    assert step["amount"] == Decimal("10000") * (Decimal("15.38") - embedded) / Decimal(100)
    assert "15.38" in step["assumption"]
    assert "12.075" in step["assumption"]
    mod = wc_cost(Decimal("10000"), rate="10", experience_mod="1.2")
    assert mod["amount"] == Decimal("1200")


def test_city_permits_and_school_fees():
    downey = city_permit_v3("Downey", valuation=200000)
    assert downey["amount"] == Decimal("2171.42") + Decimal("10.32") * 100
    assert "third-party" in downey["assumption"].lower()
    whittier = city_permit_v3("Whittier", valuation=75000)
    assert whittier["amount"] == Decimal("1850")
    assert "third-party" in whittier["assumption"].lower()
    bellflower = city_permit_v3("Bellflower", sqft=400, project_type="addition")
    assert bellflower["amount"] == Decimal("1237")
    south = city_permit_lines("South Gate", 250000)
    assert south[0]["amount"] is None
    assert south[0]["status"] == "needs_quote"
    assert "call the city" in south[0]["assumption"].lower()
    issued = next(line for line in south if line["item"] == "South Gate building permit issuance")
    assert issued["amount"] == Decimal("33.17")
    minimum = next(line for line in south if "plan check minimum" in line["item"])
    assert minimum["amount"] == Decimal("50")
    mep = next(line for line in south if "MEP" in line["item"])
    assert mep["amount"] is None
    assert mep["unit_price"] == Decimal("161")
    green = next(line for line in south if "green building" in line["item"])
    assert green["amount"] is None
    cudahy = city_permit_lines("Cudahy", 75000)
    permit = next(line for line in cudahy if line["item"].startswith("Cudahy building permit"))
    assert permit["amount"] == Decimal("1082.30")
    assert "stale" in permit["assumption"].lower()
    assert "99-34" in permit["assumption"]
    assert next(line for line in cudahy if "plan check" in line["item"])["amount"] == Decimal("919.96")
    assert next(line for line in cudahy if line["item"] == "Cudahy permit issuance")["amount"] == Decimal("28.70")
    assert next(line for line in cudahy if line["item"].startswith("Cudahy SMIP"))["amount"] == Decimal("9.75")
    assert next(line for line in cudahy if line["item"] == "Cudahy green fee")["amount"] == Decimal("3")
    at_200 = city_permit_lines("Cudahy", 200000)
    assert next(line for line in at_200 if line["item"].startswith("Cudahy building permit"))["amount"] == Decimal("2026.10")
    other = city_permit_lines("Cudahy", 100000)
    assert next(line for line in other if line["item"].startswith("Cudahy building permit"))["amount"] is None
    gardens = city_permit_lines("Bell Gardens")[0]
    assert gardens["amount"] is None
    assert "562-806-7740" in gardens["assumption"]
    assert school_fee("Paramount USD", 600)["amount"] == Decimal("5.38") * 600
    assert school_fee("Lynwood USD", 600)["amount"] == Decimal("5.38") * 600
    downey_school = school_fee("Downey USD", 600)
    assert downey_school["amount"] == Decimal("5.17") * 600
    assert "stale" in downey_school["assumption"].lower()
    assert school_fee("Downey USD", 400)["amount"] == 0


def test_sewer_and_water_per_new_unit():
    south = sewer_water("South Gate", "duplex")
    water = next(line for line in south if "water impact" in line["item"])
    assert water["amount"] == Decimal("4477.70") * 2
    lacsd = next(line for line in south if line["item"].startswith("LACSD"))
    assert lacsd["amount"] is None
    assert lacsd["status"] == "needs_quote"
    district = sewer_water("Downey", "duplex", district="2")
    priced = [line for line in district if line["amount"] is not None]
    assert priced
    adu = sewer_water("Downey", "adu", district="2")
    assert any(line["amount"] is None and "ADU" in line["item"] for line in adu)
    assert sewer_water("Downey", "addition") == []


def test_online_materials_stay_off_the_shelf_average():
    book = store_book()
    shelf = book["by_name"]["R-13 kraft insulation"]
    assert not any(str(name).startswith("Online") for name in shelf["store_means"])
    paint = book["by_name"]["Interior paint 1 gal eggshell (Behr Pro) (online)"]
    assert paint["basis"] == "online, no store selected"
    assert paint["priced"] is True
    window = book["by_name"]["Vinyl single-hung window 36x48 (3x4) (online)"]
    assert window["basis"] == "online, no store selected"
    door = book["by_name"]["Exterior prehung steel door 36x80 (online)"]
    assert door["priced"] is True
    romex = book["by_name"]["Romex 12/2 250 ft"]
    assert romex["basis"] == "LA store"
    assert romex["avg"] == "182.00"
    assert romex["store_means"] == {"Lowe's Pico Rivera": "182.00"}
    online = book["by_name"]["Romex 12/2 250 ft (online)"]
    assert online["basis"] == "online, no store selected"
    assert "Lowe's Pico Rivera" not in online["store_means"]
    assert book["by_name"]["Romex 10/2 250 ft"]["avg"] == "314.00"
    assert book["by_name"]["1-gang electrical box, new work"]["avg"] == "0.85"
    assert book["by_name"]["15A duplex receptacle"]["avg"] == "0.97"
    assert book["by_name"]["15A GFCI outlet"]["avg"] == "18.98"
    assert book["by_name"]["200A load center"]["avg"] == "219.00"
    assert book["by_name"]["20A single-pole breaker"]["avg"] == "7.28"
    assert book["by_name"]["PEX-B 3/4 in x 100 ft"]["avg"] == "55.98"
    assert book["by_name"]["PEX 1/2 in crimp elbow"]["store_means"]["Lowe's Pico Rivera"] == "25.33"
    assert all(not name.endswith("(online)") for name in (
        "R-13 kraft insulation",
        "OSB 7/16 4x8",
    ))


def test_allowance_mid_is_editable_and_not_applied_to_a_rule():
    sheet = estimate_job({
        "project_type": "addition",
        "sqft": "545",
        "base_direct": "0",
        "include_subs": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": True,
        "estimate_missing": False,
        "mobilization": False,
    }, {"markup_mode": "cited"})
    plans = next(line for line in sheet["lines"] if "room addition" in line["item"].lower())
    assert plans["amount"] is None
    drawn = estimate_job({
        "project_type": "addition",
        "sqft": "545",
        "base_direct": "0",
        "include_subs": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": True,
        "estimate_missing": False,
        "mobilization": False,
        "plans_already_drawn": "1",
    }, {"markup_mode": "cited"})
    drawn_plans = next(line for line in drawn["lines"] if "room addition" in line["item"].lower())
    assert drawn_plans["amount"] == Decimal(0)
    interior = next(line for line in sheet["lines"] if "interior remodel" in line["item"].lower())
    assert interior["amount"] is None
