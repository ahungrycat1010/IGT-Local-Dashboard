"""Local dashboard: watch the agent, approve emails, manage prospects. Binds to 127.0.0.1 by default."""
from __future__ import annotations

import json
import tempfile
import threading
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .. import discovery
from ..agent import Agent
from ..config import public_view
from ..db import now

STATIC = Path(__file__).parent / "static"
EDITABLE = {"email", "contact_name", "status", "website", "name"}


def _msg(m: dict) -> dict:
    m = dict(m)
    m["checks"] = json.loads(m.pop("checks_json") or "[]")
    m["intent_info"] = json.loads(m.pop("intent_json") or "null")
    return m


def create_app(agent: Agent) -> FastAPI:
    db, cfg = agent.db, agent.cfg
    app = FastAPI(title="Scoutkin")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/state")
    def state():
        counts = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM prospects GROUP BY status")}
        pending = db.one("SELECT COUNT(*) c FROM messages WHERE status IN ('pending_approval','blocked')")["c"]
        replies = db.one("SELECT COUNT(*) c FROM messages WHERE direction='in'")["c"]
        sent = db.one("SELECT COUNT(*) c FROM messages WHERE status='sent'")["c"]
        return {
            "running": agent.running, "stage": agent.stage,
            "last_tick_at": db.get("last_tick_at"), "next_tick_at": db.get("next_tick_at"),
            "counts": counts, "pending_approval": pending, "replies": replies, "sent_total": sent,
            "sent_today": db.sent_today(), "daily_cap": cfg["sending"]["daily_cap"],
            "dry_run": cfg["sending"].get("dry_run", True), "require_approval": cfg["sending"].get("require_approval", True),
            "llm_provider": agent.llm.provider, "model": agent.llm.model, "llm_calls": agent.llm.calls,
            "meetings": db.q("SELECT id, name, meeting_time FROM prospects WHERE status='meeting_booked' ORDER BY updated_at DESC"),
            "in_window": agent.in_window(),
            "meetings_booked": counts.get("meeting_booked", 0),
            "goals": cfg["dashboard"].get("goals", {}),
        }

    @app.get("/api/events")
    def events(after: int = 0, limit: int = 200):
        return db.q("SELECT e.*, p.name AS prospect FROM events e LEFT JOIN prospects p ON p.id=e.prospect_id "
                    "WHERE e.id > ? ORDER BY e.id DESC LIMIT ?", (after, limit))

    @app.get("/api/queue")
    def queue():
        rows = db.q("SELECT m.*, p.name AS prospect, p.score, p.hook, p.hook_evidence, p.website, p.summary "
                    "FROM messages m JOIN prospects p ON p.id=m.prospect_id "
                    "WHERE m.status IN ('pending_approval','blocked','approved') ORDER BY m.id")
        out = []
        for r in rows:
            m = _msg(r)
            if m["in_reply_to"]:
                parent = db.one("SELECT body, intent, intent_json FROM messages WHERE message_id=? AND direction='in'",
                                (m["in_reply_to"],))
                if parent:
                    m["replying_to"] = {"body": parent["body"], "intent": parent["intent"],
                                        "meaning": (json.loads(parent["intent_json"] or "{}") or {}).get("meaning")}
            out.append(m)
        return out

    @app.post("/api/messages/{mid}/check")
    def check(mid: int, payload: dict = Body(default={})):
        if not db.message(mid):
            raise HTTPException(404)
        return agent.recheck(mid, payload.get("subject"), payload.get("body"))

    @app.post("/api/messages/{mid}/approve")
    def approve(mid: int, payload: dict = Body(default={})):
        if not db.message(mid):
            raise HTTPException(404)
        return agent.approve(mid, payload.get("subject"), payload.get("body"))

    @app.post("/api/messages/{mid}/reject")
    def reject(mid: int, payload: dict = Body(default={})):
        if not db.message(mid):
            raise HTTPException(404)
        agent.reject(mid, payload.get("reason", ""))
        return {"ok": True}

    @app.post("/api/messages/{mid}/redraft")
    def redraft(mid: int):
        if not db.message(mid):
            raise HTTPException(404)
        return {"id": agent.redraft(mid)}

    @app.post("/api/messages/{mid}/send_now")
    def send_now(mid: int):
        """Send one approved email immediately (ignores the send window, still runs every check and the cap)."""
        m = db.message(mid)
        if not m or m["status"] != "approved":
            raise HTTPException(400, "only approved emails can be sent")
        if db.sent_today() >= cfg["sending"]["daily_cap"]:
            raise HTTPException(400, "daily cap reached")
        with agent.tick_lock:
            ok = agent.send_one(m)
        return {"ok": ok, "message": _msg(db.message(mid))}

    @app.get("/api/prospects")
    def prospects(status: str | None = None):
        sql = ("SELECT id, name, website, email, status, score, hook, contact_name, category, meeting_time, "
               "updated_at, error FROM prospects")
        args: tuple = ()
        if status:
            sql += " WHERE status=?"
            args = (status,)
        return db.q(sql + " ORDER BY COALESCE(score,-1) DESC, id DESC LIMIT 1000", args)

    @app.get("/api/prospects/{pid}")
    def prospect(pid: int):
        p = db.prospect(pid)
        if not p:
            raise HTTPException(404)
        p["score_info"] = json.loads(p.pop("score_json") or "null")
        p["site_text"] = (p.get("site_text") or "")[:4000]
        p["thread"] = [_msg(m) for m in db.thread(pid)]
        p["events"] = db.q("SELECT * FROM events WHERE prospect_id=? ORDER BY id DESC LIMIT 50", (pid,))
        return p

    @app.post("/api/prospects/{pid}")
    def update_prospect(pid: int, payload: dict = Body(...)):
        p = db.prospect(pid)
        if not p:
            raise HTTPException(404)
        f = {k: v for k, v in payload.items() if k in EDITABLE}
        if "email" in f and f["email"] and p["status"] == "needs_email":
            f["status"] = "qualified"
        db.update_prospect(pid, **f)
        db.log("edit", f"You updated {', '.join(f)} for {p['name']}", pid)
        return {"ok": True}

    @app.post("/api/prospects")
    def add_prospect(payload: dict = Body(...)):
        site = discovery.normalize_url(payload.get("website", ""))
        if not payload.get("name"):
            raise HTTPException(400, "name is required")
        pid = db.add_prospect(name=payload["name"], website=site or None, domain=discovery.domain_of(site) or None,
                              email=payload.get("email") or None, contact_name=payload.get("contact_name") or None,
                              source="manual")
        if not pid:
            raise HTTPException(409, "a prospect with that website already exists")
        db.log("discover", f"You added {payload['name']}", pid)
        return {"id": pid}

    @app.post("/api/import")
    async def import_csv(file: UploadFile = File(...)):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as t:
            t.write(await file.read())
        n = discovery.import_csv(t.name, db)
        Path(t.name).unlink(missing_ok=True)
        return {"added": n}

    @app.post("/api/prospects/{pid}/simulate_reply")
    def simulate_reply(pid: int, payload: dict = Body(...)):
        """Dry-run helper: pretend the prospect replied, to test the conversation flow."""
        if not cfg["sending"].get("dry_run", True):
            raise HTTPException(400, "simulated replies are only available in dry_run mode")
        p = db.prospect(pid)
        last = db.one("SELECT * FROM messages WHERE prospect_id=? AND direction='out' AND status='sent' "
                      "ORDER BY id DESC LIMIT 1", (pid,))
        if not p or not last:
            raise HTTPException(400, "send this prospect an email first")
        m = {"from": (p["email"] or "").lower(), "subject": "Re: " + last["subject"].removeprefix("Re: "),
             "message_id": f"<sim-{now()}-{pid}@scoutkin.local>", "in_reply_to": last["message_id"],
             "references": last["message_id"], "auto": False, "body": payload.get("body", "")}
        with agent.tick_lock:
            agent.process_inbound(m)
        return {"ok": True}

    @app.post("/api/loop/{action}")
    def loop(action: str):
        if action == "start":
            agent.start()
        elif action == "pause":
            agent.pause()
        elif action == "tick":
            threading.Thread(target=agent.tick, daemon=True).start()
        else:
            raise HTTPException(404)
        return {"running": agent.running}

    @app.get("/api/suppression")
    def suppression():
        return db.q("SELECT * FROM suppression ORDER BY ts DESC")

    @app.get("/api/config")
    def config():
        v = public_view(cfg)
        v["banned_phrases"] = [label for label, _ in agent.banlist.rules]
        v["template"] = {"subject": agent.cold_tpl.subject, "body": agent.cold_tpl.body}
        return v

    return app
