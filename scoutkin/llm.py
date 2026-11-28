"""Thin wrapper around the OpenAI Chat Completions API that always returns JSON.

provider "openai": real calls (works with any OpenAI-compatible base_url too).
provider "fake":   deterministic offline responses, for demos and tests. Each caller
                   passes a `fake` function that builds a plausible answer locally.
"""
from __future__ import annotations

import json
import time
from typing import Callable


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, cfg: dict):
        oc = cfg["openai"]
        self.provider = oc.get("provider", "openai")
        self.model = oc.get("model", "gpt-5-mini")
        self.client = None
        self.calls = 0
        if self.provider == "openai":
            key = cfg["_secrets"]["openai_api_key"]
            if not key:
                raise LLMError("OPENAI_API_KEY is not set. Export it, or set openai.provider: fake for a dry demo.")
            from openai import OpenAI

            kwargs = {"api_key": key}
            if oc.get("base_url"):
                kwargs["base_url"] = oc["base_url"]
            self.client = OpenAI(**kwargs)

    def json(self, system: str, user: str, fake: Callable[[], dict] | None = None, retries: int = 2) -> dict:
        self.calls += 1
        if self.provider == "fake":
            if fake is None:
                raise LLMError("no fake response available for this call")
            return fake()
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system + "\n\nRespond with a single JSON object only."},
                        {"role": "user", "content": user},
                    ],
                )
                text = resp.choices[0].message.content or "{}"
                return json.loads(text)
            except json.JSONDecodeError as e:
                last = e
            except Exception as e:  # network / rate limit
                last = e
                time.sleep(2 * (attempt + 1))
        raise LLMError(f"LLM call failed: {last}")
