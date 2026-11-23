/**
 * Keep Anthropic's prompt cache on the conversation, not on the right-now line.
 *
 * pi puts the conversation's cache marker (cache_control) on the last block of the last user
 * message. The right-now line is appended there on every call and never saved, so the marker
 * landed on a block that changes each call: the history behind it was written to the cache again
 * every call and never read back (sessions 11-12: lead-b on Sonnet wrote 3.1M cache tokens, $8.32).
 * This moves the marker to the block before the right-now line: the history is cached, and only
 * the line itself is new each call. Payloads without the marker (other providers) pass unchanged.
 */

export const RIGHT_NOW_PREFIX = "[right now:";

type Block = { type?: string; text?: string; cache_control?: unknown; [k: string]: unknown };
type Msg = { role?: string; content?: string | Block[] };

const MARKABLE = new Set(["text", "image", "tool_result", "tool_use", "document"]);

export function moveCacheMarker(payload: unknown): unknown {
  const p = payload as { messages?: Msg[] } | null;
  const msgs = p?.messages;
  if (!Array.isArray(msgs) || !msgs.length) return payload;
  const last = msgs[msgs.length - 1];
  if (!Array.isArray(last.content)) return payload;
  const i = last.content.findIndex((b) => typeof b.text === "string" && b.text.startsWith(RIGHT_NOW_PREFIX));
  if (i < 0 || !last.content[i].cache_control) return payload;
  const marker = last.content[i].cache_control;
  delete last.content[i].cache_control;
  // the nearest markable block before the right-now line: earlier in this message, then earlier messages
  for (let m = msgs.length - 1; m >= 0; m--) {
    const c = msgs[m].content;
    if (!Array.isArray(c)) continue;
    for (let b = (m === msgs.length - 1 ? i : c.length) - 1; b >= 0; b--) {
      if (MARKABLE.has(String(c[b].type))) {
        c[b].cache_control = marker;
        return payload;
      }
    }
  }
  return payload;
}
