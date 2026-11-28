"""Read a prospect's website: homepage plus a few useful inner pages. Respects robots.txt."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .discovery import domain_of, user_agent

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
USEFUL = re.compile(r"about|story|team|staff|service|menu|pricing|contact|our-|who-we", re.I)
JUNK_EMAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg)$|example\.|sentry|wixpress|godaddy|domain\.com", re.I)
MAX_TEXT = 14000


def clean_text(html: str) -> tuple[str, str, list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    desc = soup.find("meta", attrs={"name": "description"})
    mailtos = [a["href"][7:].split("?")[0] for a in soup.select('a[href^="mailto:"]')]
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "form", "nav"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    if desc and desc.get("content"):
        text = desc["content"].strip() + " | " + text
    return title, text, mailtos


def pick_email(candidates: list[str], domain: str) -> str | None:
    seen = []
    for c in candidates:
        c = c.strip().strip(".").lower()
        if EMAIL_RE.fullmatch(c) and not JUNK_EMAIL.search(c) and c not in seen:
            seen.append(c)
    if not seen:
        return None
    same = [e for e in seen if e.endswith("@" + domain) or e.split("@")[1].endswith(domain)]
    pool = same or seen
    # prefer a named/owner style inbox over noreply
    pool = [e for e in pool if not e.startswith(("noreply", "no-reply", "donotreply"))] or pool
    return pool[0]


def crawl(cfg: dict, url: str, max_pages: int = 4) -> dict:
    ua = user_agent(cfg)
    domain = domain_of(url)
    with httpx.Client(headers={"User-Agent": ua}, timeout=20, follow_redirects=True) as client:
        robots = RobotFileParser()
        try:
            rr = client.get(urljoin(url, "/robots.txt"))
            robots.parse(rr.text.splitlines() if rr.status_code == 200 else [])
        except httpx.HTTPError:
            robots.parse([])

        pages: list[dict] = []
        queue = [url]
        seen: set[str] = set()
        emails: list[str] = []
        while queue and len(pages) < max_pages:
            u = queue.pop(0)
            key = u.split("#")[0].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            if not robots.can_fetch(ua, u):
                continue
            try:
                r = client.get(u)
            except httpx.HTTPError:
                continue
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                continue
            title, text, mailtos = clean_text(r.text)
            emails += mailtos + EMAIL_RE.findall(text)
            pages.append({"url": str(r.url), "title": title, "text": text})
            if len(pages) == 1:
                soup = BeautifulSoup(r.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    link = urljoin(str(r.url), a["href"])
                    if domain_of(link) == domain and urlparse(link).scheme in ("http", "https"):
                        if USEFUL.search(link) or USEFUL.search(a.get_text(" ", strip=True)):
                            queue.append(link)
    if not pages:
        raise RuntimeError("could not fetch any page (blocked, offline, or disallowed by robots.txt)")
    combined = "\n\n".join(f"[{p['title'] or p['url']}] {p['text']}" for p in pages)[:MAX_TEXT]
    return {"pages": [p["url"] for p in pages], "text": combined, "email": pick_email(emails, domain)}
