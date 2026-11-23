/**
 * Don't send a lead's old reasoning back to the model.
 *
 * pi keeps every assistant thinking block in the session and, for GLM (openai-completions with
 * preserve_thinking), sends all of them back on every call. In session 16 thinking was ~68% of a
 * lead's context (568k of 830k characters; context reached ~275k tokens in 30 minutes). Reasoning
 * from earlier wakes is stale: what it decided is already in the tool calls and their results.
 * So thinking is kept only for the current turn (the assistant messages after the latest user/event
 * message, where the model is mid-way through a tool loop) and dropped from everything before it.
 * The session file keeps it all; only what is sent changes. Not applied to Anthropic models, which
 * manage their own thinking blocks.
 */

type Block = { type?: string; [k: string]: unknown };
type Msg = { role?: string; content?: unknown; [k: string]: unknown };

export function dropOldThinking<T extends Msg>(messages: T[]): T[] {
  let lastUser = -1;
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === "user") { lastUser = i; break; }
  }
  if (lastUser <= 0) return messages;
  const out: T[] = [];
  messages.forEach((m, i) => {
    if (i < lastUser && m.role === "assistant" && Array.isArray(m.content)) {
      const kept = (m.content as Block[]).filter((b) => b.type !== "thinking");
      if (kept.length === (m.content as Block[]).length) { out.push(m); return; }
      if (!kept.length) return;                // a thinking-only message has nothing left to send
      out.push({ ...m, content: kept });
      return;
    }
    out.push(m);
  });
  return out;
}
