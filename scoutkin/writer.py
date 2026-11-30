"""Write cold emails and follow-ups from your template, with a site-specific line."""
from __future__ import annotations

from .banlist import BanList
from .template import Template, fill

STYLE = """Writing rules (strict):
- Sound like the sender, a real person, typing a considered note. Plain words, short sentences.
- Be specific: reference the concrete detail you are given. No generic praise, no flattery.
- No exclamation marks. No em dashes or en dashes. No emojis. No buzzwords.
- Never claim things you were not told. Never invent numbers, clients or results.
- Each slot is 1-2 sentences unless its name or hint says otherwise. Do not repeat the template's other text.
- A slot must read naturally in its exact place in the template: match the grammar of the words around it
  (e.g. after "focus on" write a lowercase noun phrase with no full stop).
- Never use any phrase from the banned list."""


def base_values(cfg: dict, p: dict) -> dict:
    b = cfg["business"]
    city = ""
    if p.get("address"):
        city = p["address"].split()[-1]
    first = (p.get("contact_name") or "").split(" ")[0]
    return {
        "first_name": first or fill(cfg["email"]["fallback_name"], {"business_name": p["name"]}),
        "business_name": p["name"],
        "business_possessive": p["name"] + ("'" if p["name"].rstrip().lower().endswith("s") else "'s"),
        "website": p.get("website") or "",
        "city": city,
        "category": p.get("category") or "",
        "sender_name": b["sender_name"],
        "sender_first_name": (b["sender_name"] or "").split(" ")[0],
        "sender_title": b["sender_title"],
        "sender_company": b["sender_company"],
        "booking_link": b["booking_link"],
        "physical_address": b["physical_address"],
        "availability": b["availability"],
    }


def add_footer(cfg: dict, body: str, values: dict) -> str:
    if not cfg["email"].get("require_footer"):
        return body
    footer = fill(cfg["email"]["footer"], values).strip()
    if footer and footer.splitlines()[-1] not in body:
        body = body.rstrip() + "\n\n--\n" + footer
    return body


def _fake_slots(slots: list[str], p: dict) -> dict:
    out = {}
    for s in slots:
        if s == "personal_line":
            ev = (p.get("hook_evidence") or "").rstrip(".")
            out[s] = f'Saw this on your site: "{ev}." That stuck with me.' if ev else f"Had a look at {p['name']}'s site."
        else:
            out[s] = f"Short note about {s.replace('_', ' ')} for {p['name']}."
    return out


def write_cold(cfg: dict, llm, banlist: BanList, tpl: Template, p: dict, kind: str = "cold",
               extra_context: str = "") -> tuple[str, str, list[str]]:
    """Returns (subject, body, problems). problems is non-empty if the ban list still hits after retries."""
    values = base_values(cfg, p)
    slots = tpl.ai_slots()
    b = cfg["business"]
    hints = cfg["email"].get("slot_hints") or {}
    hint_text = "\n".join(f'- "{k}": {v}' for k, v in hints.items() if k in slots)
    feedback = ""
    subject = body = ""
    hits: list[str] = []
    for _ in range(max(1, cfg["email"]["max_rewrite_attempts"])):
        gen: dict = {}
        if slots:
            prompt = f"""You fill in the blanks of an email template written by the sender. Return JSON with exactly these keys: {slots}.
Slot meanings: "personal_line" = one or two sentences about the specific detail below, connecting it naturally to why you're writing. Other slots: follow the slot's name as the instruction.
{("Slot instructions from the sender:" + chr(10) + hint_text) if hint_text else ""}

SENDER: {b['sender_name']}, {b['sender_title']} at {b['sender_company']}
WHAT THEY SELL: {b['what_i_sell']}
PROOF POINTS (only use if relevant, never exaggerate): {b['proof_points'] or '(none)'}

PROSPECT: {p['name']} ({p.get('website') or ''})
WHAT THEY DO: {p.get('summary') or ''}
SPECIFIC DETAIL FROM THEIR SITE: {p.get('hook') or ''}
EXACT QUOTE FROM THEIR SITE: "{p.get('hook_evidence') or ''}"
FROM THEIR WEBSITE (excerpt, use it to understand what they do and who they might hire):
{(p.get('site_text') or '')[:3000]}
{extra_context}

TEMPLATE (for context, do not rewrite it):
Subject: {tpl.subject}
{tpl.body}

{STYLE}
BANNED PHRASES: {'; '.join(label for label, _ in banlist.rules)}
{feedback}"""
            gen = llm.json("You write short, human, specific cold emails.", prompt, fake=lambda: _fake_slots(slots, p))
        vals = {**values, **{k: v for k, v in gen.items() if k in slots}}
        subject, body = tpl.render(vals)
        body = add_footer(cfg, body, values)
        hits = banlist.find(subject + "\n" + body)
        if not hits:
            return subject.strip(), body.strip(), []
        fixed_hits = banlist.find(tpl.fixed_text())
        if fixed_hits:  # the user's own template text is the problem; rewriting slots won't fix it
            return subject.strip(), body.strip(), [f"your template contains banned phrase(s): {', '.join(fixed_hits)}"]
        feedback = f"Your last attempt used banned phrases: {', '.join(hits)}. Rewrite without them."
    return subject.strip(), body.strip(), hits
