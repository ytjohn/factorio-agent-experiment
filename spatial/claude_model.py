"""Claude through the Anthropic SDK, shaped like the OpenAI-style responses run.py reads (choices[0].message, usage).

Key: ANTHROPIC_API_KEY (doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY -- ...).
Thinking is adaptive (always on for Opus 5.5 and Sonnet 5.5); --effort maps to output_config.effort. The thinking
is returned as a summary (display "summarized") so transcripts and replays show it.

No refusal fallbacks on purpose: a fallback would answer with a different model, and this is a measurement of one
model. A refusal is recorded as finish_reason "refusal".
"""

from __future__ import annotations

import anthropic


class ClaudeModel:
    def __init__(self, name: str, effort: str | None, max_tokens: int):
        self.name, self.effort, self.max_tokens = name, effort, max_tokens
        self.client = anthropic.Anthropic(max_retries=4)

    def chat(self, messages: list, tools: list | None = None) -> dict:
        if tools:
            raise NotImplementedError("loop mode with Claude: tool translation not written yet")
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        msgs = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")]
        kw = {"model": self.name, "max_tokens": self.max_tokens, "messages": msgs,
              "thinking": {"type": "adaptive", "display": "summarized"}}
        if system:
            kw["system"] = system
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        with self.client.messages.stream(**kw) as stream:
            msg = stream.get_final_message()
        text = "".join(b.text for b in msg.content if b.type == "text")
        thinking = "\n".join(b.thinking for b in msg.content if b.type == "thinking" and b.thinking)
        finish = {"end_turn": "stop", "max_tokens": "length"}.get(msg.stop_reason, msg.stop_reason)
        u = msg.usage
        return {"choices": [{"message": {"content": text, "reasoning": thinking}, "finish_reason": finish}],
                "usage": {"prompt_tokens": u.input_tokens + (u.cache_read_input_tokens or 0)
                          + (u.cache_creation_input_tokens or 0),
                          "completion_tokens": u.output_tokens},
                "message_id": msg.id}
