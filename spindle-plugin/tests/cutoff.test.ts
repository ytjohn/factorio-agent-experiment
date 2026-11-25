import { describe, expect, it } from "vitest";
import { CutoffWatch, cutOffWithoutTools, MAX_NUDGES } from "../extension/cutoff";

const cut = { role: "assistant", stopReason: "length", content: [{ type: "thinking" }] };
const acted = { role: "assistant", stopReason: "toolUse", content: [{ type: "toolCall" }] };

describe("cut-off turns", () => {
  it("recognises a turn stopped by the cap with no tool call", () => {
    expect(cutOffWithoutTools(cut)).toBe(true);
    expect(cutOffWithoutTools({ ...cut, content: [{ type: "toolCall" }] })).toBe(false);
    expect(cutOffWithoutTools(acted)).toBe(false);
  });
  it("nudges once per cut-off, at most MAX_NUDGES in a row, and resets after a tool call", () => {
    const w = new CutoffWatch();
    for (let i = 0; i < MAX_NUDGES; i++) { w.turn(cut); expect(w.settle()).toBe(true); }
    w.turn(cut);
    expect(w.settle()).toBe(false);          // still cutting off: stop nudging
    w.turn(acted);
    w.turn(cut);
    expect(w.settle()).toBe(true);           // acted in between: nudge again
    expect(w.settle()).toBe(false);          // nothing new since
  });
});
