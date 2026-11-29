"""Find local businesses.

Default source is OpenStreetMap (free, open data): Nominatim to turn your area name
into a bounding box, then Overpass to list businesses matching OSM tags such as
`shop=bakery` or `amenity=dentist` that list a website. CSV import is also supported.
"""
from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import urlparse

import httpx

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = "https://overpass-api.de/api/interpreter"


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def domain_of(url: str) -> str:
    host = urlparse(normalize_url(url)).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def user_agent(cfg: dict) -> str:
    contact = cfg["discovery"].get("user_agent_contact") or "https://github.com/scoutkin"
    return f"ScoutkinBot/0.1 (+{contact})"


def geocode_bbox(area: str, ua: str) -> tuple[float, float, float, float]:
    r = httpx.get(NOMINATIM, params={"q": area, "format": "json", "limit": 1},
                  headers={"User-Agent": ua}, timeout=30)
    r.raise_for_status()
    hits = r.json()
    if not hits:
        raise ValueError(f"could not geocode area: {area!r}")
    s, n, w, e = (float(x) for x in hits[0]["boundingbox"])
    return s, w, n, e


def overpass_query(tag: str, bbox: tuple, limit: int) -> str:
    k, _, v = tag.partition("=")
    sel = f'["{k}"="{v}"]' if v else f'["{k}"]'
    b = ",".join(str(x) for x in bbox)
    return (
        f"[out:json][timeout:60];("
        f'nwr{sel}["website"]({b});'
        f'nwr{sel}["contact:website"]({b});'
        f");out tags center {limit};"
    )


def areas(cfg: dict) -> list[str]:
    dc = cfg["discovery"]
    out = list(dc.get("areas") or [])
    if dc.get("area") and dc["area"] not in out:
        out.insert(0, dc["area"])
    return out


def _norm(s: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", " ", (s or "").lower())
    s = re.sub(r"\b(ltd|limited|plc|llp|inc|uk|group|the)\b", " ", s)
    return " ".join(s.split())


def is_excluded(cfg: dict, name: str, domain: str | None) -> str | None:
    """Returns the matching exclusion rule if this business must not be contacted."""
    dc = cfg["discovery"]
    n = _norm(name)
    for ex in dc.get("exclude_names") or []:
        e = _norm(ex)
        if e and (e == n or e in n or (len(n) >= 5 and n in e)):
            return ex
    d = (domain or "").lower()
    for ex in dc.get("exclude_domains") or []:
        ex = ex.lower().removeprefix("www.")
        if d and (d == ex or d.endswith("." + ex)):
            return ex
    return None


def discover_osm(cfg: dict, db, limit: int | None = None) -> int:
    dc = cfg["discovery"]
    area_list = areas(cfg)
    if not area_list or not dc.get("categories"):
        db.log("discover", "Discovery skipped: set discovery.areas and discovery.categories in config.yaml", level="warn")
        return 0
    ua = user_agent(cfg)
    limit = limit or dc["max_per_run"]
    idx = int(db.get("discover_area_idx", 0)) % len(area_list)
    db.set("discover_area_idx", idx + 1)
    area = area_list[idx]
    db.log("discover", f"Searching {area}")
    bbox = geocode_bbox(area, ua)
    added = 0
    for tag in dc["categories"]:
        if added >= limit:
            break
        r = httpx.post(OVERPASS, data={"data": overpass_query(tag, bbox, limit * 2)},
                       headers={"User-Agent": ua}, timeout=90)
        r.raise_for_status()
        for el in r.json().get("elements", []):
            t = el.get("tags", {})
            site = normalize_url(t.get("website") or t.get("contact:website") or "")
            if not site or not t.get("name"):
                continue
            if is_excluded(cfg, t["name"], domain_of(site)):
                continue
            addr = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street"), t.get("addr:city")] if x)
            pid = db.add_prospect(
                name=t["name"], website=site, domain=domain_of(site),
                email=(t.get("email") or t.get("contact:email") or None),
                phone=t.get("phone") or t.get("contact:phone"),
                address=addr or None, category=tag, source="osm",
            )
            if pid:
                added += 1
                db.log("discover", f"Found {t['name']} ({domain_of(site)})", pid)
            if added >= limit:
                break
    return added


def import_csv(path: str | Path, db) -> int:
    """CSV columns (header row): name, website, email (optional), phone, address, category, contact_name."""
    added = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if not row.get("name"):
                continue
            site = normalize_url(row.get("website", ""))
            pid = db.add_prospect(
                name=row["name"], website=site or None, domain=domain_of(site) or None,
                email=row.get("email") or None, phone=row.get("phone") or None,
                address=row.get("address") or None, category=row.get("category") or None,
                contact_name=row.get("contact_name") or None, source="csv",
            )
            if pid:
                added += 1
                db.log("discover", f"Imported {row['name']}", pid)
    return added
