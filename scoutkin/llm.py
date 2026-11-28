"""Thin wrapper around the Claude API (Anthropic SDK) that always returns JSON.

provider "claude": real calls to Claude.
provider "fake":   deterministic offline responses, for demos and tests. Each caller
                   passes a `fake` function that builds a plausible answer locally.
"""
from __future__ import annotations

import json
import re
from typing import Callable


class LLMError(RuntimeError):
    pass


def extract_json(text: str) -> dict:
    """Parse the first JSON object in the reply (tolerates ```json fences or a stray sentence)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise json.JSONDecodeError("no JSON object found", text, 0)
    return json.loads(text[start:end + 1])


class LLM:
    def __init__(self, cfg: dict):
        cc = cfg["claude"]
        self.provider = cc.get("provider", "claude")
        self.model = cc.get("model", "claude-opus-5-5")
        self.effort = cc.get("effort", "medium")
        self.fallbacks = cc.get("fallbacks", True)
        self.client = None
        self.calls = 0
        if self.provider == "claude":
            import anthropic

            # Credentials resolve from ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or an `ant auth login` profile.
            self.client = anthropic.Anthropic(max_retries=4)
        elif self.provider != "fake":
            raise LLMError(f"unknown claude.provider {self.provider!r} (use 'claude' or 'fake')")

    def json(self, system: str, user: str, fake: Callable[[], dict] | None = None, retries: int = 1) -> dict:
        self.calls += 1
        if self.provider == "fake":
            if fake is None:
                raise LLMError("no fake response available for this call")
            return fake()
        import anthropic

        messages = [{"role": "user", "content": user}]
        kwargs: dict = {
            "model": self.model,
            "max_tokens": 16000,
            "system": system + "\n\nRespond with a single JSON object only, no prose before or after it.",
            "output_config": {"effort": self.effort},
        }
        if self.fallbacks:
            # If Claude's safety classifiers decline a request, the API re-runs it on a fallback model.
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"
        last: Exception | None = None
        for _ in range(retries + 1):
            try:
                resp = self.client.beta.messages.create(messages=messages, **kwargs)
            except anthropic.AuthenticationError as e:
                raise LLMError("Claude rejected the credentials. Set ANTHROPIC_API_KEY (or run `ant auth login`).") from e
            except anthropic.BadRequestError as e:
                raise LLMError(f"Claude API rejected the request: {e.message}") from e
            except (anthropic.RateLimitError, anthropic.APIStatusError, anthropic.APIConnectionError) as e:
                last = e  # the SDK already retried with backoff
                continue
            if resp.stop_reason == "refusal":
                raise LLMError("Claude declined this request")
            text = "".join(b.text for b in resp.content if b.type == "text")
            try:
                return extract_json(text)
            except json.JSONDecodeError as e:
                last = e
                messages = [{"role": "user", "content": user + "\n\nYour last reply was not valid JSON. "
                             "Reply with only the JSON object."}]
        raise LLMError(f"Claude call failed: {last}")
