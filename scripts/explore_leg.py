#!/usr/bin/env python3
"""explore_leg behavior: head one way until something new turns up.

    scripts/explore_leg.py AGENT HEADING_DEG [--max 400] [--step 64] [--stop-on any|iron-ore,coal,...]

Heading: 0 = east, 90 = south, 180 = west, 270 = north (Factorio y grows south).
Walks in STEP-tile legs. After each leg, scans newly charted chunks against
world memory (state/world.json). Stops on a new resource patch, enemies,
blocked heading, max distance, or error. Prints the JSON report as the
last line of output (that is what an LLM will see).
"""

import argparse
import json
import math
import time

from driver import Driver
from world import World

LAND_LUA = """
local s=game.surfaces[1] local t={{x={x},y={y}}} local ch={{x=math.floor(t.x/32),y=math.floor(t.y/32)}}
if not s.is_chunk_generated(ch) then rcon.print('{{"generated":false}}') return end
local p=s.find_non_colliding_position('character',t,12,0.5)
rcon.print(helpers.table_to_json({{generated=true, pos=p}}))
"""


BACKOFF_LUA = """
local s=game.surfaces[1] local p={{x={x},y={y}}}
local c=s.find_non_colliding_position('character',p,4,0.5)
rcon.print(helpers.table_to_json(c or {{}}))
"""
STALL_S = 2.0
STALL_PATH_S = 4.0      # following a pathfinder path: give the mod's own nudging (~1-2 s) a chance first
FIRST_MOVE_GRACE_S = 6.0  # no movement yet: the path may still be computing
PROGRESS_WINDOW_S = 4.0   # walking but covering less than PROGRESS_MIN_TILES in this window = stalled
PROGRESS_MIN_TILES = 1.5
MAX_UNSTICKS = 2


def _walk_once(d: Driver, agent: str, goal: dict, timeout_s: float) -> dict:
    """walk_to + poll last_results; stops early and returns status 'stalled' if the
    agent stops moving for STALL_S while still walking."""
    resp = d.call(agent, "walk_to", goal)
    if not resp.get("ok") and "already walking" in str(resp.get("result")):
        # A walk orphaned by an interrupted job (e.g. a gateway restart) blocks every new one: clear it.
        d.call(agent, "stop_walking")
        resp = d.call(agent, "walk_to", goal)
    if not resp.get("ok") or not resp["result"].get("queued"):
        return {"status": "error", "reason": str(resp.get("result")), "pos": None, "ticks": 0}
    aid = resp["result"]["action_id"]
    t0 = time.time()
    last_pos, last_move, moved = None, time.time(), False
    window: list = []
    while True:
        time.sleep(0.25)
        s = d.call(agent, "inspect", True, log=False)["result"]
        last = (s.get("last_results") or {}).get("walking") or {}
        base = {"pos": s["position"], "ticks": s["tick"] - resp["tick"]}
        if last.get("action_id") == aid and last.get("status") in ("completed", "failed", "cancelled"):
            return {"status": last["status"], "reason": last.get("reason"), **base}
        p = s["position"]
        now = time.time()
        if last_pos is None:
            last_pos = p
        elif math.hypot(p["x"] - last_pos["x"], p["y"] - last_pos["y"]) > 0.05:
            last_pos, last_move, moved = p, now, True
        # Progress over a window, not just "any movement": a body twitching in a pocket (the mod's
        # sidesteps) moves every poll but gets nowhere (sa-1: a keeper jittered for 80 s by the labs).
        window.append((now, p))
        while window and now - window[0][0] > PROGRESS_WINDOW_S:
            window.pop(0)
        if s["state"]["walking"]["active"]:
            following = bool(s["state"]["walking"].get("path_id"))
            limit = (STALL_PATH_S if following else STALL_S) if moved else FIRST_MOVE_GRACE_S
            span = now - window[0][0] if window else 0
            jitter = moved and span >= PROGRESS_WINDOW_S - 0.3 and max(
                math.hypot(q["x"] - window[0][1]["x"], q["y"] - window[0][1]["y"]) for _, q in window) < PROGRESS_MIN_TILES
            if now - last_move > limit or jitter:
                d.call(agent, "stop_walking")
                return {"status": "stalled", "reason": "jitter" if jitter else None, **base}
        if time.time() - t0 > timeout_s:
            d.call(agent, "stop_walking")
            return {"status": "timeout", "reason": None, **base}


ARRIVE_TOLERANCE = 3.0  # a stall this close to the goal counts as arrival


