"""Local SQLite for users, companies, and jobs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY,
  name TEXT,
  license_no TEXT,
  phone TEXT,
  address TEXT,
  logo_path TEXT,
  overhead TEXT,
  contingency TEXT,
  profit TEXT,
  wage_basis TEXT,
  validity_days INTEGER DEFAULT 30,
  burden_pct TEXT,
  crew_json TEXT DEFAULT '{}',
  demo INTEGER DEFAULT 0,
  offer_calibration INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  company_id INTEGER,
  name TEXT,
  email TEXT UNIQUE,
  password_hash TEXT,
  role TEXT,
  demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  expires TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
  id INTEGER PRIMARY KEY,
  company_id INTEGER,
  email TEXT,
  role TEXT,
  status TEXT,
  created TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  company_id INTEGER,
  kind TEXT,
  name TEXT,
  trade TEXT,
  project_type TEXT,
  result_json TEXT,
  created TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  company_id INTEGER,
  name TEXT,
  kind TEXT,
  trade TEXT,
  project_type TEXT,
  area_tier TEXT,
  sqft REAL,
  fire_zone INTEGER DEFAULT 0,
  status TEXT DEFAULT 'draft',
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
  waste_json TEXT DEFAULT '{}',
  permits_json TEXT DEFAULT '{}',
  city TEXT DEFAULT '',
  code_json TEXT DEFAULT '{}',
  extras_json TEXT DEFAULT '{}',
  cost_actuals_json TEXT DEFAULT '{}',
  use_calibration INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sub_quotes (
  id TEXT PRIMARY KEY,
  company_id INTEGER NOT NULL,
  job_id TEXT NOT NULL,
  status TEXT NOT NULL,
  selected INTEGER DEFAULT 0,
  sub_name TEXT,
  trade TEXT,
  quote_date TEXT,
  total_cents INTEGER,
  line_items_json TEXT,
  inclusions_json TEXT,
  exclusions_json TEXT,
  source_file TEXT,
  read_method TEXT,
  created TEXT
);
CREATE TABLE IF NOT EXISTS supplier_invoices (
  id TEXT PRIMARY KEY,
  company_id INTEGER NOT NULL,
  status TEXT NOT NULL,
  supplier TEXT,
  invoice_date TEXT,
  source_file TEXT,
  read_method TEXT,
  created TEXT
);
CREATE TABLE IF NOT EXISTS supplier_invoice_lines (
  id TEXT PRIMARY KEY,
  invoice_id TEXT NOT NULL,
  company_id INTEGER NOT NULL,
  description TEXT,
  sku TEXT,
  qty REAL,
  unit TEXT,
  unit_price_cents INTEGER,
  match_item TEXT,
  match_confirmed INTEGER DEFAULT 0,
  suggested_item TEXT,
  suggested_score REAL
);
"""

JOB_FIELDS = (
    "id", "user_id", "company_id", "name", "kind", "trade", "project_type", "area_tier", "sqft",
    "fire_zone", "status", "demo", "bid_cents", "valid_through", "created", "result_json",
    "choices_json", "checklist_json", "actuals_json", "reference_json", "baseline_json",
    "acknowledge", "use_waterfall", "labor_excluded_json", "excluded_json", "production_json", "waste_json",
    "permits_json", "city", "code_json", "extras_json", "cost_actuals_json", "use_calibration",
)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    _migrate(db)
    return db


