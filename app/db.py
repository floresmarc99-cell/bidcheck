"""Local SQLite. One file, no account server."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT, company TEXT, license_no TEXT,
  overhead TEXT, contingency TEXT, profit TEXT,
  wage_basis TEXT, validity_days INTEGER DEFAULT 30
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  name TEXT,
  kind TEXT,
  trade TEXT,
  project_type TEXT,
  area_tier TEXT,
  sqft REAL,
  fire_zone INTEGER DEFAULT 0,
  status TEXT DEFAULT 'pending',
  demo INTEGER DEFAULT 0,
  bid_cents INTEGER,
  valid_through TEXT,
  created TEXT,
  result_json TEXT,
  choices_json TEXT DEFAULT '{}',
  checklist_json TEXT DEFAULT '{}',
  actuals_json TEXT DEFAULT '{}',
  reference_json TEXT,
  baseline_json TEXT,
  acknowledge INTEGER DEFAULT 0,
  use_waterfall INTEGER DEFAULT 0,
  labor_excluded_json TEXT DEFAULT '[]',
  excluded_json TEXT DEFAULT '[]',
  production_json TEXT DEFAULT '{}',
  waste_json TEXT DEFAULT '{}'
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def ensure_user(db) -> sqlite3.Row:
    row = db.execute("SELECT * FROM users WHERE id = 1").fetchone()
    if row:
        return row
    db.execute(
        "INSERT INTO users (id, name, company, license_no, wage_basis, validity_days) VALUES (1, ?, ?, '', '', 30)",
        ("Marc Flores", "Phoenix General Construction"),
    )
    db.commit()
    return db.execute("SELECT * FROM users WHERE id = 1").fetchone()


def save_job(db, job: dict):
    db.execute(
        """INSERT INTO jobs (id, user_id, name, kind, trade, project_type, area_tier, sqft, fire_zone, status, demo,
           bid_cents, valid_through, created, result_json, choices_json, checklist_json, actuals_json, reference_json,
           baseline_json, acknowledge, use_waterfall, labor_excluded_json, excluded_json, production_json, waste_json)
           VALUES (:id,:user_id,:name,:kind,:trade,:project_type,:area_tier,:sqft,:fire_zone,:status,:demo,
           :bid_cents,:valid_through,:created,:result_json,:choices_json,:checklist_json,:actuals_json,:reference_json,
           :baseline_json,:acknowledge,:use_waterfall,:labor_excluded_json,:excluded_json,:production_json,:waste_json)""",
        job,
    )
    db.commit()


def get_job(db, job_id: str):
    return db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def list_jobs(db):
    return db.execute("SELECT * FROM jobs ORDER BY created DESC").fetchall()


def update_job(db, job_id: str, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE jobs SET {cols} WHERE id = ?", [*fields.values(), job_id])
    db.commit()


def update_user(db, fields: dict):
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE users SET {cols} WHERE id = 1", list(fields.values()))
    db.commit()


def loads(row, key, default):
    raw = row[key] if isinstance(row, sqlite3.Row) else row.get(key)
    if not raw:
        return default
    return json.loads(raw)
