from types import SimpleNamespace

import pytest

from scoutkin.llm import LLM, LLMError, extract_json


def test_extract_json_tolerates_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": {"b": 2}} done') == {"a": {"b": 2}}


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        stop, text = self.replies.pop(0)
        return SimpleNamespace(stop_reason=stop, content=[
            SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)])


def make(cfg, replies):
    cfg["claude"]["provider"] = "fake"
    llm = LLM(cfg)
    llm.provider = "claude"
    llm.client = SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(replies)))
    return llm


def test_claude_request_shape_and_json_retry(cfg):
    llm = make(cfg, [("end_turn", "not json"), ("end_turn", '{"score": 80}')])
    assert llm.json("sys", "user") == {"score": 80}
    kw = llm.client.beta.messages.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert "thinking" not in kw and "temperature" not in kw


def test_refusal_raises(cfg):
    llm = make(cfg, [("refusal", "")])
    with pytest.raises(LLMError):
        llm.json("sys", "user")
