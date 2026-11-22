#!/usr/bin/env python3
"""E4 part B: real walks along routes the pathfinder accepted.

    scripts/e4_walks.py [agent_iface] LABEL:DX:DY [LABEL:DX:DY ...]

Walks out and back for each route. Completion comes from last_results
(mod 0.1.5); also tracks stalls (no movement for 3 s while walking) and how
many chunks became charted.
"""

import math
import sys
import time

from driver import Driver

AGENT = sys.argv[1]
ROUTES = [(r.split(":")[0], float(r.split(":")[1]), float(r.split(":")[2])) for r in sys.argv[2:]]
CHARTED_LUA = ("local s=game.surfaces[1] local f=game.forces.player local n=0 "
               "for c in s.get_chunks() do if f.is_chunk_charted(s,c) then n=n+1 end end rcon.print(n)")


def walk(d: Driver, label: str, goal: dict, timeout_s: float = 150) -> dict:
    charted0 = d.lua(CHARTED_LUA)
    start = d.call(AGENT, "inspect", True, log=False)["result"]
    resp = d.call(AGENT, "walk_to", goal)
    aid = resp["result"].get("action_id")
    t0, last_pos, last_move_t, stalls, max_stall = time.time(), start["position"], time.time(), 0, 0.0
    outcome, last = "timeout", {}
    while time.time() - t0 < timeout_s:
        time.sleep(0.25)
        s = d.call(AGENT, "inspect", True, log=False)["result"]
        d.log("poll", label=label, tick=s["tick"], pos=s["position"], walking=s["state"]["walking"]["active"])
        if math.hypot(s["position"]["x"] - last_pos["x"], s["position"]["y"] - last_pos["y"]) > 0.05:
            last_move_t, last_pos = time.time(), s["position"]
        else:
            stall = time.time() - last_move_t
            max_stall = max(max_stall, stall)
            if stall > 3 and s["state"]["walking"]["active"]:
                stalls += 1
                last_move_t = time.time()
        last = (s.get("last_results") or {}).get("walking") or {}
        if last.get("action_id") == aid and last.get("status") in ("completed", "failed", "cancelled"):
            outcome = last["status"]
            break
    end = d.call(AGENT, "inspect", True, log=False)["result"]
    out = {
        "label": label, "goal": goal, "outcome": outcome, "reason": last.get("reason"),
        "ticks": end["tick"] - resp["tick"],
        "straight": round(math.hypot(goal["x"] - start["position"]["x"], goal["y"] - start["position"]["y"]), 1),
        "end_gap": round(math.hypot(goal["x"] - end["position"]["x"], goal["y"] - end["position"]["y"]), 2),
        "stalls_over_3s": stalls, "max_stall_s": round(max_stall, 1),
        "newly_charted_chunks": d.lua(CHARTED_LUA) - charted0,
    }
    out["tiles_per_s"] = round(out["straight"] / (out["ticks"] / 60), 2) if out["ticks"] else None
    if outcome == "timeout":
        d.call(AGENT, "stop_walking")
    d.log("result", **out)
    print(out, flush=True)
    return out


def main() -> None:
    d = Driver("e4-walks")
    print("transcript:", d.path, flush=True)
    home = d.call(AGENT, "get_position")["result"]
    home = {"x": home["x"], "y": home["y"]}
    for label, dx, dy in ROUTES:
        goal = d.lua(f"local p=game.surfaces[1].find_non_colliding_position('character',{{x={home['x'] + dx},y={home['y'] + dy}}},12,0.5) "
                     f"rcon.print(helpers.table_to_json(p or {{}}))")
        if not goal:
            print(label, "no land near target")
            continue
        walk(d, label + "-out", goal)
        time.sleep(1)
        walk(d, label + "-back", home)
        time.sleep(1)
    d.close()


if __name__ == "__main__":
    main()
