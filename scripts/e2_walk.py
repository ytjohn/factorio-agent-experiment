#!/usr/bin/env python3
"""E2 watched walk: walk/poll/verify, cancellation, unreachable goal.

    scripts/e2_walk.py [agent_iface] [dx]
"""

import math
import sys
import time

from driver import Driver

AGENT = sys.argv[1] if len(sys.argv) > 1 else "agent_1"
DX = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
POLL_S = 0.1


def state(d: Driver) -> dict:
    r = d.call(AGENT, "inspect", True, log=False)["result"]
    return {"tick": r["tick"], "pos": r["position"], "walking": r["state"]["walking"]["active"]}


def dist(a, b) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def watch_walk(d: Driver, label: str, goal: dict, timeout_s: float = 60) -> dict:
    """Issue walk_to and poll until it stops being active and stops moving."""
    start = state(d)
    resp = d.call(AGENT, "walk_to", goal)
    t0, first_move, last, still = time.time(), None, start, 0
    while time.time() - t0 < timeout_s:
        time.sleep(POLL_S)
        s = state(d)
        moved = dist(s["pos"], last["pos"]) > 0.01
        if first_move is None and moved:
            first_move = s["tick"]
        still = 0 if moved else still + 1
        last = s
        d.log("poll", label=label, **s)
        if first_move is not None and not s["walking"] and still >= 3:
            break
        if first_move is None and not s["walking"] and time.time() - t0 > 3:
            break  # never started
    out = {
        "label": label,
        "goal": goal,
        "accepted": resp,
        "start_tick": start["tick"],
        "first_move_tick": first_move,
        "end_tick": last["tick"],
        "end_pos": last["pos"],
        "end_distance": round(dist(last["pos"], goal), 3),
        "travelled": round(dist(last["pos"], start["pos"]), 3),
        "timed_out": time.time() - t0 >= timeout_s,
    }
    d.log("result", **out)
    print(out)
    return out


def cancel_test(d: Driver, label: str, goal: dict, wait_s: float) -> None:
    start = state(d)
    resp = d.call(AGENT, "walk_to", goal)
    time.sleep(wait_s)
    before = state(d)
    stop = d.call(AGENT, "stop_walking")
    time.sleep(1.5)
    after = state(d)
    out = {
        "label": label,
        "walk_resp": resp,
        "stop_after_s": wait_s,
        "before_stop": before,
        "stop_resp": stop,
        "after_1_5s": after,
        "moved_after_stop": round(dist(after["pos"], before["pos"]), 3),
        "travelled_total": round(dist(after["pos"], start["pos"]), 3),
    }
    d.log("result", **out)
    print(out)


def main() -> None:
    d = Driver("e2-walk")
    print("transcript:", d.path)
    s = state(d)
    home = s["pos"]
    d.log("start", agent=AGENT, **s)

    # 1. Plain walk east.
    target = d.lua(
        f"local p=game.surfaces[1].find_non_colliding_position('character',"
        f"{{x={home['x'] + DX},y={home['y']}}},5,0.5) rcon.print(helpers.table_to_json(p))"
    )
    watch_walk(d, "walk_east", target)
    time.sleep(2)

    # 2. Cancel in the same moment as the request (path still pending).
    cancel_test(d, "cancel_pending", home, wait_s=0.0)
    time.sleep(1)
    # 3. Cancel while moving.
    cancel_test(d, "cancel_moving", home, wait_s=1.5)
    time.sleep(1)

    # 4. Walk back home so the agent ends where it started.
    watch_walk(d, "walk_home", home)
    time.sleep(2)

    # 5. Unreachable: a water tile surrounded by water.
    water = d.lua(
        f"local s=game.surfaces[1] local best "
        f"for _,t in pairs(s.find_tiles_filtered{{position={{x={home['x']},y={home['y']}}},radius=80,name={{'deepwater','water'}}}}) do "
        f"local p=t.position if s.count_tiles_filtered{{position={{x=p.x+0.5,y=p.y+0.5}},radius=4,collision_mask='water_tile'}}>=45 then best={{x=p.x+0.5,y=p.y+0.5}} break end end "
        f"rcon.print(helpers.table_to_json(best or {{}}))"
    )
    if water:
        watch_walk(d, "walk_into_water", water, timeout_s=30)
    else:
        d.log("skip", label="walk_into_water", reason="no open water within 80 tiles")
        print("no open water found within 80 tiles")

    d.log("end", agent=AGENT, **state(d))
    d.close()


if __name__ == "__main__":
    main()
