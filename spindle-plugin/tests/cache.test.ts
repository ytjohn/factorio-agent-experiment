import { describe, expect, it } from "vitest";
import { moveCacheMarker } from "../extension/cache";

const cc = { type: "ephemeral" };

describe("moveCacheMarker", () => {
  it("moves the marker from the right-now line to the block before it", () => {
    const p = { messages: [
      { role: "user", content: [{ type: "text", text: "go" }] },
      { role: "assistant", content: [{ type: "tool_use", id: "t1", name: "x", input: {} }] },
      { role: "user", content: [{ type: "tool_result", tool_use_id: "t1", content: "ok" }, { type: "text", text: "[right now: 10:00.]", cache_control: cc }] },
    ] };
    moveCacheMarker(p);
    const last = p.messages[2].content as Record<string, unknown>[];
    expect(last[1].cache_control).toBeUndefined();
    expect(last[0].cache_control).toEqual(cc);
  });
  it("uses the previous message when the right-now line stands alone", () => {
    const p = { messages: [
      { role: "assistant", content: [{ type: "thinking", thinking: "…" }, { type: "text", text: "done" }] },
      { role: "user", content: [{ type: "text", text: "[right now: 10:00.]", cache_control: cc }] },
    ] };
    moveCacheMarker(p);
    expect((p.messages[0].content as Record<string, unknown>[])[1].cache_control).toEqual(cc);
    expect((p.messages[1].content as Record<string, unknown>[])[0].cache_control).toBeUndefined();
  });
  it("leaves payloads without the marker or the line alone", () => {
    const glm = { messages: [{ role: "user", content: "[right now: 10:00.]" }] };
    expect(moveCacheMarker(glm)).toEqual({ messages: [{ role: "user", content: "[right now: 10:00.]" }] });
    const plain = { messages: [{ role: "user", content: [{ type: "text", text: "hi", cache_control: cc }] }] };
    moveCacheMarker(plain);
    expect((plain.messages[0].content as Record<string, unknown>[])[0].cache_control).toEqual(cc);
  });
});