def _dist(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


RESCUE_MAX = 8.0        # tiles a boxed-in body is moved to open ground


def _rescue(d: Driver, agent: str, p: dict) -> dict | None:
    """A body with no path even 5 tiles away is boxed in (sa-2: drills and poles placed around it). Move it to the
    nearest open spot that has a path out, at most RESCUE_MAX tiles. Returns {from, to} or None."""
    probed = False
    for r in (5.0, 7.0):
        for k in range(8):
            a = k * math.pi / 4
            spot = d.lua(BACKOFF_LUA.format(x=p["x"] + r * math.cos(a), y=p["y"] + r * math.sin(a)))
            if not spot:
                continue
            if not probed:
                probed = True
                probe = _walk_once(d, agent, spot, 4.0)
                if probe["status"] != "failed" or probe.get("reason") != "no_path":
                    return None             # it can move: the goal is what's unreachable
            if _dist(spot, p) <= RESCUE_MAX:
                d.call(agent, "teleport", spot)
                d.log("rescue", agent=agent, at=p, to=spot)
                return {"from": {"x": round(p["x"], 1), "y": round(p["y"], 1)}, "to": spot}
    return None


def walk(d: Driver, agent: str, goal: dict, timeout_s: float) -> dict:
    """Walk to goal, recovering from getting caught on terrain.

    A stall within ARRIVE_TOLERANCE of the goal is treated as arrival. Otherwise:
    back off (checking the agent really moved, trying several directions), then
    detour via a point ~6 tiles to one side of the snag before re-pathing to the
    goal, alternating sides; after MAX_UNSTICKS report failed/stuck."""
    t0 = time.time()
    unsticks = 0
    total_ticks = 0
    rescued = None
    while True:
        res = _walk_once(d, agent, goal, max(5.0, timeout_s - (time.time() - t0)))
        if res["status"] == "failed" and res.get("reason") == "no_path" and not rescued and res.get("pos"):
            rescued = _rescue(d, agent, res["pos"])
            if rescued:
                continue
        total_ticks += res.get("ticks") or 0
        if res["status"] == "stalled" and res["pos"] and _dist(res["pos"], goal) <= ARRIVE_TOLERANCE:
            res = {**res, "status": "completed", "close_enough": round(_dist(res["pos"], goal), 2)}
        if res["status"] != "stalled":
            break
        if unsticks >= MAX_UNSTICKS:
            res = {**res, "status": "failed", "reason": "stuck"}
            break
        unsticks += 1
        p = res["pos"]
        dx, dy = goal["x"] - p["x"], goal["y"] - p["y"]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n          # toward goal
        px, py = -uy, ux                 # perpendicular
        side = 1 if unsticks % 2 else -1
        # 1. Back off: away from the goal first, then the sides; accept the first that moves us >= 1 tile.
        moved_to = None
        for bx, by in ((-ux * 3 + px * 2 * side, -uy * 3 + py * 2 * side), (-ux * 3, -uy * 3),
                       (px * 3 * side, py * 3 * side), (-px * 3 * side, -py * 3 * side)):
            back = d.lua(BACKOFF_LUA.format(x=p["x"] + bx, y=p["y"] + by))
            if not back:
                continue
            r = _walk_once(d, agent, back, 6.0)
            if r.get("pos") and _dist(r["pos"], p) >= 1.0:
                moved_to = r["pos"]
                break
        # 2. Detour: a point beside the snag, so the next path doesn't take the same corner.
        detour = None
        if moved_to:
            detour = d.lua(BACKOFF_LUA.format(x=p["x"] + px * 6 * side + ux * 2, y=p["y"] + py * 6 * side + uy * 2))
            if detour:
                _walk_once(d, agent, detour, 10.0)
        d.log("unstick", agent=agent, at=p, attempt=unsticks, moved_to=moved_to, detour=detour or None)
    res["ticks"] = total_ticks
    if rescued:
        res["boxed_in_moved"] = rescued
    if unsticks:
        res["unsticks"] = unsticks
    return res


class SoloWorld:
    """World access for a single explorer: load, update, save."""

    def __init__(self, d: Driver):
        self.d, self.world = d, World.load()

    def update(self, agent: str, pos: dict) -> dict:
        upd = self.world.update(self.d)
        self.world.save()
        return upd

    def finish(self, agent: str) -> None:
        pass


def explore_leg(d: Driver, agent: str, heading: float, max_dist: float, step: float, stop_on: set | None,
                world=None) -> dict:
    """Run one explore_leg. `world` needs update(agent, pos) -> {new_chunks, discoveries,
    ignored_small_patches, enemies} and finish(agent); default is a standalone SoloWorld."""
    world = world or SoloWorld(d)
    start = d.call(agent, "inspect", True, log=False)["result"]
    pre = world.update(agent, start["position"])  # absorb anything charted since the last run, silently

    pos, t_start = start["position"], start["tick"]
    report = {"behavior": "explore_leg", "agent": agent,
              "params": {"heading_deg": heading, "max_distance": max_dist, "step": step,
                         "stop_on": sorted(stop_on) if stop_on else "any"},
              "start": pos, "stop_reason": None, "discoveries": [], "enemies": [], "legs": [], "errors": [],
              "chunks_scanned": 0, "ignored_small_patches": 0}
    if pre["new_chunks"]:
        report["absorbed_chunks_before_start"] = pre["new_chunks"]

    def travelled() -> float:
        return math.hypot(pos["x"] - start["position"]["x"], pos["y"] - start["position"]["y"])

    while report["stop_reason"] is None:
        remaining = max_dist - travelled()
        if remaining < 4:
            report["stop_reason"] = "completed"
            break
        leg_len = min(step, remaining)
        leg = None
        tried = []
        for turn in (0, 30, -30, 60, -60):
            h = math.radians(heading + turn)
            tx, ty = pos["x"] + math.cos(h) * leg_len, pos["y"] + math.sin(h) * leg_len
            land = d.lua(LAND_LUA.format(x=tx, y=ty))
            if not land.get("generated"):
                leg = {"turn": turn, "result": {"status": "failed", "reason": "ungenerated"}}
                tried.append([turn, "ungenerated"])
                continue
            if not land.get("pos"):
                leg = {"turn": turn, "result": {"status": "failed", "reason": "no_land"}}
                tried.append([turn, "no_land"])
                continue
            res = walk(d, agent, land["pos"], timeout_s=leg_len / 4 + 20)
            leg = {"turn": turn, "goal": land["pos"], "result": res}
            tried.append([turn, res["status"] if res["status"] != "failed" else res.get("reason") or "failed"])
            if res.get("reason") == "stuck":
                break  # a stuck agent should not try other headings blindly
            if res["status"] == "completed":
                break
            if res["status"] not in ("failed",):
                break  # timeout/error/cancelled: don't keep turning
        leg["tried"] = tried
        if leg["result"].get("unsticks"):
            report["unsticks"] = report.get("unsticks", 0) + leg["result"]["unsticks"]
        report["legs"].append(leg)
        d.log("leg", **leg)
        res = leg["result"]
        if res.get("pos"):
            pos = res["pos"]
        if res["status"] != "completed":
            report["stop_reason"] = ("stuck" if res.get("reason") == "stuck" else
                                     {"failed": "blocked", "timeout": "timeout", "cancelled": "cancelled"}.get(res["status"], "error"))
            if res["status"] == "error":
                report["errors"].append(res.get("reason"))
            break

        time.sleep(0.5)  # let chart requests for freshly generated chunks land
        upd = world.update(agent, pos)
        found = [p for p in upd["discoveries"] if not stop_on or p["name"] in stop_on]
        report["chunks_scanned"] += upd["new_chunks"]
        report["ignored_small_patches"] += upd["ignored_small_patches"]
        report["discoveries"].extend(upd["discoveries"])
        report["enemies"].extend(upd["enemies"])
        if upd["enemies"]:
            report["stop_reason"] = "found_enemy"
        elif found:
            report["stop_reason"] = "found_resource"

    end = d.call(agent, "inspect", True, log=False)["result"]
    report["end"] = end["position"]
    report["distance"] = round(travelled(), 1)
    report["ticks"] = end["tick"] - t_start
    report["legs"] = [{"turn": l["turn"], "status": l["result"]["status"], "reason": l["result"].get("reason"),
                       "ticks": l["result"].get("ticks"),
                       **({"tried": l["tried"]} if len(l["tried"]) > 1 else {})} for l in report["legs"]]
    for p in report["discoveries"]:
        p["distance_from_agent"] = round(math.hypot(p["center"]["x"] - pos["x"], p["center"]["y"] - pos["y"]), 1)
    world.finish(agent)
    d.log("report", **report)
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("agent")
    ap.add_argument("heading", type=float)
    ap.add_argument("--max", type=float, default=400)
    ap.add_argument("--step", type=float, default=64)
    ap.add_argument("--stop-on", default="any")
    a = ap.parse_args()
    stop_on = None if a.stop_on == "any" else set(a.stop_on.split(","))
    d = Driver(f"explore-{a.agent}")
    print("transcript:", d.path, flush=True)
    report = explore_leg(d, a.agent, a.heading, a.max, a.step, stop_on)
    d.close()
    print(json.dumps(report))


if __name__ == "__main__":
    main()
