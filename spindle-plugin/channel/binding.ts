/**
 * Process-wide slot for the running FactorioChannel. pi's extension loader can
 * import the extension more than once, so module state is not shared; a
 * Symbol.for slot on globalThis is (same as the gothmud and telegram bindings).
 */

import type { FactorioChannel } from "./channel";

const KEY = Symbol.for("@spindle/factorio-binding");
type Slot = { [KEY]?: { channel: FactorioChannel | null } };

function slot() {
  const g = globalThis as unknown as Slot;
  if (!g[KEY]) g[KEY] = { channel: null };
  return g[KEY]!;
}

export function bindFactorioChannel(ch: FactorioChannel | null): void {
  slot().channel = ch;
}

export function getFactorioChannel(): FactorioChannel | null {
  return slot().channel;
}
