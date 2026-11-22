#!/usr/bin/env python3
"""E11 step 1: one agent builds a burner mining drill from nothing, by hand.

    scripts/e11_first_drill.py [agent]

Chain: stone -> 2 stone furnaces; coal; iron ore; place a furnace by the iron
patch and smelt 9 plates; craft 3 gears + drill; place the drill on coal and
fuel it. Uses known patches from world memory nearest spawn. Every step logs
its timing and the agent's inventory.
"""

import json
import sys
import time

import actions as A
from driver import Driver
from world import World

AGENT = sys.argv[1] if len(sys.argv) > 1 else "agent_1"


def nearest_patch(world: World, name: str, origin=(0, 0)) -> dict:
    ps = [p for p in world.patches() if p["name"] == name and p["tiles"] >= 50]
    return min(ps, key=lambda p: (p["center"]["x"] - origin[0]) ** 2 + (p["center"]["y"] - origin[1]) ** 2)


def main() -> None:
    d = Driver(f"e11-first-drill-{AGENT}")
    print("transcript:", d.path, flush=True)
    world = World.load()
    stone, coal, iron = (nearest_patch(world, n) for n in ("stone", "coal", "iron-ore"))
    print("patches:", {p["name"]: p["center"] for p in (stone, coal, iron)}, flush=True)
    t_start = time.time()
    tick0 = d.tick()

    def step(name, fn):
        t = time.time()
        out = fn()
        inv = A.inventory(d, AGENT)
        rec = {"step": name, "secs": round(time.time() - t, 1), "out": out, "inventory": inv}
        d.log("step", **rec)
        print(f"[{time.time() - t_start:6.1f}s] {name}: {json.dumps(out)[:160]}  inv={inv}", flush=True)
        return out

    step("inventory at start", lambda: A.inventory(d, AGENT))
    step("walk to stone", lambda: A.goto_resource(d, AGENT, "stone", stone["center"]))
    step("mine 10 stone", lambda: A.mine(d, AGENT, "stone", 10))
    step("craft 2 stone-furnace", lambda: A.craft(d, AGENT, "stone-furnace", 2))
    step("walk to coal", lambda: A.goto_resource(d, AGENT, "coal", coal["center"]))
    step("mine 8 coal", lambda: A.mine(d, AGENT, "coal", 8))
    step("walk to iron", lambda: A.goto_resource(d, AGENT, "iron-ore", iron["center"]))
    step("mine 9 iron-ore", lambda: A.mine(d, AGENT, "iron-ore", 9))

    here = A.position(d, AGENT)
    spot = A.free_spot(d, "stone-furnace", {"x": here["x"] + 3, "y": here["y"]})
    furnace = step("place stone-furnace", lambda: A.place(d, AGENT, "stone-furnace", spot))["position"]
    step("fuel furnace (3 coal)", lambda: A.put(d, AGENT, "stone-furnace", furnace, "fuel", "coal", 3))
    step("load 9 iron-ore", lambda: A.put(d, AGENT, "stone-furnace", furnace, "input", "iron-ore", 9))

    def wait_smelt():
        t = time.time()
        while time.time() - t < 90:
            st = A.entity_state(d, "stone-furnace", furnace)
            if (st.get("output") or {}).get("iron-plate", 0) >= 9:
                return st
            time.sleep(2)
        raise A.ActionError(f"smelting incomplete: {st}")
    step("smelt 9 plates", wait_smelt)
    step("take 9 iron-plate", lambda: A.take(d, AGENT, "stone-furnace", furnace, "output", "iron-plate", 9))
    step("craft 3 iron-gear-wheel", lambda: A.craft(d, AGENT, "iron-gear-wheel", 3))
    step("craft burner-mining-drill", lambda: A.craft(d, AGENT, "burner-mining-drill", 1))

    step("walk to coal", lambda: A.goto_resource(d, AGENT, "coal", coal["center"]))
    here = A.position(d, AGENT)
    coal_tile = A.nearest_resource(d, AGENT, "coal", {"x": here["x"] + 3, "y": here["y"]}, radius=8)
    spot = A.free_spot(d, "burner-mining-drill", coal_tile, radius=4)
    drill = step("place burner-mining-drill", lambda: A.place(d, AGENT, "burner-mining-drill", spot))["position"]
    step("fuel drill (2 coal)", lambda: A.put(d, AGENT, "burner-mining-drill", drill, "fuel", "coal", 2))
    time.sleep(3)
    step("drill state", lambda: A.entity_state(d, "burner-mining-drill", drill))

    summary = {"agent": AGENT, "wall_s": round(time.time() - t_start, 1), "game_ticks": d.tick() - tick0,
               "furnace": furnace, "drill": drill, "inventory": A.inventory(d, AGENT)}
    d.log("summary", **summary)
    print(json.dumps(summary))
    d.close()


if __name__ == "__main__":
    main()
