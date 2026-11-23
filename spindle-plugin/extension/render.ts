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
      const rep = critical + rebuilds + clip(j(ev.report), 3500);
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
          "(lead-a or lead-b) and phrased as a job. If a CRITICAL item is open, your first improvement fixes it (name the " +
          "owner and the build), whatever the science numbers say. Prefer refactors that remove manual work (hand-mining, carrying, " +
          `refuelling): burner drills into chests -> electric drills onto belts, chests carried by hand -> inserters and belts.${late}`;
      }
      return `checkpoint: factory report ${rep}\n` +
        "Call fac_report with a 1-2 sentence summary of how things are going and the ONE improvement you will make " +
        "next. If a CRITICAL item is open, that is your improvement (agree with the other lead who builds it); " +
        "otherwise start from the report's science.bottlenecks (what the mission's science is short of, deepest first; " +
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
      return `research complete: ${ev.technology} (unlocks ${(ev.unlocks as string[] | undefined)?.join(", ") || "nothing new"}).${late}`;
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
  for (const e of events) if (e.class === "ambient") heldAmbient.push(renderAmbient(e));
  if (!wake.length) return null;
  const lines = wake.map((e) => "- " + renderWake(e, me));
  let text = `[factorio] ${lines.length === 1 ? lines[0].slice(2) : "\n" + lines.join("\n")}`;
  if (heldAmbient.length) {
    const bg = heldAmbient.splice(0, heldAmbient.length).slice(-12);
    text += `\n[background: ${bg.join("; ")}]`;
  }
  return { text, steer: wake.some((e) => e.steer === true) };
}
