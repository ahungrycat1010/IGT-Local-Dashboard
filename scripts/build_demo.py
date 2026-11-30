"""Build the view-only demo of the dashboard from the real dashboard page.

    python scripts/build_demo.py                 # writes demo/index.html + demo/static/ (open with any static server)
    python scripts/build_demo.py --fragment OUT  # page body only, for hosts that add their own <html>/<head>

The demo runs entirely in the browser on sample data (demo/demo.js). Nothing connects to a server.
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scoutkin" / "dashboard" / "static"
DEMO = ROOT / "demo"
IMAGES = ["scoutkin-arm.webp", "scoutkin-body.webp", "ladybug-closed.webp", "ladybug-open.webp"]

EXTRA_CSS = """
.beta-chip{font-size:11.5px;font-weight:700;letter-spacing:.02em;padding:3px 10px;border-radius:999px;background:var(--warn-bg);color:var(--warn);border:1px solid var(--line);white-space:nowrap}
#demo-toast{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(92px + env(safe-area-inset-bottom, 0px));z-index:60;max-width:calc(100% - 32px);padding:10px 16px;border-radius:12px;background:var(--glass-strong);color:var(--ink);border:1px solid var(--line);box-shadow:0 8px 24px rgba(20,40,80,.22);font-weight:600;text-align:center}
"""


def build(fragment: bool) -> str:
    html = (SRC / "index.html").read_text(encoding="utf-8")
    head = re.search(r"<head>(.*?)</head>", html, re.S).group(1)
    body = re.search(r"<body>(.*?)</body>", html, re.S).group(1)
    head = re.sub(r"<title>.*?</title>", "<title>Scoutkin Beta</title>", head)
    head = head.replace("</style>", EXTRA_CSS + "</style>")
    body = body.replace("/static/", "static/")
    body = body.replace('<div class="brand">Scout<span>kin</span></div>',
                        '<div class="brand">Scout<span>kin</span></div>\n  <span class="beta-chip">Beta · sample data · view-only</span>')
    # inline the vendored Lenis so the demo needs no other script files (some hosts only allow CDN scripts)
    lenis_js = (SRC / "vendor" / "lenis.min.js").read_text(encoding="utf-8")
    tag = '<script src="static/vendor/lenis.min.js"></script>'
    assert tag in body, "lenis script tag not found in the dashboard page"
    body = body.replace(tag, f"<script>\n{lenis_js}\n</script>")
    demo_js = (DEMO / "demo.js").read_text(encoding="utf-8")
    body = f"<script>\n{demo_js}\n</script>\n" + body
    if fragment:
        head = re.sub(r'\s*<meta charset="utf-8">', "", head)
        head = re.sub(r'\s*<meta name="viewport"[^>]*>', "", head)
        return head.strip() + "\n" + body.strip() + "\n"
    return f"<!doctype html>\n<html lang=\"en\">\n<head>{head}</head>\n<body>{body}</body>\n</html>\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fragment", metavar="OUT", help="write the body-only page to this file instead")
    a = ap.parse_args()
    if a.fragment:
        Path(a.fragment).write_text(build(True), encoding="utf-8")
        return print(f"wrote {a.fragment}")
    (DEMO / "static").mkdir(parents=True, exist_ok=True)
    for name in IMAGES:
        shutil.copy(SRC / name, DEMO / "static" / name)
    (DEMO / "index.html").write_text(build(False), encoding="utf-8")
    print("wrote demo/index.html and demo/static/")


if __name__ == "__main__":
    main()
