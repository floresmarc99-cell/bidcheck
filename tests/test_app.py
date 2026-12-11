"""Accounts, settings, and job records."""

import io
from pathlib import Path

from fastapi.testclient import TestClient

from app.auth import DEMO_EMAIL, DEMO_PASSWORD

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / "samples" / "fixtures" / "880sf-addition-la-wui.csv").read_bytes()


def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("BIDCHECK_DATA", str(tmp_path))
    import app.main as main
    main.DATA = tmp_path
    main.DB_PATH = tmp_path / "bidcheck.db"
    return TestClient(main.app)


def sign_in(client, email, password):
    response = client.post("/signin", data={"email": email, "password": password}, follow_redirects=False)
    assert response.status_code == 303
    return response


def test_signin_page_labels_the_demo_login(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    page = client.get("/signin")
    assert page.status_code == 200
    assert "DEMO login" in page.text
    assert DEMO_EMAIL in page.text
    assert DEMO_PASSWORD in page.text
    home = client.get("/", follow_redirects=False)
    assert home.status_code == 303
    assert home.headers["location"] == "/signin"


def test_signup_signin_and_signout(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    bad = client.post("/signin", data={"email": DEMO_EMAIL, "password": "wrong-password"}, follow_redirects=False)
    assert bad.status_code == 400
    assert "does not match" in bad.text
    created = client.post(
        "/signup",
        data={"name": "Ada Owner", "email": "ada@example.com", "password": "correct-horse", "company": "Ada Builders"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    page = client.get("/")
    assert "Ada Builders" in page.text
    client.post("/signout", follow_redirects=False)
    again = client.get("/jobs", follow_redirects=False)
    assert again.status_code == 303
    sign_in(client, "ada@example.com", "correct-horse")
    assert "Ada Owner" in client.get("/settings/profile").text


def test_settings_profile_company_defaults_team_and_password(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    client.post(
        "/signup",
        data={"name": "Ada Owner", "email": "ada@example.com", "password": "correct-horse", "company": "Ada Builders"},
        follow_redirects=False,
    )
    defaults = client.get("/settings/defaults")
    assert 'value="10"' in defaults.text
    assert 'value="5"' in defaults.text
    saved = client.post("/settings/defaults", data={"overhead": "12", "contingency": "4", "profit": "8", "validity_days": "21", "wage_basis": "private"}, follow_redirects=True)
    assert 'value="12"' in saved.text
    assert 'value="21"' in saved.text
    client.post("/settings/profile", data={"name": "Ada Flores", "email": "ada@example.com"}, follow_redirects=True)
    profile = client.get("/settings/profile")
    assert "Ada Flores" in profile.text
    logo = io.BytesIO(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x00\x03\x00\x01\x00\x05\xfe\xd4\xef\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    client.post(
        "/settings/company",
        data={"company": "Ada Builders", "license_no": "1234567", "phone": "213-555-0100", "address": "1 Demo Street, Los Angeles"},
        files={"logo": ("logo.png", logo, "image/png")},
        follow_redirects=True,
    )
    company = client.get("/settings/company")
    assert "1234567" in company.text
    assert "213-555-0100" in company.text
    assert "/account/logo" in company.text
    logo_file = client.get("/account/logo")
    assert logo_file.status_code == 200
    assert logo_file.content.startswith(b"\x89PNG")
    invited = client.post("/settings/team", data={"email": "crew@example.com", "role": "member"}, follow_redirects=True)
    assert "crew@example.com" in invited.text
    assert "No email was sent" in invited.text
    changed = client.post(
        "/settings/security",
        data={"current": "correct-horse", "password": "new-password", "confirm": "new-password"},
        follow_redirects=False,
    )
    assert changed.status_code == 303
    client.post("/signout", follow_redirects=False)
    refused = client.post("/signin", data={"email": "ada@example.com", "password": "correct-horse"}, follow_redirects=False)
    assert refused.status_code == 400
    sign_in(client, "ada@example.com", "new-password")


def test_job_crud_and_company_isolation(tmp_path, monkeypatch):
    owner = client_for(tmp_path, monkeypatch)
    sign_in(owner, DEMO_EMAIL, DEMO_PASSWORD)
    created = owner.post("/import", data={"pasted": ""}, follow_redirects=False)
    assert created.status_code == 303
    job_url = created.headers["location"]
    job_id = job_url.rstrip("/").split("/")[-1]
    listing = owner.get("/jobs")
    assert "880" in listing.text or "addition" in listing.text.lower()
    page = owner.get(job_url)
    assert page.status_code == 200
    updated = owner.post(
        f"/jobs/{job_id}/settings",
        data={"name": "Renamed addition", "status": "sent", "project_type": "addition", "trade": "", "sqft": "880", "valid_through": "2027-01-09"},
        follow_redirects=True,
    )
    assert "Renamed addition" in updated.text
    assert "Sent" in updated.text
    other = client_for(tmp_path, monkeypatch)
    other.post(
        "/signup",
        data={"name": "Bea", "email": "bea@example.com", "password": "correct-horse", "company": "Bea Co"},
        follow_redirects=False,
    )
    hidden = other.get(job_url)
    assert hidden.status_code == 404
    assert job_id not in other.get("/jobs").text
    owner.post(f"/jobs/{job_id}/delete", follow_redirects=True)
    gone = owner.get("/jobs")
    assert "Renamed addition" not in gone.text
    assert owner.get(job_url).status_code == 404


def test_wizard_saves_an_estimate_with_company_defaults(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    sign_in(client, DEMO_EMAIL, DEMO_PASSWORD)
    start = client.get("/jobs/new")
    assert "What are you checking?" in start.text
    chosen = client.post("/jobs/new/start", data={"kind": "estimate"}, follow_redirects=False)
    draft_url = chosen.headers["location"]
    uploaded = client.post(
        f"{draft_url}/file",
        data={"name": "Wizard addition", "project_type": "addition"},
        files={"file": ("estimate.csv", FIXTURE, "text/csv")},
        follow_redirects=True,
    )
    assert "Review" in uploaded.text or "lines" in uploaded.text
    assert "10%" in uploaded.text
    saved = client.post(f"{draft_url}/save", follow_redirects=True)
    assert saved.status_code == 200
    assert "Wizard addition" in saved.text
    assert "327" in saved.text
