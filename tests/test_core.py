"""Behavior the demo has to keep."""

import json
from datetime import date
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from app.engine import analyze_pdf
from app.estimate import apportion, build_client, client_html, enrich, parse_import, review_import
from app.exports import write_client_pdf
from app.money import sanity, score_lines, waterfall
from app.pricing import history_range, load_catalog, validity_warnings

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "samples" / "plans" / "oakland-adu-studio.pdf"
BANNED = [
    "https://", "http://", "homedepot", "lowes", "lowe's", "bls.gov", "dir.ca.gov",
    "overhead", "profit", "margin", "markup", "unit cost", "labor rate", "prevailing",
    "wage", "contingency", "break-even", "breakeven", "supplier", "retrieved",
    "needs price", "home depot", "supreme", "source",
]


def test_studio_takeoff_has_buckets_and_a_real_conflict(tmp_path):
    result = analyze_pdf(PLAN, tmp_path / "crops")
    by = {line["code"]: line for line in result["lines"]}
    assert abs(by["exterior_wall_lf"]["quantity"] - 83.6667) < 0.1
    assert by["exterior_wall_lf"]["bucket"] == "accept"
    assert by["exterior_studs_ea"]["bucket"] == "check"
    assert by["exterior_studs_ea"]["reason"]
    assert by["interior_partitions"]["bucket"] == "unknown"
    assert by["interior_partitions"]["quantity"] is None
    kinds = [item["kind"] for item in result["conflicts"]]
    assert "plate height vs braced-wall height" in kinds
    plate = next(item for item in result["conflicts"] if "plate" in item["kind"])
    assert len(plate["sources"]) >= 2
    assert plate["rfi"]
    assert (tmp_path / "crops" / "exterior_wall_lf.png").stat().st_size > 500


def test_prices_are_cited_and_retail_was_not_invented():
    catalog = load_catalog()
    for record in catalog["records"]:
        assert record["source_url"].startswith("http")
        assert record["date_retrieved"]
        assert record["price_type"] in {"wage_data", "supplier_list", "retail_shelf"}
        assert record["price"] is not None
    assert not any(record["price_type"] == "retail_shelf" for record in catalog["records"])
    log = json.loads((ROOT / "data" / "fetch_log.json").read_text())
    assert any("403" in item["result"] for item in log["attempts"])


def test_import_catches_the_two_thousand_dollar_miss():
    text = (ROOT / "samples" / "fixtures" / "880sf-addition-la-wui.csv").read_text()
    meta, lines = parse_import(text)
    review = review_import(lines, int(meta["stated_total"]), 880, None, True)
    assert review["difference_cents"] == 200_000
    assert any(flag["kind"] == "arithmetic" for flag in review["flags"])
    assert any(flag["kind"] == "no_quantity" for flag in review["flags"])
    assert any(flag["kind"] == "missing_overhead" for flag in review["flags"])
    assert any(flag["kind"] == "missing_profit" for flag in review["flags"])
    assert any(flag["kind"] == "scope_inflates_sf" for flag in review["flags"])


def test_client_copy_hides_internal_fields(tmp_path):
    text = (ROOT / "samples" / "fixtures" / "880sf-addition-la-wui.csv").read_text()
    _, lines = parse_import(text)
    for line in lines:
        line["direct_cents"] = line["amount_cents"]
        line["kind"] = "lump"
    bid = sum(line["amount_cents"] for line in lines)
    model = build_client(lines, bid, {"company": "Phoenix General Construction", "license_no": ""}, "2027-01-09", ["Excluded: Dumpster and haul-off."])
    html = client_html(model)
    pdf_path = tmp_path / "proposal.pdf"
    write_client_pdf(model, pdf_path)
    pdf_text = "\n".join(page.get_text("text") for page in pymupdf.open(pdf_path))
    assert model["total_cents"] == bid
    assert sum(row["cents"] for row in model["rows"]) == bid
    assert "Price valid through 2027-01-09" in html
    assert "Dumpster and haul-off" in html
    folded = (html + "\n" + pdf_text).lower()
    for word in BANNED:
        assert word not in folded, word
    assert "contingency" not in folded


