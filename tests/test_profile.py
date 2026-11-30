import email
from pathlib import Path

from fastapi.testclient import TestClient

from scoutkin.agent import Agent
from scoutkin.config import load_config
from scoutkin.dashboard.server import create_app
from scoutkin.db import DB
from scoutkin.discovery import is_excluded

PROFILE = Path(__file__).parents[1] / "profiles" / "aiesec-manchester" / "config.yaml"


SENDER = {"sender_name": "Sam Example"}
EMAIL = "sam@sender.example"


def personalise(cfg):
    """Stand-in personal details, so tests never depend on anyone's config.local.yaml."""
    cfg["business"].update(SENDER)
    cfg["smtp"].update(username=EMAIL, from_address=EMAIL)
    cfg["discovery"]["exclude_names"] = ["Acme Robotics", "Northwind Data", "Rev F Marketing"]
    return cfg


def profile_cfg(tmp_path):
    cfg = personalise(load_config(PROFILE))
    cfg["claude"]["provider"] = "fake"
    cfg["discovery"]["enabled"] = False
    cfg["imap"]["enabled"] = False
    cfg["sending"]["dry_run"] = True
    cfg["sending"]["window"] = {"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "00:00", "end": "23:59"}
    cfg["scoring"]["min_score"] = 0   # the local test site is a barber shop; score it through so writing is exercised
    cfg["data_dir"] = str(tmp_path / "data")
    pdf = tmp_path / "Filling-the-Gap-Booklet.pdf"
    pdf.write_bytes(b"%PDF-1.4 test booklet")
    cfg["email"]["attachments"] = [str(pdf)]
    return cfg


def test_exclusions_match_already_contacted_companies():
    cfg = personalise(load_config(PROFILE))
    assert is_excluded(cfg, "Acme Robotics Ltd", "acmerobotics.example")
    assert is_excluded(cfg, "Northwind Data Limited", None)
    assert is_excluded(cfg, "Rev F Marketing", None)
    assert not is_excluded(cfg, "Northern Data Labs", "ndl.example")


def test_committed_profile_has_no_personal_details():
    import yaml
    shared = yaml.safe_load(PROFILE.read_text())
    assert shared["business"]["sender_name"] == ""
    assert shared["smtp"]["username"] == "" and shared["imap"]["username"] == ""
    assert shared["discovery"]["exclude_names"] == []


def test_local_file_is_layered_over_config(tmp_path):
    (tmp_path / "config.yaml").write_text("business:\n  sender_name: ''\n  sender_title: Lead\n")
    (tmp_path / "config.local.yaml").write_text("business:\n  sender_name: Sam Example\n")
    cfg = load_config(tmp_path / "config.yaml")
    assert cfg["business"]["sender_name"] == "Sam Example"
    assert cfg["business"]["sender_title"] == "Lead"


def test_profile_drafts_personalised_email_with_attachment(tmp_path, site):
    cfg = profile_cfg(tmp_path)
    db = DB(tmp_path / "data" / "t.db")
    agent = Agent(cfg, db)
    client = TestClient(create_app(agent))
    pid = client.post("/api/prospects", json={"name": "Fade & Co Barbers", "website": site}).json()["id"]
    agent.tick()
    m = client.get("/api/queue").json()[0]
    assert m["status"] == "pending_approval", [c for c in m["checks"] if not c["ok"]]
    body = m["body"]
    assert body.startswith("Dear Fade & Co Barbers team,")          # greeting fallback filled in
    assert "{{" not in body and "..." not in body
    assert "Given Fade & Co Barbers' focus on" in body
    assert "I'm Sam, an Incoming Global Talent Member" in body
    assert "Best regards,\nSam Example" in body and "no thanks" in body
    assert any(c["name"] == "Attachment found" and c["ok"] for c in m["checks"])
    client.post(f"/api/messages/{m['id']}/approve", json={})
    agent.tick()
    eml = next((tmp_path / "data" / "outbox").glob("*.eml"))
    msg = email.message_from_bytes(eml.read_bytes())
    assert msg["From"] == f"Sam Example <{EMAIL}>"
    names = [p.get_filename() for p in msg.walk() if p.get_filename()]
    assert names == ["Filling-the-Gap-Booklet.pdf"]


def test_excluded_company_is_skipped(tmp_path, site):
    cfg = profile_cfg(tmp_path)
    db = DB(tmp_path / "data" / "t.db")
    agent = Agent(cfg, db)
    pid = db.add_prospect(name="Acme Robotics", website=site, domain="acmerobotics.test")
    agent.tick()
    assert db.prospect(pid)["status"] == "excluded"
    assert db.one("SELECT COUNT(*) c FROM messages")["c"] == 0


def test_missing_attachment_blocks_cold_email(tmp_path, site):
    cfg = profile_cfg(tmp_path)
    cfg["email"]["attachments"] = [str(tmp_path / "missing.pdf")]
    db = DB(tmp_path / "data" / "t.db")
    agent = Agent(cfg, db)
    db.add_prospect(name="Fade & Co Barbers", website=site, domain="fadeco.test")
    agent.tick()
    m = db.one("SELECT * FROM messages")
    assert m["status"] == "blocked" and "Attachment found" in m["checks_json"]
