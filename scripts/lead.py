#!/usr/bin/env python3
"""E10: one Claude session ("expedition lead") directing several embodied agents.

    doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY -- \\
        .venv/bin/python scripts/lead.py --mission "..." [--max-explores 9] [--max-turns 30]

Tools: list_agents, world_summary, explore (non-blocking), wait_for_reports,
finish. Behaviors run in background threads (explore_leg + SharedWorld from
E9). Decisions are echoed to in-game chat. Transcript: runs/<stamp>-lead.jsonl.
"""

import argparse
import json
import math
import queue
import threading
import time

import anthropic

from driver import Driver
import actions as A
import behaviors as B
import plans as PL
from explore_leg import explore_leg
from explorers import SharedWorld

MODEL = "claude-opus-5-5"
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ, PRICE_CACHE_WRITE = 4.0, 20.0, 0.20, 5.0  # $/MTok (cache write ~1.25x)

SYSTEM = """You are the expedition lead for a small team of embodied engineer agents in a Factorio \
world (enemies are disabled). You direct their movement with behaviors; you do not move them tile by tile.

Coordinates: x grows east, y grows south. Spawn is near (0, 0). Headings are degrees: 0 = east, \
90 = south, 180 = west, 270 = north.

`explore` starts an explore_leg for one agent and returns immediately. The agent walks in about \
64-tile legs toward the heading, scanning newly charted map, and stops on its own when it finds a \
new resource patch (filtered by stop_on), gets blocked by water, gets stuck, or reaches max_distance. \
Its report arrives later through `wait_for_reports`. Keep idle agents busy: after a report, decide \
that agent's next move. Several agents can explore at once; spread them into different, \
uncharted directions rather than overlapping. Stone is very common: leave it out of stop_on unless \
the mission needs stone.

Each `explore` call has a short `note` that is shown to the human watching in game chat. Write it \
as a brief, plain sentence about why (e.g. "Nothing charted past 300 tiles south-east yet").

Building and production (measured in this world):
- Agents hand-mine at about 2 s per item and must stand on the patch; `gather` walks there and mines.
  `gather` with resource "wood" chops trees (4 wood each).
- burner-mining-drill = 3 iron-plate + 3 iron-gear-wheel + 1 stone-furnace (9 plates + 5 stone in total).
  iron-gear-wheel = 2 iron-plate; stone-furnace = 5 stone; wooden-chest = 2 wood; iron-chest = 8 iron-plate.
  `craft` makes intermediates automatically only if you ask for them; craft gears and furnaces first.
- Plates can only be made in a placed, fuelled furnace: `smelt` uses an idle furnace near the agent or places
  one from the agent's inventory. About 0.075 coal per plate.
- A burner drill stops after dropping one item unless something is at its output, so `build_drill` always
  places a chest (any patch) or a furnace (iron/copper ore: it smelts plates directly) at the drill's output.
  A drill burns about 1 coal per 27 s; fuel lasts a few minutes, so refuel or have coal on hand.
  On coal, output "pair" places two drills facing each other (needs 2 drills): each feeds the other's fuel,
  so they keep running with no refuelling. A pair stockpiles coal in its own fuel slots; collect coal from
  a chest drill instead.
- `collect` takes items from a chest or furnace output; `refuel` adds coal to a drill or furnace.
- Behaviors fail with a clear error (e.g. missing items); read it, fix the cause, and try again.
- Agents carry their own inventories; one agent can't use another's items. Plan who carries what.
- Technology: some early technologies complete by themselves when something is produced (e.g. crafting a
  lab triggers automation-science-pack). world_summary shows researched technology, what comes next and how;
  wait_for_reports announces research_completed with the recipes it unlocked. Use `recipe` to look up anything
  not listed above before planning to make it.
- Layouts: find_site -> plan_layout (ghosts appear in game) -> agents craft the bill of materials -> build_plan
  (several agents in parallel) -> load_plan -> plan_status. A smelting_column with n furnaces per side needs
  2n stone furnaces, 4n+5 burner inserters, 4n+10 belts (2n+6 per feed side + 2n output) and 5 wooden chests,
  i.e. roughly (8n+18) gears and plates' worth of iron, 10n stone and 10 wood, plus ~6 coal per furnace and
  10 per output/hopper inserter to start. Hoppers are fed by agents (load_plan, deposit). Output inserters
  and ore-hopper inserters can't refuel themselves: watch inserters_without_coal in plan_status.
  Use recipe() for exact costs (transport-belt and burner-inserter each = 1 plate + 1 gear).
- Use `deposit` + `collect` to move items between agents through a chest.
- Fuel upkeep is constant: burner drills burn ~1 coal per 27 s. Run `upkeep` with one agent regularly (every
  few minutes, or whenever world_summary shows no_fuel) instead of many single refuels.
- Power and research: a steam plant by the spawn lake (pump (49.5,13.5), boiler, engine) feeds a pole line to two
  labs near (-23,8). The boiler burns coal (upkeep refuels it). Research: craft science packs, load_labs, research.
  Agents' crafting counts for trigger research, like a player's.
- Use `goto` to move an agent somewhere; `explore` is for discovering new map, not travel.
- Keep every agent useful: wait_for_reports lists idle_agents; give each idle agent work that helps the
  mission (gathering coal or stone, refuelling, crafting parts) unless there is genuinely nothing to do.

Each action call takes a short `note` shown in game chat. Work within the action budget. When the mission is \
met or the budget is spent and all agents have reported, call `finish` with a short summary."""

