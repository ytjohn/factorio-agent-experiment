#!/usr/bin/env python3
"""E13 (resume): finish the steam plant and pole line, power two labs, research automation."""

import json
import math
import threading
import time

import actions as A
import behaviors as B
import layouts as L
import plans as P
from driver import Driver
from e13_power import LAB_NEAR, POLE_REACH, POWER_LUA

LAB_STATE_LUA = """
local s=game.surfaces[1] local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end local out={{}}
for _,e in pairs(s.find_entities_filtered{{name='lab',force='player'}}) do
  local c={{}} pcall(function() for _,it in pairs(e.get_inventory(defines.inventory.lab_input).get_contents()) do c[it.name]=it.count end end)
  out[#out+1]={{pos=e.position,status=names[e.status],packs=c,energy=math.floor(e.energy)}} end
local f=game.forces.player
rcon.print(helpers.table_to_json({{labs=out, research=f.current_research and f.current_research.name or 'none',
  progress=f.research_progress, automation=f.technologies['automation'].researched,
  asp=f.technologies['automation-science-pack'].researched}}))
"""


def main() -> None:
    d = Driver("e13-resume")
    print("transcript:", d.path, flush=True)
    t0 = time.time()

    def log(msg):
        print(f"[{time.time() - t0:5.0f}s] {msg}", flush=True)
        d.log("step", msg=msg)

    # 1. drop stale plans/ghosts and the two off-grid poles
    plans = P._load()
    for pid in [p for p in plans if p.startswith(("steam_power", "pole_line"))]:
        for it in plans[pid]["items"]:
            d.lua(f"for _,g in pairs(game.surfaces[1].find_entities_filtered{{name='entity-ghost',position={{({it['pos']['x']}),({it['pos']['y']})}},radius=1.0}}) do g.destroy() end rcon.print('1')")
        plans.pop(pid)
    P._save(plans)
    for pos in ({"x": -1.5, "y": 11.5}, {"x": 5.5, "y": 12.5}):
        try:
            B._near(d, "agent_3", pos)
            A._ok(d.call("agent_3", "pickup_entity", "small-electric-pole", pos), "pickup stray pole")
        except Exception as exc:
            log(f"stray pole {pos}: {exc}")

    # 2. plan the missing parts
    site = L.find_steam_site(d, LAB_NEAR, 10, -40, 80, 40)
    existing = d.lua("local o={} for _,e in pairs(game.surfaces[1].find_entities_filtered{name={'offshore-pump','boiler'},force='player'}) do o[#o+1]=e.position end rcon.print(helpers.table_to_json(o))") or []
    chain = [it for it in site["items"] if not any(A.dist(it.pos, p) < 0.6 for p in existing)] if existing else site["items"]
    # Re-solve from the existing pump if it exists (site search would now see it as blocked)
    pump = d.lua("local e=game.surfaces[1].find_entities_filtered{name='offshore-pump',force='player'}[1] rcon.print(helpers.table_to_json(e and {x=e.position.x,y=e.position.y,dir=e.direction} or {}))")
    if pump:
        full = L.steam_chain({"x": pump["x"], "y": pump["y"]}, pump["dir"], "west")
        chain = [it for it in full if it.name not in ("offshore-pump", "boiler")]
        boiler = next(it for it in full if it.name == "boiler")
    else:
        boiler = next(it for it in chain if it.name == "boiler")
    plant_pole = next(it.pos for it in chain if it.role == "pole")
    lab_pos = A.free_spot(d, "lab", LAB_NEAR, radius=8)
    lab_pos = {"x": math.floor(lab_pos["x"]) + 0.5, "y": math.floor(lab_pos["y"]) + 0.5}
    lab2_pos = {"x": lab_pos["x"], "y": lab_pos["y"] + 3}
    lab_pole = {"x": lab_pos["x"] + 2, "y": lab_pos["y"] + 1.5}
    dist = math.hypot(lab_pole["x"] - plant_pole["x"], lab_pole["y"] - plant_pole["y"])
    n = math.ceil(dist / POLE_REACH)
    poles, prev = [], plant_pole
    for i in range(1, n + 1):
        f = i / n
        ideal = {"x": plant_pole["x"] + (lab_pole["x"] - plant_pole["x"]) * f,
                 "y": plant_pole["y"] + (lab_pole["y"] - plant_pole["y"]) * f}
        spot = None
        for r in (0.5, 1.0, 1.5, 2.0):
            cand = A.free_spot(d, "small-electric-pole", ideal, radius=r)
            if cand:
                cand = {"x": math.floor(cand["x"]) + 0.5, "y": math.floor(cand["y"]) + 0.5}
                if math.hypot(cand["x"] - prev["x"], cand["y"] - prev["y"]) <= 7.4:
                    spot = cand
                    break
        if not spot:
            raise SystemExit(f"no pole spot near {ideal}")
        poles.append(L.Item("small-electric-pole", spot, None, f"pole-{i}"))
        prev = spot
    plant = P.register_plan(d, "agent_2", "steam_power", chain)
    line = P.register_plan(d, "agent_2", "pole_line", poles + [L.Item("lab", lab_pos, None, "lab")])
    log(f"plans {plant['plan_id']} ({plant['ghosts']}) {line['plan_id']} ({line['ghosts']}); {len(poles)} poles; lab {lab_pos}")

    # 3. build + second lab in parallel
    res, errs = {}, {}

    def a1():
        res["agent_1"] = P.build_plan(d, "agent_1", plant["plan_id"])

    def a3():
        inv = A.inventory(d, "agent_3")
        if inv.get("small-electric-pole", 0) < len(poles):
            B.craft(d, "agent_3", "copper-cable", (len(poles) - inv.get("small-electric-pole", 0)))
            B.craft(d, "agent_3", "small-electric-pole", math.ceil((len(poles) - inv.get("small-electric-pole", 0)) / 2))
        res["agent_3"] = P.build_plan(d, "agent_3", line["plan_id"])
        B.collect(d, "agent_3", {"x": -39.5, "y": -13.5}, "iron-plate", 60)
        B.craft(d, "agent_3", "copper-cable", 15)
        B.craft(d, "agent_3", "electronic-circuit", 10)
        B.craft(d, "agent_3", "iron-gear-wheel", 12)
        B.craft(d, "agent_3", "transport-belt", 2)
        B.craft(d, "agent_3", "lab", 1)

    def run(fn, name):
        try:
            fn()
        except Exception as exc:
            errs[name] = repr(exc)[:300]

    ts = [threading.Thread(target=run, args=(f, n), name=n) for f, n in ((a1, "agent_1"), (a3, "agent_3"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log("built: " + json.dumps({a: {k: r[k] for k in ("built_now", "errors", "still_missing")} for a, r in res.items()}) + f" errors {errs}")
    tech = B.technology(d)
    log(f"researched now: {[t['name'] for t in tech['researched']]}")

    # 4. fuel the boiler, place the second lab, check power
    B._fetch_coal(d, "agent_2", 20, [])
    B._near(d, "agent_2", boiler.pos)
    A.put(d, "agent_2", "boiler", boiler.pos, "fuel", "coal", min(20, A.inventory(d, "agent_2").get("coal", 0)))
    try:
        B._near(d, "agent_3", lab2_pos)
        A.place(d, "agent_3", "lab", lab2_pos)
    except Exception as exc:
        log(f"second lab: {exc}")
    time.sleep(5)
    engine = next(it for it in chain if it.name == "steam-engine")
    power = d.lua(POWER_LUA.format(px=pump["x"] if pump else 0, py=pump["y"] if pump else 0, bx=boiler.pos["x"], by=boiler.pos["y"],
                                   ex=engine.pos["x"], ey=engine.pos["y"], lx=lab_pos["x"], ly=lab_pos["y"]))
    log(f"power: {json.dumps(power)}")
    log(f"labs: {json.dumps(d.lua(LAB_STATE_LUA.format()))}")

    # 5. red science -> labs -> research automation
    if not d.lua("rcon.print(game.forces.player.recipes['automation-science-pack'].enabled and 1 or 0)"):
        log("automation-science-pack recipe still locked; stopping before research")
        d.close()
        return
    B.collect(d, "agent_1", {"x": -39.5, "y": -13.5}, "iron-plate", 30)
    B.collect(d, "agent_1", {"x": -24, "y": 37}, "copper-plate", None)
    have_cu = A.inventory(d, "agent_1").get("copper-plate", 0)
    packs = min(20, have_cu)
    B.craft(d, "agent_1", "iron-gear-wheel", packs)
    B.craft(d, "agent_1", "automation-science-pack", packs)
    for lp in (lab_pos, lab2_pos):
        try:
            B._near(d, "agent_1", lp)
            A.put(d, "agent_1", "lab", lp, "lab", "automation-science-pack", packs // 2)
        except Exception as exc:
            log(f"load lab {lp}: {exc}")
    r = d.call("agent_1", "enqueue_research", "automation")
    log(f"enqueue automation: {r.get('result')}")
    for _ in range(8):
        time.sleep(15)
        log(f"labs: {json.dumps(d.lua(LAB_STATE_LUA.format()))}")
    d.close()


if __name__ == "__main__":
    main()
