import { describe, expect, it } from "vitest";
import type { GatewayEvent } from "../channel/channel";
import { renderBatch, renderWake } from "../extension/render";

const ev = (o: Partial<GatewayEvent> & { kind: string; class: "wake" | "ambient" }): GatewayEvent => ({ type: "event", ...o }) as GatewayEvent;

describe("renderBatch", () => {
  it("returns null for ambient-only batches and holds them for later", () => {
    const held: string[] = [];
    const out = renderBatch([ev({ class: "ambient", kind: "production", rates_per_min: { "iron-plate": 42 } })], "lead-a", held);
    expect(out).toBeNull();
    expect(held).toEqual(["production (10 min avg): iron-plate 42/min"]);
  });

  it("folds held ambient into the next wake as one background line", () => {
    const held = ["lead-b's gather on agent_4 done"];
    const out = renderBatch([ev({ class: "wake", kind: "job", job: { id: "j1", body: "agent_1", tool: "goto", state: "done", secs: 4, result: { distance: 5 } } })], "lead-a", held)!;
    expect(out.text).toBe('[factorio] job j1 goto on agent_1: done after 4s. {"distance":5}\n[background: lead-b\'s gather on agent_4 done]');
    expect(out.steer).toBe(false);
    expect(held).toEqual([]);
  });

  it("lists several wake events and steers when any asks to", () => {
    const out = renderBatch([
      ev({ class: "wake", kind: "research", technology: "logistics", unlocks: ["splitter"] }),
      ev({ class: "wake", kind: "message", steer: true, message: { from: "lead-b", to: "lead-a", text: "need coal" } }),
    ], "lead-a", [])!;
    expect(out.text).toBe("[factorio] \n- research complete: logistics (unlocks splitter).\n- message from lead-b: need coal");
    expect(out.steer).toBe(true);
  });
});

describe("renderWake", () => {
  it("says 'you' for the controller in lease moves", () => {
    expect(renderWake(ev({ class: "wake", kind: "lease", body: "agent_2", previous: "lead-b", holder: "lead-a", reason: "offer" }), "lead-a"))
      .toBe("lease: agent_2 moved from lead-b to you (offer).");
  });
  it("marks late events", () => {
    expect(renderWake(ev({ class: "wake", kind: "research", technology: "x", unlocks: [], late: true }), "a"))
      .toContain("(sent while you were disconnected)");
  });
});

it("session_ending asks for notes; reviewer checkpoint lists pending lessons", () => {
  const end = renderWake({ class: "wake", kind: "session_ending", minutes: 3 } as never, "lead-a");
  expect(end).toContain("fac_note kind=world");
  const cp = renderWake({ class: "wake", kind: "checkpoint", role: "reviewer", report: {},
    pending_lessons: [{ id: "p1", by: "lead-a", text: "belts must end in an inserter" }] } as never, "reviewer");
  expect(cp).toContain("p1 from lead-a: belts must end in an inserter");
  expect(cp).toContain("fac_curate_lessons");
});

it("checkpoint lists declared rebuilds first", () => {
  const cp = renderWake({ class: "wake", kind: "checkpoint", role: "reviewer", report: {
    rebuilds: [{ id: "r1", by: "lead-a", what: "rebuild the iron field", expect: "iron near 0", age_min: 12, eta_min: 30 }] },
  } as never, "reviewer");
  expect(cp.startsWith("checkpoint: time to review. Factory report: Declared rebuilds")).toBe(true);
  expect(cp).toContain("r1 by lead-a, 12 min of ~30: rebuild the iron field (expect: iron near 0)");
});
