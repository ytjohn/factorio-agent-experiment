#!/usr/bin/env python3
"""E13: steam power by the spawn lake, a pole line to the base, a powered lab, first research.

All materials are made by the agents. Steps log progress; failures stop the script with a
clear message so it can be resumed by hand.
"""

import json
import math
import sys
import threading
import time

import actions as A
import behaviors as B
import layouts as L
import plans as P
from driver import Driver

LAB_NEAR = {"x": -24.0, "y": 8.0}
POLE_REACH = 7.0   # small electric pole wire reach is 7.5


def main() -> None:
    d = Driver("e13-power")
    print("transcript:", d.path, flush=True)
    t0 = time.time()

    def log(msg):
        print(f"[{time.time() - t0:5.0f}s] {msg}", flush=True)
        d.log("step", msg=msg)

    site = L.find_steam_site(d, LAB_NEAR, 10, -40, 80, 40)
    if not site:
        sys.exit("no steam site")
    chain = site["items"]
    plant_pole = next(it.pos for it in chain if it.role == "pole")
    log(f"steam site: pump {site['pump']} dir {site['pump_dir']}")

    # Pole line from the plant pole to the lab site (positions chosen on free tiles)
    lab_pos = A.free_spot(d, "lab", LAB_NEAR, radius=8)
    lab_pole_target = {"x": lab_pos["x"] + 2.5, "y": lab_pos["y"]}
    dist = math.hypot(lab_pole_target["x"] - plant_pole["x"], lab_pole_target["y"] - plant_pole["y"])
    n = math.ceil(dist / POLE_REACH)
    poles, prev = [], plant_pole
    for i in range(1, n + 1):
        f = i / n
        ideal = {"x": plant_pole["x"] + (lab_pole_target["x"] - plant_pole["x"]) * f,
                 "y": plant_pole["y"] + (lab_pole_target["y"] - plant_pole["y"]) * f}
        spot = A.free_spot(d, "small-electric-pole", ideal, radius=1.5)
        if spot:
            spot = {"x": math.floor(spot["x"]) + 0.5, "y": math.floor(spot["y"]) + 0.5}
        if not spot or math.hypot(spot["x"] - prev["x"], spot["y"] - prev["y"]) > 7.4:
            sys.exit(f"no pole spot near {ideal}")
        poles.append(L.Item("small-electric-pole", spot, None, f"pole-{i}"))
        prev = spot
    lab = L.Item("lab", lab_pos, None, "lab")
    log(f"pole line: {len(poles)} poles over {dist:.0f} tiles; lab at {lab_pos}")

    # ---- materials
    need_poles = len(poles) + 1
    out = {}

    def agent1():  # power plant parts
        B.collect(d, "agent_1", {"x": -39.5, "y": -13.5}, "iron-plate", 60)
        B.craft(d, "agent_1", "pipe", 12)
        B.craft(d, "agent_1", "iron-gear-wheel", 10)
        B.craft(d, "agent_1", "offshore-pump", 1)
        if not A.inventory(d, "agent_1").get("stone-furnace"):
            B.gather(d, "agent_1", "stone", 5, 3)
            B.craft(d, "agent_1", "stone-furnace", 1)
        B.craft(d, "agent_1", "boiler", 1)
        B.craft(d, "agent_1", "steam-engine", 1)
        out["agent_1"] = A.inventory(d, "agent_1")

    def agent3():  # poles, circuits, lab
        B.collect(d, "agent_3", {"x": -24, "y": 37}, "copper-plate", None)
        B.gather(d, "agent_3", "wood", 4 * math.ceil(need_poles / 4) + 4, None)
        B.collect(d, "agent_3", {"x": -39.5, "y": -13.5}, "iron-plate", 60)
        cu = A.inventory(d, "agent_3").get("copper-plate", 0)
        cables = need_poles * 2 + 30
        if cu * 2 < cables:
            raise A.ActionError(f"not enough copper: {cu} plates for {cables} cables")
        B.craft(d, "agent_3", "copper-cable", math.ceil(cables / 2))
        B.craft(d, "agent_3", "small-electric-pole", math.ceil(need_poles / 2))
        B.craft(d, "agent_3", "electronic-circuit", 10)
        B.craft(d, "agent_3", "iron-gear-wheel", 14)
        B.craft(d, "agent_3", "transport-belt", 2)
        B.craft(d, "agent_3", "lab", 1)
        out["agent_3"] = A.inventory(d, "agent_3")

    errs = {}

    def run(fn, name):
        try:
            fn()
        except Exception as exc:
            errs[name] = repr(exc)

    ts = [threading.Thread(target=run, args=(f, n), name=n) for f, n in ((agent1, "agent_1"), (agent3, "agent_3"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log(f"materials: {json.dumps(out)} errors: {errs}")
    if errs:
        sys.exit(1)
    tech = B.technology(d)
    log(f"research after crafting the lab: researched={[t['name'] for t in tech['researched']]}")

    # ---- build: plant by agent_1, poles + lab by agent_3 (plans as ghosts first)
    plant = P.register_plan(d, "agent_2", "steam_power", chain)
    line = P.register_plan(d, "agent_2", "pole_line", poles + [lab])
    log(f"plans: {plant['plan_id']} {line['plan_id']}")
    res = {}

    def build(agent, pid):
        res[agent] = P.build_plan(d, agent, pid)

    ts = [threading.Thread(target=build, args=a, name=a[0]) for a in (("agent_1", plant["plan_id"]), ("agent_3", line["plan_id"]))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log("built: " + json.dumps({a: {k: r[k] for k in ("built_now", "errors", "still_missing")} for a, r in res.items()}))

    # ---- fuel the boiler (coal from agent_2 via the coal banks)
    boiler = next(it for it in chain if it.name == "boiler")
    B._fetch_coal(d, "agent_2", 20, [])
    B._near(d, "agent_2", boiler.pos)
    A.put(d, "agent_2", "boiler", boiler.pos, "fuel", "coal", min(20, A.inventory(d, "agent_2").get("coal", 0)))
    time.sleep(5)
    power = d.lua(POWER_LUA.format(**{k: v for k, v in (
        ("px", chain[0].pos["x"]), ("py", chain[0].pos["y"]), ("bx", boiler.pos["x"]), ("by", boiler.pos["y"]),
        ("ex", chain[2].pos["x"]), ("ey", chain[2].pos["y"]), ("lx", lab_pos["x"]), ("ly", lab_pos["y"]))}))
    log(f"power: {json.dumps(power)}")
    d.close()


POWER_LUA = """
local s=game.surfaces[1] local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local function st(name,x,y) local e=s.find_entity(name,{{x,y}}) if not e then return 'missing' end
  local fb={{}} pcall(function() for i=1,#e.fluidbox do local f=e.fluidbox[i] fb[i]=f and (f.name..':'..math.floor(f.amount)) or 'empty' end end)
  return {{status=names[e.status], fluid=fb, network=e.electric_network_id}} end
rcon.print(helpers.table_to_json({{pump=st('offshore-pump',{px},{py}), boiler=st('boiler',{bx},{by}),
  engine=st('steam-engine',{ex},{ey}), lab=st('lab',{lx},{ly})}}))
"""


if __name__ == "__main__":
    main()