TOOLS = [
    {"name": "list_agents", "description": "List agents: position, whether busy, and their latest report summary.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "world_summary",
     "description": "Known resource patches (id, name, tiles, center, distance from spawn), how far the map is "
                    "charted from spawn in 8 directions, and agent positions.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "explore",
     "description": "Start an explore_leg for an idle agent. Returns immediately; the report comes via wait_for_reports.",
     "input_schema": {"type": "object", "additionalProperties": False,
                      "required": ["agent", "heading_deg", "max_distance", "stop_on", "note"],
                      "properties": {
                          "agent": {"type": "string", "description": "Agent interface name, e.g. agent_1"},
                          "heading_deg": {"type": "number", "description": "0=east, 90=south, 180=west, 270=north"},
                          "max_distance": {"type": "number", "description": "Tiles of straight-line travel, 64-800"},
                          "stop_on": {"type": "array", "items": {"type": "string"},
                                      "description": "Resource names that should stop the agent when newly found, "
                                                     "e.g. ['iron-ore','copper-ore','coal','crude-oil']. "
                                                     "Empty list = stop on any new resource."},
                          "note": {"type": "string", "description": "One short sentence shown in game chat."}}}},
    {"name": "wait_for_reports",
     "description": "Block until at least one running behavior finishes (or timeout), then return the new reports.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["timeout_s"],
                      "properties": {"timeout_s": {"type": "number", "description": "Seconds to wait, 10-300"}}}},
    {"name": "recipe",
     "description": "Look up a recipe: ingredients, craft seconds, whether it is unlocked, whether agents can hand-craft it, "
                    "and which technology unlocks it.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["name"],
                      "properties": {"name": {"type": "string", "description": "Recipe name, e.g. lab, electronic-circuit"}}}},
    {"name": "find_site",
     "description": "Find the nearest place (spiralling out from `near`) where a layout fits: clear ground, no ore under it. "
                    "Returns an origin to pass to plan_layout.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["layout", "n_per_side", "near"],
                      "properties": {"layout": {"type": "string", "enum": ["smelting_column"]},
                                     "n_per_side": {"type": "integer", "description": "Furnaces per side, 1-12"},
                                     "near": {"type": "object", "additionalProperties": False, "required": ["x", "y"],
                                              "properties": {"x": {"type": "number"}, "y": {"type": "number"}}}}}},
    {"name": "plan_layout",
     "description": "Place a layout as ghosts (a visible plan in game) and record it. Returns plan_id, bill of materials "
                    "and the coal needed to start it. Agents then fill it with build_plan.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["layout", "origin", "n_per_side", "ore"],
                      "properties": {"layout": {"type": "string", "enum": ["smelting_column"]},
                                     "origin": {"type": "object", "additionalProperties": False, "required": ["x", "y"],
                                                "properties": {"x": {"type": "number"}, "y": {"type": "number"}}},
                                     "n_per_side": {"type": "integer"},
                                     "ore": {"type": "string", "enum": ["iron-ore", "copper-ore"]}}}},
    {"name": "plan_status",
     "description": "A plan's progress: entities still missing (by item), furnace states, hopper and collector contents, "
                    "inserters out of coal.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["plan_id"],
                      "properties": {"plan_id": {"type": "string"}}}},
    {"name": "research",
     "description": "Queue a technology for research in the labs (they need power and science packs: load_labs).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["technology"],
                      "properties": {"technology": {"type": "string"}}}},
    {"name": "finish", "description": "End the expedition with a short summary.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["summary"],
                      "properties": {"summary": {"type": "string"}}}},
]

