"""The Scoutkin loop: discover -> read site -> score -> draft -> (your approval) -> send -> read replies -> converse."""
from __future__ import annotations

import json
import threading
import traceback
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import conversation, crawler, discovery, mailer, presend, scorer, writer
from .banlist import BanList
from .config import resolve
from .db import DB, now
from .llm import LLM
from .template import Template

ACTIVE_FOR_FOLLOWUP = ("contacted",)
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class Agent:
    def __init__(self, cfg: dict, db: DB, llm: LLM | None = None):
        self.cfg = cfg
        self.db = db
        self.llm = llm or LLM(cfg)
        self.banlist = BanList.load(resolve(cfg, cfg["email"]["banned_phrases"]), cfg["email"]["ban_em_dash"])
        self.cold_tpl = Template.load(resolve(cfg, cfg["email"]["template"]))
        fp = resolve(cfg, cfg["email"]["followup_template"])
        self.followup_tpl = Template.load(fp) if fp.exists() else None
        self.tick_lock = threading.Lock()
        self.wake = threading.Event()
        self.stop_flag = threading.Event()
        self.thread: threading.Thread | None = None
        self.stage = "idle"
        for t, label in ((self.cold_tpl, "cold template"), (self.followup_tpl, "follow-up template")):
            if t and (hits := self.banlist.find(t.fixed_text())):
                db.log("setup", f"Your {label} contains banned phrases: {', '.join(hits)}. Drafts will be blocked until fixed.",
                       level="warn")

    # ------------------------------------------------------------------ loop
    @property
    def running(self) -> bool:
        return bool(self.db.get("loop_running", False))

    def start(self):
        self.db.set("loop_running", True)
        self.db.log("loop", "Loop started")
        self.wake.set()

    def pause(self):
        self.db.set("loop_running", False)
        self.db.log("loop", "Loop paused")

    def run_in_background(self):
        if self.cfg["agent"].get("autostart"):
            self.db.set("loop_running", True)
        self.thread = threading.Thread(target=self._loop, daemon=True, name="scoutkin-loop")
        self.thread.start()

    def _loop(self):
        while not self.stop_flag.is_set():
            if self.running:
                self.tick()
                self.db.set("next_tick_at", (datetime.now(timezone.utc) + timedelta(
                    seconds=self.cfg["agent"]["interval_seconds"])).isoformat(timespec="seconds"))
            self.wake.wait(self.cfg["agent"]["interval_seconds"] if self.running else 2)
            self.wake.clear()

    def tick(self) -> None:
        if not self.tick_lock.acquire(blocking=False):
            return
        try:
            self.db.set("last_tick_at", now())
            for name, fn in [("discover", self.discover), ("crawl", self.crawl), ("score", self.score),
                             ("draft", self.draft), ("followup", self.followups), ("inbox", self.inbox),
                             ("send", self.send)]:
                self.stage = name
                try:
                    fn()
                except Exception as e:
                    self.db.log(name, f"Stage failed: {e}", level="error")
                    traceback.print_exc()
        finally:
            self.stage = "idle"
            self.tick_lock.release()

    def per_tick(self, stage: str) -> int:
        return int(self.cfg["agent"]["per_tick"].get(stage, 5))

    # -------------------------------------------------------------- stages
    def discover(self):
        dc = self.cfg["discovery"]
        if not dc.get("enabled"):
            return
        queue = self.db.one("SELECT COUNT(*) c FROM prospects WHERE status IN ('new','crawled','qualified')")["c"]
        last = self.db.get("last_discover_at")
        if queue >= dc["min_queue"]:
            return
        if last and datetime.fromisoformat(last) > datetime.now(timezone.utc) - timedelta(hours=1):
            return
        self.db.set("last_discover_at", now())
        n = discovery.discover_osm(self.cfg, self.db)
        self.db.log("discover", f"Added {n} new businesses")

    def crawl(self):
        for p in self.db.q("SELECT * FROM prospects WHERE status='new' ORDER BY id LIMIT ?", (self.per_tick("crawl"),)):
            rule = discovery.is_excluded(self.cfg, p["name"], p.get("domain"))
            if rule:
                self.db.update_prospect(p["id"], status="excluded")
                self.db.log("crawl", f"{p['name']}: on your do-not-contact list ({rule}), skipping", p["id"])
                continue
            if not p.get("website"):
                self.db.update_prospect(p["id"], status="no_website")
                self.db.log("crawl", f"{p['name']}: no website, skipping", p["id"])
                continue
            self.db.log("crawl", f"Reading {p['website']}", p["id"])
            try:
                site = crawler.crawl(self.cfg, p["website"])
            except Exception as e:
                self.db.update_prospect(p["id"], status="error", error=str(e)[:500])
                self.db.log("crawl", f"{p['name']}: {e}", p["id"], level="warn")
                continue
            self.db.update_prospect(p["id"], status="crawled", site_text=site["text"],
                                    email=p.get("email") or site["email"], error=None)
            self.db.log("crawl", f"{p['name']}: read {len(site['pages'])} page(s)"
                        + (f", found {site['email']}" if site["email"] and not p.get("email") else ""), p["id"])

    def score(self):
        min_score = self.cfg["scoring"]["min_score"]
        for p in self.db.q("SELECT * FROM prospects WHERE status='crawled' ORDER BY id LIMIT ?", (self.per_tick("score"),)):
            r = scorer.score_prospect(self.cfg, self.llm, p)
            ok = r["score"] >= min_score and r.get("hook")
            self.db.update_prospect(
                p["id"], score=r["score"], score_json=json.dumps(r), hook=r.get("hook"),
                hook_evidence=r.get("hook_evidence"), summary=r.get("business_summary"),
                contact_name=p.get("contact_name") or r.get("contact_name") or None,
                status="qualified" if ok else "disqualified")
            why = "; ".join(r.get("fit_reasons", [])[:2]) if ok else "; ".join(r.get("concerns", [])[:2])
            self.db.log("score", f"{p['name']}: {r['score']}/100 {'qualified' if ok else 'skipped'}. {why}", p["id"])

    def draft(self):
        for p in self.db.q("SELECT * FROM prospects WHERE status='qualified' ORDER BY score DESC LIMIT ?",
                           (self.per_tick("draft"),)):
            if not p.get("email"):
                self.db.update_prospect(p["id"], status="needs_email")
                self.db.log("draft", f"{p['name']}: no email found. Add one in the dashboard to continue.", p["id"], "warn")
                continue
            if self.db.is_suppressed(p["email"]):
                self.db.update_prospect(p["id"], status="unsubscribed")
                continue
            self._draft_outbound(p, "cold", self.cold_tpl)

    def _draft_outbound(self, p: dict, kind: str, tpl: Template, extra: str = "", in_reply_to: str | None = None):
        subject, body, problems = writer.write_cold(self.cfg, self.llm, self.banlist, tpl, p, kind, extra)
        checks = presend.run_checks(self.cfg, self.db, self.banlist, kind=kind, to_addr=p["email"],
                                    subject=subject, body=body, prospect=p)
        ok = presend.passed(checks) and not problems
        mid = self.db.add_message(prospect_id=p["id"], direction="out", kind=kind, to_addr=p["email"],
                                  from_addr=mailer.from_address(self.cfg), subject=subject, body=body,
                                  status="pending_approval" if ok else "blocked", checks_json=checks,
                                  in_reply_to=in_reply_to)
        if kind == "cold":
            self.db.update_prospect(p["id"], status="drafted")
        if ok:
            self.db.log("draft", f"{kind.title()} email for {p['name']} ready for your approval", p["id"])
        else:
            self.db.log("draft", f"{kind.title()} email for {p['name']} blocked by pre-send checks: "
                        f"{'; '.join(presend.failures(checks) + problems)}. Edit it in Approvals.", p["id"], "warn")
        return mid

    def followups(self):
        fc = self.cfg["followups"]
        if not fc.get("enabled") or not self.followup_tpl:
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(days=fc["after_days"])).isoformat(timespec="seconds")
        rows = self.db.q(
            "SELECT * FROM prospects p WHERE status='contacted' AND followups_sent < ? AND last_contact_at < ? "
            "AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.prospect_id=p.id AND m.status IN ('pending_approval','approved','blocked')) "
            "LIMIT ?", (fc["max"], cutoff, self.per_tick("draft")))
        for p in rows:
            last = self.db.one("SELECT * FROM messages WHERE prospect_id=? AND direction='out' AND status='sent' "
                               "ORDER BY id DESC LIMIT 1", (p["id"],))
            extra = f"This is follow-up #{p['followups_sent'] + 1}. They have not replied to:\n{(last or {}).get('body', '')[:800]}"
            self._draft_outbound(p, "followup", self.followup_tpl, extra, in_reply_to=(last or {}).get("message_id"))

    def send(self):
        sc = self.cfg["sending"]
        if not sc.get("require_approval", True):
            for m in self.db.q("SELECT id FROM messages WHERE status='pending_approval'"):
                self.db.update_message(m["id"], status="approved", note="auto-approved (require_approval: false)")
        queue = self.db.q("SELECT * FROM messages WHERE status='approved' AND direction='out' ORDER BY id LIMIT ?",
                          (self.per_tick("send"),))
        if not queue:
            return
        if not self.in_window():
            self.db.log("send", f"{len(queue)} approved email(s) waiting for the send window")
            return
        for m in queue:
            if self.db.sent_today() >= sc["daily_cap"]:
                self.db.log("send", f"Daily cap of {sc['daily_cap']} reached; the rest wait until tomorrow", level="warn")
                return
            self.send_one(m)

    def send_one(self, m: dict) -> bool:
        p = self.db.prospect(m["prospect_id"])
        checks = presend.run_checks(self.cfg, self.db, self.banlist, kind=m["kind"], to_addr=m["to_addr"],
                                    subject=m["subject"], body=m["body"], prospect=p)
        if not presend.passed(checks):
            self.db.update_message(m["id"], status="blocked", checks_json=checks)
            self.db.log("send", f"Final pre-send check stopped the email to {p['name']}: "
                        f"{'; '.join(presend.failures(checks))}", p["id"], "warn")
            return False
        parent = self.db.one("SELECT * FROM messages WHERE message_id=?", (m["in_reply_to"],)) if m.get("in_reply_to") else None
        attachments = [resolve(self.cfg, a) for a in self.cfg["email"].get("attachments") or []] \
            if m["kind"] == "cold" else []
        msg = mailer.build(self.cfg, m["to_addr"], m["subject"], m["body"], m.get("in_reply_to"),
                           (parent or {}).get("in_reply_to"), attachments)
        try:
            message_id = mailer.send(self.cfg, msg)
        except Exception as e:
            self.db.update_message(m["id"], status="failed", note=str(e)[:500])
            self.db.log("send", f"Send to {p['name']} failed: {e}", p["id"], "error")
            return False
        self.db.update_message(m["id"], status="sent", sent_at=now(), message_id=message_id, checks_json=checks)
        upd = {"last_contact_at": now()}
        if m["kind"] == "cold":
            upd["status"] = "contacted"
        elif m["kind"] == "followup":
            upd["followups_sent"] = (p["followups_sent"] or 0) + 1
        if (m.get("note") or "").startswith("books_meeting:"):
            upd["status"] = "meeting_booked"
            upd["meeting_time"] = m["note"].split(":", 1)[1]
        self.db.update_prospect(p["id"], **upd)
        dry = " (dry run, saved to data/outbox)" if self.cfg["sending"].get("dry_run", True) else ""
        self.db.log("send", f"Sent {m['kind']} email to {p['name']} <{m['to_addr']}>{dry}", p["id"])
        if upd.get("status") == "meeting_booked":
            self.db.log("meeting", f"Meeting booked with {p['name']}: {upd['meeting_time']}", p["id"])
        return True

    def in_window(self) -> bool:
        w = self.cfg["sending"]["window"]
        t = datetime.now(ZoneInfo(self.cfg["business"]["timezone"]))
        if DAYS[t.weekday()] not in [d.lower()[:3] for d in w["days"]]:
            return False
        return w["start"] <= t.strftime("%H:%M") < w["end"]

    # --------------------------------------------------------------- inbox
    def inbox(self):
        last_uid = int(self.db.get("imap_last_uid", 0))
        msgs, new_uid = mailer.fetch_new(self.cfg, last_uid)
        if last_uid == 0 and new_uid:
            self.db.log("inbox", "Connected to inbox; watching for new replies from now on")
        last_uid = new_uid
        self.db.set("imap_last_uid", last_uid)
        for m in msgs:
            self.process_inbound(m)

    def match_prospect(self, m: dict) -> dict | None:
        ids = [x for x in (m.get("in_reply_to", "") + " " + m.get("references", "")).split() if x]
        for mid in ids:
            row = self.db.one("SELECT prospect_id FROM messages WHERE message_id=?", (mid,))
            if row:
                return self.db.prospect(row["prospect_id"])
        if m.get("from"):
            row = self.db.one("SELECT * FROM prospects WHERE lower(email)=?", (m["from"],))
            if row:
                return row
            dom = m["from"].split("@")[-1]
            row = self.db.one("SELECT * FROM prospects WHERE domain=? AND status NOT IN ('new','crawled')", (dom,))
            if row:
                return row
        return None

    def process_inbound(self, m: dict) -> int | None:
        if m.get("message_id") and self.db.one("SELECT 1 FROM messages WHERE message_id=?", (m["message_id"],)):
            return None
        p = self.match_prospect(m)
        if not p:
            return None
        thread = self.db.thread(p["id"])
        info = conversation.classify(self.llm, m["body"], m["from"], conversation.thread_text(thread))
        if m.get("auto") and info["intent"] not in ("bounce",):
            info["intent"] = "out_of_office"
        mid = self.db.add_message(prospect_id=p["id"], direction="in", kind="inbound", from_addr=m["from"],
                                  to_addr=mailer.from_address(self.cfg), subject=m["subject"], body=m["body"],
                                  status="received", message_id=m.get("message_id") or None,
                                  in_reply_to=m.get("in_reply_to") or None, intent=info["intent"], intent_json=info)
        self.db.log("inbox", f"Reply from {p['name']}: {info['intent'].replace('_', ' ')}. {info.get('meaning', '')}", p["id"])
        # a reply cancels any unsent follow-ups
        for d in self.db.q("SELECT id FROM messages WHERE prospect_id=? AND kind='followup' AND status IN "
                           "('pending_approval','approved','blocked')", (p["id"],)):
            self.db.update_message(d["id"], status="rejected", note="cancelled: prospect replied")

        intent = info["intent"]
        if intent in ("unsubscribe", "not_interested", "bounce"):
            self.db.suppress(p["email"] or m["from"], intent)
            self.db.update_prospect(p["id"], status={"unsubscribe": "unsubscribed", "bounce": "bounced"}.get(intent, "lost"))
            for d in self.db.q("SELECT id FROM messages WHERE prospect_id=? AND status IN "
                               "('pending_approval','approved','blocked')", (p["id"],)):
                self.db.update_message(d["id"], status="rejected", note=f"cancelled: {intent}")
            self.db.log("inbox", f"{p['name']} added to suppression list ({intent}); no further emails", p["id"])
            return mid
        if intent == "out_of_office":
            self.db.update_prospect(p["id"], last_contact_at=now())
            return mid
        if intent == "meeting_confirmed":
            self.db.update_prospect(p["id"], status="meeting_booked", meeting_time=info.get("proposed_time") or "confirmed")
            self.db.log("meeting", f"Meeting booked with {p['name']}: {info.get('proposed_time') or 'see thread'}", p["id"])
        else:
            self.db.update_prospect(p["id"], status="replied" if intent not in ("wants_meeting", "proposes_time")
                                    else "meeting_proposed")
        if info.get("referral_email"):
            self.db.log("inbox", f"{p['name']} referred you to {info['referral_email']}", p["id"])

        r = conversation.draft_reply(self.cfg, self.llm, self.banlist, self.db.prospect(p["id"]),
                                     self.db.thread(p["id"]), info)
        subject = m["subject"] if m["subject"].lower().startswith("re:") else f"Re: {m['subject']}"
        checks = presend.run_checks(self.cfg, self.db, self.banlist, kind="reply", to_addr=m["from"],
                                    subject=subject, body=r.get("body", ""), prospect=self.db.prospect(p["id"]))
        ok = presend.passed(checks) and not r["problems"]
        note = f"books_meeting:{r['meeting_time']}" if intent == "proposes_time" and r.get("meeting_time") else None
        self.db.add_message(prospect_id=p["id"], direction="out", kind="reply", to_addr=m["from"],
                            from_addr=mailer.from_address(self.cfg), subject=subject, body=r.get("body", ""),
                            status="pending_approval" if ok else "blocked", checks_json=checks,
                            in_reply_to=m.get("message_id") or None, note=note)
        self.db.log("draft", f"Reply to {p['name']} drafted" + (" and waiting for approval" if ok else
                    " but blocked by checks; edit it in Approvals"), p["id"], "info" if ok else "warn")
        return mid

    # ------------------------------------------------------ approvals API
    def recheck(self, mid: int, subject: str | None = None, body: str | None = None) -> dict:
        m = self.db.message(mid)
        subject = m["subject"] if subject is None else subject
        body = m["body"] if body is None else body
        p = self.db.prospect(m["prospect_id"])
        checks = presend.run_checks(self.cfg, self.db, self.banlist, kind=m["kind"], to_addr=m["to_addr"],
                                    subject=subject, body=body, prospect=p)
        status = m["status"]
        if status in ("pending_approval", "blocked"):
            status = "pending_approval" if presend.passed(checks) else "blocked"
        self.db.update_message(mid, subject=subject, body=body, checks_json=checks, status=status)
        return {"checks": checks, "status": status}

    def approve(self, mid: int, subject: str | None = None, body: str | None = None) -> dict:
        r = self.recheck(mid, subject, body)
        if r["status"] != "pending_approval":
            return {"ok": False, **r}
        self.db.update_message(mid, status="approved")
        m = self.db.message(mid)
        self.db.log("approve", f"You approved the {m['kind']} email to {m['to_addr']}", m["prospect_id"])
        self.wake.set() if self.running else None
        return {"ok": True, **r, "status": "approved"}

    def reject(self, mid: int, reason: str = "") -> None:
        m = self.db.message(mid)
        self.db.update_message(mid, status="rejected", note=reason or "rejected by you")
        p = self.db.prospect(m["prospect_id"])
        if m["kind"] == "cold" and p["status"] == "drafted":
            self.db.update_prospect(p["id"], status="skipped")
        self.db.log("approve", f"You rejected the {m['kind']} email to {m['to_addr']}", m["prospect_id"])

    def redraft(self, mid: int) -> int | None:
        m = self.db.message(mid)
        p = self.db.prospect(m["prospect_id"])
        if m["kind"] not in ("cold", "followup"):
            return None
        self.db.update_message(mid, status="rejected", note="replaced by redraft")
        tpl = self.cold_tpl if m["kind"] == "cold" else self.followup_tpl
        return self._draft_outbound(p, m["kind"], tpl, in_reply_to=m.get("in_reply_to"))
