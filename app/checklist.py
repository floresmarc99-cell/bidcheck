"""Scope prompts. These are questions, not prices and not a code ruling."""

ITEMS = [
    {"id": "permits", "label": "Permits and plan check", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "detail": "Fees and the time to get the set through plan check."},
    {"id": "inspections", "label": "Inspections", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "detail": "Inspection trips are easy to leave out of a trade-only takeoff."},
    {"id": "title24", "label": "Title 24 energy compliance", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "detail": "Confirm whether Title 24 applies. This checklist does not decide that."},
    {"id": "dumpster", "label": "Dumpster and haul-off", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "detail": "Debris box and dump fees."},
    {"id": "cleanup", "label": "Cleanup", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "detail": "Final and progress cleanup."},
    {"id": "temp", "label": "Temporary power and toilet", "job_types": ["addition", "new_build", "adu"], "trades": ["general"],
     "detail": "Temp power and a job toilet when the site does not already have them."},
    {"id": "demo", "label": "Demolition", "job_types": ["addition", "remodel"], "trades": ["general"],
     "detail": "Selective demo where the new work meets the existing building."},
    {"id": "patch", "label": "Patching existing finishes", "job_types": ["addition", "remodel"], "trades": ["general", "drywall"],
     "detail": "Patch and paint where new work ties into finishes that stay."},
    {"id": "wui_vents", "label": "Fire-zone vents and ember-resistant details", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["general"],
     "fire_zone": True, "detail": "Shown only when you mark the job as a fire zone. Confirm the details against the code for that parcel. This tool does not look up the parcel."},
    {"id": "framing_hardware", "label": "Hold-downs, straps, and shear nailing", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["framing"],
     "detail": "Hardware and shear nailing beyond the stud count."},
    {"id": "framing_sill", "label": "Treated sill plates", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["framing"],
     "detail": "Pressure-treated sill where wood bears on concrete."},
    {"id": "framing_brace", "label": "Rafter or truss bracing", "job_types": ["addition", "new_build", "adu"], "trades": ["framing"],
     "detail": "Bracing called out on the roof or truss sheets."},
    {"id": "drywall_bead", "label": "Corner bead", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["drywall"],
     "detail": "Bead is often outside the board square footage."},
    {"id": "drywall_backer", "label": "Wet-area backer board", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["drywall"],
     "detail": "Cement board at tile is not the same as the gypsum area."},
    {"id": "concrete_vb", "label": "Vapor barrier under the slab", "job_types": ["addition", "new_build", "adu"], "trades": ["concrete"],
     "detail": "The slab note may name a vapor barrier. Confirm it is in the price."},
    {"id": "concrete_rebar", "label": "Slab reinforcement", "job_types": ["addition", "new_build", "adu", "remodel"], "trades": ["concrete"],
     "detail": "Wire mesh or rebar named on the sheet, plus lap. No price is assumed."},
    {"id": "concrete_anchors", "label": "Anchor bolts", "job_types": ["addition", "new_build", "adu"], "trades": ["concrete"],
     "detail": "Bolts and washers at the sill."},
    {"id": "floor_prep", "label": "Floor prep and underlayment", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["flooring"],
     "detail": "Prep, underlayment, and transitions are separate from the area."},
    {"id": "floor_base", "label": "Baseboard or shoe tied to the floor", "job_types": ["addition", "remodel", "new_build", "adu"], "trades": ["flooring"],
     "detail": "Base that has to come out and go back when the floor is replaced."},
]


def applicable(project_type: str, trade: str, kind: str, fire_zone: bool) -> list[dict]:
    rows = []
    for item in ITEMS:
        if not project_type or project_type not in item["job_types"]:
            continue
        if item.get("fire_zone") and not fire_zone:
            continue
        trades = item["trades"]
        if kind == "import":
            show = "general" in trades or trades[0] in ("framing", "drywall", "concrete", "flooring", "general")
        else:
            show = "general" in trades or trade in trades
        if show:
            rows.append(item)
    return rows


def exclusion_lines(items: list[dict], states: dict) -> list[str]:
    lines = []
    for item in items:
        if states.get(item["id"]) == "exclude":
            lines.append(f"Excluded: {item['label']}. {item['detail']}")
    return lines
