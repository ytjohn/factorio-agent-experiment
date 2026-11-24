/**
 * FactorioChannel: one websocket to the gateway for this controller.
 *
 * Calls are request/reply by id (no capture windows). Events arrive already
 * batched by the gateway; the extension decides what becomes a turn. Reconnects
 * with exponential backoff and ±25% jitter, no retry limit, the attempt counter
 * reset only after a welcome (lessons from gothmud's GOTHMUD-RECONNECT.md).
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import type { AgentConfig, Channel, ChannelLiveness } from "../spindle-api";
import { bindFactorioChannel } from "./binding";

export interface GatewayEvent {
  type: "event";
  class: "wake" | "ambient";
  kind: string;
  tick?: number | null;
  t?: number;
  late?: boolean;
  steer?: boolean;
  [k: string]: unknown;
}

export interface GatewayTool {
  name: string;
  kind: "read" | "instant" | "job";
  description: string;
  input_schema: Record<string, unknown>;
}

export interface FactorioConfig {
  controller: string;
  gateway_url: string;
  token_file: string;
  coalesce_ms: number;
  connect_timeout_ms: number;
  call_timeout_ms: number;
  budget_usd_per_day: number;
  wait_cap_minutes: number;
  /** reasoning_effort sent for the compaction summary (openai-completions models), e.g. "minimal" for GLM
   *  through otari, which drops every other thinking-off switch (factotum-66nl). Unset: pi's default. */
  summary_reasoning_effort?: string;
}

export class GatewayCallError extends Error {
  constructor(readonly code: string, message: string) {
    super(`${code}: ${message}`);
  }
}

type Pending = { resolve: (v: unknown) => void; reject: (e: Error) => void; timer: ReturnType<typeof setTimeout> };

export function readConfig(raw: Record<string, unknown>): FactorioConfig {
  const controller = String(raw.controller ?? "");
  if (!/^[a-z][a-z0-9-]{1,30}$/.test(controller)) throw new Error("[factorio] channels.factorio.controller is required (e.g. lead-a)");
  const home = homedir();
  return {
    controller,
    gateway_url: String(raw.gateway_url ?? "ws://127.0.0.1:27100"),
    token_file: String(raw.token_file ?? join(home, ".config", "factorio-agents", `${controller}.env`)).replace(/^~/, home),
    coalesce_ms: Number(raw.coalesce_ms ?? 3000),
    connect_timeout_ms: Number(raw.connect_timeout_ms ?? 10_000),
    call_timeout_ms: Number(raw.call_timeout_ms ?? 120_000),
    budget_usd_per_day: Number(raw.budget_usd_per_day ?? 5),
    wait_cap_minutes: Number(raw.wait_cap_minutes ?? 15),
    summary_reasoning_effort: raw.summary_reasoning_effort ? String(raw.summary_reasoning_effort) : undefined,
  };
}

function readToken(file: string): string {
  for (const line of readFileSync(file, "utf8").split("\n")) {
    const m = /^FAC_GATEWAY_TOKEN=(.*)$/.exec(line.trim());
    if (m) return m[1].trim().replace(/^"|"$/g, "");
  }
  throw new Error(`[factorio] no FAC_GATEWAY_TOKEN in ${file} (scripts/new_controller.py)`);
}

export class FactorioChannel implements Channel {
  readonly name = "factorio";
  readonly cfg: FactorioConfig;
  readonly agentDir: string;
  tools: GatewayTool[] = [];
  welcome: Record<string, unknown> | null = null;

  private ws: WebSocket | null = null;
  private pending = new Map<string, Pending>();
  private seq = 0;
  private attempts = 0;
  private stopped = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private eventHandler: ((events: GatewayEvent[]) => void) | null = null;
  private early: GatewayEvent[] = [];
  private lastActivity: string | null = null;
  private lastError: string | null = null;

  constructor(opts: { agentDir: string; config: Record<string, unknown> }) {
    this.agentDir = opts.agentDir;
    this.cfg = readConfig(opts.config);
    bindFactorioChannel(this);
  }

  private get toolCache(): string {
    return resolve(this.agentDir, ".pi", "factorio-tools.json");
  }

  /** Before the session: connect and learn the tool list (or fall back to the last one seen). */
  async connectForTools(): Promise<void> {
    try {
      await this.open();
    } catch (e) {
      this.lastError = (e as Error).message;
      if (existsSync(this.toolCache)) {
        this.tools = JSON.parse(readFileSync(this.toolCache, "utf8"));
        console.warn(`[factorio] gateway not reachable (${this.lastError}); using cached tool list, will keep retrying`);
        this.scheduleReconnect();
        return;
      }
      throw new Error(`[factorio] gateway not reachable at ${this.cfg.gateway_url} and no cached tool list: ${this.lastError}`);
    }
  }

  async start(_session: unknown, _config: AgentConfig): Promise<void> {
    // Connection is opened in create(); nothing to do once the session exists.
  }

