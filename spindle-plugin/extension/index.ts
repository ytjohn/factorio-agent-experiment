/**
 * The factorio pi extension: fac_* tools from the gateway's tool list, fac_wait,
 * event delivery, and a daily spend cap.
 *
 * - Every gateway tool becomes `fac_<name>`, its JSON Schema passed straight to pi
 *   (pi-ai validates plain JSON Schema). Job tools return a job id at once; the result
 *   comes back later as a wake event.
 * - fac_wait ends the run cleanly after this turn (requestStopAfterTurn, the mud_wait
 *   pattern). The next wake event starts the next run; if nothing comes within the wait
 *   (capped by wait_cap_minutes), a "nothing happened" note does.
 * - Spend cap: assistant message costs are summed per session (per UTC day outside run_session.sh)
 *   in .pi/factorio-spend.json. Over budget_usd_per_day, wake events are held (no new turns start) and the operator
 *   is told once; holding resumes delivery on the next day.
 */

import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { convertToLlm, serializeConversation } from "@earendil-works/pi-coding-agent";
import { uuidv7 } from "@earendil-works/pi-ai";
import { CutoffWatch, NUDGE_TEXT } from "./cutoff";
import { MIN_SALVAGE_CHARS, salvage, SUMMARY_MAX_TOKENS, SUMMARY_SYSTEM, summaryPrompt } from "./compaction";
import { getFactorioChannel } from "../channel/binding";
import { GatewayCallError, type GatewayEvent } from "../channel/channel";
import { deliver, hasDestination, isMainSession, origin, requestStopAfterTurn, sendUserMessageFrom, setQueuedHandler } from "../spindle-api";
import { renderBatch, renderRightNow, type RightNow } from "./render";
import { moveCacheMarker } from "./cache";
import { dropOldThinking } from "./thinking";

type ToolResult = { content: { type: "text"; text: string }[]; details: Record<string, unknown> };

const text = (t: string, details: Record<string, unknown> = {}): ToolResult => ({ content: [{ type: "text", text: t }], details });

/** The spend period: one session when run by scripts/run_session.sh (FAC_SESSION_END set), else the
 * UTC day. Per day, a lead's earlier sessions used up the cap: session 12, lead-a stopped 18 minutes
 * in after its Sonnet runs in sessions 9-11 had spent $5 that day. */
function day(): string {
  const end = process.env.FAC_SESSION_END;
  return end ? `session-${end}` : new Date().toISOString().slice(0, 10);
}

