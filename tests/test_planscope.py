"""Plan findings come from sheet text. A blank or ambiguous note is not a price."""

from decimal import Decimal
from pathlib import Path

from app.jobcost import estimate_job
from app.planscope import detect_pages, detect_pdf
from app.rentals import rental_lines, rental_total

PLANS = Path(__file__).resolve().parents[1] / "samples" / "plans"


def _page(text: str, sheet: str = "A0.1") -> dict:
    return {"sheet": sheet, "title": "", "text": text, "number": 1}


def test_yes_no_sprinklers_are_confirm_and_a_sink_is_not_a_flood_zone():
    scope = detect_pages([
        _page("SHEET INDEX:\nA0.1     COVER SHEET\nFIRE SPRINKLERS: YES/NO\nHERS Verification required per T24"),
        _page("Install air gaps at the flood-level of the sink.", "A1"),
    ])
    assert scope["items"]["sprinklers"]["status"] == "confirm"
    assert scope["items"]["flood"]["status"] == "off"
    assert scope["items"]["title24"]["status"] == "on"
    assert "HERS" in scope["items"]["title24"]["snippet"] or "T24" in scope["items"]["title24"]["snippet"]
    assert scope["plans_already_drawn"] is True


def test_s_sheet_turns_structural_on_and_nfpa_turns_sprinklers_on():
    scope = detect_pages([
        _page("SHEET INDEX:\nS1     STRUCTURAL\nFP1     FIRE SPRINKLER\nA1     FLOOR PLAN"),
        _page("NFPA 13D system throughout the dwelling.", "FP1"),
    ])
    assert scope["items"]["structural"]["status"] == "on"
    assert scope["items"]["structural"]["sheet"] == "S1"
    assert scope["items"]["sprinklers"]["status"] == "on"


def test_confirm_is_not_priced_and_an_upload_zeros_the_architect():
    scope = detect_pages([_page("FIRE SPRINKLERS: YES/NO\nTRUSS CALCS REQUIRED")])
    sheet = estimate_job({
        "project_type": "addition",
        "sqft": "400",
        "base_direct": "1000",
        "include_subs": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": True,
        "estimate_missing": False,
        "mobilization": False,
        "plan_scope": scope,
        "plans_already_drawn": "1",
    }, {"markup_mode": "cited"})
    sprinkler = next(line for line in sheet["lines"] if "small ADU" in line["item"])
    structural = next(line for line in sheet["lines"] if line["item"].startswith("Structural engineer - per project"))
    architect = next(line for line in sheet["lines"] if "room addition" in line["item"].lower())
    assert sprinkler["amount"] is None
    assert "confirm" in structural["assumption"].lower() or structural["amount"] is None
    assert architect["amount"] == Decimal(0)
    forced = estimate_job({
        "project_type": "addition",
        "sqft": "400",
        "base_direct": "0",
        "include_subs": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": True,
        "estimate_missing": False,
        "mobilization": False,
        "scope_sprinklers": "on",
    }, {"markup_mode": "cited"})
    assert next(line for line in forced["lines"] if "small ADU" in line["item"])["amount"] == Decimal("8000")


def test_owned_equipment_is_zero_and_rentals_stay_out_of_direct():
    rented = rental_lines(2, set())
    mini = next(line for line in rented if line["rental_key"] == "mini_excavator")
    assert mini["amount"] == Decimal("315") * 2
    assert mini["in_total"] is False
    owned = rental_lines(2, {"mini_excavator", "plate_compactor"})
    assert rental_total(owned) == Decimal(0)
    assert next(line for line in owned if line["rental_key"] == "mini_excavator")["amount"] == Decimal(0)
    pump = next(line for line in rented if line["rental_key"] == "concrete_pump")
    assert pump["amount"] is None


def test_sample_plan_sets_detect_adu_hers_and_an_open_sprinkler_box():
    studio = detect_pdf(PLANS / "oakland-adu-studio.pdf")
    onebed = detect_pdf(PLANS / "oakland-adu-1bed.pdf")
    for scope in (studio, onebed):
        assert scope["items"]["sprinklers"]["status"] == "confirm"
        assert "YES/NO" in scope["items"]["sprinklers"]["snippet"].upper() or "YES" in scope["items"]["sprinklers"]["snippet"].upper()
        assert scope["items"]["title24"]["status"] == "on"
        assert scope["items"]["adu"]["status"] == "on"
        assert scope["items"]["adu"]["units"] == 1
        assert scope["items"]["flood"]["status"] == "off"
        assert scope["items"]["fire_zone"]["status"] == "off"
        assert scope["items"]["survey"]["status"] == "off"
        assert scope["items"]["soils"]["status"] == "off"
        assert scope["items"]["demolition"]["status"] == "off"
        assert scope["items"]["finish"]["status"] == "off"
        assert scope["plans_already_drawn"] is True
        assert any(row["prefix"] == "A" for row in scope["sheets"])
    assert studio["items"]["structural"]["status"] == "confirm"
    assert onebed["items"]["utilities"]["status"] == "on"
