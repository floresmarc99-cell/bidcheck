"""Cited price records. A missing price stays missing."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICE_PATH = ROOT / "data" / "prices.json"
STALE_DAYS = 30

def load_catalog(path: Path | None = None) -> dict:
    raw = json.loads((path or PRICE_PATH).read_text())
    raw["by_id"] = {record["id"]: record for record in raw["records"]}
    return raw


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    return datetime.strptime(value[:10], "%Y-%m-%d").date()


def age_days(value: str | None, today: date) -> int | None:
    day = parse_day(value)
    if day is None:
        return None
    return (today - day).days


def is_stale(record: dict, today: date) -> bool:
    basis = record.get("price_date") or record.get("published_date") or record.get("date_retrieved")
    age = age_days(basis, today)
    return age is None or age > STALE_DAYS


def record_date(record: dict) -> str | None:
    return record.get("price_date") or record.get("published_date") or record.get("date_retrieved")


def group_records(catalog: dict, group: str) -> list[dict]:
    return [record for record in catalog["records"] if record.get("group") == group]


def benchmark_choices(catalog: dict) -> list[dict]:
    return list(catalog["benchmarks"])


def find_benchmark(catalog: dict, project_type: str, area_tier: str) -> dict | None:
    for item in catalog["benchmarks"]:
        if item["project_type"] == project_type and item["area_tier"] == area_tier:
            return item
    return None


def history_range(jobs: list[dict], project_type: str) -> dict | None:
    """Min and max bid $/SF from won jobs. Real jobs win over labeled demo rows."""
    def usable(job, demo: bool):
        return (
            job.get("project_type") == project_type
            and job.get("status") == "won"
            and bool(job.get("demo")) == demo
            and job.get("sqft")
            and job.get("bid_cents")
        )
    real = [job for job in jobs if usable(job, False)]
    demo = [job for job in jobs if usable(job, True)]
    chosen = real if len(real) >= 3 else demo if len(demo) >= 3 else []
    if len(chosen) < 3:
        return None
    values = [job["bid_cents"] / 100 / job["sqft"] for job in chosen]
    return {
        "source": "your_history",
        "demo": not real,
        "low": min(values),
        "high": max(values),
        "n": len(chosen),
        "label": "Your history" if real else "Your history (labeled demo rows, not real jobs)",
        "jobs": [
            {"name": job["name"], "psf": job["bid_cents"] / 100 / job["sqft"], "demo": bool(job.get("demo"))}
            for job in chosen
        ],
    }


def validity_warnings(records: list[dict], *, valid_through: date, window_days: int, today: date) -> list[str]:
    warnings = []
    seen = set()
    for record in records:
        name = record.get("item") or record.get("label") or record.get("publisher")
        basis = record_date(record)
        age = age_days(basis, today)
        pending = []
        if age is None:
            pending.append(f"{name}: the source page has no date. Retrieved {record.get('date_retrieved') or 'on an unknown day'}.")
        else:
            if age > window_days:
                pending.append(
                    f"{name}: dated {basis}, {age} days ago, which is older than this proposal's {window_days}-day validity window."
                )
            from datetime import timedelta
            stale_on = parse_day(basis) + timedelta(days=STALE_DAYS)
            if stale_on < valid_through and age is not None and age <= window_days:
                pending.append(
                    f"{name}: crosses the {STALE_DAYS}-day stale mark on {stale_on.isoformat()}, before the proposal expires {valid_through.isoformat()}."
                )
            elif age > STALE_DAYS and age <= window_days:
                pending.append(f"{name}: already older than {STALE_DAYS} days (dated {basis}).")
        for note in pending:
            if note not in seen:
                seen.add(note)
                warnings.append(note)
    return warnings
