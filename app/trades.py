"""Trade names shared by actuals, sub quotes, and exclusion checks."""

from __future__ import annotations

import re

# Longer aliases are checked first so "flooring" wins over "floor".
ALIASES: dict[str, tuple[str, ...]] = {
    "electrical": ("electrical", "electric"),
    "plumbing": ("plumbing", "plumber"),
    "hvac": ("hvac", "mechanical"),
    "roofing": ("roofing", "roof"),
    "drywall": ("drywall", "gypsum"),
    "stucco": ("stucco"),
    "concrete": ("concrete"),
    "sprinklers": ("sprinklers", "sprinkler"),
    "solar": ("solar", "photovoltaic"),
    "framing": ("framing"),
    "flooring": ("flooring", "floor"),
    "painting": ("painting", "paint"),
    "insulation": ("insulation"),
    "demolition": ("demolition", "demo"),
    "grading": ("grading"),
    "openings": ("openings", "windows", "doors"),
    "cabinets": ("cabinets", "cabinet"),
    "tile": ("tile"),
}

LABELS = {
    "hvac": "HVAC",
    "pm": "Project management",
}

SKIP_ESTIMATE = {"contingency", "overhead", "profit", "markup"}

_LOOKUP = {}
for _name, _aliases in ALIASES.items():
    _LOOKUP[_name] = _name
    for _alias in _aliases:
        _LOOKUP[_alias] = _name


def canon(value: str) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip().lower())
    if not text:
        return ""
    return _LOOKUP.get(text, text)


def trade_label(name: str) -> str:
    key = canon(name)
    if key in LABELS:
        return LABELS[key]
    return key.replace("_", " ").title()


def known_trades() -> list[str]:
    return sorted(ALIASES)


def trades_mentioned(text: str, skip: str = "") -> list[str]:
    """Other trades named in a sentence, for exclusion overlap."""
    low = (text or "").lower()
    skipped = canon(skip)
    found = []
    aliases = []
    for name, words in ALIASES.items():
        if name == skipped:
            continue
        for word in words:
            aliases.append((len(word), name, word))
    aliases.sort(reverse=True)
    seen = set()
    for _, name, word in aliases:
        if name in seen:
            continue
        if re.search(rf"\b{re.escape(word)}\b", low):
            seen.add(name)
            found.append(name)
    return found
