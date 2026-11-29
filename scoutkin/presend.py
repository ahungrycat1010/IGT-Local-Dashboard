"""Pre-send checks. Run when a draft is created, again when you edit/approve it,
and one final time right before it goes out. Any failed check blocks sending."""
from __future__ import annotations

import re

from .banlist import BanList
from .template import unfilled

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def evidence_on_site(evidence: str, site_text: str) -> bool:
    ev = squash(evidence)
    return len(ev) >= 8 and ev in squash(site_text)


def run_checks(cfg: dict, db, banlist: BanList, *, kind: str, to_addr: str | None, subject: str,
               body: str, prospect: dict) -> list[dict]:
    ec = cfg["email"]
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str = ""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    to = (to_addr or "").strip()
    add("Recipient address", bool(EMAIL_RE.match(to)), to or "missing")
    add("Not on suppression list", not (to and db.is_suppressed(to)), "")
    if prospect.get("status") in ("unsubscribed", "bounced", "lost"):
        add("Prospect still active", False, f"status is {prospect['status']}")

    if kind == "cold" and to:
        dup = db.one("SELECT id FROM messages WHERE direction='out' AND kind='cold' AND status='sent' "
                     "AND (lower(to_addr)=lower(?) OR prospect_id=?)", (to, prospect["id"]))
        add("Not already cold-emailed", dup is None, "a cold email was already sent" if dup else "")

    hits = banlist.find(subject + "\n" + body)
    add("No banned phrases", not hits, ", ".join(hits))

    left = unfilled(subject + "\n" + body)
    add("No unfilled placeholders", not left, ", ".join(left))

    add("Subject present", bool(subject.strip()), "")
    add(f"Subject ≤ {ec['max_subject_chars']} chars", len(subject) <= ec["max_subject_chars"], f"{len(subject)} chars")
    letters = [c for c in subject if c.isalpha()]
    add("Subject not shouting", not (letters and sum(c.isupper() for c in letters) / len(letters) > 0.6), "")

    words = len(re.findall(r"\b\w+\b", body))
    if kind in ("cold", "followup"):
        lo = ec["min_words"] if kind == "cold" else 15
        add(f"Length {lo}–{ec['max_words']} words", lo <= words <= ec["max_words"], f"{words} words")
    else:
        add(f"Length ≤ {ec['max_words']} words", words <= ec["max_words"], f"{words} words")

    links = len(URL_RE.findall(body))
    add(f"At most {ec['max_links']} link(s)", links <= ec["max_links"], f"{links} links")
    excl = (subject + body).count("!")
    add(f"At most {ec['max_exclamations']} exclamation mark(s)", excl <= ec["max_exclamations"], f"{excl}")

    if kind == "cold":
        hook = (prospect.get("hook") or "").strip()
        ev = prospect.get("hook_evidence") or ""
        add("Personal detail is grounded in their site", evidence_on_site(ev, prospect.get("site_text") or ""),
            f'evidence: "{ev[:120]}"' if ev else "no evidence quote")
        add("Mentions their business by name or detail",
            squash(prospect.get("name", "")) in squash(body) or (hook and any(
                w in squash(body) for w in squash(ev).split() if len(w) > 5)),
            "")

    if ec.get("require_footer") and kind in ("cold", "followup"):
        add("Opt-out line present", bool(re.search(r"no thanks|unsubscribe|won't email|opt out", body, re.I)), "")
        if ec.get("require_address", True):
            addr = (cfg["business"].get("physical_address") or "").strip()
            add("Physical address in footer", bool(addr) and squash(addr) in squash(body),
                "set business.physical_address" if not addr else "")
    if kind == "cold" and ec.get("attachments"):
        from .config import resolve
        missing = [a for a in ec["attachments"] if not resolve(cfg, a).is_file()]
        add("Attachment found", not missing, ", ".join(missing) + " missing" if missing else "")
    return checks


def passed(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)


def failures(checks: list[dict]) -> list[str]:
    return [f"{c['name']}" + (f" ({c['detail']})" if c["detail"] else "") for c in checks if not c["ok"]]
