#!/usr/bin/env python3
"""E11 transfers: agent <-> drill, drill -> ground/chest/furnace, chest/furnace -> agent.

    scripts/e11_transfers.py [agent]

Assumes the state left by e11_first_drill.py: a fuelled coal drill at
(-15, -52) and a stone furnace at (-23, -34) by the iron patch. Each test
logs pass/fail with the observed state; the run continues past failures
where it can.
"""

import json
import sys
import time

import actions as A
from driver import Driver

AGENT = sys.argv[1] if len(sys.argv) > 1 else "agent_1"
COAL_DRILL = {"x": -15, "y": -52}
SMELTER = {"x": -23, "y": -34}
IRON = {"x": -26.8, "y": -32.5}

# Find a position for `name` whose tile footprint covers point (ignoring items lying on the ground there) (px,py) and where it can be placed.
COVER_LUA = """
local s=game.surfaces[1] local proto=prototypes.entity[{name}] local hw,hh=proto.tile_width/2,proto.tile_height/2
local px,py={px},{py} local best,bd=nil,1e9
for cx=math.floor(px)-2,math.ceil(px)+2,0.5 do for cy=math.floor(py)-2,math.ceil(py)+2,0.5 do
  if px>=cx-hw and px<=cx+hw and py>=cy-hh and py<=cy+hh
     and (s.can_place_entity{{name={name},position={{cx,cy}},force='player'}}
          or s.count_entities_filtered{{area={{{{cx-hw,cy-hh}},{{cx+hw,cy+hh}}}},type={{'item-entity','resource'}},invert=true}}==0) then
    local d=(cx-px)^2+(cy-py)^2 if d<bd then bd=d best={{x=cx,y=cy}} end end end end
rcon.print(helpers.table_to_json(best or {{}}))
"""

results = []


def test(d: Driver, name: str, fn):
    t = time.time()
    try:
        detail = fn()
        ok = True
    except Exception as exc:  # record and keep going
        detail, ok = repr(exc), False
    rec = {"test": name, "pass": ok, "secs": round(time.time() - t, 1), "detail": detail,
           "inventory": A.inventory(d, AGENT)}
    results.append(rec)
    d.log("test", **rec)
    print(f"{'PASS' if ok else 'FAIL'} {name} ({rec['secs']}s): {json.dumps(detail)[:240]}\n     inv={rec['inventory']}",
          flush=True)
    return detail if ok else None


def covering_spot(d: Driver, name: str, point: dict) -> dict:
    spot = d.lua(COVER_LUA.format(name=json.dumps(name), px=f"({point['x']})", py=f"({point['y']})"))
    if not spot:
        raise A.ActionError(f"no placeable {name} covering {point}")
    return spot


