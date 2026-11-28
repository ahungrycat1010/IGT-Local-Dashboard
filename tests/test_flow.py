from pathlib import Path

from fastapi.testclient import TestClient

from scoutkin.agent import Agent
from scoutkin.dashboard.server import create_app


def test_full_flow_waits_for_approval_then_books_meeting(cfg, db, site, tmp_path):
    agent = Agent(cfg, db)
    client = TestClient(create_app(agent))
    pid = client.post("/api/prospects", json={"name": "Fade & Co Barbers", "website": site}).json()["id"]

    agent.tick()
    p = db.prospect(pid)
    assert p["email"] == "marco@fadeco.test"          # found on the site
    assert p["status"] == "drafted", (p["status"], p["score"])
    assert p["hook_evidence"]

    queue = client.get("/api/queue").json()
    assert len(queue) == 1 and queue[0]["status"] == "pending_approval", queue[0]["checks"]
    m = queue[0]
    assert "{{" not in m["body"] and "1 Main St" in m["body"]

    # nothing goes out without approval, however many ticks run
    agent.tick(); agent.tick()
    assert db.one("SELECT COUNT(*) c FROM messages WHERE status='sent'")["c"] == 0
    assert not list((tmp_path / "data" / "outbox").glob("*.eml")) if (tmp_path / "data" / "outbox").exists() else True

    # editing in a banned phrase blocks approval
    r = client.post(f"/api/messages/{m['id']}/approve", json={"body": m["body"] + "\nWe leverage synergy."}).json()
    assert r["ok"] is False and r["status"] == "blocked"
    r = client.post(f"/api/messages/{m['id']}/approve", json={"body": m["body"]}).json()
    assert r["ok"] is True

    agent.tick()
    sent = db.message(m["id"])
    assert sent["status"] == "sent" and sent["message_id"]
    assert len(list((tmp_path / "data" / "outbox").glob("*.eml"))) == 1
    assert db.prospect(pid)["status"] == "contacted"

    # they reply proposing a time; agent understands it and drafts a reply that waits for approval
    client.post(f"/api/prospects/{pid}/simulate_reply", json={"body": "Sounds useful. Could we talk Thursday at 2pm?"})
    inbound = db.one("SELECT * FROM messages WHERE direction='in'")
    assert inbound["intent"] == "proposes_time"
    reply = db.one("SELECT * FROM messages WHERE kind='reply'")
    assert reply["status"] == "pending_approval" and reply["in_reply_to"] == inbound["message_id"]
    assert db.prospect(pid)["status"] == "meeting_proposed"

    assert client.post(f"/api/messages/{reply['id']}/approve", json={}).json()["ok"]
    agent.tick()
    p = db.prospect(pid)
    assert p["status"] == "meeting_booked" and "thursday" in p["meeting_time"].lower()


def test_unsubscribe_suppresses_and_cancels(cfg, db, site):
    agent = Agent(cfg, db)
    client = TestClient(create_app(agent))
    pid = client.post("/api/prospects", json={"name": "Fade & Co Barbers", "website": site}).json()["id"]
    agent.tick()
    m = client.get("/api/queue").json()[0]
    client.post(f"/api/messages/{m['id']}/approve", json={})
    agent.tick()
    client.post(f"/api/prospects/{pid}/simulate_reply", json={"body": "Please remove me from your list."})
    assert db.is_suppressed("marco@fadeco.test")
    assert db.prospect(pid)["status"] == "unsubscribed"
    assert db.one("SELECT COUNT(*) c FROM messages WHERE kind='reply'")["c"] == 0


def test_daily_cap_and_auto_approve_off_by_default(cfg, db, site):
    cfg["sending"]["daily_cap"] = 0
    agent = Agent(cfg, db)
    client = TestClient(create_app(agent))
    client.post("/api/prospects", json={"name": "Fade & Co Barbers", "website": site})
    agent.tick()
    m = client.get("/api/queue").json()[0]
    client.post(f"/api/messages/{m['id']}/approve", json={})
    agent.tick()
    assert db.message(m["id"])["status"] == "approved"   # held by cap
