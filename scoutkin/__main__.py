"""Scoutkin command line.

  scoutkin init                 create config.yaml, templates/ and banned_phrases.txt here
  scoutkin run                  start the dashboard (and the loop, if you press Start or autostart is on)
  scoutkin tick                 run one pass of the loop in the terminal, no dashboard
  scoutkin import FILE.csv      add prospects from a CSV
  scoutkin lint                 check your templates against the ban list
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
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
