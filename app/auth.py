"""Passwords and the signed-in account. No extra auth service."""

from __future__ import annotations

import hashlib
import secrets

DEMO_EMAIL = "demo@bidcheck.local"
DEMO_PASSWORD = "demo-bidcheck"
COOKIE = "bidcheck_session"
PBKDF2_ROUNDS = 120_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    try:
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    except ValueError:
        return False
    return secrets.compare_digest(check, digest)


def initials(name: str) -> str:
    parts = [part for part in (name or "").split() if part]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return "?"


def actor_from(user, company) -> dict:
    logo = company["logo_path"] or ""
    name = user["name"] or ""
    return {
        "id": user["id"],
        "company_id": company["id"],
        "name": name,
        "email": user["email"] or "",
        "role": user["role"] or "member",
        "demo": bool(user["demo"]),
        "initials": initials(name),
        "company": company["name"] or "",
        "license_no": company["license_no"] or "",
        "phone": company["phone"] or "",
        "address": company["address"] or "",
        "logo_path": logo,
        "logo_url": "/account/logo" if logo else "",
        "overhead": "" if company["overhead"] is None else company["overhead"],
        "contingency": "" if company["contingency"] is None else company["contingency"],
        "profit": "" if company["profit"] is None else company["profit"],
        "wage_basis": company["wage_basis"] or "",
        "validity_days": company["validity_days"] or 30,
        "burden_pct": company["burden_pct"] or "",
        "crew_json": company["crew_json"] or "{}",
        "offer_calibration": 1 if company["offer_calibration"] is None else int(company["offer_calibration"]),
        "markup_mode": company["markup_mode"] if "markup_mode" in company.keys() and company["markup_mode"] else "cited",
        "insurance_json": company["insurance_json"] if "insurance_json" in company.keys() and company["insurance_json"] else "{}",
        "equipment_json": company["equipment_json"] if "equipment_json" in company.keys() and company["equipment_json"] else "{}",
    }