def _columns(db, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _add(db, table: str, name: str, ddl: str):
    if name not in _columns(db, table):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def _migrate(db):
    if "jobs" in {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        _add(db, "jobs", "company_id", "INTEGER")
        _add(db, "jobs", "permits_json", "TEXT DEFAULT '{}'")
        _add(db, "jobs", "city", "TEXT DEFAULT ''")
        _add(db, "jobs", "code_json", "TEXT DEFAULT '{}'")
        _add(db, "jobs", "extras_json", "TEXT DEFAULT '{}'")
        _add(db, "jobs", "cost_actuals_json", "TEXT DEFAULT '{}'")
        _add(db, "jobs", "use_calibration", "INTEGER DEFAULT 0")
    if "companies" in {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        _add(db, "companies", "burden_pct", "TEXT")
        _add(db, "companies", "crew_json", "TEXT DEFAULT '{}'")
        _add(db, "companies", "offer_calibration", "INTEGER DEFAULT 1")
        _add(db, "companies", "markup_mode", "TEXT DEFAULT 'cited'")
        _add(db, "companies", "insurance_json", "TEXT DEFAULT '{}'")
        _add(db, "companies", "equipment_json", "TEXT DEFAULT '{}'")
    if "users" in {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        _add(db, "users", "company_id", "INTEGER")
        _add(db, "users", "email", "TEXT")
        _add(db, "users", "password_hash", "TEXT")
        _add(db, "users", "role", "TEXT")
        _add(db, "users", "demo", "INTEGER DEFAULT 0")
    db.commit()


def seed_demo(db):
    from app.auth import DEMO_EMAIL, DEMO_PASSWORD, hash_password

    row = db.execute("SELECT id FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone()
    if not row:
        cur = db.execute(
            """INSERT INTO companies (name, license_no, phone, address, logo_path, overhead, contingency, profit, wage_basis, validity_days, demo)
               VALUES ('Phoenix General Construction', '', '', '', '', '10', '5', '10', '', 30, 1)"""
        )
        db.execute(
            """INSERT INTO users (company_id, name, email, password_hash, role, demo)
               VALUES (?, 'Marc Flores', ?, ?, 'owner', 1)""",
            (cur.lastrowid, DEMO_EMAIL, hash_password(DEMO_PASSWORD)),
        )
        db.commit()
    company = db.execute("SELECT id FROM companies WHERE demo = 1 ORDER BY id LIMIT 1").fetchone()
    if company:
        db.execute("UPDATE jobs SET company_id = ? WHERE company_id IS NULL", (company["id"],))
        db.commit()


def get_company(db, company_id: int):
    return db.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()


def get_user(db, user_id: int):
    return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_user_by_email(db, email: str):
    return db.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()


def insert_company(db, name: str, demo: int = 0) -> int:
    cur = db.execute(
        """INSERT INTO companies (name, license_no, phone, address, logo_path, overhead, contingency, profit, wage_basis, validity_days, demo)
           VALUES (?, '', '', '', '', '10', '5', '10', '', 30, ?)""",
        (name, demo),
    )
    db.commit()
    return cur.lastrowid


def insert_user(db, company_id: int, name: str, email: str, password_hash: str, role: str = "owner", demo: int = 0) -> int:
    cur = db.execute(
        """INSERT INTO users (company_id, name, email, password_hash, role, demo)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_id, name, email.strip().lower(), password_hash, role, demo),
    )
    db.commit()
    return cur.lastrowid


def update_user(db, user_id: int, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE users SET {cols} WHERE id = ?", [*fields.values(), user_id])
    db.commit()


def update_company(db, company_id: int, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE companies SET {cols} WHERE id = ?", [*fields.values(), company_id])
    db.commit()


def create_session(db, user_id: int) -> str:
    import secrets

    token = secrets.token_urlsafe(32)
    expires = (datetime.utcnow() + timedelta(days=14)).isoformat(timespec="seconds")
    db.execute("INSERT INTO sessions (token, user_id, expires) VALUES (?, ?, ?)", (token, user_id, expires))
    db.commit()
    return token


def session_user(db, token: str):
    if not token:
        return None
    now = datetime.utcnow().isoformat(timespec="seconds")
    return db.execute(
        """SELECT users.* FROM sessions
           JOIN users ON users.id = sessions.user_id
           WHERE sessions.token = ? AND sessions.expires > ?""",
        (token, now),
    ).fetchone()


def delete_session(db, token: str):
    if token:
        db.execute("DELETE FROM sessions WHERE token = ?", (token,))
        db.commit()


def list_company_users(db, company_id: int):
    return db.execute("SELECT * FROM users WHERE company_id = ? ORDER BY id", (company_id,)).fetchall()


def list_invites(db, company_id: int):
    return db.execute("SELECT * FROM invites WHERE company_id = ? ORDER BY id", (company_id,)).fetchall()


def add_invite(db, company_id: int, email: str, role: str = "member"):
    db.execute(
        "INSERT INTO invites (company_id, email, role, status, created) VALUES (?, ?, ?, 'invited', ?)",
        (company_id, email.strip().lower(), role, datetime.utcnow().isoformat(timespec="seconds")),
    )
    db.commit()


def save_draft(db, draft: dict):
    db.execute(
        """INSERT INTO drafts (id, user_id, company_id, kind, name, trade, project_type, result_json, created)
           VALUES (:id, :user_id, :company_id, :kind, :name, :trade, :project_type, :result_json, :created)""",
        draft,
    )
    db.commit()


def get_draft(db, draft_id: str, user_id: int):
    return db.execute("SELECT * FROM drafts WHERE id = ? AND user_id = ?", (draft_id, user_id)).fetchone()


def update_draft(db, draft_id: str, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE drafts SET {cols} WHERE id = ?", [*fields.values(), draft_id])
    db.commit()


def delete_draft(db, draft_id: str):
    db.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
    db.commit()


def save_job(db, job: dict):
    payload = {key: job.get(key) for key in JOB_FIELDS}
    columns = ", ".join(JOB_FIELDS)
    places = ", ".join(f":{key}" for key in JOB_FIELDS)
    db.execute(f"INSERT INTO jobs ({columns}) VALUES ({places})", payload)
    db.commit()


def get_job(db, job_id: str):
    return db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def list_jobs(db, company_id=None):
    if company_id is None:
        return db.execute("SELECT * FROM jobs ORDER BY created DESC").fetchall()
    return db.execute("SELECT * FROM jobs WHERE company_id = ? ORDER BY created DESC", (company_id,)).fetchall()


def update_job(db, job_id: str, fields: dict):
    if not fields:
        return
    cols = ", ".join(f"{key} = ?" for key in fields)
    db.execute(f"UPDATE jobs SET {cols} WHERE id = ?", [*fields.values(), job_id])
    db.commit()


def delete_job(db, job_id: str):
    db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    db.commit()


def loads(row, key, default):
    raw = row[key] if isinstance(row, sqlite3.Row) else row.get(key)
    if not raw:
        return default
    return json.loads(raw)
