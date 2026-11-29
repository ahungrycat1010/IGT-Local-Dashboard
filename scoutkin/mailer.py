"""Sending (SMTP, or dry-run to data/outbox) and reading (IMAP)."""
from __future__ import annotations

import email
import imaplib
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from pathlib import Path

from .config import resolve


def from_address(cfg: dict) -> str:
    return cfg["smtp"].get("from_address") or cfg["smtp"].get("username") or "you@example.com"


def build(cfg: dict, to: str, subject: str, body: str, in_reply_to: str | None = None,
          references: str | None = None, attachments: list | None = None) -> EmailMessage:
    m = EmailMessage()
    name = cfg["business"].get("sender_name") or ""
    frm = from_address(cfg)
    m["From"] = f"{name} <{frm}>" if name else frm
    m["To"] = to
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain=frm.split("@")[-1])
    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
        m["References"] = (references + " " if references else "") + in_reply_to
    m.set_content(body)
    for path in attachments or []:
        import mimetypes
        p = Path(path)
        ctype, _ = mimetypes.guess_type(p.name)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        m.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype, filename=p.name)
    return m


def send(cfg: dict, msg: EmailMessage) -> str:
    """Send and return the Message-ID. Dry-run writes an .eml file instead."""
    if cfg["sending"].get("dry_run", True):
        out = resolve(cfg, cfg["data_dir"]) / "outbox"
        out.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9]+", "_", msg["Message-ID"])[:80]
        (out / f"{safe}.eml").write_bytes(bytes(msg))
        return msg["Message-ID"]
    s = cfg["smtp"]
    pw = cfg["_secrets"]["smtp_password"]
    if not s.get("host"):
        raise RuntimeError("smtp.host is not configured")
    if s.get("use_ssl"):
        server = smtplib.SMTP_SSL(s["host"], s["port"], context=ssl.create_default_context(), timeout=30)
    else:
        server = smtplib.SMTP(s["host"], s["port"], timeout=30)
        if s.get("starttls", True):
            server.starttls(context=ssl.create_default_context())
    try:
        if s.get("username"):
            server.login(s["username"], pw)
        server.send_message(msg)
    finally:
        server.quit()
    return msg["Message-ID"]


def body_text(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition")):
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                from bs4 import BeautifulSoup
                html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                return BeautifulSoup(html, "html.parser").get_text("\n")
        return ""
    payload = msg.get_payload(decode=True)
    return payload.decode(msg.get_content_charset() or "utf-8", "replace") if payload else ""


def strip_quoted(text: str) -> str:
    """Keep only the new part of a reply."""
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"^\s*On .+wrote:\s*$", line) or re.match(r"^-{2,}\s*Original Message", line, re.I) \
                or re.match(r"^From: .+", line) and out:
            break
        if line.startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def parse(raw: bytes) -> dict:
    msg = email.message_from_bytes(raw)
    return {
        "from": parseaddr(msg.get("From", ""))[1].lower(),
        "from_raw": msg.get("From", ""),
        "subject": msg.get("Subject", ""),
        "message_id": (msg.get("Message-ID") or "").strip(),
        "in_reply_to": (msg.get("In-Reply-To") or "").strip(),
        "references": (msg.get("References") or "").strip(),
        "auto": msg.get("Auto-Submitted", "no").lower() != "no" or bool(msg.get("X-Autoreply")),
        "body": strip_quoted(body_text(msg)),
    }


def fetch_new(cfg: dict, last_uid: int) -> tuple[list[dict], int]:
    """Fetch messages with UID > last_uid. Returns (parsed messages, new last uid)."""
    im = cfg["imap"]
    if not im.get("enabled") or not im.get("host"):
        return [], last_uid
    conn = imaplib.IMAP4_SSL(im["host"], im["port"])
    try:
        conn.login(im["username"] or cfg["smtp"].get("username"), cfg["_secrets"]["imap_password"]
                   or cfg["_secrets"]["smtp_password"])
        conn.select(im.get("folder", "INBOX"), readonly=True)
        if last_uid == 0:  # first run: remember where the inbox is now, don't process old mail
            typ, data = conn.uid("search", None, "ALL")
            uids = [int(u) for u in (data[0] or b"").split()]
            return [], max(uids, default=1)
        typ, data = conn.uid("search", None, f"UID {last_uid + 1}:*")
        uids = [int(u) for u in (data[0] or b"").split() if int(u) > last_uid]
        out = []
        for uid in uids[:50]:
            typ, d = conn.uid("fetch", str(uid), "(RFC822)")
            if d and d[0]:
                m = parse(d[0][1])
                m["uid"] = uid
                out.append(m)
            last_uid = max(last_uid, uid)
        return out, last_uid
    finally:
        try:
            conn.logout()
        except Exception:
            pass
