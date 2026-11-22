#!/usr/bin/env python3
"""E12 step 2: feed the smelting column's ore hoppers by belt from burner drills.

Route (found by search, wreckage cleared): x=-30.5 from the iron patch south to y=2.5,
west to x=-39.5, north to the head at y=-1.5. Two burner inserters lift ore from the
belt end into the left/right ore hoppers. Materials are made by the agents.
"""

import json
import threading
import time

import actions as A
import behaviors as B
import layouts as L
import plans as P
from belts import E, W
from driver import Driver

ROUTE = [{"x": -30.5, "y": -26.5}, {"x": -30.5, "y": 2.5}, {"x": -39.5, "y": 2.5}, {"x": -39.5, "y": -1.5}]
COLUMN = "smelting_column-1"


def main() -> None:
    d = Driver("e12-ore-line")
    print("transcript:", d.path, flush=True)
    t0 = time.time()

    def log(msg):
        print(f"[{time.time() - t0:5.0f}s] {msg}", flush=True)

    belt = L.belt_route(ROUTE)
    drills = L.drills_along(d, belt[:12], "iron-ore", 6)
    inserters = [L.Item("burner-inserter", {"x": -40.5, "y": -1.5}, E, "hopper-lift-left", fuel=10),
                 L.Item("burner-inserter", {"x": -38.5, "y": -1.5}, W, "hopper-lift-right", fuel=10)]
    items = belt + drills + inserters
    log(f"plan: {len(belt)} belts, {len(drills)} drills, 2 inserters")

    # Materials, in parallel: agent_1 belts + inserters, agent_3 drills.
    out = {}

    def agent1():
        need_plates = len(belt) * 2 + 2 * 2
        have = A.inventory(d, "agent_1").get("iron-plate", 0)
        for f in ({"x": -25, "y": -31}, {"x": -26, "y": -39}, {"x": -24, "y": -38}):
            if have >= need_plates:
                break
            try:
                have += B.collect(d, "agent_1", f, "iron-plate", None)["collected"]["iron-plate"]
            except A.ActionError:
                pass
        B.craft(d, "agent_1", "iron-gear-wheel", len(belt) // 2 + 2 + 1)
        B.craft(d, "agent_1", "transport-belt", (len(belt) + 1) // 2)
        B.craft(d, "agent_1", "burner-inserter", 2)
        out["agent_1"] = A.inventory(d, "agent_1")

    def agent3():
        B.gather(d, "agent_3", "stone", 5 * len(drills), 3)
        B.craft(d, "agent_3", "stone-furnace", len(drills))
        B.collect(d, "agent_3", {"x": -39.5, "y": -13.5}, "iron-plate", 9 * len(drills))
        B.craft(d, "agent_3", "iron-gear-wheel", 3 * len(drills))
        B.craft(d, "agent_3", "burner-mining-drill", len(drills))
        out["agent_3"] = A.inventory(d, "agent_3")

    ts = [threading.Thread(target=f, name=n) for f, n in ((agent1, "agent_1"), (agent3, "agent_3"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log(f"materials: {json.dumps(out)}")

    plan = P.register_plan(d, "agent_2", "ore_line", items, {"ore": "iron-ore", "feeds": COLUMN})
    log(f"ghosted {plan}")
    res = {}

    def build(agent):
        res[agent] = P.build_plan(d, agent, plan["plan_id"])

    ts = [threading.Thread(target=build, args=(a,), name=a) for a in ("agent_1", "agent_3")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log(f"built: {json.dumps({a: {k: r[k] for k in ('built_now', 'already_built_skipped', 'errors', 'still_missing')} for a, r in res.items()})}")

    up = B.upkeep(d, "agent_2", min_coal=8, fill_to=10)
    log(f"upkeep: refuelled {up['refuelled']}, skipped {up['skipped']}")

    # Verify: ore on the belt, ore reaching the hoppers, plates at the collector
    col0 = sum((P.plan_status(d, COLUMN)["collector"] or {}).values())
    for i in range(12):
        time.sleep(15)
        st = P.plan_status(d, COLUMN)
        drill_states = [s["status"] for s in B.structures(d) if s["name"] == "burner-mining-drill"
                        and any(A.dist(s["position"], dr.pos) < 0.1 for dr in drills)]
        log(f"hoppers={st['hoppers']} collector={st['collector']} furnaces={st['furnaces']} "
            f"drills={ {s: drill_states.count(s) for s in set(drill_states)} }")
    col1 = sum((P.plan_status(d, COLUMN)["collector"] or {}).values())
    result = {"plan_id": plan["plan_id"], "plates_added_3min": col1 - col0}
    d.log("result", **result)
    log(f"RESULT {json.dumps(result)}")
    d.close()


if __name__ == "__main__":
    main()
