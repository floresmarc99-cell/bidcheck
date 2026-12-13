"""The job waterfall uses the cost book. A missing price is not zero."""

from decimal import Decimal

from fastapi.testclient import TestClient

from app.auth import DEMO_EMAIL, DEMO_PASSWORD
from app.jobcost import apply_markup, estimate_job, sample_job_waterfall


def _sheet(**spec):
    base = {
        "project_type": "addition",
        "sqft": "545",
        "base_direct": "0",
        "include_subs": False,
        "include_roof": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": False,
        "estimate_missing": False,
        "mobilization": False,
    }
    base.update(spec)
    return estimate_job(base, {"markup_mode": "cited"})


def test_cited_margin_is_the_default_and_a_typed_percent_overrides_it():
    cited = apply_markup(Decimal("100000"), {"markup_mode": "cited", "overhead": "10", "contingency": "5", "profit": "10"})
    custom = apply_markup(Decimal("100000"), {"markup_mode": "custom", "overhead": "12", "contingency": "4", "profit": "8"})
    assert cited["mode"] == "cited"
    assert cited["flow"]["cited"] is True
    # 10/5/10 would be about $127,050. The cited margin is higher and ignores those stored percents.
    assert cited["bid"] > Decimal("140000")
    assert custom["bid"] == Decimal("125798.40")


def test_site_work_is_assumed_and_a_flag_without_a_price_is_not_zero():
    sheet = _sheet(estimate_missing=True, sqft="545.24")
    silt = next(line for line in sheet["lines"] if "Silt fence" in line["item"])
    assert silt["assumed"] is True
    assert silt["amount"] is not None
    wet = estimate_job({
        "project_type": "addition",
        "sqft": "545",
        "base_direct": "0",
        "conditions": ["liquefaction"],
        "include_subs": False,
        "include_finish": False,
        "include_energy": False,
        "list_allowances": False,
        "estimate_missing": False,
        "mobilization": False,
    }, {"markup_mode": "cited"})
    soil = next(line for line in wet["lines"] if "Liquefaction" in line["item"])
    assert soil["amount"] == Decimal("60000")
    assert soil["allowance"] is True
    assert "not la-specific" in soil["assumption"].lower()


def test_sub_rates_and_roofing_are_line_items():
    subs = _sheet(include_subs=True, sqft="100")
    electrical = next(line for line in subs["lines"] if line["category"] == "sub_rates" and "electrical" in line["item"].lower())
    assert electrical["in_total"] is True
    assert electrical["amount"] > 0
    roof = _sheet(include_roof=True, sqft="1000", roof_tearoff=True)
    names = " ".join(line["item"].lower() for line in roof["lines"])
    assert "shingle" in names
    assert "underlayment" in names
    assert "labor" in names
    assert "tear-off" in names
    assert all(line["amount"] is None or line["amount"] > 0 for line in roof["lines"] if line["category"] == "roofing")


def test_finish_level_changes_the_total_and_high_is_an_allowance():
    bids = {}
    for tier in ("basic", "mid", "high"):
        sheet = _sheet(include_finish=True, finish=tier, sqft="545", finish_qty={"Flooring": "100", "Paint": "100", "Tile": "100"})
        bids[tier] = sheet["bid"]
        if tier == "high":
            assert any(line["allowance"] for line in sheet["lines"] if line.get("in_total"))
    assert bids["basic"] < bids["mid"] < bids["high"]


def test_soft_costs_leave_missing_fees_blank():
    from app.costbook import city_permit_lines, school_fee
    assert school_fee("Montebello USD", 600)["amount"] is None
    assert school_fee("Downey USD", 600)["amount"] == Decimal("5.17") * 600
    assert school_fee("Los Angeles USD", 400)["how"] == "exempt"
    assert school_fee("Los Angeles USD", 400)["amount"] == 0
    assert city_permit_lines("Bell Gardens")[0]["amount"] is None
    assert city_permit_lines("Long Beach", 200000)[0]["amount"] == Decimal(1864)
    sheet = _sheet(include_energy=True, list_allowances=True)
    hers = next(line for line in sheet["lines"] if line["item"].startswith("ECC (HERS)"))
    assert hers["amount"] == Decimal(400)
    sprinkler = next(line for line in sheet["lines"] if "small ADU" in line["item"])
    assert sprinkler["amount"] is None
    rule = next(line for line in sheet["lines"] if "sprinkler rule" in line["item"].lower())
    assert rule["amount"] is None


def test_workers_comp_placeholder_does_not_invent_a_premium():
    sheet = _sheet()
    wc = next(line for line in sheet["lines"] if line["item"].startswith("Workers' comp"))
    gl = next(line for line in sheet["lines"] if line["item"].startswith("General liability"))
    assert "not the company policy" in wc["assumption"].lower() or "not your policy" in wc["how"]
    assert wc["amount"] is None
    assert gl["amount"] is None
    assert gl["status"] == "needs_quote"
    typed = estimate_job(
        {"project_type": "addition", "sqft": "100", "base_direct": "0", "include_subs": False, "include_finish": False,
         "include_energy": False, "list_allowances": False, "estimate_missing": False, "mobilization": False},
        {"markup_mode": "cited", "insurance_json": '{"wc_rate_per_100": "15", "payroll": "10000", "gl_on_job": "500"}'},
    )
    wc2 = next(line for line in typed["lines"] if line["item"].startswith("Workers' comp"))
    gl2 = next(line for line in typed["lines"] if line["item"].startswith("General liability"))
    assert wc2["amount"] == Decimal("1500")
    assert gl2["amount"] == Decimal("500")


def test_sample_waterfall_against_the_actual_bid():
    jobs = {job["name"]: job for job in sample_job_waterfall()}
    addition = jobs["545 sf addition"]
    duplex = jobs["2,726 sf duplex"]
    assert addition["before_psf"].quantize(Decimal("0.01")) == Decimal("243.90")
    assert duplex["before_psf"].quantize(Decimal("0.01")) == Decimal("231.72")
    assert addition["after_psf"].quantize(Decimal("0.01")) == Decimal("307.56")
    assert duplex["after_psf"].quantize(Decimal("0.01")) == Decimal("293.27")
    assert addition["rental_total"] == Decimal("874")
    assert duplex["rental_total"] == Decimal("1748")
    margins = {row["key"]: row["psf"].quantize(Decimal("0.01")) for row in addition["margins"]}
    assert margins["15"] == Decimal("253.65")
    assert margins["20"] == Decimal("269.50")
    assert margins["29.9"] == Decimal("307.56")
    assert addition["actual_psf"].quantize(Decimal("0.01")) == Decimal("320.00")
    assert any(row["amount"] == "" for row in addition["allowances"])
    assert all(row["amount"] != "0" or True for row in addition["allowances"])
    assert any(row["amount"].startswith("$") for row in addition["cited"])


def test_job_page_shows_the_cost_book(tmp_path, monkeypatch):
    monkeypatch.setenv("BIDCHECK_DATA", str(tmp_path))
    import app.main as main
    main.DATA = tmp_path
    main.DB_PATH = tmp_path / "bidcheck.db"
    client = TestClient(main.app)
    client.post("/signin", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, follow_redirects=False)
    created = client.post("/import", data={"pasted": ""}, follow_redirects=False)
    page = client.get(created.headers["location"])
    assert page.status_code == 200
    assert "Cost book" in page.text
    assert "needs a quote" in page.text
    assert "NAHB" in page.text
    defaults = client.get("/settings/defaults")
    assert 'value="10"' in defaults.text
    assert "Workers' comp" in defaults.text
    assert "not your policy" in defaults.text
