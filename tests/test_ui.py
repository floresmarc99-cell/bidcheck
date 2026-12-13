"""The polish is markup and motion, not a change to prices."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth import DEMO_EMAIL, DEMO_PASSWORD

ROOT = Path(__file__).resolve().parents[1]


def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("BIDCHECK_DATA", str(tmp_path))
    import app.main as main
    main.DATA = tmp_path
    main.DB_PATH = tmp_path / "bidcheck.db"
    return TestClient(main.app)


def test_templates_have_motion_hooks_and_no_alerts():
    templates = "\n".join(path.read_text() for path in (ROOT / "app" / "templates").rglob("*.html"))
    script = (ROOT / "app" / "static" / "ui.js").read_text()
    css = (ROOT / "app" / "static" / "style.css").read_text()
    assert "alert(" not in templates
    assert "alert(" not in script
    assert "prefers-reduced-motion" in css
    assert "pop-num" in templates
    assert "quick-actions" in templates
    assert "theme-toggle" in templates
    assert "draw-check" in templates
    assert "stack-card" in templates
    assert "data-shimmer" in templates
    assert "tilt-cards" in templates
    for hook in ("Reading plans...", "Running OCR...", "Checking contract rules..."):
        assert hook in templates


def test_signed_in_pages_render_the_hooks(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    signin = client.get("/signin")
    assert "ui.js" in signin.text
    client.post("/signin", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, follow_redirects=False)
    home = client.get("/")
    assert home.status_code == 200
    assert "pop-num" in home.text
    assert "quick-actions" in home.text
    assert "theme-toggle" in home.text
    jobs = client.get("/jobs")
    assert jobs.status_code == 200
    prices = client.get("/prices")
    assert "clearable" in prices.text
    assert "See source" in prices.text
    team = client.get("/settings/team")
    assert "avatar-group" in team.text
    noted = client.get("/?toast=Job+saved")
    assert 'role="status"' in noted.text
    assert "Job saved" in noted.text
