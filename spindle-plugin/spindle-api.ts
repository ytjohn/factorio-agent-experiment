/**
 * How this plugin reaches spindle-next, without importing it at run time.
 *
 * Spindle publishes its public API (src/api.ts) on a process-wide slot before
 * it loads plugins; everything here looks it up when called, so the channel
 * (loaded by spindle) and the extension (loaded by pi's own module loader)
 * share one copy of spindle's state. Same pattern as the gothmud plugin.
 * Types come from spindle-next through the `spindle/api` path alias.
 */

import type * as Spindle from "spindle/api";

type Api = typeof Spindle;
const KEY = Symbol.for("@spindle/api");

export function spindle(): Api {
  const api = (globalThis as unknown as { [KEY]?: Api })[KEY];
  if (!api) throw new Error("[factorio] spindle's API is not published; run this inside spindle-next (agent.yaml plugins:).");
  return api;
}

export type { AgentConfig, Channel, ChannelHost, ChannelLiveness, ChannelPlugin, Origin, SpindlePlugin } from "spindle/api";

const late = <K extends keyof Api>(name: K): Api[K] =>
  ((...args: unknown[]) => (spindle()[name] as (...a: unknown[]) => unknown)(...args)) as Api[K];

export const sendUserMessageFrom = late("sendUserMessageFrom");
export const requestStopAfterTurn = late("requestStopAfterTurn");
export const setQueuedHandler = late("setQueuedHandler");
export const isMainSession = late("isMainSession");
export const origin = late("origin");
export const deliver = late("deliver");
export const hasDestination = late("hasDestination");
