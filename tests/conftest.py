import functools
import http.server
import shutil
import threading
from pathlib import Path

import pytest

from scoutkin.config import load_config
from scoutkin.db import DB

DEFAULTS = Path(__file__).parents[1] / "scoutkin" / "defaults"

SITE = """<html><head><title>Fade &amp; Co Barbers</title>
<meta name="description" content="Walk-in and appointment barbers in Springfield."></head>
<body><nav>Home About</nav>
<h1>Fade &amp; Co Barbers</h1>
<p>Family run since 1998 by Marco and his two sons.</p>
<p>To book an appointment please call us on 555-0100 between 9am and 5pm, we can't take bookings by text.</p>
<p>We cater for salons customers who want classic cuts, beard trims and hot towel shaves.</p>
<a href="/about">About us</a> <a href="mailto:marco@fadeco.test">Email Marco</a>
</body></html>"""
ABOUT = "<html><body><p>Marco opened the shop after twenty years cutting hair in Chicago.</p></body></html>"


@pytest.fixture()
def site(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    (root / "index.html").write_text(SITE)
    (root / "about").mkdir()
    (root / "about" / "index.html").write_text(ABOUT)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "templates").mkdir()
    shutil.copy(DEFAULTS / "cold_email.txt", tmp_path / "templates" / "cold_email.txt")
    shutil.copy(DEFAULTS / "followup_email.txt", tmp_path / "templates" / "followup_email.txt")
    shutil.copy(DEFAULTS / "banned_phrases.txt", tmp_path / "banned_phrases.txt")
    c = load_config(None)
    c["claude"]["provider"] = "fake"
    c["discovery"]["enabled"] = False
    c["imap"]["enabled"] = False
    c["business"].update(
        sender_name="Sam", sender_title="Founder", sender_company="Brightside",
        what_i_sell="online booking and appointment reminders for barbers and salons that book by phone",
        ideal_customer="independent barbers salons that take appointment bookings by phone",
        physical_address="1 Main St, Springfield", timezone="UTC",
    )
    c["sending"]["window"] = {"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "00:00", "end": "23:59"}
    return c


@pytest.fixture()
def db(tmp_path):
    return DB(tmp_path / "data" / "t.db")
