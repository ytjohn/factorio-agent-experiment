"""Claude through the Anthropic SDK, shaped like the OpenAI-style responses run.py reads (choices[0].message, usage).

Key: ANTHROPIC_API_KEY (doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY -- ...).
Thinking is adaptive (always on for Opus 5.5 and Sonnet 5.5); --effort maps to output_config.effort. The thinking
is returned as a summary (display "summarized") so transcripts and replays show it.

No refusal fallbacks on purpose: a fallback would answer with a different model, and this is a measurement of one
model. A refusal is recorded as finish_reason "refusal".
"""

from __future__ import annotations

import json

import anthropic


class ClaudeModel:
    def __init__(self, name: str, effort: str | None, max_tokens: int):
        self.name, self.effort, self.max_tokens = name, effort, max_tokens
        self.client = anthropic.Anthropic(max_retries=4)
        self._turns: dict = {}     # first tool_use id -> the assistant's content blocks, thinking included

    def _messages(self, messages: list) -> list:
        """OpenAI-style messages (assistant tool_calls, role "tool" replies) as Anthropic turns: tool replies and
        the user message after them become one user turn; an assistant turn with tool calls goes back as it came,
        thinking and all, so the model keeps its reasoning across the tool loop."""
        out: list = []

        def add(role: str, blocks: list) -> None:
            if out and out[-1]["role"] == role:
                out[-1]["content"] += blocks
            else:
                out.append({"role": role, "content": blocks})

        for m in messages:
            if m["role"] == "system":
                continue
            if m["role"] == "tool":
                add("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"],
                              "content": m.get("content") or "(nothing)"}])
            elif m["role"] == "assistant" and m.get("tool_calls"):
                raw = self._turns.get(m["tool_calls"][0].get("id"))
                if raw is None:
                    raw = ([{"type": "text", "text": m["content"]}] if m.get("content") else []) + [
                        {"type": "tool_use", "id": c["id"], "name": c["function"]["name"],
                         "input": _loads(c["function"].get("arguments"))} for c in m["tool_calls"]]
                add("assistant", list(raw))
            else:
                text = m.get("content") or ""
                if text:
                    add(m["role"], [{"type": "text", "text": text}])
        if out and out[-1]["content"]:        # cache everything up to here for the next turn
            last = dict(out[-1]["content"][-1])
            last["cache_control"] = {"type": "ephemeral"}
            out[-1] = {"role": out[-1]["role"], "content": out[-1]["content"][:-1] + [last]}
        return out

    def chat(self, messages: list, tools: list | None = None) -> dict:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        if tools:
            msgs = self._messages(messages)
        else:
            msgs = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")]
        kw = {"model": self.name, "max_tokens": self.max_tokens, "messages": msgs,
              "thinking": {"type": "adaptive", "display": "summarized"}}
        if system:
            kw["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if tools else system
        if tools:
            kw["tools"] = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                            "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}}
                           for t in tools]
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        with self.client.messages.stream(**kw) as stream:
            msg = stream.get_final_message()
        text = "".join(b.text for b in msg.content if b.type == "text")
        thinking = "\n".join(b.thinking for b in msg.content if b.type == "thinking" and b.thinking)
        finish = {"end_turn": "stop", "max_tokens": "length", "tool_use": "tool_calls"}.get(msg.stop_reason,
                                                                                            msg.stop_reason)
        uses = [b for b in msg.content if b.type == "tool_use"]
        message = {"content": text, "reasoning": thinking}
        if uses:
            message["tool_calls"] = [{"id": b.id, "type": "function",
                                      "function": {"name": b.name, "arguments": json.dumps(b.input)}} for b in uses]
            self._turns[uses[0].id] = [b.model_dump(exclude_none=True) for b in msg.content]
        u = msg.usage
        return {"choices": [{"message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": u.input_tokens + (u.cache_read_input_tokens or 0)
                          + (u.cache_creation_input_tokens or 0),
                          "completion_tokens": u.output_tokens},
                "message_id": msg.id}


def _loads(x) -> dict:
    try:
        v = json.loads(x or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return v if isinstance(v, dict) else {}

