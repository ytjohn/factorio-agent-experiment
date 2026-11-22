#!/usr/bin/env python3
"""E12 F+G: build a smelting column from a template, ghosts first, then verify it runs.

    scripts/e12_column.py [agent] [--n 4] [--origin -60,8] [--keep] [--fixture]

--fixture gives the agent the bill of materials via the admin API (mechanics test);
without it the agent must already carry everything. Ghosts are placed for the whole
plan, the agent fills them in walking order, then fuel and hopper contents are loaded
and the column is sampled until the collector stops gaining plates.
"""

import argparse
import json
import time

import actions as A
import belts as Bt
import layouts as L
from belts import N
from driver import Driver


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", nargs="?", default="agent_2")
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--origin", default="-60,8")
    ap.add_argument("--ore", default="iron-ore")
    ap.add_argument("--hopper-ore", type=int, default=30)
    ap.add_argument("--hopper-coal", type=int, default=20)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--fixture", action="store_true")
    a = ap.parse_args()
    ox, oy = (float(v) for v in a.origin.split(","))
    d = Driver("e12-column")
    print("transcript:", d.path, flush=True)
    col = L.smelting_column({"x": ox, "y": oy}, a.n, N, a.ore, hopper_ore=a.hopper_ore, hopper_coal=a.hopper_coal)
    items = col["items"]
    ore_total = sum((it.contents or {}).get(a.ore, 0) for it in items)
    need = dict(col["bom"])
    need["coal"] = col["fuel_coal"]
    need[a.ore] = ore_total
    print("bill of materials:", need, "expected rate", col["plate_rate_per_s"], "plates/s", flush=True)
    bad = L.dry_run(d, items)
    if bad:
        raise SystemExit(f"dry run failed at items {bad}")
    if a.fixture:
        Bt.fixture(d, a.agent, need)
    inv = A.inventory(d, a.agent)
    short = {k: v - inv.get(k, 0) for k, v in need.items() if inv.get(k, 0) < v}
    if short:
        raise SystemExit(f"agent is short of {short}")

    t0 = time.time()
    # G: the whole plan as ghosts (no reach needed)
    for it in items:
        args = [it.name, it.pos, it.direction, True]
        r = A._ok(d.call(a.agent, "place_entity", *args), f"ghost {it.role}")
        assert r.get("entity_type") == "entity-ghost", r
    ghosts = d.lua(f"rcon.print(game.surfaces[1].count_entities_filtered{{name='entity-ghost',area={{{{{ox - 8},{oy - 2 * a.n - 8}}},{{{ox + 20},{oy + 8}}}}}}})")
    print(f"[{time.time() - t0:5.0f}s] placed {len(items)} ghosts (counted {ghosts})", flush=True)
    d.log("ghosts", count=len(items), counted=ghosts)
    time.sleep(5)

    # Build: walk the plan in order of distance along the column (snake by v)
    placed = []
    order = sorted(items, key=lambda it: (round(-it.pos["y"]), it.pos["x"]))
    from_ghost = 0
    for it in order:
        pos = Bt.place_one(d, a.agent, it.name, it.pos, it.direction, placed)
        from_ghost += 1
    left = d.lua(f"rcon.print(game.surfaces[1].count_entities_filtered{{name='entity-ghost',area={{{{{ox - 8},{oy - 2 * a.n - 8}}},{{{ox + 20},{oy + 8}}}}}}})")
    print(f"[{time.time() - t0:5.0f}s] built {len(placed)} entities; ghosts left {left}", flush=True)

    # Load fuel and hoppers
    for it in order:
        if it.fuel:
            if A.dist(A.position(d, a.agent), it.pos) > 7:
                A.walk(d, a.agent, A.free_spot(d, "character", {"x": it.pos["x"], "y": it.pos["y"] + 1.5}, 4), 60)
            A.put(d, a.agent, it.name, it.pos, "fuel", "coal", it.fuel)
        for item, n in (it.contents or {}).items():
            if A.dist(A.position(d, a.agent), it.pos) > 7:
                A.walk(d, a.agent, A.free_spot(d, "character", {"x": it.pos["x"], "y": it.pos["y"] + 1.5}, 4), 60)
            A.put(d, a.agent, it.name, it.pos, "chest", item, n)
    print(f"[{time.time() - t0:5.0f}s] loaded fuel and hoppers", flush=True)

    collector = next(it for it in items if it.role == "collector-chest").pos
    furnaces = [it.pos for it in items if it.name == "stone-furnace"]
    feeds = {side: [it.pos for it in items if it.role == f"{side}-feed-belt"][4] for side in ("left", "right")}
    last, still, samples = -1, 0, []
    t_run = time.time()
    while time.time() - t_run < 400:
        time.sleep(10)
        plates = (A.entity_state(d, "wooden-chest", collector).get("chest") or {})
        n = sum(plates.values())
        fs = [A.entity_state(d, "stone-furnace", f).get("status") for f in furnaces]
        lanes = {s: {k: v for k, v in Bt.belt_state(d, [p])[0].items() if k in ("left", "right")} for s, p in feeds.items()}
        s = {"t": round(time.time() - t_run), "collector": plates, "furnaces": fs, "feed_lanes": lanes}
        samples.append(s)
        d.log("sample", **s)
        print(f"t={s['t']:3}s collector={plates} working={fs.count('working')}/{len(fs)} lanes={lanes}", flush=True)
        still = still + 1 if n == last else 0
        last = n
        if n >= ore_total or still >= 4:
            break

    result = {"plates_collected": last, "ore_loaded": ore_total, "run_s": round(time.time() - t_run),
              "entities": len(items), "bom": need, "furnace_status_end": samples[-1]["furnaces"]}
    d.log("result", **result)
    print("RESULT", json.dumps(result), flush=True)
    if not a.keep:
        print("cleanup:", json.dumps(Bt.cleanup(d, a.agent, placed)), flush=True)
    d.close()


if __name__ == "__main__":
    main()
