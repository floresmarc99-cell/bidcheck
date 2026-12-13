"""Plan-reader regressions. Fixtures are synthetic. Real plan sets stay out of the repo."""

from pathlib import Path

import pymupdf

from app.engine import analyze_pdf


def _text_plan(path: Path):
    doc = pymupdf.open()
    cover = doc.new_page(width=1224, height=792)
    cover.insert_text((40, 70), "SHEET INDEX")
    cover.insert_text((40, 100), "G1.00")
    cover.insert_text((140, 100), "COVER SHEET")
    cover.insert_text((40, 124), "A1.0")
    cover.insert_text((140, 124), "FLOOR PLAN")
    cover.insert_text((40, 148), "A2.0")
    cover.insert_text((140, 148), "WINDOW AND DOOR SCHEDULE")
    cover.insert_text((40, 172), "S1.0")
    cover.insert_text((140, 172), "FOUNDATION PLAN")
    cover.insert_text((40, 230), "SCOPE OF WORK: LEGALIZE AS-BUILT ADDITION (180.5 SQ.FT), REMODEL KITCHEN (40 SQ.FT)")
    cover.insert_text((40, 254), "THREE CAR CARPORT 514 SQ.FT")
    cover.insert_text((40, 290), "OCCUPANCY GROUP = R-3")
    cover.insert_text((40, 314), "TYPE OF CONSTRUCTION = V-B")
    cover.insert_text((40, 338), "CLIMATE ZONE 9")
    cover.insert_text((40, 362), "FIRE SPRINKLERS = NOT PROVIDED")
    _title(cover, "COVER SHEET", "G1.00", "SCALE : AS SHOWN")

    floor = doc.new_page(width=1224, height=792)
    floor.insert_text((80, 200), "FLOOR PLAN")
    _title(floor, "FLOOR PLAN", "A1.0", "SCALE 1/4\" = 1'-0\"")

    schedule = doc.new_page(width=1224, height=792)
    schedule.insert_text((80, 160), "MARKS")
    schedule.insert_text((220, 160), "SIZE")
    schedule.insert_text((420, 160), "QTY.")
    schedule.insert_text((80, 190), "W1")
    schedule.insert_text((220, 190), "3'-0\" x 4'-0\"")
    schedule.insert_text((420, 190), "02")
    schedule.insert_text((80, 220), "D1")
    schedule.insert_text((220, 220), "2'-8\" x 6'-8\"")
    schedule.insert_text((420, 220), "01")
    schedule.insert_text((80, 250), "W9")
    schedule.insert_text((220, 250), "2'-0\" x 3'-0\"")
    _title(schedule, "WINDOW AND DOOR SCHEDULE", "A2.0", "SCALE : AS SHOWN")

    found = doc.new_page(width=1224, height=792)
    found.insert_text((80, 200), "AREA FOR INSTALLATION OF SINGLE LEVEL DECK.")
    _title(found, "FOUNDATION PLAN", "S1.0", "SCALE 1/4\" = 1'-0\"")

    site = doc.new_page(width=1224, height=792)
    site.insert_text((80, 200), "THREE CAR CARPORT 541 SQ.FT")
    _title(site, "SITE PLAN", "A1.1", "SCALE : AS SHOWN")
    doc.save(path)
    doc.close()


def _pad(page):
    # Keep the text layer above the scan threshold without changing the title block.
    note = "GENERAL NOTE THE CONTRACTOR SHALL VERIFY ALL DIMENSIONS BEFORE WORK."
    for step in range(8):
        page.insert_text((40, 460 + step * 18), note)


def _title(page, title: str, sheet: str, scale: str):
    page.insert_text((980, 700), "SHEET TITLE:")
    page.insert_text((980, 722), title)
    page.insert_text((980, 744), scale)
    page.insert_text((1080, 770), sheet)
    _pad(page)


def _scan(path: Path):
    drawn = pymupdf.open()
    page = drawn.new_page(width=1224, height=792)
    page.insert_text((980, 700), "SHEET TITLE:")
    page.insert_text((980, 722), "FLOOR PLAN")
    page.insert_text((980, 744), "SCALE: 1/4\" = 1'-0\"")
    page.insert_text((1080, 770), "A9.0")
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    drawn.close()
    doc = pymupdf.open()
    blank = doc.new_page(width=1224, height=792)
    blank.insert_image(blank.rect, pixmap=pixmap)
    doc.save(path)
    doc.close()


def test_title_scope_schedule_and_conflicts(tmp_path):
    path = tmp_path / "plan.pdf"
    _text_plan(path)
    result = analyze_pdf(path)
    by_sheet = {page["sheet"]: page for page in result["pages"]}
    assert by_sheet["G1.00"]["title"] == "COVER SHEET"
    assert "FLOOR PLAN" in by_sheet["A1.0"]["title"]
    assert by_sheet["A2.0"]["on_index"] is True
    assert "1/4" in (by_sheet["A1.0"]["scale"] or "")
    scope = result["scope"]
    assert scope["occupancy"] == "R-3"
    assert scope["construction_type"] == "V-B"
    assert scope["climate_zone"] == "9"
    assert scope["sprinklers"] == "not provided"
    assert scope["as_built"] is True
    areas = {item["area"] for item in scope["items"]}
    assert 180.5 in areas
    assert 40 in areas
    kinds = {item["kind"] for item in scope["items"] if item["area"] in {180.5, 40}}
    assert "legalize" in kinds
    assert "remodel" in kinds
    windows = [line for line in result["lines"] if line["code"] == "window_w1"]
    doors = [line for line in result["lines"] if line["code"] == "door_d1"]
    assert windows and windows[0]["quantity"] == 2
    assert "3'-0" in windows[0]["item"]
    assert windows[0]["sheet"] == "A2.0"
    assert doors and doors[0]["quantity"] == 1
    assert not any(line["code"] == "window_w9" for line in result["lines"])
    assert all(line.get("scope_tag") == "as-built" for line in result["lines"] if line["code"] in {"window_w1", "door_d1"})
    conflict_kinds = [item["kind"] for item in result["conflicts"]]
    assert "area mismatch" in conflict_kinds
    assert "note outside scope" in conflict_kinds
    mismatch = next(item for item in result["conflicts"] if item["kind"] == "area mismatch")
    assert "514" in mismatch["summary"] and "541" in mismatch["summary"]


def test_scanned_title_block_uses_ocr(tmp_path):
    path = tmp_path / "scan.pdf"
    _scan(path)
    # The image page has no text layer.
    doc = pymupdf.open(path)
    assert sum(char.isalnum() for char in doc[0].get_text("text")) < 20
    doc.close()
    result = analyze_pdf(path)
    page = result["pages"][0]
    assert page["ocr"] is True
    assert page["sheet"] == "A9.0"
    assert "FLOOR PLAN" in page["title"]
    assert page["confidence"] > 0
    assert result["lines"] == [] or all(line["quantity"] is None or line["bucket"] == "check" for line in result["lines"])