def main() -> None:
    d = Driver(f"e11-transfers-{AGENT}")
    print("transcript:", d.path, flush=True)

    # T1 ground -> agent
    def t1():
        A.walk(d, AGENT, {"x": COAL_DRILL["x"] - 1, "y": COAL_DRILL["y"] - 2.5}, 60)
        st = A.entity_state(d, "burner-mining-drill", COAL_DRILL)
        before = A.inventory(d, AGENT).get("coal", 0)
        r = A._ok(d.call(AGENT, "pickup_entity", "item-on-ground", st["drop_position"]), "pickup item-on-ground")
        after = A.inventory(d, AGENT).get("coal", 0)
        assert after == before + 1, f"coal {before} -> {after}"
        time.sleep(3)
        return {"pickup": r, "drill_after": A.entity_state(d, "burner-mining-drill", COAL_DRILL)["status"]}
    test(d, "T1 ground item -> agent (pickup_entity item-on-ground)", t1)

    # T2 drill fuel -> agent -> drill
    def t2():
        st = A.entity_state(d, "burner-mining-drill", COAL_DRILL)
        n = (st.get("fuel") or {}).get("coal", 0)
        assert n >= 1, f"drill fuel {st.get('fuel')}"
        A.take(d, AGENT, "burner-mining-drill", COAL_DRILL, "fuel", "coal", 1)
        mid = (A.entity_state(d, "burner-mining-drill", COAL_DRILL).get("fuel") or {}).get("coal", 0)
        A.put(d, AGENT, "burner-mining-drill", COAL_DRILL, "fuel", "coal", 3)
        end = (A.entity_state(d, "burner-mining-drill", COAL_DRILL).get("fuel") or {}).get("coal", 0)
        assert mid == n - 1 and end == mid + 3, f"fuel {n} -> {mid} -> {end}"
        return {"fuel": [n, mid, end]}
    test(d, "T2 drill fuel -> agent -> drill", t2)

    # T3 wood -> wooden chest at the coal drill's drop point
    chest = None

    def t3():
        nonlocal chest
        tree = d.lua("local s=game.surfaces[1] local t=s.find_entities_filtered{type='tree',position={-15,-52},radius=80} "
                     "local best,bd=nil,1e9 for _,e in pairs(t) do local dd=(e.position.x+15)^2+(e.position.y+52)^2 "
                     "if dd<bd then bd=dd best=e end end rcon.print(helpers.table_to_json(best and best.position or {}))")
        A.walk(d, AGENT, tree, 90)
        A.mine(d, AGENT, "tree", 2)
        A.craft(d, AGENT, "wooden-chest", 1)
        st = A.entity_state(d, "burner-mining-drill", COAL_DRILL)
        A.walk(d, AGENT, {"x": COAL_DRILL["x"] + 2.5, "y": COAL_DRILL["y"] - 2.5}, 60)
        if st.get("items_on_ground_at_drop"):
            A._ok(d.call(AGENT, "pickup_entity", "item-on-ground", st["drop_position"]), "clear drop point")
        spot = covering_spot(d, "wooden-chest", st["drop_position"])
        chest = A.place(d, AGENT, "wooden-chest", spot)["position"]
        time.sleep(2)
        st2 = A.entity_state(d, "burner-mining-drill", COAL_DRILL)
        assert st2.get("drop_target") == "wooden-chest", st2
        return {"tree": tree, "chest": chest, "drill": {k: st2.get(k) for k in ("status", "drop_target")}}
    test(d, "T3 mine tree -> craft wooden-chest -> place at drill output", t3)

    # T4 drill -> chest over time, then chest -> agent
    def t4():
        assert chest, "no chest"
        time.sleep(30)
        c = A.entity_state(d, "wooden-chest", chest).get("chest") or {}
        n = c.get("coal", 0)
        assert n >= 3, f"chest after 30s: {c}"
        before = A.inventory(d, AGENT).get("coal", 0)
        A.take(d, AGENT, "wooden-chest", chest, "chest", "coal", n)
        after = A.inventory(d, AGENT).get("coal", 0)
        assert after == before + n, f"coal {before} -> {after}"
        return {"chest_coal_after_30s": n, "taken": n}
    test(d, "T4 drill -> chest (30 s), chest -> agent", t4)

    # T5 second drill on iron feeding a furnace directly
    iron_drill = furnace2 = None

    def t5():
        nonlocal iron_drill, furnace2
        A.goto_resource(d, AGENT, "iron-ore", IRON)
        A.mine(d, AGENT, "iron-ore", 9)
        A.walk(d, AGENT, {"x": SMELTER["x"] - 2.5, "y": SMELTER["y"]}, 60)
        A.put(d, AGENT, "stone-furnace", SMELTER, "fuel", "coal", 2)
        A.put(d, AGENT, "stone-furnace", SMELTER, "input", "iron-ore", 9)
        t = time.time()
        while (A.entity_state(d, "stone-furnace", SMELTER).get("output") or {}).get("iron-plate", 0) < 9:
            assert time.time() - t < 60, "smelting stalled"
            time.sleep(2)
        A.take(d, AGENT, "stone-furnace", SMELTER, "output", "iron-plate", 9)
        A.craft(d, AGENT, "iron-gear-wheel", 3)
        A.craft(d, AGENT, "stone-furnace", 2)
        A.craft(d, AGENT, "burner-mining-drill", 1)
        here = A.position(d, AGENT)
        ore = A.nearest_resource(d, AGENT, "iron-ore", {"x": here["x"], "y": here["y"] + 4}, 10)
        spot = A.free_spot(d, "burner-mining-drill", ore, 4)
        iron_drill = A.place(d, AGENT, "burner-mining-drill", spot)["position"]
        st = A.entity_state(d, "burner-mining-drill", iron_drill)
        fspot = covering_spot(d, "stone-furnace", st["drop_position"])
        furnace2 = A.place(d, AGENT, "stone-furnace", fspot)["position"]
        A.put(d, AGENT, "burner-mining-drill", iron_drill, "fuel", "coal", 3)
        A.put(d, AGENT, "stone-furnace", furnace2, "fuel", "coal", 2)
        time.sleep(3)
        st = A.entity_state(d, "burner-mining-drill", iron_drill)
        assert st.get("drop_target") == "stone-furnace", st
        return {"iron_drill": iron_drill, "furnace": furnace2, "drill": {k: st.get(k) for k in ("status", "drop_target", "resources_under")}}
    test(d, "T5 build iron drill feeding a furnace", t5)

    # T6 furnace output -> agent after it has run a while
    def t6():
        assert furnace2, "no furnace"
        time.sleep(30)
        f = A.entity_state(d, "stone-furnace", furnace2)
        n = (f.get("output") or {}).get("iron-plate", 0)
        assert n >= 1, f"furnace after 30s: {f}"
        A.take(d, AGENT, "stone-furnace", furnace2, "output", "iron-plate", n)
        return {"plates_after_30s": n, "furnace": {k: f.get(k) for k in ("status", "input", "fuel")},
                "drill": A.entity_state(d, "burner-mining-drill", iron_drill)["status"]}
    test(d, "T6 drill -> furnace (30 s), furnace -> agent", t6)

    passed = sum(r["pass"] for r in results)
    summary = {"passed": passed, "total": len(results), "chest": chest, "iron_drill": iron_drill, "furnace2": furnace2}
    d.log("summary", **summary)
    print(json.dumps(summary))
    d.close()


if __name__ == "__main__":
    main()
