"""SQLite storage. One file, thread-safe through a single lock."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS prospects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    website TEXT,
    domain TEXT UNIQUE,
    email TEXT,
    phone TEXT,
    address TEXT,
    category TEXT,
    source TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    score INTEGER,
    score_json TEXT,
    hook TEXT,
    hook_evidence TEXT,
    contact_name TEXT,
    summary TEXT,
    site_text TEXT,
    meeting_time TEXT,
    followups_sent INTEGER NOT NULL DEFAULT 0,
    last_contact_at TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    direction TEXT NOT NULL,            -- out | in
    kind TEXT NOT NULL,                 -- cold | followup | reply | inbound
    to_addr TEXT,
    from_addr TEXT,
    subject TEXT,
    body TEXT,
    status TEXT NOT NULL,               -- pending_approval | approved | rejected | sent | failed | blocked | received
    checks_json TEXT,
    message_id TEXT,
    in_reply_to TEXT,
    intent TEXT,
    intent_json TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status);
CREATE INDEX IF NOT EXISTS idx_messages_msgid ON messages(message_id);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    stage TEXT NOT NULL,
    prospect_id INTEGER,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppression (
    email TEXT PRIMARY KEY,
    reason TEXT,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ---- generic helpers -------------------------------------------------
    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, args: tuple = ()) -> dict | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # ---- events ----------------------------------------------------------
    def log(self, stage: str, message: str, prospect_id: int | None = None, level: str = "info") -> None:
        self.x(
            "INSERT INTO events(ts, level, stage, prospect_id, message) VALUES (?,?,?,?,?)",
            (now(), level, stage, prospect_id, message),
        )

    # ---- kv --------------------------------------------------------------
    def get(self, key: str, default=None):
        row = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value) -> None:
        self.x("INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value)))

    # ---- prospects -------------------------------------------------------
    def add_prospect(self, **f) -> int | None:
        """Insert a prospect; returns id, or None if the domain already exists."""
        if f.get("domain") and self.one("SELECT id FROM prospects WHERE domain=?", (f["domain"],)):
            return None
        f.setdefault("status", "new")
        f["created_at"] = f["updated_at"] = now()
        cols = ",".join(f)
        marks = ",".join("?" for _ in f)
        return self.x(f"INSERT INTO prospects({cols}) VALUES ({marks})", tuple(f.values()))

    def update_prospect(self, pid: int, **f) -> None:
        if not f:
            return
        f["updated_at"] = now()
        sets = ",".join(f"{k}=?" for k in f)
        self.x(f"UPDATE prospects SET {sets} WHERE id=?", (*f.values(), pid))

    def prospect(self, pid: int) -> dict | None:
        return self.one("SELECT * FROM prospects WHERE id=?", (pid,))

    # ---- messages --------------------------------------------------------
    def add_message(self, **f) -> int:
        f["created_at"] = now()
        if isinstance(f.get("checks_json"), (list, dict)):
            f["checks_json"] = json.dumps(f["checks_json"])
        if isinstance(f.get("intent_json"), (list, dict)):
            f["intent_json"] = json.dumps(f["intent_json"])
        cols = ",".join(f)
        marks = ",".join("?" for _ in f)
        return self.x(f"INSERT INTO messages({cols}) VALUES ({marks})", tuple(f.values()))

    def update_message(self, mid: int, **f) -> None:
        if isinstance(f.get("checks_json"), (list, dict)):
            f["checks_json"] = json.dumps(f["checks_json"])
        sets = ",".join(f"{k}=?" for k in f)
        self.x(f"UPDATE messages SET {sets} WHERE id=?", (*f.values(), mid))

    def message(self, mid: int) -> dict | None:
        return self.one("SELECT * FROM messages WHERE id=?", (mid,))

    def thread(self, pid: int) -> list[dict]:
        return self.q("SELECT * FROM messages WHERE prospect_id=? ORDER BY id", (pid,))

    # ---- suppression -----------------------------------------------------
    def suppress(self, email: str, reason: str) -> None:
        self.x("INSERT OR REPLACE INTO suppression(email, reason, ts) VALUES (?,?,?)",
               (email.strip().lower(), reason, now()))

    def is_suppressed(self, email: str) -> bool:
        return bool(self.one("SELECT 1 FROM suppression WHERE email=?", (email.strip().lower(),)))

    def sent_today(self) -> int:
        today = datetime.now(timezone.utc).date().isoformat()
        row = self.one("SELECT COUNT(*) c FROM messages WHERE direction='out' AND status='sent' AND sent_at >= ?",
                       (today,))
        return row["c"] if row else 0
