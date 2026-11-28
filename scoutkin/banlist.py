"""Hard ban list for AI-sounding phrases."""
from __future__ import annotations

import re
from pathlib import Path

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


def normalize(text: str) -> str:
    return (text or "").translate(_QUOTES)


class BanList:
    def __init__(self, phrases: list[str], ban_em_dash: bool = True):
        self.rules: list[tuple[str, re.Pattern]] = []
        for raw in phrases:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("re:"):
                self.rules.append((line, re.compile(line[3:], re.I)))
            else:
                p = re.escape(normalize(line)).replace(r"\ ", r"\s+")
                self.rules.append((line, re.compile(rf"(?<![\w']){p}(?![\w'])", re.I)))
        if ban_em_dash:
            self.rules.append(("em dash (—)", re.compile("—|–| -- ")))

    @classmethod
    def load(cls, path: str | Path, ban_em_dash: bool = True) -> "BanList":
        p = Path(path)
        lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        return cls(lines, ban_em_dash)

    def find(self, text: str) -> list[str]:
        t = normalize(text)
        return [label for label, rx in self.rules if rx.search(t)]
