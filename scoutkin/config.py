"""Configuration loading. YAML file merged over safe defaults; secrets come from env vars."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

DEFAULTS: dict = {
    "business": {
        "sender_name": "",
        "sender_title": "",
        "sender_company": "",
        "what_i_sell": "",
        "ideal_customer": "",
        "disqualifiers": "",
        "proof_points": "",
        "physical_address": "",
        "booking_link": "",
        "availability": "Tuesday to Thursday, 10am to 4pm",
        "timezone": "America/New_York",
        "meeting_length_minutes": 20,
    },
    "discovery": {
        "enabled": True,
        "area": "",
        "areas": [],  # several areas are searched in rotation, one per discovery run
        "categories": [],
        "exclude_names": [],  # businesses never to contact (e.g. already emailed by hand)
        "exclude_domains": [],
        "max_per_run": 25,
        "min_queue": 10,
        "user_agent_contact": "",
    },
    "claude": {
        "provider": "claude",  # "claude" or "fake" (offline demo / tests)
        "model": "claude-opus-5-5",
        "effort": "medium",  # low | medium | high | xhigh | max
        "fallbacks": True,  # re-run on a fallback model if Claude declines a request
    },
    "scoring": {"min_score": 60},
    "email": {
        "template": "templates/cold_email.txt",
        "followup_template": "templates/followup_email.txt",
        "banned_phrases": "banned_phrases.txt",
        "min_words": 35,
        "max_words": 160,
        "max_subject_chars": 60,
        "max_links": 1,
        "max_exclamations": 1,
        "ban_em_dash": True,
        "fallback_name": "there",
        "require_footer": True,
        "footer": "{{sender_company}} · {{physical_address}}\nIf this isn't relevant, reply \"no thanks\" and I won't email again.",
        "max_rewrite_attempts": 3,
        "require_address": True,  # CAN-SPAM (US) wants a postal address; UK B2B email does not
        "attachments": [],  # files attached to first-touch (cold) emails, e.g. a brochure PDF
        "slot_hints": {},  # extra instructions per template placeholder the agent fills in
    },
    "followups": {"enabled": True, "after_days": 4, "max": 2},
    "sending": {
        "require_approval": True,
        "dry_run": True,
        "daily_cap": 20,
        "window": {
            "days": ["mon", "tue", "wed", "thu", "fri"],
            "start": "09:00",
            "end": "17:00",
        },
    },
    "smtp": {
        "host": "",
        "port": 587,
        "username": "",
        "from_address": "",
        "use_ssl": False,
        "starttls": True,
    },
    "imap": {"enabled": True, "host": "", "port": 993, "username": "", "folder": "INBOX"},
    "agent": {
        "interval_seconds": 300,
        "autostart": False,
        "per_tick": {"discover": 1, "crawl": 5, "score": 5, "draft": 5, "send": 10},
    },
    "dashboard": {
        "host": "127.0.0.1",
        "port": 8765,
        "goals": {"emails_sent": 100, "replies": 20, "meetings": 5},  # targets for the overview progress bars
    },
    "data_dir": "data",
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = "config.yaml") -> dict:
    data: dict = {}
    root = Path.cwd()
    if path and Path(path).exists():
        p = Path(path)
        root = p.resolve().parent
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        # personal settings (name, email, do-not-contact list) live in config.local.yaml next to it,
        # which is gitignored, so a shared config.yaml can be committed without them
        local = p.with_name(p.stem + ".local" + p.suffix)
        if local.exists():
            data = _merge(data, yaml.safe_load(local.read_text(encoding="utf-8")) or {})
    cfg = _merge(DEFAULTS, data)
    cfg["_root"] = str(root)
    cfg["_secrets"] = {
        "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY", ""),
        "smtp_password": os.environ.get("SCOUTKIN_SMTP_PASSWORD", ""),
        "imap_password": os.environ.get("SCOUTKIN_IMAP_PASSWORD", ""),
    }
    return cfg


def resolve(cfg: dict, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else Path(cfg["_root"]) / p


def public_view(cfg: dict) -> dict:
    """Config safe to show in the dashboard (no secrets, no internals)."""
    out = {k: v for k, v in cfg.items() if not k.startswith("_")}
    out["secrets_present"] = {k: bool(v) for k, v in cfg["_secrets"].items()}
    return out
