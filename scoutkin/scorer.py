"""Score a prospect's relevancy to what you sell, and pull one specific, verifiable detail."""
from __future__ import annotations

import re

from .presend import evidence_on_site, squash

SYSTEM = """You qualify local businesses as sales prospects for a small vendor.
You read the text scraped from the business's website and judge how relevant the vendor's offer is.
Be skeptical and concrete. Never invent facts that are not in the website text.

Return JSON with these keys:
  score: integer 0-100. 80+ = clear fit and an obvious need; 60-79 = plausible fit; below 60 = weak or no fit.
  fit_reasons: list of short strings, each tied to something on the site.
  concerns: list of short strings (reasons it may not fit, or disqualifiers hit).
  business_summary: one plain sentence describing what the business does.
  hook: one specific, non-generic observation about THIS business that a person would only know from
        reading their site (a named product, a service, a recent change, how they book, their story).
        Not flattery. Not "your website looks great".
  hook_evidence: an EXACT short quote (8-25 words) copied verbatim from the website text that supports the hook.
  contact_name: first name of the owner/manager if the site clearly names one, else "".
  contact_role: their role if stated, else ""."""


def build_prompt(cfg: dict, p: dict) -> str:
    b = cfg["business"]
    return f"""WHAT THE VENDOR SELLS:
{b['what_i_sell']}

IDEAL CUSTOMER:
{b['ideal_customer'] or '(not specified)'}

DISQUALIFIERS:
{b['disqualifiers'] or '(none)'}

PROSPECT: {p['name']}  |  {p.get('website') or ''}  |  category: {p.get('category') or 'unknown'}

WEBSITE TEXT:
{(p.get('site_text') or '')[:12000]}"""


def _fake(cfg: dict, p: dict) -> dict:
    text = p.get("site_text") or ""
    want = set(squash(cfg["business"]["what_i_sell"] + " " + cfg["business"]["ideal_customer"]).split())
    want = {w for w in want if len(w) > 4}
    have = set(squash(text).split())
    overlap = len(want & have)
    score = max(5, min(95, 35 + overlap * 9))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?|])\s+", text) if 8 <= len(s.split()) <= 30]
    ev = " ".join(sentences[1].split()[:18]) if len(sentences) > 1 else (sentences[0] if sentences else "")
    return {
        "score": score,
        "fit_reasons": [f"site mentions {w}" for w in sorted(want & have)[:4]],
        "concerns": [] if score >= 60 else ["little overlap with the offer"],
        "business_summary": f"{p['name']} is a local {p.get('category') or 'business'}.",
        "hook": f"Your site says: {ev[:90]}" if ev else "",
        "hook_evidence": ev,
        "contact_name": "",
        "contact_role": "",
    }


def score_prospect(cfg: dict, llm, p: dict) -> dict:
    prompt = build_prompt(cfg, p)
    result = llm.json(SYSTEM, prompt, fake=lambda: _fake(cfg, p))
    # verify the evidence really is on the site; ask once more if not
    if not evidence_on_site(result.get("hook_evidence", ""), p.get("site_text") or ""):
        retry = llm.json(
            SYSTEM,
            prompt + "\n\nYour previous hook_evidence was not found verbatim in the website text. "
                     "Pick a hook whose hook_evidence is copied EXACTLY from the text above.",
            fake=lambda: _fake(cfg, p),
        )
        if evidence_on_site(retry.get("hook_evidence", ""), p.get("site_text") or ""):
            result = retry
        else:
            result["hook"], result["hook_evidence"] = "", ""
            result.setdefault("concerns", []).append("no verifiable specific detail found on site")
    try:
        result["score"] = max(0, min(100, int(result.get("score", 0))))
    except (TypeError, ValueError):
        result["score"] = 0
    return result
