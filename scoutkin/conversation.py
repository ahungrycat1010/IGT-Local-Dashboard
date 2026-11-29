"""Understand replies and move the conversation toward a meeting."""
from __future__ import annotations

import re

from .banlist import BanList

INTENTS = {
    "wants_meeting": "they want to meet or talk; no time agreed yet",
    "proposes_time": "they suggested a specific day/time",
    "meeting_confirmed": "they accepted a specific time you offered, or booked",
    "interested": "positive, wants to know more, but hasn't asked to meet",
    "question": "asked a question (price, how it works, etc.)",
    "objection": "pushback (too expensive, already have someone, skeptical)",
    "not_now": "maybe later / bad timing",
    "referral": "pointed you to someone else",
    "not_interested": "clear no",
    "unsubscribe": "asked not to be contacted",
    "out_of_office": "automatic out-of-office",
    "bounce": "delivery failure",
    "other": "anything else",
}
NO_REPLY = {"not_interested", "unsubscribe", "out_of_office", "bounce"}

CLASSIFY_SYSTEM = "You read replies to cold emails and work out what the person actually meant. Be literal and careful; " \
                  "a polite 'no thanks' is not_interested, 'stop emailing me' is unsubscribe."


def _fake_classify(text: str, sender: str) -> dict:
    t = text.lower()
    rules = [
        ("bounce", r"undeliverable|delivery (status|failure)|mailer-daemon|address not found"),
        ("out_of_office", r"out of (the )?office|on vacation|away until|auto.?reply"),
        ("unsubscribe", r"unsubscribe|stop emailing|remove me|do not contact|don't contact"),
        ("not_interested", r"no thanks|not interested|no thank you|we're good|we are good|pass\b"),
        ("meeting_confirmed", r"(that|this) works|see you (then|on)|booked|confirmed"),
        ("proposes_time", r"(monday|tuesday|wednesday|thursday|friday)\b.*\b(\d{1,2}(:\d\d)?\s*(am|pm)?)"),
        ("wants_meeting", r"call|chat|meet|talk|hop on"),
        ("referral", r"talk to|reach out to|contact (my|our)|cc'?d"),
        ("not_now", r"not right now|maybe later|next (month|quarter|year)|busy season"),
        ("question", r"\?"),
        ("objection", r"too expensive|already (have|use|work)|budget"),
        ("interested", r"interested|sounds good|tell me more|curious"),
    ]
    intent = next((name for name, rx in rules if re.search(rx, t)), "other")
    m = re.search(r"(monday|tuesday|wednesday|thursday|friday)[^.\n]*", t)
    return {"intent": intent, "meaning": f"(offline guess) reads as {intent.replace('_', ' ')}",
            "confidence": 0.5, "proposed_time": m.group(0) if m and intent in ("proposes_time", "meeting_confirmed") else "",
            "referral_email": "", "questions": [], "sentiment": "neutral"}


def classify(llm, text: str, sender: str, thread_summary: str) -> dict:
    labels = "\n".join(f"- {k}: {v}" for k, v in INTENTS.items())
    prompt = f"""CONVERSATION SO FAR:
{thread_summary}

NEW REPLY FROM {sender}:
\"\"\"{text[:4000]}\"\"\"

Classify the new reply. Return JSON:
  intent: one of [{', '.join(INTENTS)}]
{labels}
  meaning: one plain-English sentence on what they meant and what they want from us.
  confidence: 0-1
  proposed_time: the day/time they suggested or accepted, as written ("" if none)
  referral_email: email of the person they referred us to ("" if none)
  questions: list of the questions they asked that need an answer
  sentiment: positive | neutral | negative"""
    r = llm.json(CLASSIFY_SYSTEM, prompt, fake=lambda: _fake_classify(text, sender))
    if r.get("intent") not in INTENTS:
        r["intent"] = "other"
    return r


def thread_text(thread: list[dict], limit: int = 6) -> str:
    parts = []
    for m in thread[-limit:]:
        who = "US" if m["direction"] == "out" else "THEM"
        parts.append(f"[{who}] Subject: {m.get('subject') or ''}\n{(m.get('body') or '')[:1500]}")
    return "\n\n".join(parts) or "(none)"