def _action_tool(name, desc, props, required):
    props = {"agent": {"type": "string", "description": "Agent interface name, e.g. agent_1"}, **props,
             "note": {"type": "string", "description": "One short sentence shown in game chat."}}
    return {"name": name, "description": desc + " Runs in the background; the report comes via wait_for_reports.",
            "input_schema": {"type": "object", "additionalProperties": False,
                             "required": ["agent", *required, "note"], "properties": props}}


POS = {"type": "object", "additionalProperties": False, "required": ["x", "y"],
       "properties": {"x": {"type": "number"}, "y": {"type": "number"}}}
TOOLS += [
    _action_tool("goto", "Walk an agent to a place (use this for travel, not explore).",
                 {"x": {"type": "number"}, "y": {"type": "number"}}, ["x", "y"]),
    _action_tool("gather", "Walk to a patch and hand-mine items (iron-ore, copper-ore, coal, stone, or wood from trees).",
                 {"resource": {"type": "string", "enum": ["iron-ore", "copper-ore", "coal", "stone", "wood"]},
                  "count": {"type": "integer", "description": "Items to mine, 1-100"},
                  "patch_id": {"type": ["integer", "null"], "description": "Patch id, or null for the nearest"}},
                 ["resource", "count", "patch_id"]),
    _action_tool("craft", "Hand-craft items from the agent's own inventory.",
                 {"recipe": {"type": "string"}, "count": {"type": "integer"}}, ["recipe", "count"]),
    _action_tool("smelt", "Smelt ore from the agent's inventory into plates and take them back (max 50).",
                 {"ore": {"type": "string", "enum": ["iron-ore", "copper-ore"]}, "count": {"type": "integer"}},
                 ["ore", "count"]),
    _action_tool("build_drill", "Place a burner mining drill on a patch with a chest or furnace at its output, and fuel it. "
                                "output 'pair' (coal patches only) needs 2 drills and feeds them into each other. "
                                "Otherwise needs a burner-mining-drill, the output item (wooden-chest/iron-chest or stone-furnace) and coal.",
                 {"patch_id": {"type": "integer"}, "output": {"type": "string", "enum": ["chest", "furnace", "pair"]},
                  "fuel": {"type": "integer", "description": "Coal for the drill, 2-10"}},
                 ["patch_id", "output", "fuel"]),
    _action_tool("build_plan", "Fill a plan's ghosts with entities from this agent's inventory (nearest first). "
                               "Several agents can build the same plan at once.",
                 {"plan_id": {"type": "string"}}, ["plan_id"]),
    _action_tool("load_plan", "Fuel a built plan's burner inserters and stock its hoppers from this agent's inventory "
                              "(coal per side defaults to 6 per furnace; ore per side as given).",
                 {"plan_id": {"type": "string"}, "ore_per_side": {"type": "integer"}}, ["plan_id", "ore_per_side"]),
    _action_tool("deposit", "Put items from this agent's inventory into the chest at a position (hand items to "
                            "another agent, who can collect them).",
                 {"position": POS, "item": {"type": "string"}, "count": {"type": "integer"}}, ["position", "item", "count"]),
    _action_tool("upkeep", "One maintenance round: refuel every drill, furnace and burner inserter that is low on coal, "
                           "fetching coal from the coal chest as needed. Prefer this over many single refuels.",
                 {"min_coal": {"type": "integer", "description": "Refuel entities below this (default 4)"}}, ["min_coal"]),
    _action_tool("load_labs", "Split this agent's science packs between all labs.",
                 {"pack": {"type": "string", "description": "e.g. automation-science-pack"}}, ["pack"]),
    _action_tool("collect", "Take items from the chest or furnace output at a position (count null = all).",
                 {"position": POS, "item": {"type": "string"}, "count": {"type": ["integer", "null"]}},
                 ["position", "item", "count"]),
    _action_tool("refuel", "Put coal from the agent's inventory into a drill or furnace.",
                 {"position": POS, "coal": {"type": "integer"}}, ["position", "coal"]),
]


