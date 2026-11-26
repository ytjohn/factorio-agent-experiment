/**
 * Turning gateway events into short lines for the model. Pure; tested in tests/render.test.ts.
 *
 * The gateway already filters and batches; here a batch becomes one message:
 * wake events as lines, ambient events folded into one [background: …] line.
 */

import type { GatewayEvent } from "../channel/channel";

const MAX_LINE = 600;

function clip(s: string, n = MAX_LINE): string {
  return s.length <= n ? s : s.slice(0, n - 1) + "…";
}

function j(v: unknown): string {
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
}

interface JobView {
  id: string;
  body: string;
  tool: string;
  state: string;
  controller?: string;
  secs?: number;
  result?: Record<string, unknown>;
}

export function renderWake(ev: GatewayEvent, me: string): string {
  const late = ev.late ? " (sent while you were disconnected)" : "";
  switch (ev.kind) {
    case "job": {
      const jv = ev.job as JobView;
      const res = jv.result ? " " + clip(j(jv.result)) : "";
      return `job ${jv.id} ${jv.tool} on ${jv.body}: ${jv.state} after ${jv.secs ?? "?"}s.${res}${late}`;
    }
    case "message": {
      const m = ev.message as { from: string; to: string; text: string };
      const to = m.to === "all" ? " (to all)" : "";
      return `message from ${m.from}${to}: ${clip(m.text, 1000)}${late}`;
    }
    case "lease": {
      const who = (x: unknown) => (x === me ? "you" : x ? String(x) : "the pool");
      return `lease: ${ev.body} moved from ${who(ev.previous)} to ${who(ev.holder)} (${ev.reason}).${late}`;
    }
    case "lease_offer": {
      const o = ev.offer as { offer_id: string; body: string; from: string; reason?: string };
      return `${o.from} offers you ${o.body} (offer ${o.offer_id})${o.reason ? `: ${o.reason}` : ""}. fac_lease_accept to take it.${late}`;
    }
    case "lease_request": {
      const r = ev.request as { by: string; count: number; reason: string };
      return `${r.by} asks for ${r.count} bod${r.count === 1 ? "y" : "ies"}: ${r.reason}. Offer with fac_lease_offer if you can spare them.${late}`;
    }
    case "checkpoint": {
      const rb = ((ev.report as { rebuilds?: { id: string; by: string; what: string; expect: string; age_min: number;
        eta_min?: number; overdue?: boolean }[] } | undefined)?.rebuilds) ?? [];
      const rebuilds = rb.length
        ? "Declared rebuilds (planned drops, not failures): " + rb.map((r) =>
          `${r.id} by ${r.by}, ${r.age_min} min${r.eta_min ? ` of ~${r.eta_min}` : ""}${r.overdue ? " OVERDUE" : ""}: ` +
          `${clip(r.what, 160)} (expect: ${clip(r.expect, 120)})`).join(" | ") + "\n"
        : "";
      const cr = ((ev.report as { critical?: { open?: { id: string; what: string; measured?: string; fix?: string }[] } } | undefined)
        ?.critical?.open) ?? [];
      const critical = cr.length
        ? "CRITICAL, before any science work (the whole factory stops without these): " + cr.map((c) =>
          `${c.id}: ${c.measured ?? c.what}. Fix: ${clip(c.fix ?? "", 260)}`).join(" | ") + "\n"
        : "";
      const ur = ((ev.report as { removed_not_rebuilt?: { by: string; what: string; count: number;
        around: { x: number; y: number } }[] } | undefined)?.removed_not_rebuilt) ?? [];
      const unrebuilt = ur.filter((u) => u.what).length
        ? "REMOVED, NOT REBUILT (production picked up with nothing built back near it; build it back, or say where it went): " +
          ur.filter((u) => u.what).map((u) => `${u.count} ${u.what} by ${u.by} around (${u.around.x},${u.around.y})`).join("; ") + "\n"
        : "";
      const cm = ((ev.report as { commitments?: Record<string, { text: string; status: string }> } | undefined)
        ?.commitments) ?? {};
      const openCm = Object.entries(cm).filter(([, v]) => v.status === "open");
      const commitments = openCm.length
        ? "COMMITMENTS carried from last session, still open: " +
          openCm.map(([who, v]) => `${who}: "${clip(v.text, 180)}"`).join(" | ") + "\n"
        : "";
      const ar = ((ev.report as { areas?: string[] } | undefined)?.areas) ?? [];
      const areas = ar.length
        ? "PRODUCTION AREAS (success = runs UNATTENDED at its target: no body feeding, emptying or refuelling it): " +
          ar.map((a) => clip(a, 700)).join(" || ") + "\n"
        : "";
      const rest = { ...(ev.report as Record<string, unknown>) };
      delete rest.areas;
      const rep = critical + areas + commitments + unrebuilt + rebuilds + clip(j(rest), 3500);
      if (ev.role === "reviewer") {
        const pend = (ev.pending_lessons as { id: string; by: string; text: string }[] | undefined) ?? [];
        const lessons = pend.length
          ? `\nPending lessons to curate (you are the librarian; fac_curate_lessons): ` +
            pend.slice(0, 15).map((p) => `${p.id} from ${p.by}: ${clip(p.text, 200)}`).join(" | ") +
            (pend.length > 15 ? ` (+${pend.length - 15} more in fac_notes)` : "")
          : "";
        return `checkpoint: time to review. Factory report: ${rep}${lessons}\n` +
          "Read fac_reports for the leads' latest reports and your previous review (were those improvements done?). " +
          "Then call fac_review with a short assessment and at most 3 concrete improvements, each with an owner " +
          "(lead-a or lead-b) and phrased as a job. If the report's removed_working_production is not empty, check it first: " +
          "working machines torn down outside a declared rebuild (to pass a check, or by mistake) usually cost output; " +
          "ask for them back unless the lead says why. PRODUCTION AREAS: judge each by its status, not by builds finished; " +
          "working unattended is the goal. Where REDESIGN REVIEW is due, the owner decides repair or replace " +
          "(fac_area decide): NOT you, so never tell them which. Give the evidence (status history, hand jobs, sessions " +
          "of repairs) and ask what will make the area run with no hands that the last repairs didn't (a chest a body " +
          "restocks is still a hand; 'the last build is done' is not an answer). A replacement goes beside the old " +
          "section (fac_templates where one fits) and takes over once it runs unattended. Make each improvement about " +
          "an area's status where you can. COMMITMENTS are builds a lead promised at the end of last session; " +
          "if one is still open and still right, make it that lead's first improvement. REMOVED, NOT REBUILT lists older removals nothing replaced: if one costs " +
          "output (drills on an ore nothing else mines, a smelting column), give its rebuild to a lead. If a CRITICAL item is open, your first improvement fixes it (name the " +
          "owner and the build), whatever the science numbers say. Prefer refactors that remove manual work (hand-mining, carrying, " +
          `refuelling): burner drills into chests -> electric drills onto belts, chests carried by hand -> inserters and belts. ` +
          `The report's science.stranded lists stock in chests nothing unloads: a chest-to-belt inserter is usually ` +
          `the cheapest gain there is.${late}`;
      }
      return `checkpoint: factory report ${rep}\n` +
        "Call fac_report with a 1-2 sentence summary of how things are going and the ONE improvement you will make " +
        "next (with `area`: the production area it is for), and `previous` for the commitment you carried from last " +
        "session (done, in_progress, dropped). Your areas' job is to run UNATTENDED at their target: a build that " +
        "leaves an area needing hands is not done. Where one of your areas shows REDESIGN REVIEW DUE, decide first " +
        "(fac_area decide: repair, saying what will be different this time, or replace with a parallel section). If a " +
        "CRITICAL item is open, that is your improvement (agree with the other lead who builds it); then your open " +
        "COMMITMENT, if it is still the right build; " +
        "otherwise start from the report's science.bottlenecks and science.stranded (stock sitting in chests nothing " +
        "unloads: an inserter from the chest onto the belt that needs it makes it flow; never hand-carry it) (what the mission's science is short of, deepest first; " +
        "fac_plan_production for the whole chain) and never add to science.surplus; then prefer removing manual work. " +
        "fac_note anything worth remembering next session (world facts, or a lesson about the game). " +
        `Then carry on.${late}`;
    }
    case "report": {
      const r = ev.report as { from: string; summary: string; next_improvement: string };
      return `${r.from} reported: ${r.summary} Next: ${r.next_improvement}${late}`;
    }
    case "chat":
      return `${ev.player} (a human in the game) says${ev.mentioned ? " to you" : " in game chat"}: ${clip(String(ev.text), 1000)} ` +
        `(reply with fac_chat, briefly, if a reply fits)${late}`;
    case "idle": {
      const pos = ev.position as { x: number; y: number } | null | undefined;
      const at = pos ? ` at (${Math.round(pos.x)},${Math.round(pos.y)})` : "";
      return ev.pool
        ? `${ev.body} is unassigned and has been idle ${ev.minutes} min${at}. fac_lease_take it if you have work for it.${late}`
        : `your ${ev.body} has been idle ${ev.minutes} min${at}. Give it a job (or lend it with fac_lease_offer).${late}`;
    }
    case "critical": {
      const opened = (ev.opened as { id: string; measured?: string; fix?: string }[] | undefined) ?? [];
      const closed = (ev.closed as string[] | undefined) ?? [];
      const parts: string[] = [];
      if (opened.length) parts.push("CRITICAL now open: " + opened.map((c) => `${c.id} (${c.measured ?? ""}). Fix: ${clip(c.fix ?? "", 240)}`).join(" | "));
      if (closed.length) parts.push(`critical now passing: ${closed.join(", ")}`);
      return parts.join(". ") + late;
    }
    case "gateway_restart":
      return `${ev.note}${late}`;
    case "session_ending":
      return `The session ends in ${ev.minutes} minutes and your next session starts with no memory of this one. ` +
        "Now: write fac_note kind=world for what you'd need to know next time (what you own and where, what's half-built, " +
        "what's broken, what you planned next), fac_forget_note stale ones, and fac_note kind=lesson for anything you " +
        "learned about how the game works. Leave your bodies' jobs running, above all the fuel keeper's " +
        `keep_fueled: the factory keeps going between sessions only if someone keeps feeding it.${late}`;
    case "duty_ended":
      return `${ev.by} ended ${ev.body}'s fuel-keeper duty: ${ev.reason}. Nobody is refuelling now; agree who takes it over.${late}`;
    case "research":
      // Lua sends an empty unlock list as {} (session 26: .join on it crashed both leads at start)
      return `research complete: ${ev.technology} (unlocks ${(Array.isArray(ev.unlocks) ? ev.unlocks as string[] : []).join(", ") || "nothing new"}).${late}`;
    case "mission": {
      const m = ev.mission as { id: string; title: string; state: string; claimed_by?: string; criteria: { what: string; ok: boolean }[] };
      const ok = m.criteria.filter((c) => c.ok).length;
      const open = m.criteria.filter((c) => !c.ok).map((c) => c.what).slice(0, 4).join("; ");
      return `mission ${m.id} (${m.title}) is ${m.state}: ${ok}/${m.criteria.length} criteria met` +
        (open ? `; open: ${open}` : "") + (m.claimed_by ? `; claimed by ${m.claimed_by}` : "") + `.${late}`;
    }
    default:
      return `${ev.kind}: ${clip(j(ev))}${late}`;
  }
}