def _fake_reply(cfg: dict, intent: str, first: str, info: dict) -> dict:
    b = cfg["business"]
    link = f" or grab a slot here: {b['booking_link']}" if b.get("booking_link") else ""
    bodies = {
        "meeting_confirmed": f"Hi {first},\n\nGreat, {info.get('proposed_time') or 'that time'} is locked in. I'll send a calendar invite shortly.\n\n{b['sender_name']}",
        "proposes_time": f"Hi {first},\n\n{info.get('proposed_time') or 'That'} works for me. I'll send an invite for {b['meeting_length_minutes']} minutes.\n\n{b['sender_name']}",
    }
    body = bodies.get(intent) or (f"Hi {first},\n\nThanks for getting back to me. Happy to walk you through it in a "
                                  f"{b['meeting_length_minutes']} minute call. Would {b['availability']} work{link}?\n\n{b['sender_name']}")
    return {"body": body, "meeting_time": info.get("proposed_time", "") if intent in ("proposes_time", "meeting_confirmed") else ""}


def draft_reply(cfg: dict, llm, banlist: BanList, prospect: dict, thread: list[dict], info: dict) -> dict:
    """Returns {"body", "meeting_time", "problems"}."""
    b = cfg["business"]
    from .template import fill
    first = (prospect.get("contact_name") or "").split(" ")[0] or fill(cfg["email"]["fallback_name"], {"business_name": prospect["name"]})
    goal = {
        "wants_meeting": "Offer two concrete time windows from the availability (or the booking link) for a short call.",
        "proposes_time": "Accept their proposed time if it falls in the availability; otherwise offer the closest alternative. Say an invite will follow.",
        "meeting_confirmed": "Confirm the time in one line and say an invite will follow. Nothing else.",
        "interested": "Answer briefly and suggest a short call with two time windows.",
        "question": "Answer their questions honestly using only the facts given. If you don't know (e.g. exact pricing), say it depends and offer a short call to work it out.",
        "objection": "Acknowledge the objection plainly, give one honest, relevant point, and offer a low-pressure short call. Don't argue.",
        "not_now": "Thank them, ask if it's okay to check back in a couple of months. No pitch.",
        "referral": "Thank them and say you'll reach out to the person they mentioned.",
        "other": "Reply helpfully and briefly, steering toward a short call if appropriate.",
    }.get(info["intent"], "Reply briefly.")
    prompt = f"""You are replying on behalf of {b['sender_name']} ({b['sender_title']}, {b['sender_company']}).
WHAT WE SELL: {b['what_i_sell']}
PROOF POINTS: {b['proof_points'] or '(none)'}
AVAILABILITY ({b['timezone']}): {b['availability']}
BOOKING LINK: {b['booking_link'] or '(none)'}
MEETING LENGTH: {b['meeting_length_minutes']} minutes

PROSPECT: {prospect['name']}, contact first name: {first}
THEIR SITE IN ONE LINE: {prospect.get('summary') or ''}

CONVERSATION:
{thread_text(thread)}

WHAT THEY MEANT: {info.get('meaning')}
INTENT: {info['intent']}  PROPOSED TIME: {info.get('proposed_time') or '-'}
YOUR GOAL: {goal}

Write the reply body only (no subject), starting "Hi {first}," and signed "{b['sender_name']}". Under 90 words.
Plain, warm, direct, like a person typing quickly. No exclamation marks, no em dashes, no buzzwords.
Never invent prices, features, clients or results that weren't given.
BANNED PHRASES: {'; '.join(label for label, _ in banlist.rules)}

Return JSON: {{"body": "...", "meeting_time": "agreed time if one is now agreed, else empty"}}"""
    out: dict = {}
    for _ in range(cfg["email"]["max_rewrite_attempts"]):
        out = llm.json("You write short, human email replies that move toward a meeting.", prompt,
                       fake=lambda: _fake_reply(cfg, info["intent"], first, info))
        hits = banlist.find(out.get("body", ""))
        if not hits:
            out["problems"] = []
            return out
        prompt += f"\n\nYour last draft used banned phrases: {', '.join(hits)}. Rewrite without them."
    out["problems"] = banlist.find(out.get("body", ""))
    return out

