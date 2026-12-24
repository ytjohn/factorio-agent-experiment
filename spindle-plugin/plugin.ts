/**
 * The Factorio gateway as a spindle plugin.
 *
 * agent.yaml:
 *
 *   plugins:
 *     - module: ../../spindle-plugin/plugin.ts     # from agents/<name>/
 *   channels:
 *     factorio:
 *       controller: lead-a                       # token in ~/.config/factorio-agents/lead-a.env
 *       gateway_url: ws://127.0.0.1:27100        # optional
 *
 * `channel/` holds the websocket to the gateway (scripts/gateway.py) and turns its
 * events into turns; `extension/` registers fac_* tools from the gateway's tool list,
 * plus fac_wait. See docs/gateway.md.
 */

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ChannelPlugin, SpindlePlugin } from "./spindle-api";

const here = dirname(fileURLToPath(import.meta.url));

const factorio: ChannelPlugin = {
  key: "factorio",
  label: "Factorio",
  order: 250,
  async create(channelConfig, host) {
    const { FactorioChannel } = await import("./channel/channel");
    const ch = new FactorioChannel({ agentDir: host.agentDir, config: channelConfig as Record<string, unknown> });
    // Connect now, before the session exists: the extension registers one tool per
    // gateway tool when pi builds the session, so the tool list must be known.
    await ch.connectForTools();
    return ch;
  },
  extensionPaths: () => [join(here, "extension")],
};

const plugin: SpindlePlugin = { name: "factorio", requiresApi: "1.0", channels: [factorio] };
export default plugin;