export function renderAmbient(ev: GatewayEvent): string {
  switch (ev.kind) {
    case "job": {
      const jv = ev.job as JobView;
      return `${jv.controller}'s ${jv.tool} on ${jv.body} ${jv.state}`;
    }
    case "production": {
      const r = (ev.rates_per_min ?? {}) as Record<string, number>;
      const parts = Object.entries(r).map(([k, v]) => `${k} ${v}/min`);
      return `production (10 min avg): ${parts.join(", ") || "nothing"}`;
    }
    case "removal": {
      const r = ev.removal as { by: string; entity: string; x: number; y: number; status?: string; note?: string };
      return `${r.by} removed a ${r.status ?? ""} ${r.entity} at (${r.x},${r.y})${r.note ? ` ("${clip(r.note, 80)}")` : " (no reason given)"}`;
    }
    case "claim":
      return `${ev.claimed_by} claimed mission ${ev.mission}`;
    case "report": {
      const r = ev.report as { from: string; next_improvement: string };
      return `${r.from} checkpoint, next: ${clip(r.next_improvement, 160)}`;
    }
    default:
      return `${ev.kind}`;
  }
}

/** One message for a batch, or null if there is nothing that should wake the agent. */
export function renderBatch(events: GatewayEvent[], me: string, heldAmbient: string[]): { text: string; steer: boolean } | null {
  const wake = events.filter((e) => e.class === "wake");
  // One malformed event must not take the controller down: render it as its kind and carry on.
  const safe = (f: () => string, e: GatewayEvent) => {
    try { return f(); } catch { return `${e.kind} (could not render this event)`; }
  };
  for (const e of events) if (e.class === "ambient") heldAmbient.push(safe(() => renderAmbient(e), e));
  if (!wake.length) return null;
  const lines = wake.map((e) => "- " + safe(() => renderWake(e, me), e));
  let text = `[factorio] ${lines.length === 1 ? lines[0].slice(2) : "\n" + lines.join("\n")}`;
  if (heldAmbient.length) {
    const bg = heldAmbient.splice(0, heldAmbient.length).slice(-12);
    text += `\n[background: ${bg.join("; ")}]`;
  }
  return { text, steer: wake.some((e) => e.steer === true) };
}

