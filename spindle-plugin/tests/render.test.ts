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

import { renderRightNow } from "../extension/render";

describe("renderRightNow", () => {
  const base = {
    bodies: [{ body: "agent_1", job: "place_belt", min: 2 }, { body: "agent_7", idle_min: 6 }],
    pool: ["agent_8"],
    power: { boilers: 3, boilers_no_fuel: 3 },
    players: [{ name: "someone", x: 40, y: -60 }],
    critical_open: [{ id: "power_fuel", measured: "0/3 boilers fed automatically" }],
    science_per_min: { automation: 2.5 },
    my_plan: { next: "coal belt to the boilers", min_ago: 9 },
    others: { "lead-b": { next: "copper terminus", min_ago: 3 } },
  };
  it("renders one bracketed line with the clock, bodies, power and plans", () => {
    const now = new Date("2026-11-23T10:12:00");
    const end = now.getTime() / 1000 + 16 * 60;
    const out = renderRightNow(base, now, end, 30);
    expect(out.startsWith("[right now: 10:12, session minute 14 of 30 (16 left).")).toBe(true);
    expect(out).toContain("Power: OUT, 3/3 boilers without fuel.");
    const first = renderRightNow({ ...base, power: { boilers: 7, boilers_no_fuel: 7, first_build: true } }, now, end, 30);
    expect(first).toContain("Power: not on yet: the first steam block is being built (7 boilers placed");
    expect(first).not.toContain("OUT");
    expect(out).toContain("Critical open: power_fuel");
    expect(out).toContain("agent_7 IDLE 6m");
    expect(out).toContain("1 idle: give each a CHAIN of jobs");
    expect(out).toContain("Unassigned: agent_8");
    expect(out).toContain('lead-b is on: "copper terminus"');
    expect(out).toContain("someone near (40,-60)");
    expect(out.endsWith("]")).toBe(true);
    expect(out.includes("\n")).toBe(false);
  });
  it("works without a session clock or power and with no bodies", () => {
    const out = renderRightNow({ bodies: [], pool: [] }, new Date("2026-11-23T10:12:00"));
    expect(out).toBe("[right now: 10:12. You hold no bodies. Science/min: none.]");
  });
});

describe("idle and critical wakes", () => {
  const ev = (x: Record<string, unknown>) => ({ type: "event", class: "wake", tick: 1, t: 1, ...x }) as never;
  it("names an idle body of yours, or an unassigned one", () => {
    expect(renderWake(ev({ kind: "idle", body: "agent_7", minutes: 3, position: { x: 3.2, y: 5 }, pool: false }), "lead-a"))
      .toBe("your agent_7 has been idle 3 min at (3,5). Give it a job (or lend it with fac_lease_offer).");
    expect(renderWake(ev({ kind: "idle", body: "agent_8", minutes: 4, position: null, pool: true }), "lead-a"))
      .toContain("agent_8 is unassigned");
  });
  it("says which critical items opened and closed", () => {
    const out = renderWake(ev({ kind: "critical", opened: [{ id: "power_fuel", measured: "0/3", fix: "belt it" }], closed: ["furnace_fuel"] }), "lead-a");
    expect(out).toContain("CRITICAL now open: power_fuel (0/3). Fix: belt it");
    expect(out).toContain("critical now passing: furnace_fuel");
  });
});

import { renderAmbient } from "../extension/render";

describe("removal notes", () => {
  it("says who removed a working machine and why", () => {
    const ev = { type: "event", class: "ambient", kind: "removal", tick: 1, t: 1,
      removal: { by: "lead-a", entity: "stone-furnace", x: 36, y: -89, status: "working", note: null } } as never;
    expect(renderAmbient(ev)).toBe("lead-a removed a working stone-furnace at (36,-89) (no reason given)");
  });
});

describe("renderRightNow commitment", () => {
  it("shows an open commitment carried from last session", () => {
    const out = renderRightNow({ bodies: [], pool: [], my_commitment: { text: "chest + inserter into the pack maker", said_min_ago: 50, status: "open" } },
      new Date("2026-11-23T21:30:00"));
    expect(out).toContain("YOUR COMMITMENT from last session");
    expect(out).toContain("chest + inserter into the pack maker");
  });
  it("says nothing when there is none", () => {
    const out = renderRightNow({ bodies: [], pool: [] }, new Date("2026-11-23T21:30:00"));
    expect(out).not.toContain("COMMITMENT");
  });
});


describe("production areas", () => {
  it("puts each area's assessment ahead of the report, not inside the JSON", () => {
    const out = renderWake(ev({ class: "wake", kind: "checkpoint", role: "lead", report: {
      areas: ["green-science (Green science; owner lead-b, mode repair): stalled. REDESIGN REVIEW DUE: decide"],
      rates_per_min: { "iron-plate": 4 } } }), "lead-b")!;
    expect(out).toContain("PRODUCTION AREAS (success = runs UNATTENDED");
    expect(out).toContain("REDESIGN REVIEW DUE");
    expect(out.indexOf("PRODUCTION AREAS")).toBeLessThan(out.indexOf("rates_per_min"));
    expect(out.match(/REDESIGN REVIEW DUE/g)?.length).toBe(2);   // the area line + the instruction, not the JSON copy
    expect(out).toContain("fac_area decide");
  });
  it("tells the reviewer to judge areas by status", () => {
    const out = renderWake(ev({ class: "wake", kind: "checkpoint", role: "reviewer", report: { areas: ["red-science: assisted"] } }), "reviewer")!;
    expect(out).toContain("judge each by its status");
  });
  it("lists the lead's own areas in the right-now line", () => {
    const out = renderRightNow({ bodies: [], pool: [], my_areas: ["green-science: stalled, 0.4/5/min, mode repair REDESIGN REVIEW DUE"] },
      new Date("2026-11-23T21:30:00"));
    expect(out).toContain("Your areas: green-science: stalled");
  });
});

describe("malformed events", () => {
  it("renders research with an empty unlock list sent as {}", () => {
    const out = renderWake(ev({ class: "wake", kind: "research", technology: "stone-wall", unlocks: {} } as never), "lead-a")!;
    expect(out).toContain("research complete: stone-wall (unlocks nothing new)");
  });
  it("doesn't let one bad event break the batch", () => {
    const bad = ev({ class: "wake", kind: "checkpoint", report: undefined, role: "lead" } as never);
    const good = ev({ class: "wake", kind: "research", technology: "railway", unlocks: ["rail"] } as never);
    const out = renderBatch([bad, good], "lead-a", [])!;
    expect(out.text).toContain("research complete: railway (unlocks rail)");
  });
});
