import { describe, expect, it } from "vitest";
import { salvage, summaryPrompt } from "../extension/compaction";

describe("salvage", () => {
  it("cuts a summary at the point it starts looping", () => {
    const good = ["## Goal and commitment", "Get green packs to the labs at 10/min.", "## Built and verified",
      "- Loader at (73.5,-99.5) facing north, traced to the lab belt."];
    const loop = Array.from({ length: 40 }, (_, i) => `- Refuelled furnace at (${i % 3},-62) with 5 coal.`);
    const s = salvage([...good, ...loop].join("\n"));
    expect(s.text).toContain("Loader at (73.5,-99.5)");
    expect(s.text.match(/Refuelled furnace at \(0,-62\)/g)?.length).toBe(1);
    expect(s.repeatedShare).toBeGreaterThan(0.5);
  });

  it("drops the last line, which the cap cut mid-way", () => {
    expect(salvage("## Goal\nfirst line here, complete\nsecond line cut mi").text).not.toContain("cut mi");
  });

  it("keeps short repeated markers like headings and blank lines", () => {
    const s = salvage("## Done\n\n- a line that is long enough\n\n## Done\n\n- another line long enough\nlast");
    expect(s.text.split("## Done").length).toBe(3);
  });
});

describe("summaryPrompt", () => {
  it("folds in the previous summary only when there is one", () => {
    expect(summaryPrompt("convo")).not.toContain("previous-summary");
    expect(summaryPrompt("convo", "old")).toContain("<previous-summary>\nold\n</previous-summary>");
  });
});