  async stop(): Promise<void> {
    this.stopped = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.ws?.close(1000, "agent stopping");
    this.failPending("agent stopping");
    bindFactorioChannel(null);
  }

  getLiveness(): ChannelLiveness {
    const bodies = (this.welcome?.bodies as string[] | undefined) ?? [];
    return {
      connected: this.ws?.readyState === WebSocket.OPEN,
      logged_in: this.welcome !== null,
      last_activity_at: this.lastActivity,
      puppet: this.welcome ? bodies.join(",") || "(no bodies)" : null,
      detail: `${this.cfg.controller} @ ${this.cfg.gateway_url}` + (this.lastError ? ` (last error: ${this.lastError})` : ""),
    };
  }

  setEventHandler(fn: (events: GatewayEvent[]) => void): void {
    this.eventHandler = fn;
    if (this.early.length) {
      const evs = this.early;
      this.early = [];
      fn(evs);
    }
  }

  /** One gateway tool call; resolves with its result or rejects with GatewayCallError. */
  call(tool: string, args: Record<string, unknown> = {}, timeoutMs = this.cfg.call_timeout_ms): Promise<unknown> {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN || !this.welcome) {
      return Promise.reject(new GatewayCallError("disconnected", "not connected to the gateway; it reconnects on its own"));
    }
    const id = `c${++this.seq}`;
    return new Promise((resolveP, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new GatewayCallError("timeout", `${tool} got no reply in ${timeoutMs} ms`));
      }, timeoutMs);
      this.pending.set(id, { resolve: resolveP, reject, timer });
      ws.send(JSON.stringify({ type: "call", id, tool, args }));
    });
  }

  // ── connection ─────────────────────────────────────────────────────

  private open(): Promise<void> {
    const token = readToken(this.cfg.token_file);
    return new Promise((resolveP, reject) => {
      const ws = new WebSocket(this.cfg.gateway_url);
      let settled = false;
      const fail = (msg: string) => {
        if (!settled) {
          settled = true;
          reject(new Error(msg));
        }
      };
      const timer = setTimeout(() => {
        fail("timed out waiting for welcome");
        try { ws.close(); } catch { /* ignore */ }
      }, this.cfg.connect_timeout_ms);
      ws.onopen = () => {
        ws.send(JSON.stringify({ type: "hello", controller: this.cfg.controller, token, coalesce_ms: this.cfg.coalesce_ms }));
      };
      ws.onmessage = (m) => {
        let msg: Record<string, unknown>;
        try { msg = JSON.parse(String(m.data)); } catch { return; }
        this.lastActivity = new Date().toISOString();
        if (msg.type === "welcome") {
          clearTimeout(timer);
          this.ws = ws;
          this.welcome = msg;
          this.tools = (msg.tools as GatewayTool[]) ?? [];
          this.attempts = 0;
          this.lastError = null;
          this.saveTools();
          if (!settled) { settled = true; resolveP(); }
        } else if (msg.type === "reply") {
          const p = this.pending.get(String(msg.id));
          if (!p) return;
          this.pending.delete(String(msg.id));
          clearTimeout(p.timer);
          if (msg.ok) p.resolve(msg.result);
          else {
            const e = (msg.error ?? {}) as { code?: string; message?: string };
            p.reject(new GatewayCallError(e.code ?? "error", e.message ?? ""));
          }
        } else if (msg.type === "events") {
          const evs = (msg.events as GatewayEvent[]) ?? [];
          if (this.eventHandler) this.eventHandler(evs);
          else this.early.push(...evs);
        } else if (msg.type === "error") {
          const e = (msg.error ?? {}) as { code?: string; message?: string };
          this.lastError = `${e.code}: ${e.message}`;
          fail(this.lastError);
        }
      };
      ws.onerror = () => fail("websocket error");
      ws.onclose = (ev) => {
        clearTimeout(timer);
        fail(`closed (${ev.code} ${ev.reason})`);
        if (this.ws === ws) {
          this.ws = null;
          this.welcome = null;
          this.failPending("connection closed");
          if (ev.code === 4001) this.lastError = "auth refused";
          this.scheduleReconnect();
        }
      };
    });
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.reconnectTimer) return;
    const base = Math.min(60_000, 1000 * 2 ** this.attempts);
    const delay = base * (0.75 + Math.random() * 0.5);
    this.attempts += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.open().catch((e) => {
        this.lastError = (e as Error).message;
        this.scheduleReconnect();
      });
    }, delay);
  }

  private failPending(reason: string): void {
    for (const [id, p] of this.pending) {
      clearTimeout(p.timer);
      p.reject(new GatewayCallError("disconnected", reason));
      this.pending.delete(id);
    }
  }

  private saveTools(): void {
    try {
      mkdirSync(dirname(this.toolCache), { recursive: true });
      writeFileSync(this.toolCache, JSON.stringify(this.tools, null, 1));
    } catch { /* cache is best effort */ }
  }
}