def test_waterfall_and_history_and_validity():
    flow = waterfall(1_000_000, "0.10", "0", "0.10")
    assert flow["breakeven_cents"] == 1_100_000
    assert flow["bid_cents"] == 1_210_000
    assert flow["gross_profit_cents"] == flow["bid_cents"] - flow["breakeven_cents"]
    jobs = [
        {"project_type": "addition", "status": "won", "demo": False, "sqft": 100, "bid_cents": 10000, "name": "a"},
        {"project_type": "addition", "status": "won", "demo": False, "sqft": 100, "bid_cents": 20000, "name": "b"},
    ]
    assert history_range(jobs, "addition") is None
    jobs.append({"project_type": "addition", "status": "won", "demo": True, "sqft": 100, "bid_cents": 30000, "name": "DEMO"})
    # Two real jobs do not get topped up with a demo row.
    assert history_range(jobs, "addition") is None
    demo = [
        {"project_type": "addition", "status": "won", "demo": True, "sqft": 100, "bid_cents": 30000, "name": "DEMO 1"},
        {"project_type": "addition", "status": "won", "demo": True, "sqft": 100, "bid_cents": 40000, "name": "DEMO 2"},
        {"project_type": "addition", "status": "won", "demo": True, "sqft": 100, "bid_cents": 50000, "name": "DEMO 3"},
    ]
    found = history_range(demo, "addition")
    assert found["demo"] is True
    assert found["low"] == 3 and found["high"] == 5
    catalog = load_catalog()
    old = catalog["benchmarks"][0]
    warnings = validity_warnings([old], valid_through=date(2027, 1, 9), window_days=30, today=date(2026, 12, 10))
    assert warnings
    check = sanity(32_700_000, 880, {"low": 300, "high": 650, "high_open": False}, True)
    assert check["flag"] == "In range"
    # The benchmark must not be an input to the bid.
    assert waterfall(32_700_000, 0, 0, 0)["bid_cents"] == 32_700_000


def test_author_reference_scores_without_claiming_field_accuracy():
    result = analyze_pdf(PLAN)
    ref = json.loads((ROOT / "samples" / "references" / "oakland-studio-author.json").read_text())
    framing = [line for line in result["lines"] if line["trade"] == "framing"]
    score = score_lines(framing, ref["lines"])
    assert score["accept_accuracy"] == 1
    assert "not a contractor" in ref["label"].lower() or "Not a contractor" in ref["label"]


def test_mix_is_not_auto_priced():
    catalog = load_catalog()
    result = analyze_pdf(PLAN)
    slab = next(line for line in result["lines"] if line["code"] == "slab_cy")
    bare = enrich([slab], catalog, {}, {}, {}, "", set(), set())[0]
    assert bare["material_cents"] is None
    chosen = enrich([slab], catalog, {"slab_cy": "supreme-2500-1in-5050"}, {}, {}, "public", {"slab_cy"}, set())[0]
    assert chosen["material_cents"] is not None
    assert chosen["labor_cents"] is None
    assert "DIR" in chosen["labor_note"] or "left labor" in chosen["labor_note"]


def test_http_sample_and_import(tmp_path, monkeypatch):
    monkeypatch.setenv("BIDCHECK_DATA", str(tmp_path))
    import app.main as main
    from app.auth import DEMO_EMAIL, DEMO_PASSWORD
    main.DATA = tmp_path
    main.DB_PATH = tmp_path / "bidcheck.db"
    client = TestClient(main.app)
    signin = client.post("/signin", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, follow_redirects=False)
    assert signin.status_code == 303
    response = client.post("/jobs/sample", data={"trade": "framing"}, follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "Exterior wall length" in page.text
    assert "Plate height" in page.text or "plate height" in page.text
    imported = client.post("/import", data={"pasted": ""}, follow_redirects=True)
    assert "327" in imported.text or "327,000" in imported.text or "$327,000" in imported.text
    assert apportion(10, [1, 1, 1]) == [4, 3, 3] or sum(apportion(10, [1, 1, 1])) == 10
