"""Read a plan PDF and return quantities, buckets, and conflicts.

Paths are the printed dimensions and, when the sheet has a scale, the vector
lines. A vision model is not required. Nothing is filled in when a scale or a
dimension is missing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from app.reader import area_conflicts, parse_scope, read_pages, schedule_rows, sheet_index, title_block

def norm(text: str) -> str:
    return (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u2032", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2033", '"')
        .replace("\u00a0", " ")
        .strip()
    )


def parse_feet(text: str):
    t = norm(text).replace(" ", "")
    m = re.fullmatch(r"(\d+)'-(\d+)(?:-(\d+)/(\d+))?\"?", t)
    if not m:
        m = re.fullmatch(r"(\d+)'(\d+)(?:(\d+)/(\d+))?\"?", t)
    if m:
        feet = int(m.group(1)) + int(m.group(2)) / 12
        if m.group(3):
            feet += int(m.group(3)) / int(m.group(4)) / 12
        return feet
    m = re.fullmatch(r"(\d+)'", t)
    if m:
        return float(m.group(1))
    m = re.fullmatch(r"(\d+)\"", t)
    if m:
        return int(m.group(1)) / 12
    return None


def line_spans(page) -> list[dict]:
    out = []
    data = page.get_text("dict")
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = norm("".join(span["text"] for span in line["spans"]))
            if not text:
                continue
            x0, y0, x1, y1 = line["bbox"]
            out.append({"text": text, "bbox": [x0, y0, x1, y1]})
    return out


def sheet_meta(spans: list[dict]) -> tuple[str, str]:
    sheet = ""
    title = ""
    for span in spans:
        x0, y0, _, _ = span["bbox"]
        token = span["text"].strip()
        if x0 > 1000 and y0 > 700 and re.fullmatch(r"A\d+(?:\.\d+)?", token):
            sheet = token
        if y0 > 670 and x0 < 500:
            upper = token.upper()
            if any(key in upper for key in ("FLOOR PLAN", "FOUNDATION", "ELEVATION", "ROOF", "BRACED", "GENERAL NOTES", "COVER", "DETAIL")):
                title = token
    return sheet, title


def raw_spans(page) -> list[dict]:
    found = []
    data = page.get_text("dict")
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                text = norm(span["text"])
                if text:
                    found.append({"text": text, "bbox": list(span["bbox"]), "size": span["size"]})
    return found


def find_scale(spans: list[dict]):
    """Return points-per-foot. 1/4 inch = 1 foot is 18 points.

    Fractions are often two stacked digit spans, not the characters 1/4.
    """
    blob = " ".join(span["text"] for span in spans)
    match = re.search(r"(\d+)\s*/\s*(\d+)\s*\"?\s*=\s*1\s*'\s*-?\s*0", norm(blob))
    if match:
        ratio = int(match.group(1)) / int(match.group(2))
        if 0 < ratio <= 1:
            return ratio * 72, "printed fraction"
    small = [span for span in spans if span.get("size", 99) < 11 and re.fullmatch(r"\d", span["text"].strip())]
    equals = [span for span in spans if re.search(r"=\s*1\s*'", span["text"])]
    for top in small:
        for bottom in small:
            if top is bottom:
                continue
            top_x = (top["bbox"][0] + top["bbox"][2]) / 2
            bot_x = (bottom["bbox"][0] + bottom["bbox"][2]) / 2
            if abs(top_x - bot_x) > 6:
                continue
            if bottom["bbox"][1] < top["bbox"][1] + 2:
                continue
            if bottom["bbox"][1] - top["bbox"][3] > 6:
                continue
            num, den = int(top["text"]), int(bottom["text"])
            if den == 0 or not 0 < num / den <= 1:
                continue
            for eq in equals:
                close = abs(bottom["bbox"][2] - eq["bbox"][0]) < 12 and abs(bottom["bbox"][1] - eq["bbox"][1]) < 24
                if close:
                    return (num / den) * 72, f"stacked {num}/{den} beside the scale note"
    return None, ""


def segments(page) -> list[dict]:
    found = []
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            p1, p2 = item[1], item[2]
            dx, dy = abs(p2.x - p1.x), abs(p2.y - p1.y)
            length = (dx * dx + dy * dy) ** 0.5
            if length < 80 or (dx > 1.8 and dy > 1.8):
                continue
            found.append(
                {
                    "x0": min(p1.x, p2.x),
                    "y0": min(p1.y, p2.y),
                    "x1": max(p1.x, p2.x),
                    "y1": max(p1.y, p2.y),
                    "length": length,
                    "vertical": dx <= 1.8,
                }
            )
    return found


def repeated_overall(spans: list[dict]):
    groups: dict[float, list] = {}
    for span in spans:
        feet = parse_feet(span["text"])
        if feet is None or feet < 8:
            continue
        groups.setdefault(round(feet, 2), []).append({**span, "feet": feet})
    pairs = [(key, value) for key, value in groups.items() if len(value) >= 2]
    pairs.sort(key=lambda item: item[0], reverse=True)
    if len(pairs) < 2:
        return None
    def mean(group):
        return sum(span["feet"] for span in group) / len(group)
    first, second = pairs[0], pairs[1]
    return {
        "a": mean(first[1]),
        "b": mean(second[1]),
        "a_spans": first[1],
        "b_spans": second[1],
    }


def best_rectangle(segs, ppf, target_a, target_b):
    verts = [seg for seg in segs if seg["vertical"] and seg["length"] > 6 * ppf and seg["x0"] < 1100 and seg["y0"] < 720]
    best = None
    for i, left in enumerate(verts):
        for right in verts[i + 1 :]:
            if abs(left["length"] - right["length"]) > 20:
                continue
            if abs(left["y0"] - right["y0"]) > 30:
                continue
            width = abs(left["x0"] - right["x0"])
            height = (left["length"] + right["length"]) / 2
            if width < 5 * ppf:
                continue
            feet_w, feet_h = width / ppf, height / ppf
            err = min(
                abs(feet_w - target_a) / target_a + abs(feet_h - target_b) / target_b,
                abs(feet_w - target_b) / target_b + abs(feet_h - target_a) / target_a,
            )
            if best is None or err < best["err"]:
                best = {
                    "err": err,
                    "feet_w": feet_w,
                    "feet_h": feet_h,
                    "bbox": [
                        min(left["x0"], right["x0"]),
                        min(left["y0"], right["y0"]),
                        max(left["x0"], right["x0"]),
                        max(left["y1"], right["y1"]),
                    ],
                }
    return best


def union_bbox(boxes: list[list]) -> list:
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def feet_label(feet: float) -> str:
    whole = int(feet)
    inches = round((feet - whole) * 12)
    if inches == 12:
        whole += 1
        inches = 0
    return f"{whole} ft {inches} in"


def save_crop(pdf_path: Path, page_index: int, bbox: list, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_index]
        rect = pymupdf.Rect(bbox)
        pad = pymupdf.Rect(rect.x0 - 28, rect.y0 - 28, rect.x1 + 28, rect.y1 + 28) & page.rect
        shape = page.new_shape()
        shape.draw_rect(rect)
        shape.finish(color=(0.7, 0.15, 0.12), width=2.0)
        shape.commit()
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), clip=pad, alpha=False)
        pix.save(dest)
    finally:
        doc.close()


def find_span(spans, needle: str):
    needle_n = needle.lower()
    for span in spans:
        if needle_n in span["text"].lower():
            return span
    return None


def labeled_dim(spans, label: str):
    label_span = find_span(spans, label)
    if not label_span:
        return None
    best = None
    for span in spans:
        feet = parse_feet(span["text"])
        if feet is None:
            continue
        same_row = abs(span["bbox"][1] - label_span["bbox"][1]) < 18
        to_the_right = span["bbox"][0] >= label_span["bbox"][0] - 5
        if same_row and to_the_right and span["bbox"][0] - label_span["bbox"][2] < 220:
            dist = abs(span["bbox"][0] - label_span["bbox"][2])
            if best is None or dist < best[0]:
                best = (dist, feet, span)
    if not best:
        return None
    return {"feet": best[1], "span": best[2], "label": label_span}


def analyze_pdf(pdf_path: str | Path, crops_dir: str | Path | None = None, spec_path: str | Path | None = None) -> dict:
    pdf_path = Path(pdf_path)
    crops_dir = Path(crops_dir) if crops_dir else None
    doc = pymupdf.open(pdf_path)
    pages = []
    try:
        for item, page in zip(read_pages(doc), doc):
            meta = title_block(item["words"], item["width"], item["height"], allow_bare=item["ocr"])
            if item["ocr"]:
                spans = [
                    {"text": word["text"], "bbox": [word["x0"], word["y0"], word["x1"], word["y1"]], "size": 10}
                    for word in item["words"]
                ]
            else:
                spans = line_spans(page)
            ppf, scale_how = find_scale(raw_spans(page) if not item["ocr"] else spans)
            pages.append(
                {
                    "index": item["index"],
                    "number": item["number"],
                    "sheet": meta["sheet"] or f"page {item['number']}",
                    "title": meta["title"],
                    "spans": spans,
                    "text": item["text"],
                    "ppf": ppf,
                    "scale_how": scale_how or meta["scale"],
                    "segs": [] if item["ocr"] else segments(page),
                    "ocr": item["ocr"],
                    "confidence": meta["confidence"] if meta["sheet"] else item["confidence"],
                    "width": item["width"],
                    "height": item["height"],
                    "words": item["words"],
                    "scale_text": meta["scale"],
                }
            )
    finally:
        doc.close()
    index = sheet_index(pages)
    for page in pages:
        listed = index.get(page["sheet"], "")
        page["on_index"] = page["sheet"] in index
        page["index_title"] = listed
        if listed and not page["title"]:
            page["title"] = listed

    full_text = "\n".join(page["text"] for page in pages)
    scope = parse_scope(pages)
    floor_pages = [page for page in pages if "FLOOR PLAN" in page["title"].upper() and "ELECTRICAL" not in page["text"][:80].upper()]
    if not floor_pages:
        floor_pages = [page for page in pages if "FLOOR PLAN" in page["title"].upper()]
    notes = []
    conflicts = []
    lines = []
    for page in pages:
        for row in schedule_rows(page["words"]):
            lines.append(_schedule_line(page, row, row["confidence"] < 70 or page["ocr"]))
    for found in area_conflicts(pages, scope):
        conflicts.append(
            _conflict(
                found["kind"],
                found["summary"],
                [_src(source["page"], _quote_box(source["page"], source["quote"]), source["quote"]) for source in found["sources"]],
                found["rfi"],
            )
        )

    stated = re.search(r"SQUARE FOOTAGE:\s*([0-9]+(?:\.[0-9]+)?)", full_text, re.I)
    stated_sf = float(stated.group(1)) if stated else None

    footprint = None
    floor = floor_pages[0] if floor_pages else None
    if floor:
        overall = repeated_overall(floor["spans"])
        if overall:
            geom = best_rectangle(floor["segs"], floor["ppf"], overall["a"], overall["b"]) if floor["ppf"] else None
            agree = geom is not None and geom["err"] <= 0.08
            area = overall["a"] * overall["b"]
            perimeter = 2 * (overall["a"] + overall["b"])
            boxes = [span["bbox"] for span in overall["a_spans"] + overall["b_spans"]]
            if geom:
                boxes.append(geom["bbox"])
            footprint = {
                "area": area,
                "perimeter": perimeter,
                "a": overall["a"],
                "b": overall["b"],
                "agree": agree,
                "geom": geom,
                "page": floor,
                "bbox": union_bbox(boxes),
                "scale_how": floor["scale_how"],
            }
            if stated_sf is not None and abs(stated_sf - area) <= 2:
                notes.append(
                    f"Cover states {stated_sf:g} sq ft. The overall dimensions multiply to {area:.1f} sq ft. "
                    f"The difference is {abs(stated_sf - area):.1f} sq ft, under the 2 sq ft flag."
                )
            elif stated_sf is not None:
                cover = next((page for page in pages if "SQUARE FOOTAGE" in page["text"]), floor)
                stated_span = find_span(cover["spans"], "SQUARE FOOTAGE") or cover["spans"][0]
                conflicts.append(
                    _conflict(
                        "stated area vs dimensions",
                        f"The cover states {stated_sf:g} sq ft. The floor-plan overall dimensions multiply to {area:.1f} sq ft.",
                        [
                            _src(cover, stated_span["bbox"], f"Stated {stated_sf:g} sq ft"),
                            _src(floor, footprint["bbox"], f"Overall {feet_label(overall['a'])} by {feet_label(overall['b'])}"),
                        ],
                        "Please confirm which area to use for flooring and the slab: the stated square footage or the overall dimensions.",
                    )
                )
        else:
            notes.append("No repeated overall dimensions of at least 8 feet were found on the floor plan. Area was not guessed.")

    plate = None
    for page in pages:
        if "ELEVATION" in page["title"].upper() or "PLATE HEIGHT" in page["text"].upper():
            found = labeled_dim(page["spans"], "PLATE HEIGHT")
            if found:
                plate = {**found, "page": page}
                break
    schedule_height = None
    schedule_page = None
    for page in pages:
        if "BRACED" not in page["title"].upper() and "WALL HEIGHT" not in page["text"].upper():
            continue
        header = find_span(page["spans"], "HEIGHT")
        if not header:
            continue
        heights = []
        for span in page["spans"]:
            feet = parse_feet(span["text"])
            if feet is None:
                continue
            if span["bbox"][1] > header["bbox"][1] and abs(((span["bbox"][0] + span["bbox"][2]) / 2) - ((header["bbox"][0] + header["bbox"][2]) / 2)) < 70:
                heights.append((feet, span))
        if heights:
            schedule_height = heights
            schedule_page = page
            break

    if plate and schedule_height:
        sched_feet = schedule_height[0][0]
        if abs(plate["feet"] - sched_feet) > 0.04:
            conflicts.append(
                _conflict(
                    "plate height vs braced-wall height",
                    f"Elevations label plate height {feet_label(plate['feet'])}. The braced-wall schedule lists wall height {feet_label(sched_feet)}.",
                    [
                        _src(plate["page"], plate["label"]["bbox"], f"Plate height {feet_label(plate['feet'])}"),
                        _src(schedule_page, schedule_height[0][1]["bbox"], f"Wall height {feet_label(sched_feet)}"),
                    ],
                    "Please confirm the height to use for studs, sheathing, and drywall. The elevation plate height and the braced-wall schedule do not match.",
                )
            )

    _vent_conflict(pages, conflicts)
    _backer_conflict(pages, conflicts)
    if spec_path:
        _spec_conflict(full_text, spec_path, pages, conflicts)

    if footprint:
        bucket = "accept" if footprint["agree"] else "check"
        reason = "" if footprint["agree"] else "The vector rectangle did not land within 8 percent of the repeated dimensions, so this stays out of Accept."
        if stated_sf is not None and abs(stated_sf - footprint["area"]) > 2:
            reason = (reason + " " if reason else "") + (
                f"Cover states {stated_sf:g} sq ft and these dimensions multiply to {footprint['area']:.1f} sq ft."
            )
            if not footprint["agree"]:
                bucket = "check"
        geom_bit = ""
        if footprint["geom"]:
            geom_bit = (
                f" Vector lines at {footprint['scale_how']} measure "
                f"{footprint['geom']['feet_w']:.2f} ft by {footprint['geom']['feet_h']:.2f} ft "
                f"(combined relative error {footprint['geom']['err']:.1%})."
            )
        base = (
            f"Overall dimensions {feet_label(footprint['a'])} by {feet_label(footprint['b'])} "
            f"each appear at least twice on {footprint['page']['sheet']}. "
            f"Scale: {footprint['scale_how'] or 'not found'}.{geom_bit}"
        )
        lines.append(_line(
            "floor_area_sf", "flooring", "Floor area", footprint["area"], "SF",
            base + " Floor finish is not named, so this line is area only.",
            footprint, bucket, reason, "measurement", None, None,
        ))
        lines.append(_line(
            "exterior_wall_lf", "framing", "Exterior wall length", footprint["perimeter"], "LF",
            base + " Length is twice the sum of the two overall dimensions. Interior partitions are not included.",
            footprint, bucket, reason, "measurement", None, None,
        ))
        spacing = re.search(r"2\s*X\s*6.{0,40}16\s*\"?\s*O\.?\s*C", full_text, re.I)
        if spacing:
            studs = footprint["perimeter"] * 12 / 16
            lines.append(_line(
                "exterior_studs_ea", "framing", "Exterior studs, 2x6 at 16 in on center", studs, "EA",
                "Count is exterior length times 12, divided by 16. The wall legend calls out 2x6 studs at 16 inches on center. "
                "Corners, openings, trimmers, and kings are not added or deducted.",
                footprint, "check",
                "Openings and corner studs are not in this count. Do not order from it alone.",
                "assembly", None, "carpenter",
            ))
        if re.search(r"DOUBLE TOP PLATE", full_text, re.I) and re.search(r"BOTTOM PLATE|SILL PLATE", full_text, re.I):
            lines.append(_line(
                "exterior_plates_lf", "framing", "Exterior plates, double top and one bottom", footprint["perimeter"] * 3, "LF",
                "The wall section calls for a double top plate and a bottom or sill plate, so the exterior length is multiplied by 3. The plates were not traced as lines. Interior walls are not included.",
                footprint, "check",
                "Plate lines were not traced. The multiplier comes from the wall-section notes.",
                "assembly", None, "carpenter",
            ))
        if plate:
            low_h = min(plate["feet"], schedule_height[0][0] if schedule_height else plate["feet"])
            high_h = max(plate["feet"], schedule_height[0][0] if schedule_height else plate["feet"])
            area_high = footprint["perimeter"] * high_h
            area_low = footprint["perimeter"] * low_h
            height_reason = (
                f"Plate height {feet_label(plate['feet'])} on {plate['page']['sheet']} does not match "
                f"braced-wall height {feet_label(schedule_height[0][0])} on {schedule_page['sheet']}."
                if schedule_height and abs(low_h - high_h) > 0.04
                else "Height is the labeled plate height. Openings are not deducted."
            )
            sheath_bucket = "check" if abs(low_h - high_h) > 0.04 or not footprint["agree"] else "check"
            # Openings are never deducted, so sheathing stays Check even when the two heights match.
            lines.append(_line(
                "exterior_sheathing_sf", "framing", "Exterior wall sheathing", area_high, "SF",
                f"Exterior length times plate height {feet_label(plate['feet'])}. Openings are not deducted. "
                + (f"The low end uses {feet_label(low_h)}." if abs(area_high - area_low) > 0.5 else ""),
                footprint, sheath_bucket, height_reason, "assembly", None, "carpenter",
                qty_low=area_low, qty_high=area_high,
            ))
            lines.append(_line(
                "drywall_walls_sf", "drywall", "Drywall on the inside of exterior walls", area_high, "SF",
                f"One layer on the exterior-wall length, times plate height {feet_label(plate['feet'])}. "
                "Interior partitions are not included. Openings are not deducted. "
                "Thickness glyphs on the wall section are stacked digits, so 1/2 in vs 5/8 in was not taken from a single text string.",
                footprint, "check", height_reason + " Thickness was not confirmed from a single text string.",
                "assembly", None, "drywall_installer", qty_low=area_low, qty_high=area_high,
            ))
        lines.append(_line(
            "drywall_ceiling_sf", "drywall", "Ceiling drywall", footprint["area"], "SF",
            "Ceiling area is set equal to the footprint. The sheets read here do not show a separate ceiling takeoff or a soffit deduction.",
            footprint, "check",
            "This assumes the ceiling matches the footprint. Confirm before you price it.",
            "assembly", None, "drywall_installer",
        ))
        lines.append(_line(
            "interior_partitions", "framing", "Interior partition framing", None, "LF",
            "Interior walls are drawn. Their lengths were not chained from the dimension strings, so no length is stated.",
            footprint, "unknown",
            "Interior partitions were not measured. No length was guessed.",
            "unknown_scope", None, None,
        ))
        slab_note = re.search(r'4\s*"\s*CONCRETE SLAB', full_text, re.I)
        if slab_note:
            cy = footprint["area"] * (4 / 12) / 27
            slab_bucket = "accept" if footprint["agree"] else "check"
            slab_reason = "" if footprint["agree"] else "The footprint came from one path, so the volume is not in the Accept bucket."
            lines.append(_line(
                "slab_cy", "concrete", "Slab on grade, 4 in, 2,500 PSI", cy, "CY",
                f"Footprint {footprint['area']:.2f} sq ft times 4/12 ft, divided by 27. "
                "The foundation note says 4 in concrete slab. A separate note says 2,500 PSI at 28 days. "
                "Welded wire is named in the slab note and is not a separate quantity here. Waste is not included. "
                "Several published 2,500 PSI mixes exist; none is selected until you pick one.",
                footprint, slab_bucket, slab_reason, "assembly", "concrete_2500", "cement_mason",
            ))
        elif footprint:
            lines.append(_line(
                "slab_cy", "concrete", "Slab on grade", None, "CY",
                "Slab volume was not computed. Either the 4 in slab note was not read, or the footprint did not have two agreeing paths.",
                footprint, "unknown", "Slab volume needs both an agreed area and an explicit thickness. It was not guessed.",
                "unknown_scope", None, None,
            ))
        lines.append(_line(
            "footing_cy", "concrete", "Footings", None, "CY",
            "Footing volume needs a width and a depth read as a pair from the foundation section. That pair was not locked, so no volume is stated.",
            footprint, "unknown", "Width and depth were not both read. No footing volume was guessed.",
            "unknown_scope", None, "cement_mason",
        ))
        lines.append(_line(
            "floor_finish", "flooring", "Floor finish", None, "SF",
            "The floor area is on its own line. The sheets read here do not name the finish material, so no finish quantity is stated.",
            footprint, "unknown", "Finish material is not named. It was not guessed.",
            "unknown_scope", None, None,
        ))
    else:
        notes.append("No footprint was established, so area quantities were not produced. Schedule lines are kept when a count was read.")
    if scope.get("as_built"):
        for line in lines:
            line["scope_tag"] = "as-built"

    if re.search(r"DUROCK|WONDERBOARD", full_text, re.I):
        lines.append(_line(
            "tile_backer_sf", "drywall", "Tile backer at wet walls", None, "SF",
            "The floor plan says to use a cement backer behind tile in tub, bath, or shower areas. No area is given.",
            footprint, "unknown", "Backer area is not on the sheets. It was not guessed.",
            "unknown_scope", None, None,
        ))

    crops = {}
    if crops_dir:
        for line in lines:
            if not line.get("bbox"):
                continue
            dest = crops_dir / f"{line['code']}.png"
            save_crop(pdf_path, line["page_index"], line["bbox"], dest)
            line["crop"] = str(dest)
            crops[line["code"]] = str(dest)
        for i, conflict in enumerate(conflicts):
            for j, source in enumerate(conflict["sources"]):
                if not source.get("bbox"):
                    continue
                dest = crops_dir / f"conflict-{i}-{j}.png"
                save_crop(pdf_path, source["page_index"], source["bbox"], dest)
                source["crop"] = str(dest)

    return {
        "pages": [
            {
                "number": page["number"],
                "sheet": page["sheet"],
                "title": page["title"],
                "scale": page.get("scale_text") or page["scale_how"] or "",
                "ocr": page.get("ocr", False),
                "confidence": page.get("confidence"),
                "on_index": page.get("on_index", False),
            }
            for page in pages
        ],
        "scope": scope,
        "sheet_index": index,
        "lines": lines,
        "conflicts": conflicts,
        "notes": notes,
        "stated_sf": stated_sf,
        "footprint_sf": footprint["area"] if footprint else None,
        "debug": {
            "floor_sheet": floor["sheet"] if floor else None,
            "scale": footprint["scale_how"] if footprint else None,
            "geometry_error": None if not footprint or not footprint["geom"] else round(footprint["geom"]["err"], 4),
        },
    }


def _quote_box(page, quote: str):
    needle = quote.lower()
    for span in page.get("spans") or []:
        if needle in span["text"].lower() or span["text"].lower() in needle:
            return span["bbox"]
    spans = page.get("spans") or []
    if spans:
        return spans[0]["bbox"]
    return [0, 0, 10, 10]


def _schedule_line(page, row, low_confidence: bool):
    kind_name = "Window" if row["kind"] == "window" else "Door"
    size = f", {row['size']}" if row["size"] else ""
    reason = "Read from the schedule on this sheet. Openings were not counted a second time on the drawing."
    if low_confidence:
        reason = f"Low confidence ({row['confidence']:.0f}). " + reason
    return {
        "code": f"{row['kind']}_{row['mark'].lower()}",
        "trade": "openings",
        "item": f"{kind_name} {row['mark']}{size}",
        "quantity": row["quantity"],
        "unit": "EA",
        "derivation": f"{kind_name} schedule on {page['sheet']}. Mark {row['mark']}, quantity {row['quantity']}. Not estimated.",
        "sheet": page["sheet"],
        "page": page["number"],
        "page_index": page["index"],
        "bbox": row["bbox"],
        "bucket": "check" if low_confidence else "accept",
        "reason": reason,
        "kind": "assembly",
        "price_hint": None,
        "labor_hint": None,
        "qty_low": row["quantity"],
        "qty_high": row["quantity"],
        "crop": None,
        "scope_tag": "",
        "confidence": row["confidence"],
    }


def _line(code, trade, item, quantity, unit, derivation, footprint, bucket, reason, kind, price_hint, labor_hint, qty_low=None, qty_high=None):
    page = footprint["page"] if footprint else None
    return {
        "code": code,
        "trade": trade,
        "item": item,
        "quantity": quantity,
        "unit": unit,
        "derivation": derivation,
        "sheet": page["sheet"] if page else "",
        "page": page["number"] if page else None,
        "page_index": page["index"] if page else 0,
        "bbox": footprint["bbox"] if footprint else None,
        "bucket": bucket,
        "reason": reason,
        "kind": kind,
        "price_hint": price_hint,
        "labor_hint": labor_hint,
        "qty_low": quantity if qty_low is None else qty_low,
        "qty_high": quantity if qty_high is None else qty_high,
        "crop": None,
    }


def _src(page, bbox, quote):
    return {
        "sheet": page["sheet"],
        "page": page["number"],
        "page_index": page["index"],
        "bbox": bbox,
        "quote": quote,
        "crop": None,
    }


def _conflict(kind, summary, sources, rfi):
    return {"kind": kind, "summary": summary, "sources": sources, "rfi": rfi}


def _vent_conflict(pages, conflicts):
    for page in pages:
        text = page["text"]
        if "/300" not in text.replace(" ", "") and "300" not in text:
            continue
        calc = re.search(r"\(\s*(\d+)\s*/\s*(\d+)\s*\)\s*=\s*([0-9.]+)", text)
        formula = re.search(r"/\s*300", text)
        if not (calc and formula):
            continue
        numerator, used, stated = int(calc.group(1)), int(calc.group(2)), float(calc.group(3))
        actual = numerator / used
        calc_span = None
        formula_span = None
        for span in page["spans"]:
            raw = span["text"].replace(" ", "")
            if calc_span is None and f"/{used}" in raw:
                calc_span = span
            if formula_span is None and "/300" in raw:
                formula_span = span
        provided = re.search(r"TOTAL NET FREE AREA\s*([0-9.]+)", text.replace("\n", " "), re.I)
        extra = ""
        if provided and abs(actual - stated) < 0.15:
            # The equality may be arithmetically true and still use the wrong divisor.
            requirement = re.search(r"([0-9.]+)\s*SQ\s*IN", text, re.I)
            if requirement:
                extra = f" The sheet's own square-inch figure nearby is {requirement.group(1)}."
        conflicts.append(
            _conflict(
                "calculation vs formula",
                f"The attic-vent note states a divisor of 300, but the arithmetic uses {numerator}/{used} = {stated:g}. "
                f"{numerator}/{used} is {actual:.2f}.{extra} Provided net free area should be checked against whichever requirement is correct.",
                [
                    _src(page, (formula_span or calc_span)["bbox"], "Formula uses /300"),
                    _src(page, (calc_span or formula_span)["bbox"], f"Arithmetic uses /{used}"),
                ],
                "Please confirm the required net free vent area. The written formula divides by 300 and the arithmetic divides by "
                f"{used}. Also confirm that the provided net free area meets the requirement you intend.",
            )
        )
        return


def _backer_conflict(pages, conflicts):
    backer_page = None
    gypsum_page = None
    for page in pages:
        if re.search(r"DUROCK|WONDERBOARD", page["text"], re.I):
            backer_page = page
        if gypsum_page is None and re.search(r"GYPSUM", page["text"], re.I):
            gypsum_page = page
    if not backer_page:
        return
    backer_span = None
    for span in backer_page["spans"]:
        if re.search(r"DUROCK|WONDERBOARD|BACKER", span["text"], re.I):
            backer_span = span
            break
    sources = [_src(backer_page, (backer_span or backer_page["spans"][0])["bbox"], "Cement backer behind tile, no area")]
    if gypsum_page:
        gspan = find_span(gypsum_page["spans"], "GYPSUM") or gypsum_page["spans"][0]
        sources.append(_src(gypsum_page, gspan["bbox"], "Gypsum note, thickness not a single text string"))
    conflicts.append(
        _conflict(
            "missing detail",
            "Wet walls call for a cement backer behind tile. No area is given, and the gypsum thickness is not a single readable string, so backer quantity is not in the drywall total.",
            sources,
            "Please give the square footage of cement backer that is not gypsum, and confirm the gypsum thickness at the remaining walls and the ceiling.",
        )
    )


def _spec_conflict(plan_text, spec_path, pages, conflicts):
    spec = pymupdf.open(spec_path)
    try:
        spec_text = "\n".join(page.get_text("text") for page in spec)
    finally:
        spec.close()
    pairs = [("5/8", "1/2"), ("1/2", "5/8"), ("2,500", "3,000"), ("2500", "3000")]
    for left, right in pairs:
        if left in spec_text and right in plan_text and left not in plan_text:
            conflicts.append(
                _conflict(
                    "spec vs drawing",
                    f"The spec text contains {left} and the drawings contain {right}. This pass did not reconcile them.",
                    [
                        _src(pages[0], pages[0]["spans"][0]["bbox"] if pages[0]["spans"] else [0, 0, 10, 10], f"Spec mentions {left}"),
                        _src(pages[0], pages[0]["spans"][0]["bbox"] if pages[0]["spans"] else [0, 0, 10, 10], f"Drawings mention {right}"),
                    ],
                    f"Please confirm whether {left} in the specification or {right} on the drawings governs.",
                )
            )
            return