/** What fac right_now returns (scripts/gateway_core.py Gateway.right_now). */
export interface RightNow {
  bodies: ({ body: string; job: string; min: number } | { body: string; idle_min: number })[];
  pool: string[];
  power?: { boilers: number; boilers_no_fuel: number; engines_working?: number; first_build?: boolean } | null;
  players?: { name: string; x?: number; y?: number }[];
  critical_open?: { id: string; measured?: string }[];
  science_per_min?: Record<string, number>;
  my_plan?: { next: string; min_ago: number } | null;
  my_commitment?: { text: string; said_min_ago: number; status: string; area?: string } | null;
  others?: Record<string, { next: string; min_ago: number }>;
  my_rebuilds?: string[];
  my_areas?: string[];
  blocks?: { rules: string; yours?: string[]; bus?: string[] };
}

/**
 * The right-now block: one bracketed line at the end of every model call, never saved to the
 * session (the gothmud pattern, but per call and not persisted: a lead makes ~150 calls a session,
 * and saved snapshots would only grow the context; events already record what happened).
 * Bracketed and impersonal so the model doesn't answer it.
 */
export function renderRightNow(r: RightNow, now: Date, sessionEnd?: number, sessionMin?: number): string {
  const p: string[] = [];
  const hhmm = now.toTimeString().slice(0, 5);
  if (sessionEnd && sessionMin) {
    const left = Math.max(0, Math.round((sessionEnd - now.getTime() / 1000) / 60));
    p.push(`${hhmm}, session minute ${Math.max(0, sessionMin - left)} of ${sessionMin} (${left} left).`);
  } else {
    p.push(`${hhmm}.`);
  }
  if (r.power && r.power.boilers && r.power.first_build) {
    p.push(`Power: not on yet: the first steam block is being built (${r.power.boilers} boilers placed; boilers need water and coal).`);
  } else if (r.power && r.power.boilers) {
    p.push(r.power.boilers_no_fuel
      ? `Power: ${r.power.boilers_no_fuel === r.power.boilers ? "OUT" : "failing"}, ${r.power.boilers_no_fuel}/${r.power.boilers} boilers without fuel.`
      : "Power: on.");
  }
  if (r.critical_open?.length) {
    p.push("Critical open: " + r.critical_open.map((c) => `${c.id} (${clip(c.measured ?? "", 90)})`).join("; ") + ".");
  }
  const mine = r.bodies.map((b) => ("job" in b ? `${b.body} ${b.job} ${b.min}m` : `${b.body} IDLE ${b.idle_min}m`));
  p.push(mine.length ? `Your bodies: ${mine.join(", ")}.` : "You hold no bodies.");
  const idle = r.bodies.filter((b) => !("job" in b)).length;
  if (idle) {
    p.push(`${idle} idle: give each a CHAIN of jobs (then: [{tool, args}, ...]) that lasts until your next turn, then fac_wait.`);
  }
  if (r.pool.length) p.push(`Unassigned: ${r.pool.join(", ")} (fac_lease_take).`);
  if (r.my_commitment?.text) {
    p.push(`YOUR COMMITMENT from last session (still open): "${clip(r.my_commitment.text, 160)}"` +
      (r.my_commitment.area ? ` [area ${r.my_commitment.area}]` : "") + ". Build it first " +
      "(after any critical item); report previous=done when it stands, or dropped with why.");
  }
  if (r.my_plan?.next) p.push(`Your plan (report ${r.my_plan.min_ago}m ago): "${clip(r.my_plan.next, 140)}".`);
  for (const [c, v] of Object.entries(r.others ?? {})) if (v.next) p.push(`${c} is on: "${clip(v.next, 110)}".`);
  if (r.my_rebuilds?.length) p.push(`Your rebuilds: ${r.my_rebuilds.join("; ")}.`);
  if (r.my_areas?.length) p.push(`Your areas: ${r.my_areas.join("; ")}.`);
  if (r.blocks) p.push(`City blocks (${r.blocks.rules}): yours ${r.blocks.yours?.length ? r.blocks.yours.join(", ") : "none yet (claim a free one: fac_blocks, fac_area define blocks)"}` + (r.blocks.bus?.length ? `; bus ${r.blocks.bus.join(", ")}.` : "."));
  const sci = Object.entries(r.science_per_min ?? {}).map(([k, v]) => `${k} ${v}`);
  p.push(sci.length ? `Science/min: ${sci.join(", ")}.` : "Science/min: none.");
  const ppl = (r.players ?? []).map((x) => (x.x !== undefined && x.x !== null ? `${x.name} near (${x.x},${x.y})` : x.name));
  if (ppl.length) p.push(`In the game: ${ppl.join(", ")}.`);
  return `[right now: ${p.join(" ")}]`;
}
