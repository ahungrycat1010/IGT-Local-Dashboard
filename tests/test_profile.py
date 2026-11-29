import email
from pathlib import Path

from fastapi.testclient import TestClient

from scoutkin.agent import Agent
from scoutkin.config import load_config
from scoutkin.dashboard.server import create_app
from scoutkin.db import DB
from scoutkin.discovery import is_excluded

PROFILE = Path(__file__).parents[1] / "profiles" / "aiesec-manchester" / "config.yaml"


def profile_cfg(tmp_path):
    cfg = load_config(PROFILE)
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
    cfg = load_config(PROFILE)
    assert is_excluded(cfg, "Optalysys Ltd", "optalysys.com")
    assert is_excluded(cfg, "Aire Logic Limited", None)
    assert is_excluded(cfg, "Rev F Marketing", None)
    assert not is_excluded(cfg, "Northern Data Labs", "ndl.example")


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
    assert "Callista J Ramadhany" in body and "no thanks" in body
    assert any(c["name"] == "Attachment found" and c["ok"] for c in m["checks"])
    client.post(f"/api/messages/{m['id']}/approve", json={})
    agent.tick()
    eml = next((tmp_path / "data" / "outbox").glob("*.eml"))
    msg = email.message_from_bytes(eml.read_bytes())
    assert msg["From"].endswith("<callista.rahmadhany@manchester.aiesec.co.uk>")
    names = [p.get_filename() for p in msg.walk() if p.get_filename()]
    assert names == ["Filling-the-Gap-Booklet.pdf"]


def test_excluded_company_is_skipped(tmp_path, site):
    cfg = profile_cfg(tmp_path)
    db = DB(tmp_path / "data" / "t.db")
    agent = Agent(cfg, db)
    pid = db.add_prospect(name="Optalysys", website=site, domain="optalysys.test")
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
