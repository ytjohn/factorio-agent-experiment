#!/usr/bin/env python3
"""E12 checks A-E2: belts, lanes, sideloading, drill->belt, burner inserters.

    scripts/e12_checks.py [agent] [--keep]

Builds in the clear test area x -64..-32, y -16..16 (and one drill on the
iron patch edge) using admin fixture items, samples state over time, logs
results, then picks everything back up unless --keep.
Inserter direction = the side it picks up from (verified 2026-11-21).
"""

import json
import sys
import time

import actions as A
import behaviors as B
import belts as Bt
from belts import E, N, S, W
from driver import Driver

AGENT = next((a for a in sys.argv[1:] if a.startswith("agent_")), "agent_2")
KEEP = "--keep" in sys.argv
results = {}


def P(x, y):
    return {"x": x, "y": y}


def main() -> None:
    d = Driver("e12-checks")
    print("transcript:", d.path, flush=True)
    placed: list = []
    Bt.fixture(d, AGENT, {"transport-belt": 40, "burner-inserter": 10, "wooden-chest": 6, "stone-furnace": 2,
                          "coal": 60, "iron-ore": 60, "burner-mining-drill": 1})

    def put_chest(pos, item, n):
        Bt.place_one(d, AGENT, "wooden-chest", pos, None, placed)
        A.put(d, AGENT, "wooden-chest", pos, "chest", item, n)

    def inserter(pos, direction, coal):
        Bt.place_one(d, AGENT, "burner-inserter", pos, direction, placed)
        if coal:
            A.put(d, AGENT, "burner-inserter", pos, "fuel", "coal", coal)

    # ---- A: chest -> inserter -> belt east, corner north
    put_chest(P(-62.5, -12.5), "iron-ore", 20)
    inserter(P(-61.5, -12.5), W, 2)                       # pick west (chest), drop east (belt)
    run_a = Bt.place_run(d, AGENT, "transport-belt", P(-60.5, -12.5), E, 8, placed)
    corner = Bt.place_run(d, AGENT, "transport-belt", P(-52.5, -12.5), N, 4, placed)

    # ---- D: main belt north with two sideloads (coal from the west, ore from the east)
    main = Bt.place_run(d, AGENT, "transport-belt", P(-44.5, -4.5), N, 11, placed)   # y -4.5 .. -14.5
    put_chest(P(-48.5, -8.5), "coal", 20)
    inserter(P(-47.5, -8.5), W, 2)
    Bt.place_run(d, AGENT, "transport-belt", P(-46.5, -8.5), E, 2, placed)          # ends into main's west side
    put_chest(P(-40.5, -6.5), "iron-ore", 30)
    inserter(P(-41.5, -6.5), E, 2)                         # pick east (chest), drop west
    Bt.place_run(d, AGENT, "transport-belt", P(-42.5, -6.5), W, 2, placed)          # ends into main's east side

    # ---- E / E2: belt -> input inserter -> furnace -> output inserter -> chest, twice
    furnaces = []
    for y, out_coal in ((-12.5, 1), (-14.5, 0)):
        inserter(P(-43.5, y), W, 1)                        # pick west (belt), drop east (furnace)
        f = Bt.place_one(d, AGENT, "stone-furnace", P(-42, y + 0.5), None, placed)
        furnaces.append(f)
        inserter(P(-40.5, y), W, out_coal)                 # pick west (furnace), drop east (chest)
        Bt.place_one(d, AGENT, "wooden-chest", P(-39.5, y), None, placed)

    t0 = time.time()
    samples = []
    for i in range(10):  # ~100 s
        time.sleep(10)
        s = {"t": round(time.time() - t0),
             "corner_end": Bt.belt_state(d, [corner[-1]])[0],
             "main": {f"{p['y']}": {k: v for k, v in b.items() if k in ("left", "right")}
                      for p, b in zip(main, Bt.belt_state(d, main))},
             "furnaces": [{k: A.entity_state(d, "stone-furnace", f).get(k) for k in ("status", "fuel", "input", "output")}
                          for f in furnaces],
             "in_inserters": [Bt.inserter_state(d, P(-43.5, y)) for y in (-12.5, -14.5)],
             "out_inserters": [Bt.inserter_state(d, P(-40.5, y)) for y in (-12.5, -14.5)],
             "out_chests": [A.entity_state(d, "wooden-chest", P(-39.5, y)).get("chest") for y in (-12.5, -14.5)]}
        samples.append(s)
        d.log("sample", **s)
        print(f"t={s['t']}s corner_end={s['corner_end'].get('left')}/{s['corner_end'].get('right')} "
              f"main[-10.5]={s['main'].get('-10.5')} furnaces={[(f['status'], f['fuel'], f['output']) for f in s['furnaces']]} "
              f"out_ins={[(o['status'], o['fuel']) for o in s['out_inserters']]} chests={s['out_chests']}", flush=True)

    # ---- C: drill -> belt lanes, on the iron patch edge
    here = A.position(d, AGENT)
    spots = d.lua(B.DRILL_SPOTS_LUA.format(res=json.dumps("iron-ore"), ax="(-30)", ay="(-14)")) or []
    lanes = {}
    for sp in spots:
        try:
            dr = Bt.place_one(d, AGENT, "burner-mining-drill", P(sp["x"], sp["y"]), S, placed)
        except A.ActionError:
            continue
        A.put(d, AGENT, "burner-mining-drill", dr, "fuel", "coal", 2)
        drop = A.entity_state(d, "burner-mining-drill", dr)["drop_position"]
        tile = P(int(drop["x"] // 1) + 0.5, int(drop["y"] // 1) + 0.5)
        for bdir in (E, W):
            try:
                Bt.place_one(d, AGENT, "transport-belt", tile, bdir, placed)
            except A.ActionError as exc:
                lanes[Bt.DIR_NAME[bdir]] = f"could not place belt: {exc}"
                continue
            time.sleep(12)
            bs = Bt.belt_state(d, Bt.tiles(tile, bdir, 1))[0]
            lanes[Bt.DIR_NAME[bdir]] = {"left": bs["left"], "right": bs["right"]}
            A._ok(d.call(AGENT, "pickup_entity", "transport-belt", tile), "pickup belt")
            placed.pop()
        lanes["drill_drop"] = drop
        lanes["drill"] = dr
        break
    results["C_drill_to_belt"] = lanes
    print("C drill->belt lanes:", json.dumps(lanes), flush=True)

    results["samples_last"] = samples[-1]
    results["samples"] = samples
    d.log("results", **results)
    if not KEEP:
        print("cleanup:", json.dumps(Bt.cleanup(d, AGENT, placed)), flush=True)
    print("inventory after:", A.inventory(d, AGENT))
    d.close()


if __name__ == "__main__":
    main()
