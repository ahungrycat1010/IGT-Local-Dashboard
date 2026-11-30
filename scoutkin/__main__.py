"""Scoutkin command line.

  scoutkin init                 create config.yaml, templates/ and banned_phrases.txt here
  scoutkin run                  start the dashboard (and the loop, if you press Start or autostart is on)
  scoutkin tick                 run one pass of the loop in the terminal, no dashboard
  scoutkin import FILE.csv      add prospects from a CSV
  scoutkin lint                 check your templates against the ban list
  scoutkin doctor [--live]      check everything needed to run for real (--live also logs in to Claude/SMTP/IMAP)
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from .config import load_config, resolve
from .db import DB

DEFAULTS = Path(__file__).parent / "defaults"


def cmd_init(args):
    here = Path.cwd()
    plan = [
        (DEFAULTS / "config.example.yaml", here / "config.yaml"),
        (DEFAULTS / "cold_email.txt", here / "templates" / "cold_email.txt"),
        (DEFAULTS / "followup_email.txt", here / "templates" / "followup_email.txt"),
        (DEFAULTS / "banned_phrases.txt", here / "banned_phrases.txt"),
        (DEFAULTS / "prospects.example.csv", here / "prospects.example.csv"),
    ]
    for src, dst in plan:
        if dst.exists():
            print(f"  keep    {dst.relative_to(here)} (already exists)")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)
        print(f"  create  {dst.relative_to(here)}")
    print("\nNext: edit config.yaml (what you sell, your area) and templates/cold_email.txt,\n"
          "export ANTHROPIC_API_KEY=..., then run:  scoutkin run")


def _open(args):
    cfg = load_config(args.config)
    if args.fake:
        cfg["claude"]["provider"] = "fake"
    db = DB(resolve(cfg, cfg["data_dir"]) / "scoutkin.db")
    return cfg, db


def _agent(cfg, db):
    from .agent import Agent
    from .llm import LLMError
    try:
        return Agent(cfg, db)
    except (LLMError, FileNotFoundError, ValueError) as e:
        sys.exit(f"scoutkin: {e}")


def cmd_run(args):
    import uvicorn

    from .dashboard.server import create_app

    cfg, db = _open(args)
    agent = _agent(cfg, db)
    agent.run_in_background()
    host, port = cfg["dashboard"]["host"], args.port or cfg["dashboard"]["port"]
    print(f"Scoutkin dashboard: http://{host}:{port}")
    print(f"  approval required: {cfg['sending']['require_approval']}   dry run: {cfg['sending']['dry_run']}   "
          f"llm: {agent.llm.provider}/{agent.llm.model}")
    uvicorn.run(create_app(agent), host=host, port=port, log_level="warning")


def cmd_tick(args):
    cfg, db = _open(args)
    agent = _agent(cfg, db)
    start = (db.one("SELECT MAX(id) m FROM events") or {}).get("m") or 0
    agent.tick()
    for e in db.q("SELECT * FROM events WHERE id > ? ORDER BY id", (start,)):
        print(f"[{e['stage']:>8}] {e['message']}")


def cmd_import(args):
    from .discovery import import_csv

    cfg, db = _open(args)
    print(f"Imported {import_csv(args.file, db)} prospects")


def cmd_lint(args):
    from .banlist import BanList
    from .template import Template

    cfg = load_config(args.config)
    bl = BanList.load(resolve(cfg, cfg["email"]["banned_phrases"]), cfg["email"]["ban_em_dash"])
    bad = False
    for key in ("template", "followup_template"):
        p = resolve(cfg, cfg["email"][key])
        if not p.exists():
            print(f"{key}: {p} not found")
            continue
        t = Template.load(p)
        hits = bl.find(t.fixed_text())
        print(f"{p.name}: placeholders {t.placeholders()}; agent writes {t.ai_slots()}")
        if hits:
            bad = True
            print(f"  banned phrases in your own text: {', '.join(hits)}")
    print(f"{len(bl.rules)} ban rules loaded")
    sys.exit(1 if bad else 0)


def sc_dry_run(cfg) -> bool:
    return bool(cfg["sending"].get("dry_run", True))


def cmd_doctor(args):
    """Readiness check before running for real. Never prints secrets."""
    import os
    cfg = load_config(args.config)
    ok_all = True

    def line(ok, what, hint=""):
        nonlocal ok_all
        ok_all &= bool(ok) if ok is not None else True
        mark = {True: "OK  ", False: "FIX ", None: "--  "}[ok if ok is None else bool(ok)]
        print(f"  {mark} {what}" + (f"\n         -> {hint}" if hint and not ok else ""))

    print(f"Scoutkin doctor ({args.config})")
    line(Path(args.config).exists(), "config file found", "run `scoutkin init` here, or pass -c path/to/config.yaml")
    b, cc, sc, ec = cfg["business"], cfg["claude"], cfg["sending"], cfg["email"]
    line(bool(b["what_i_sell"].strip()), "business.what_i_sell is filled in")
    local = Path(args.config).with_name(Path(args.config).stem + ".local.yaml")
    if local.exists():
        line(None, f"personal settings loaded from {local.name}")
    placeholder = "your" in b["sender_name"].lower() or not b["sender_name"].strip()
    line(not placeholder, f"sender name set ({b['sender_name'] or 'missing'})",
         "copy config.local.example.yaml to config.local.yaml and fill in your name and email")
    if not sc_dry_run(cfg):
        addr = cfg["smtp"].get("from_address") or cfg["smtp"].get("username") or ""
        line(bool(addr) and not addr.endswith(".example"), f"sending address set ({addr or 'missing'})",
             "set smtp.username and smtp.from_address in config.local.yaml")
    line(cc["provider"] == "claude", f"Claude is on (provider: {cc['provider']})", "set claude.provider: claude")
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    line(has_key or None, "Claude credentials in the environment" if has_key else
         "no ANTHROPIC_API_KEY set (fine if you used `ant auth login`)")
    for key in ("template", "followup_template", "banned_phrases"):
        line(resolve(cfg, ec[key]).exists(), f"{key}: {ec[key]}")
    try:
        from .banlist import BanList
        from .template import Template
        bl = BanList.load(resolve(cfg, ec["banned_phrases"]), ec["ban_em_dash"])
        hits = bl.find(Template.load(resolve(cfg, ec["template"])).fixed_text())
        line(not hits, "your template passes the ban list", "remove: " + ", ".join(hits))
    except Exception as e:
        line(False, "template parses", str(e))
    for a in ec.get("attachments") or []:
        line(resolve(cfg, a).is_file(), f"attachment present: {a}", "put the file at that path (relative to config.yaml)")
    from .discovery import areas
    line(bool(areas(cfg)) and bool(cfg["discovery"]["categories"]) or None,
         f"discovery: {len(areas(cfg))} area(s), {len(cfg['discovery']['categories'])} categories")
    line(sc["require_approval"] or None, "every email waits for your approval" if sc["require_approval"]
         else "approval is OFF: emails passing all checks send by themselves")
    if sc["dry_run"]:
        line(None, "dry_run is ON: approved emails go to data/outbox, nothing is sent")
    else:
        line(bool(cfg["smtp"]["host"]), f"SMTP host set ({cfg['smtp']['host'] or 'missing'})")
        line(bool(os.environ.get("SCOUTKIN_SMTP_PASSWORD")), "SCOUTKIN_SMTP_PASSWORD is set",
             "export SCOUTKIN_SMTP_PASSWORD=... (an app password for Google/Microsoft accounts)")
    if cfg["imap"]["enabled"]:
        line(bool(cfg["imap"]["host"]), f"IMAP host set ({cfg['imap']['host'] or 'missing'}) so replies are read")

    if args.live:
        print("Live checks:")
        try:
            import anthropic
            anthropic.Anthropic().models.retrieve(cc["model"])
            line(True, f"Claude API reachable, model {cc['model']} available")
        except Exception as e:
            line(False, "Claude API reachable", str(e)[:200])
        if not sc["dry_run"]:
            import smtplib, ssl
            s = cfg["smtp"]
            try:
                srv = smtplib.SMTP_SSL(s["host"], s["port"], timeout=20) if s.get("use_ssl") else smtplib.SMTP(s["host"], s["port"], timeout=20)
                if not s.get("use_ssl") and s.get("starttls", True):
                    srv.starttls(context=ssl.create_default_context())
                srv.login(s["username"], os.environ.get("SCOUTKIN_SMTP_PASSWORD", ""))
                srv.quit()
                line(True, "SMTP login works")
            except Exception as e:
                line(False, "SMTP login works", str(e)[:200])
        if cfg["imap"]["enabled"] and cfg["imap"]["host"]:
            import imaplib
            im = cfg["imap"]
            try:
                c = imaplib.IMAP4_SSL(im["host"], im["port"])
                c.login(im["username"] or cfg["smtp"]["username"],
                        os.environ.get("SCOUTKIN_IMAP_PASSWORD") or os.environ.get("SCOUTKIN_SMTP_PASSWORD", ""))
                c.logout()
                line(True, "IMAP login works")
            except Exception as e:
                line(False, "IMAP login works", str(e)[:200])
    print("\nReady to run for real." if ok_all else "\nFix the items marked FIX, then run this again.")
    sys.exit(0 if ok_all else 1)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="scoutkin", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-c", "--config", default="config.yaml")
    ap.add_argument("--fake", action="store_true", help="offline demo: simulate Claude, no API calls")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    r = sub.add_parser("run")
    r.add_argument("--port", type=int)
    r.set_defaults(fn=cmd_run)
    sub.add_parser("tick").set_defaults(fn=cmd_tick)
    i = sub.add_parser("import")
    i.add_argument("file")
    i.set_defaults(fn=cmd_import)
    sub.add_parser("lint").set_defaults(fn=cmd_lint)
    d = sub.add_parser("doctor")
    d.add_argument("--live", action="store_true", help="also log in to Claude, SMTP and IMAP")
    d.set_defaults(fn=cmd_doctor)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
