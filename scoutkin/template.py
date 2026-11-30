"""Email templates.

File format:
    Subject: <subject line, may use {{placeholders}}>
    <blank line>
    <body with {{placeholders}}>

Known placeholders are filled from data (first_name, business_name, sender_name, ...).
{{personal_line}} is written by the agent from something specific on the prospect's site.
Any other {{placeholder}} is also written by the agent, using its name as the instruction,
e.g. {{one_sentence_on_how_we_help_bakeries}}.
"""
from __future__ import annotations

import re
from pathlib import Path

PH = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
DATA_FIELDS = {
    "first_name", "business_name", "business_possessive", "website", "city", "category",
    "sender_name", "sender_first_name", "sender_title", "sender_company", "booking_link",
    "physical_address", "availability",
}


class Template:
    def __init__(self, subject: str, body: str):
        self.subject = subject.strip()
        self.body = body.strip("\n")

    @classmethod
    def parse(cls, text: str) -> "Template":
        lines = text.replace("\r\n", "\n").split("\n")
        if not lines or not lines[0].lower().startswith("subject:"):
            raise ValueError("template must start with a 'Subject:' line")
        subject = lines[0].split(":", 1)[1]
        return cls(subject, "\n".join(lines[1:]))

    @classmethod
    def load(cls, path: str | Path) -> "Template":
        return cls.parse(Path(path).read_text(encoding="utf-8"))

    def placeholders(self) -> list[str]:
        out: list[str] = []
        for name in PH.findall(self.subject + "\n" + self.body):
            if name not in out:
                out.append(name)
        return out

    def ai_slots(self) -> list[str]:
        return [p for p in self.placeholders() if p not in DATA_FIELDS]

    def fixed_text(self) -> str:
        """The parts you wrote yourself (used to check your template against the ban list)."""
        return PH.sub(" ", self.subject + "\n" + self.body)

    def render(self, values: dict) -> tuple[str, str]:
        def sub(m):
            v = values.get(m.group(1))
            return str(v).strip() if v not in (None, "") else m.group(0)

        return PH.sub(sub, self.subject), PH.sub(sub, self.body)


def fill(text: str, values: dict) -> str:
    return PH.sub(lambda m: str(values.get(m.group(1), "")).strip(), text)


def unfilled(text: str) -> list[str]:
    found = PH.findall(text)
    found += re.findall(r"\[(?:insert|your|name|company|first name)[^\]]*\]", text, re.I)
    return found
