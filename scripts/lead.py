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

Work within the explore budget you are given. When the mission is met or the budget is spent and \
all agents have reported, call `finish` with a short summary of what was found and where."""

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
                          "note": {"type": "string", "description": "One short sentence shown in game chat."}}},
     "strict": True},
    {"name": "wait_for_reports",
     "description": "Block until at least one running behavior finishes (or timeout), then return the new reports.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["timeout_s"],
                      "properties": {"timeout_s": {"type": "number", "description": "Seconds to wait, 10-300"}}},
     "strict": True},
    {"name": "finish", "description": "End the expedition with a short summary.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["summary"],
                      "properties": {"summary": {"type": "string"}}},
     "strict": True},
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
        self.explores = 0

    def say(self, text: str) -> None:
        msg = text.replace("]==]", "] ==]").replace("\n", " ")
        self.d.lua(f"game.print('[Lead] ' .. [==[{msg}]==], {{color={{r=1,g=0.8,b=0.3}}}}) rcon.print('1')")

    def positions(self) -> dict:
        res = self.d.call("agent", "list_agents", log=False)["result"]
        return {a["interface_name"]: {"x": round(a["position"]["x"], 1), "y": round(a["position"]["y"], 1)} for a in res}

    def list_agents(self) -> dict:
        pos = self.positions()
        return {"agents": [{"agent": a, "tag": f"Agent-{a.split('_')[1]}", "position": pos.get(a),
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
        return {"reports": out, "still_running": sorted(self.busy)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mission", default="Find new iron, copper, coal and oil patches in directions that are "
                                         "not yet charted, using all three agents.")
    ap.add_argument("--max-explores", type=int, default=9)
    ap.add_argument("--max-turns", type=int, default=30)
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    a = ap.parse_args()

    d = Driver("lead")
    fleet = Fleet(d)
    client = anthropic.Anthropic()
    print("transcript:", d.path, flush=True)
    messages = [{"role": "user", "content": f"Mission: {a.mission}\nExplore budget: {a.max_explores} explore "
                                            f"calls in total. Agents: {', '.join(fleet.agents)}. Start by looking "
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
        for b in resp.content:
            if b.type != "tool_use":
                continue
            args = b.input
            if b.name == "list_agents":
                out = fleet.list_agents()
            elif b.name == "world_summary":
                out = fleet.world_summary()
            elif b.name == "explore":
                out = fleet.explore(args["agent"], args["heading_deg"], args["max_distance"], args["stop_on"],
                                    args["note"], a.max_explores)
            elif b.name == "wait_for_reports":
                out = fleet.wait_for_reports(args["timeout_s"])
            elif b.name == "finish":
                finished = args["summary"]
                out = {"ok": True}
            else:
                out = {"error": f"unknown tool {b.name}"}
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
