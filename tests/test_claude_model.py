"""The Claude client's translation of OpenAI-style tool loops (no API calls)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spatial"))
from claude_model import ClaudeModel  # noqa: E402


def bare():
    c = ClaudeModel.__new__(ClaudeModel)
    c._turns = {}
    return c


def test_tool_replies_and_the_next_view_make_one_user_turn():
    calls = [{"id": "t1", "function": {"name": "look", "arguments": "{}"}},
             {"id": "t2", "function": {"name": "walk", "arguments": '{"body": "agent_1"}'}}]
    out = bare()._messages([
        {"role": "system", "content": "rules"}, {"role": "user", "content": "goal"},
        {"role": "assistant", "content": "", "tool_calls": calls},
        {"role": "tool", "tool_call_id": "t1", "content": "view"},
        {"role": "tool", "tool_call_id": "t2", "content": ""},
        {"role": "user", "content": "Events: done"}])
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert [b["type"] for b in out[1]["content"]] == ["tool_use", "tool_use"]
    assert out[1]["content"][1]["input"] == {"body": "agent_1"}
    last = out[2]["content"]
    assert [b["type"] for b in last] == ["tool_result", "tool_result", "text"]
    assert last[1]["content"] and last[-1]["cache_control"] == {"type": "ephemeral"}


def test_an_assistant_turn_goes_back_with_its_thinking():
    c = bare()
    raw = [{"type": "thinking", "thinking": "plan", "signature": "sig"},
           {"type": "tool_use", "id": "t1", "name": "look", "input": {}}]
    c._turns["t1"] = raw
    out = c._messages([{"role": "user", "content": "goal"},
                       {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "function": {"name": "look"}}]},
                       {"role": "tool", "tool_call_id": "t1", "content": "view"}])
    assert out[1]["content"] == raw