export default function factorioExtension(pi: ExtensionAPI): void {
  if (!isMainSession()) return;               // daydream / scheduler sessions do not act in the world
  const ch = getFactorioChannel();
  if (!ch) {
    console.warn("[factorio] extension loaded without a channel (channels.factorio missing?)");
    return;
  }
  const me = ch.cfg.controller;
  const spendFile = resolve(ch.agentDir, ".pi", "factorio-spend.json");
  let spend: { day: string; usd: number; warned: boolean } = existsSync(spendFile)
    ? JSON.parse(readFileSync(spendFile, "utf8"))
    : { day: day(), usd: 0, warned: false };
  const heldAmbient: string[] = [];
  const heldWake: GatewayEvent[] = [];
  let waitTimer: ReturnType<typeof setTimeout> | null = null;
  const debugFile = resolve(ch.agentDir, ".pi", "factorio-debug.log");
  const dbg = (line: string) => {
    try { appendFileSync(debugFile, `${new Date().toISOString()} ${line}\n`); } catch { /* best effort */ }
  };
  dbg("extension registered");

  const overBudget = (): boolean => {
    if (spend.day !== day()) spend = { day: day(), usd: 0, warned: false };
    return spend.usd >= ch.cfg.budget_usd_per_day;
  };

  // Always steer. A followUp queued during a run is not delivered by pi's continue()
  // after fac_wait stops the run: the model gets a blind run, waits again, and loops
  // (smoke test 2026-11-22: 314 model calls in 7 minutes). Steering is injected before
  // the next model call; when the agent is idle it starts a run like any prompt.
  // The queued handler is the backstop: anything still queued when a stop fires is
  // kept, and spindle turns kept messages into steering instead of stopping.
  setQueuedHandler((queued: unknown[]) => queued);
  const send = (msg: string, _steer: boolean, actor: { kind: "human" | "agent" | "schedule" | "system"; id: string }) => {
    dbg(`send steer ${msg.length} chars: ${msg.slice(0, 120).replace(/\n/g, " | ")}`);
    void sendUserMessageFrom(pi, msg, origin("factorio", actor), { deliverAs: "steer" })
      .then(() => dbg("send ok"))
      .catch((e: Error) => {
        dbg(`send FAILED: ${e?.message ?? e}`);
        console.warn(`[factorio] event not delivered: ${e?.message ?? e}`);
      });
  };

  const deliverEvents = (events: GatewayEvent[]) => {
    dbg(`events ${events.length}: ${events.map((e) => `${e.class}/${e.kind}`).join(",")}`);
    if (overBudget()) {
      heldWake.push(...events.filter((e) => e.class === "wake"));
      if (!spend.warned) {
        spend.warned = true;
        saveSpend();
        const note = `[factorio] ${me} reached its daily budget ($${spend.usd.toFixed(2)} of $${ch.cfg.budget_usd_per_day}); holding events until tomorrow.`;
        console.warn(note);
        try {
          if (hasDestination("telegram")) {
            void deliver({ kind: "text", text: note, from: { session: null, label: `factorio:${me}` } }).catch(() => {});
          }
        } catch { /* optional */ }
      }
      return;
    }
    const all = heldWake.length ? [...heldWake.splice(0), ...events] : events;
    const batch = renderBatch(all, me, heldAmbient);
    if (!batch) return;
    if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
    const from = all.find((e) => e.class === "wake" && e.kind === "message")?.message as { from?: string } | undefined;
    send(batch.text, batch.steer, from?.from ? { kind: "agent", id: from.from } : { kind: "system", id: "gateway" });
  };
  // Hold events for a few seconds after start: an event delivered first starts a run, and spindle's
  // on_start_prompt then fails with "Agent is already processing" (sa-1 session 4).
  setTimeout(() => ch.setEventHandler(deliverEvents), 8_000);

  function saveSpend(): void {
    try { writeFileSync(spendFile, JSON.stringify(spend)); } catch { /* best effort */ }
  }

  pi.on("message_end", (ev) => {
    const m = ev.message as { role?: string; usage?: { cost?: { total?: number } } };
    const c = m?.role === "assistant" ? m.usage?.cost?.total ?? 0 : 0;
    if (c > 0) {
      overBudget();
      spend.usd += c;
      saveSpend();
      if (overBudget()) {
        dbg(`budget reached ($${spend.usd.toFixed(2)}): stopping the run`);
        requestStopAfterTurn("factorio-budget");
      }
    }
  });
  // ── right now ─────────────────────────────────────────────────────
  // One bracketed line appended to every model call and never saved: the lead's bodies (busy/idle),
  // unassigned bodies, power, open critical items, its plan and the other lead's, science, humans in
  // the game, the session clock. Last in the request, so the cached prefix (system prompt + history)
  // is untouched. The gateway read is cached here for a few seconds: a burst of tool calls asks once.
  const sessionEnd = Number(process.env.FAC_SESSION_END || 0) || undefined;
  const sessionMin = Number(process.env.FAC_SESSION_MIN || 0) || undefined;
  let rnCache: { t: number; v: RightNow } | null = null;
  pi.on("context", async (ev, ctx) => {
    // GLM: send only the current turn's thinking (extension/thinking.ts); Anthropic keeps its own
    const api = (ctx as { model?: { api?: string } } | undefined)?.model?.api;
    const base = api === "anthropic-messages" ? ev.messages : dropOldThinking(ev.messages as never[]);
    try {
      if (!rnCache || Date.now() - rnCache.t > 8_000) {
        rnCache = { t: Date.now(), v: (await ch.call("right_now", {}, 4_000)) as RightNow };
      }
      const line = renderRightNow(rnCache.v, new Date(), sessionEnd, sessionMin);
      dbg(`right_now ${line.length} chars: ${line.slice(0, 300)}`);
      const msg = { role: "custom", customType: "factorio-right-now", content: line, display: false, timestamp: Date.now() };
      return { messages: [...base, msg as never] };
    } catch (e) {
      dbg(`right_now failed: ${(e as Error)?.message ?? e}`);
      return base === ev.messages ? undefined : { messages: base };   // never block a model call on it
    }
  });

  // Anthropic: keep the cache marker on the history, not on the right-now line (extension/cache.ts).
  pi.on("before_provider_request", (ev) => moveCacheMarker((ev as { payload: unknown }).payload));

  // Compaction summaries without reasoning. pi summarises at the session's thinking level, and GLM's
  // reasoning counts toward the summary's token cap (0.8 x reserveTokens): sessions 18 and 21 each had a
  // compaction fail on that cap although the summaries that succeeded were ~8k chars. The level is
  // restored when compaction ends either way.
  // The summary itself is written here (extension/compaction.ts): a small response budget, a bounded
  // prompt, every result kept in .pi/compactions/, and a summary cut off by a loop salvaged. pi's default
  // (thinking off as above) runs only when this returns nothing.
  let thinkingBeforeCompact: ReturnType<ExtensionAPI["getThinkingLevel"]> | null = null;
  pi.on("session_before_compact", async (event, ctx) => {
    thinkingBeforeCompact = pi.getThinkingLevel();
    if (thinkingBeforeCompact !== "off") pi.setThinkingLevel("off");
    dbg(`compact: thinking ${thinkingBeforeCompact} -> off`);
    try {
      return await writeSummary(event, ctx);
    } catch (e) {
      dbg(`compact: own summary threw (${(e as Error).message}); pi's default runs`);
      return undefined;
    }
  });
  const compactDir = resolve(ch.agentDir, ".pi", "compactions");
  const writeSummary = async (event: any, ctx: any) => {
    const model = ctx.model;
    if (!model) return undefined;
    const { preparation, signal } = event;
    const { messagesToSummarize, turnPrefixMessages, tokensBefore, firstKeptEntryId, previousSummary } = preparation;
    const convo = serializeConversation(convertToLlm([...messagesToSummarize, ...turnPrefixMessages]));
    const t0 = Date.now();
    // GLM through otari reasons 3-8k tokens on a summary whatever pi sends to turn it off (otari drops
    // chat_template_kwargs, factotum-66nl); a top-level reasoning_effort does pass ("minimal": 1 token).
    // Only this call is changed: the leads' own turns keep their model settings.
    const effort = ch.cfg.summary_reasoning_effort;
    const summaryModel = effort && model.api === "openai-completions"
      ? { ...model, compat: { ...(model.compat ?? {}), thinkingFormat: "openai", supportsReasoningEffort: true },
          thinkingLevelMap: { ...(model.thinkingLevelMap ?? {}), off: effort } }
      : model;
    const response = await ctx.modelRegistry.complete(
      summaryModel,
      { systemPrompt: SUMMARY_SYSTEM, messages: [{ role: "user", content: [{ type: "text", text: summaryPrompt(convo, previousSummary, event.customInstructions) }], timestamp: Date.now() }] },
      { maxTokens: SUMMARY_MAX_TOKENS, signal, cacheRetention: "none", sessionId: uuidv7() },
    );
    const raw = (response.content ?? []).filter((c: any) => c.type === "text").map((c: any) => c.text).join("\n");
    const secs = Math.round((Date.now() - t0) / 1000);
    let summary = raw.trim();
    let how = "ok";
    if (response.stopReason === "length") {
      const s = salvage(raw);
      how = `cut by the cap, ${Math.round(s.repeatedShare * 100)}% repeated`;
      summary = s.text.length >= MIN_SALVAGE_CHARS ? s.text : "";
      if (summary) how += `, salvaged ${summary.length} chars`;
    } else if (response.stopReason === "error" || response.stopReason === "aborted") {
      how = `${response.stopReason}: ${response.errorMessage ?? ""}`;
      summary = "";
    }
    try {
      mkdirSync(compactDir, { recursive: true });
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      writeFileSync(resolve(compactDir, `${stamp}.md`),
        `<!-- ${how}; ${secs}s; in ${tokensBefore} tokens; out ${response.usage?.output ?? "?"} tokens; convo ${convo.length} chars -->\n${raw}\n`);
    } catch { /* best effort */ }
    dbg(`compact: own summary ${how}, ${raw.length} chars in ${secs}s (out ${response.usage?.output ?? "?"} tokens, effort ${effort ?? "default"})`);
    if (!summary) return undefined;
    return { compaction: { summary, firstKeptEntryId, tokensBefore, usage: response.usage } };
  };
  const restoreThinking = (how: string) => {
    if (thinkingBeforeCompact && thinkingBeforeCompact !== "off") pi.setThinkingLevel(thinkingBeforeCompact);
    dbg(`compact ${how}: thinking back to ${thinkingBeforeCompact}`);
    thinkingBeforeCompact = null;
  };
  pi.on("session_compact", () => restoreThinking("done"));
  pi.on("session_compact_failed", () => restoreThinking("failed"));

  // A turn cut off by the response cap with no tool call leaves the lead asleep: wake it (extension/cutoff.ts).
  const cutoff = new CutoffWatch();
  pi.on("turn_end", (ev) => cutoff.turn(ev.message as never));
  pi.on("agent_settled" as never, (() => {
    if (cutoff.settle()) {
      dbg("cut-off turn with no tool call: nudging");
      send(NUDGE_TEXT, true, { kind: "system", id: "cutoff" });
    }
  }) as never);

  for (const evName of ["agent_start", "agent_end", "input"]) {
    pi.on(evName as never, (() => dbg(`pi ${evName}`)) as never);
  }

  // ── gateway tools ─────────────────────────────────────────────────
  for (const t of ch.tools) {
    const isJob = t.kind === "job";
    pi.registerTool({
      name: `fac_${t.name}`,
      label: t.name,
      description: t.description + (isJob ? " Returns a job id immediately. Call fac_wait when you have nothing else to do; you will be woken with the result." : ""),
      parameters: t.input_schema as never,
      async execute(_id, params) {
        if (overBudget()) {
          requestStopAfterTurn("factorio-budget");
          return text(`error budget: ${me} has spent its daily budget ($${ch.cfg.budget_usd_per_day}). Stop now.`, { error: "budget" });
        }
        try {
          const res = await ch.call(t.name, (params ?? {}) as Record<string, unknown>);
          const out = JSON.stringify(res);
          return text(out.length > 8000 ? out.slice(0, 8000) + "…(truncated)" : out, { tool: t.name });
        } catch (e) {
          const err = e instanceof GatewayCallError ? e : new GatewayCallError("error", String((e as Error)?.message ?? e));
          return text(`error ${err.message}`, { tool: t.name, error: err.code });
        }
      },
    });
  }

  // ── fac_wait ──────────────────────────────────────────────────────
  pi.registerTool({
    name: "fac_wait",
    label: "Wait",
    description:
      "End your turn and wait. You are woken when one of your jobs finishes, a message or lease offer " +
      "arrives, research completes or a mission changes, or after `minutes` (default and cap " +
      `${ch.cfg.wait_cap_minutes}). Use it whenever your bodies are busy and there is nothing to decide. ` +
      "Before waiting, give every idle body work, best a chain (then: [...] on any job) long enough to last " +
      "until you wake: a body with nothing queued stands idle until your next turn.",
    parameters: {
      type: "object",
      properties: {
        minutes: { type: "number", description: "Longest wait in minutes" },
        reason: { type: "string", description: "What you are waiting for (private note)" },
      },
      additionalProperties: false,
    } as never,
    async execute(_id, params) {
      const p = (params ?? {}) as { minutes?: number; reason?: string };
      const mins = Math.max(0.5, Math.min(ch.cfg.wait_cap_minutes, Number(p.minutes ?? ch.cfg.wait_cap_minutes)));
      if (waitTimer) clearTimeout(waitTimer);
      waitTimer = setTimeout(() => {
        waitTimer = null;
        if (overBudget()) return;
        const bg = heldAmbient.splice(0);
        send(`[factorio] ${mins} minutes passed with no events${p.reason ? ` (you were waiting for: ${p.reason})` : ""}.` +
          (bg.length ? `\n[background: ${bg.slice(-12).join("; ")}]` : ""), false, { kind: "schedule", id: "fac_wait" });
      }, mins * 60_000);
      const stopped = requestStopAfterTurn("fac_wait");
      return text(`Waiting up to ${mins} minutes.${stopped ? "" : " (no stop hook: the run may continue)"}`);
    },
  });
}
