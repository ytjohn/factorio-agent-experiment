import { describe, expect, it } from "vitest";
import { dropOldThinking } from "../extension/thinking";

const th = (t: string) => ({ type: "thinking", thinking: t });
const call = (n: string) => ({ type: "toolCall", name: n, arguments: {} });

describe("dropOldThinking", () => {
  it("drops thinking before the latest user message and keeps it after", () => {
    const msgs = [
      { role: "user", content: "wake 1" },
      { role: "assistant", content: [th("old plan"), call("fac_goto")] },
      { role: "toolResult", content: [{ type: "text", text: "ok" }] },
      { role: "assistant", content: [th("only thinking")] },
      { role: "user", content: "wake 2" },
      { role: "assistant", content: [th("current"), call("fac_place")] },
      { role: "toolResult", content: [{ type: "text", text: "ok" }] },
    ];
    const out = dropOldThinking(msgs);
    expect(out.length).toBe(6);                                   // the thinking-only message is gone
    expect(out[1].content).toEqual([call("fac_goto")]);
    expect(out[4].content).toEqual([th("current"), call("fac_place")]);
    expect(msgs[1].content).toEqual([th("old plan"), call("fac_goto")]);   // input untouched
  });
  it("leaves a conversation with one user message alone", () => {
    const msgs = [{ role: "user", content: "go" }, { role: "assistant", content: [th("x"), call("a")] }];
    expect(dropOldThinking(msgs)).toBe(msgs);
  });
});