def compact(r: dict) -> dict:
    """Report as the LLM sees it: outcome and findings, not the leg-by-leg trace."""
    out = {k: r.get(k) for k in ("agent", "stop_reason", "start", "end", "distance", "chunks_scanned", "errors")}
    out["params"] = {k: r.get("params", {}).get(k) for k in ("heading_deg", "max_distance")}
    out["discoveries"] = [{"id": p["id"], "name": p["name"], "tiles": p["tiles"], "amount": p["amount"],
                           "center": p["center"]} for p in r.get("discoveries", [])]
    turned = [l for l in r.get("legs", []) if l.get("tried")]
    if turned:
        out["turns"] = [l["tried"] for l in turned]
    for k in ("unsticks",):
        if r.get(k):
            out[k] = r[k]
    return out


class Fleet:
    def __init__(self, d: Driver):
        self.d = d
        agents = [a["interface_name"] for a in d.call("agent", "list_agents", log=False)["result"]]
        self.world = SharedWorld(d, agents)
        self.world.active = set()  # only exploring agents receive discoveries
        self.busy: dict[str, dict] = {}
        self.latest: dict[str, dict] = {}
        self.reports: queue.Queue = queue.Queue()
        self.agents = agents
        self.explores = 0  # counts every started behavior (explore or action)

    def say(self, text: str) -> None:
        msg = text.replace("]==]", "] ==]").replace("\n", " ")
        self.d.lua(f"game.print('[Lead] ' .. [==[{msg}]==], {{color={{r=1,g=0.8,b=0.3}}}}) rcon.print('1')")

    def positions(self) -> dict:
        res = self.d.call("agent", "list_agents", log=False)["result"]
        return {a["interface_name"]: {"x": round(a["position"]["x"], 1), "y": round(a["position"]["y"], 1)} for a in res}

    def list_agents(self) -> dict:
        pos = self.positions()
        return {"agents": [{"agent": a, "tag": f"Agent-{a.split('_')[1]}", "position": pos.get(a),
                            "inventory": A.inventory(self.d, a),
                            "busy": a in self.busy,
                            **({"busy_with": self.busy[a]} if a in self.busy else {}),
                            "latest_report": self.latest.get(a)} for a in self.agents]}

    def world_summary(self) -> dict:
        with self.world.lock:
            patches = self.world.world.patches()
            charted = list(self.world.world.charted)
        reach = {}
        names = ["east", "south-east", "south", "south-west", "west", "north-west", "north", "north-east"]
        for cx, cy in charted:
            x, y = cx * 32 + 16, cy * 32 + 16
            b = names[int(((math.degrees(math.atan2(y, x)) + 22.5) % 360) // 45)]
            reach[b] = max(reach.get(b, 0), int(math.hypot(x, y)))
        return {"charted_chunks": len(charted),
                "charted_reach_from_spawn_tiles": {n: reach.get(n, 0) for n in names},
                "patches": [{"id": p["id"], "name": p["name"], "tiles": p["tiles"], "center": p["center"],
                             "distance_from_spawn": int(math.hypot(p["center"]["x"], p["center"]["y"]))}
                            for p in patches],
                "structures": B.structures(self.d),
                "technology": self.tech_summary(),
                "agents": self.positions()}

    def explore(self, agent: str, heading_deg: float, max_distance: float, stop_on: list, note: str,
                budget: int) -> dict:
        if agent not in self.agents:
            return {"error": f"unknown agent {agent}"}
        if agent in self.busy:
            return {"error": f"{agent} is busy", "busy_with": self.busy[agent]}
        if self.explores >= budget:
            return {"error": "explore budget spent"}
        max_distance = max(64.0, min(800.0, float(max_distance)))
        self.explores += 1
        self.busy[agent] = {"heading_deg": heading_deg, "max_distance": max_distance, "stop_on": stop_on}
        with self.world.lock:
            self.world.active.add(agent)
            self.world.inbox.setdefault(agent, [])
            self.world.enemy_inbox.setdefault(agent, [])
        self.say(f"Agent-{agent.split('_')[1]}: {note}")

        def run():
            try:
                r = explore_leg(self.d, agent, heading_deg, max_distance, 64, set(stop_on) or None, world=self.world)
            except Exception as exc:
                r = {"agent": agent, "stop_reason": "error", "errors": [repr(exc)]}
                self.world.finish(agent)
            c = compact(r)
            self.latest[agent] = c
            self.busy.pop(agent, None)
            self.reports.put(c)
            found = ", ".join(f"{p['name']} ({p['tiles']} tiles)" for p in c["discoveries"]) or "nothing new"
            self.say(f"Agent-{agent.split('_')[1]} {c['stop_reason']} after {c.get('distance')} tiles: {found}")

        threading.Thread(target=run, name=agent, daemon=True).start()
        return {"started": True, "agent": agent, "explores_used": self.explores, "explores_left": budget - self.explores}

    def tech_summary(self) -> dict:
        t = B.technology(self.d)
        self.known_tech = {x["name"] for x in t["researched"]}
        return {"researched": [x["name"] for x in t["researched"]], "current_research": t["current"],
                "next": t["next"], "recipes_unlocked_by_research": sorted({r for x in t["researched"] for r in x["unlocks"]})}

    def new_research(self) -> list:
        """Technologies researched since the lead last looked (trigger techs complete on their own)."""
        t = B.technology(self.d)
        known = getattr(self, "known_tech", None)
        now = {x["name"]: x for x in t["researched"]}
        self.known_tech = set(now)
        if known is None:
            return []
        fresh = [now[n] for n in sorted(set(now) - known)]
        for x in fresh:
            self.say(f"Research complete: {x['name']} (unlocks {', '.join(x['unlocks']) or 'nothing new'})")
        return fresh

    def start(self, kind: str, agent: str, params: dict, note: str, fn, budget: int) -> dict:
        """Run a blocking behavior for an idle agent in a background thread."""
        if agent not in self.agents:
            return {"error": f"unknown agent {agent}"}
        if agent in self.busy:
            return {"error": f"{agent} is busy", "busy_with": self.busy[agent]}
        if self.explores >= budget:
            return {"error": "action budget spent"}
        self.explores += 1
        self.busy[agent] = {"action": kind, **params}
        self.say(f"Agent-{agent.split('_')[1]}: {note}")

        def run():
            t0 = time.time()
            try:
                r = {"agent": agent, "action": kind, "ok": True, **fn()}
            except Exception as exc:
                r = {"agent": agent, "action": kind, "ok": False, "error": str(exc)[:400],
                     "inventory": A.inventory(self.d, agent)}
            r["secs"] = round(time.time() - t0)
            self.latest[agent] = r
            self.busy.pop(agent, None)
            self.reports.put(r)
            self.say(f"Agent-{agent.split('_')[1]} {kind}: " + ("done" if r["ok"] else "failed: " + r["error"][:120]))

        threading.Thread(target=run, name=agent, daemon=True).start()
        return {"started": True, "agent": agent, "action": kind, "actions_used": self.explores,
                "actions_left": budget - self.explores}

    def wait_for_reports(self, timeout_s: float) -> dict:
        if not self.busy and self.reports.empty():
            return {"reports": [], "note": "no behaviors running"}
        timeout_s = max(10.0, min(300.0, float(timeout_s)))
        out = []
        try:
            out.append(self.reports.get(timeout=timeout_s))
            while True:
                out.append(self.reports.get_nowait())
        except queue.Empty:
            pass
        fresh = self.new_research()
        return {"reports": out, "still_running": sorted(self.busy),
                **({"research_completed": fresh} if fresh else {}),
                "idle_agents": sorted(a for a in self.agents if a not in self.busy)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mission", default="Find new iron, copper, coal and oil patches in directions that are "
                                         "not yet charted, using all three agents.")
    ap.add_argument("--max-explores", "--max-actions", dest="max_explores", type=int, default=9)
    ap.add_argument("--max-turns", type=int, default=30)
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    a = ap.parse_args()

    d = Driver("lead")
    fleet = Fleet(d)
    client = anthropic.Anthropic()
    print("transcript:", d.path, flush=True)
    messages = [{"role": "user", "content": f"Mission: {a.mission}\nAction budget: {a.max_explores} behavior "
                                            f"calls (explore and build actions) in total. Agents: {', '.join(fleet.agents)}. Start by looking "
                                            f"at the world and the agents."}]
    cost = 0.0
    finished = None
    fleet.say(f"Expedition lead online. Mission: {a.mission}")

    for turn in range(1, a.max_turns + 1):
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages,
            cache_control={"type": "ephemeral"},
            output_config={"effort": a.effort},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        u = resp.usage
        cost += (u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT
                 + (u.cache_read_input_tokens or 0) * PRICE_CACHE_READ
                 + (u.cache_creation_input_tokens or 0) * PRICE_CACHE_WRITE) / 1e6
        d.log("llm", turn=turn, stop_reason=resp.stop_reason, model=resp.model,
              usage={"in": u.input_tokens, "out": u.output_tokens, "cache_read": u.cache_read_input_tokens,
                     "cache_write": u.cache_creation_input_tokens}, cost_so_far=round(cost, 4),
              content=[b.model_dump() for b in resp.content if b.type in ("text", "tool_use")])
        for b in resp.content:
            if b.type == "text" and b.text.strip():
                print(f"[turn {turn}] lead: {b.text.strip()}", flush=True)
        if resp.stop_reason == "refusal":
            print("refused:", resp.stop_details)
            break
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            messages.append({"role": "user", "content": "Continue with the tools. Call finish when done."})
            continue

        results = []
        finish_box: list = []
        schemas = {t["name"]: t["input_schema"] for t in TOOLS}
        for b in resp.content:
            if b.type != "tool_use":
                continue
            args = b.input if isinstance(b.input, dict) else {}
            missing = [k for k in schemas.get(b.name, {}).get("required", []) if k not in args]
            if b.name not in schemas or missing:
                out = {"error": f"unknown tool {b.name}" if b.name not in schemas else f"missing fields: {missing}"}
                print(f"[turn {turn}] {b.name} rejected: {out}", flush=True)
                d.log("tool", turn=turn, name=b.name, input=args, output=out)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out), "is_error": True})
                continue
            def dispatch(name, args):
                out = None
                if name == "list_agents":
                    out = fleet.list_agents()
                elif name == "world_summary":
                    out = fleet.world_summary()
                elif name == "explore":
                    out = fleet.explore(args["agent"], args["heading_deg"], args["max_distance"], args["stop_on"],
                                        args["note"], a.max_explores)
                elif name == "find_site":
                    try:
                        out = PL.find_site(d, args["layout"], int(args["n_per_side"]), args["near"])
                    except Exception as exc:
                        out = {"error": str(exc)[:300]}
                elif name == "plan_layout":
                    try:
                        out = PL.plan_layout(d, fleet.agents[0], args["layout"], args["origin"], int(args["n_per_side"]),
                                             ore=args["ore"])
                        fleet.say(f"Planned {out['plan_id']}: {out['ghosts']} ghosts at {args['origin']}")
                    except Exception as exc:
                        out = {"error": str(exc)[:300]}
                elif name == "plan_status":
                    try:
                        out = PL.plan_status(d, args["plan_id"])
                    except Exception as exc:
                        out = {"error": str(exc)[:300]}
                elif name in ("goto", "gather", "craft", "smelt", "build_drill", "collect", "refuel",
                                "build_plan", "load_plan", "deposit", "upkeep", "load_labs"):
                    ag = args["agent"]
                    params = {k: v for k, v in args.items() if k not in ("agent", "note")}
                    fn = {
                        "goto": lambda: B.goto(d, ag, float(params["x"]), float(params["y"])),
                        "gather": lambda: B.gather(d, ag, params["resource"], int(params["count"]), params["patch_id"]),
                        "craft": lambda: B.craft(d, ag, params["recipe"], int(params["count"])),
                        "smelt": lambda: B.smelt(d, ag, params["ore"], int(params["count"])),
                        "build_drill": lambda: B.build_drill(d, ag, int(params["patch_id"]), params["output"],
                                                             max(2, min(10, int(params["fuel"])))),
                        "collect": lambda: B.collect(d, ag, params["position"], params["item"], params["count"]),
                        "refuel": lambda: B.refuel(d, ag, params["position"], int(params["coal"])),
                        "build_plan": lambda: PL.build_plan(d, ag, params["plan_id"]),
                        "load_plan": lambda: PL.load_plan(d, ag, params["plan_id"], ore_per_side=int(params["ore_per_side"])),
                        "deposit": lambda: B.deposit(d, ag, params["position"], params["item"], int(params["count"])),
                        "upkeep": lambda: B.upkeep(d, ag, int(params.get("min_coal") or 4)),
                        "load_labs": lambda: B.load_labs(d, ag, params["pack"]),
                    }[name]
                    out = fleet.start(name, ag, params, args["note"], fn, a.max_explores)
                elif name == "wait_for_reports":
                    out = fleet.wait_for_reports(args["timeout_s"])
                elif name == "research":
                    out = d.call(fleet.agents[0], "enqueue_research", args["technology"]).get("result")
                elif name == "recipe":
                    out = B.recipe(d, args["name"])
                elif name == "finish":
                    finish_box.append(args["summary"])
                    out = {"ok": True}
                else:
                    out = {"error": f"unknown tool {name}"}
                return out
            try:
                out = dispatch(b.name, args)
            except Exception as exc:
                out = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
            if finish_box:
                finished = finish_box[-1]
            brief = json.dumps(args)[:160]
            print(f"[turn {turn}] {b.name}({brief}) -> {json.dumps(out)[:300]}", flush=True)
            d.log("tool", turn=turn, name=b.name, input=args, output=out)
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out),
                            **({"is_error": True} if isinstance(out, dict) and "error" in out else {})})
        messages.append({"role": "user", "content": results})
        print(f"[turn {turn}] tokens in={u.input_tokens} cache_read={u.cache_read_input_tokens} "
              f"out={u.output_tokens}  cost so far ${cost:.3f}", flush=True)
        if finished is not None:
            break

    # Let anything still walking finish so the world state and memory stay consistent.
    while fleet.busy:
        time.sleep(1)
    fleet.say(f"Expedition finished. {finished or 'Turn limit reached.'}")
    d.log("end", finished=finished, cost=round(cost, 4), explores=fleet.explores)
    print(json.dumps({"finished": finished, "turns": turn, "explores": fleet.explores, "cost_usd": round(cost, 3)}))
    d.close()


if __name__ == "__main__":
    main()
