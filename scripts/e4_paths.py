#!/usr/bin/env python3
"""E4 pathfinder probes: path compute time and detour, without walking.

    scripts/e4_paths.py [agent_iface]

For each target: teleport the agent home, walk_to(target), poll until the
path arrives or fails, record ticks/waypoints/length, then stop_walking.
Prints a table and logs to runs/. Uses mod 0.1.5 last_results for failures.
"""

import json
import math
import sys
import time

from driver import Driver

AGENT = sys.argv[1] if len(sys.argv) > 1 else "agent_1"
DIRS = {"E": (1, 0), "NE": (1, -1), "N": (0, -1), "NW": (-1, -1), "W": (-1, 0), "SW": (-1, 1), "S": (0, 1), "SE": (1, 1)}
DISTS = [50, 100, 200, 400, 550]
TIMEOUT_TICKS = 60 * 30

PROBE_LUA = """
local st=remote.call('{a}','inspect_state') local w=st.walking or {{}}
local ins=remote.call('{a}','inspect',true)
local n=w.path and #w.path or 0 local len=0 local last=nil
if n>0 then local p=st.character.position local px,py=p.x,p.y
  for i=1,n do local q=w.path[i].position len=len+math.sqrt((q.x-px)^2+(q.y-py)^2) px,py=q.x,q.y end
  last=w.path[n].position end
rcon.print(helpers.table_to_json({{tick=game.tick, pending=w.path_id~=nil, waypoints=n, length=len, path_end=last,
  pos=ins.position, last=ins.last_results and ins.last_results.walking}}))
"""

TARGET_LUA = """
local s=game.surfaces[1] local t={{x={x},y={y}}}
local c=s.find_non_colliding_position('character',t,12,0.5)
local ch={{x=math.floor(t.x/32),y=math.floor(t.y/32)}}
rcon.print(helpers.table_to_json({{target=c, generated=s.is_chunk_generated(ch), charted=game.forces.player.is_chunk_charted(s,ch)}}))
"""

SEGMENT_LUA = """
local s=game.surfaces[1] local x0,y0,x1,y1={x0},{y0},{x1},{y1}
local L=math.sqrt((x1-x0)^2+(y1-y0)^2) local water,trees=0,0
for i=0,math.floor(L/4) do local f=(i*4)/L local x,y=x0+(x1-x0)*f,y0+(y1-y0)*f
  water=water+s.count_tiles_filtered{{position={{x,y}},radius=2,collision_mask='water_tile'}}
  trees=trees+s.count_entities_filtered{{position={{x,y}},radius=2,type='tree'}} end
local cliffs=s.count_entities_filtered{{type='cliff',area={{{{math.min(x0,x1)-2,math.min(y0,y1)-2}},{{math.max(x0,x1)+2,math.max(y0,y1)+2}}}}}}
rcon.print(helpers.table_to_json({{water_samples=water, tree_samples=trees, cliffs_in_bbox=cliffs}}))
"""


def probe(d: Driver, home: dict, label: str, raw_target: dict, options: dict | None) -> dict:
    d.call(AGENT, "teleport", home)
    tgt = d.lua(TARGET_LUA.format(x=raw_target["x"], y=raw_target["y"]))
    rec = {"label": label, "raw_target": raw_target, "options": options or {}, **tgt}
    goal = tgt.get("target") or raw_target  # in water/ungenerated: ask for the raw point anyway
    rec["goal"] = goal
    seg = d.lua(SEGMENT_LUA.format(x0=home["x"], y0=home["y"], x1=goal["x"], y1=goal["y"]))
    rec.update(seg)
    straight = math.hypot(goal["x"] - home["x"], goal["y"] - home["y"])
    rec["straight"] = round(straight, 1)

    args = [goal, False, options] if options else [goal]
    resp = d.call(AGENT, "walk_to", *args)
    t0 = resp["tick"]
    before_seq = None
    rec["outcome"] = "timeout"
    while True:
        time.sleep(0.03)
        p = d.lua(PROBE_LUA.format(a=AGENT))
        last = p.get("last") or {}
        if last.get("action_id") == resp["result"].get("action_id") and last.get("status") == "failed":
            rec.update(outcome="failed", reason=last.get("reason"), ticks=last["tick"] - t0)
            break
        if p["waypoints"] > 0:
            rec.update(outcome="path", ticks=p["tick"] - t0, waypoints=p["waypoints"],
                       path_length=round(p["length"], 1), path_end=p["path_end"],
                       detour=round(p["length"] / straight, 3) if straight else None)
            if p["path_end"]:
                rec["end_gap"] = round(math.hypot(p["path_end"]["x"] - goal["x"], p["path_end"]["y"] - goal["y"]), 2)
            break
        if p["tick"] - t0 > TIMEOUT_TICKS:
            rec["ticks"] = p["tick"] - t0
            break
    d.call(AGENT, "stop_walking")
    d.log("probe", **rec)
    return rec


def main() -> None:
    d = Driver("e4-paths")
    print("transcript:", d.path)
    home = d.call(AGENT, "get_position")["result"]
    home = {"x": home["x"], "y": home["y"]}
    d.log("start", agent=AGENT, home=home)
    rows = []
    for name, (ux, uy) in DIRS.items():
        norm = math.hypot(ux, uy)
        for dist in DISTS:
            tgt = {"x": round(home["x"] + ux / norm * dist, 1), "y": round(home["y"] + uy / norm * dist, 1)}
            rows.append(probe(d, home, f"{name}{dist}", tgt, None))
            if dist >= 400:
                rows.append(probe(d, home, f"{name}{dist}+long", tgt, {"pathfind_flags": {"long_path": True}}))
    for dist in (650, 800):  # beyond generated chunks (edge ~576)
        tgt = {"x": home["x"] + dist, "y": home["y"]}
        rows.append(probe(d, home, f"E{dist}-ungenerated", tgt, None))
    d.call(AGENT, "teleport", home)
    d.close()

    print(f"{'label':22} {'gen':3} {'water':>5} {'trees':>5} {'cliff':>5} {'straight':>8} {'outcome':8} {'ticks':>5} {'len':>7} {'detour':>6} {'gap':>5}")
    for r in rows:
        print(f"{r['label']:22} {'y' if r.get('generated') else 'n':3} {r['water_samples']:5} {r['tree_samples']:5} "
              f"{r['cliffs_in_bbox']:5} {r['straight']:8} {r['outcome'] + ('/' + r['reason'] if r.get('reason') else ''):8} "
              f"{r.get('ticks', ''):>5} {r.get('path_length', ''):>7} {r.get('detour', ''):>6} {r.get('end_gap', ''):>5}"
              + ("" if r.get("target") else "  (goal not on land)"))


if __name__ == "__main__":
    main()
