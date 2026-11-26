"""Built templates stay as drawn: the gateway refuses changes that take a city-block template away from its plan.

Session 38: a lead filtered a template's inserters, picked up a template part as "stealing belts" and added a
belt join that squeezed the pack belt onto one lane. Each step was locally reasonable; together they broke the
block, and fac_plan_status (template parts only) couldn't see the extra join. The playbook bets that agents can
follow a rigid definition, so the rigidity lives here, not in the prompt:

- inside a block template's footprint (the block's interior, inside the streets) a job may only move the block
  toward its plan: place a missing part at its tile and direction, turn a part to its plan direction, pick up
  something that isn't in the plan;
- picking up or turning a plan part off-plan, setting a filter the template doesn't have, or placing anything the
  plan doesn't have there is refused, unless the lead declared a rebuild (fac_rebuild_start) whose area covers it;
- fac_plan_status lists what is inside the footprint that the plan doesn't have (foreign).
Electric poles are free: a pole line to the block's power point may end inside it.
"""

from __future__ import annotations

import json
from pathlib import Path

import blocks as BK
import plans as PL
import templates as TP

DIRS = {"north": 0, "east": 4, "south": 8, "west": 12}
NAMES = {v: k for k, v in DIRS.items()}
PLACING = ("place", "place_many", "place_belt", "place_underground", "place_pipe", "place_blueprint", "build_drill")
GUARDED = PLACING + ("pickup", "rotate", "set_inserter_filter", "set_splitter", "set_recipe")
FREE = ("small-electric-pole", "medium-electric-pole", "big-electric-pole", "substation")

FOREIGN_LUA = """
local s=game.surfaces[1]
local want={{}} for _,it in pairs(helpers.json_to_table([==[{items}]==])) do want[it.name..'@'..it.x..','..it.y]=true end
local out={{}}
for _,e in pairs(s.find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},force='player'}}) do
  local n=e.name local t=e.type
  if t=='entity-ghost' then n=e.ghost_name end
  if t~='character' and t~='electric-pole' and t~='item-request-proxy' and t~='entity-ghost' then
    local k=n..'@'..e.position.x..','..e.position.y
    if not want[k] then out[#out+1]={{name=n,x=e.position.x,y=e.position.y,direction=e.direction}} end
  end
end
rcon.print(helpers.table_to_json(out))
"""


def _block_template(name: str) -> bool:
    try:
        return bool(TP.load(name).get("block"))
    except Exception:
        return False


def footprint(plan: dict) -> list | None:
    """[x0, y0, x1, y1] a block template's plan owns: its block's interior (inside the 2-tile streets)."""
    tpl, tl = plan.get("template"), plan.get("top_left")
    if not tpl or not tl or not _block_template(tpl):
        return None
    x0, y0, x1, y1 = BK.bounds(BK.block_at(tl["x"] + 0.5, tl["y"] + 0.5))
    return [x0 + BK.STREET, y0 + BK.STREET, x1 - BK.STREET, y1 - BK.STREET]


def template_plans() -> list:
    """The newest plan of each block template, with its footprint."""
    newest = {}
    for p in PL._load().values():
        fp = footprint(p)
        if fp:
            k = tuple(fp)
            if k not in newest or p.get("created_tick", 0) >= newest[k].get("created_tick", 0):
                newest[k] = {**p, "footprint": fp}
    return list(newest.values())


def _inside(fp: list, x: float, y: float) -> bool:
    return fp[0] <= x <= fp[2] and fp[1] <= y <= fp[3]


def _key(x: float, y: float) -> tuple:
    return (round(float(x) * 2), round(float(y) * 2))


def _index(plan: dict) -> dict:
    return {_key(i["pos"]["x"], i["pos"]["y"]): i for i in plan.get("items") or []}


def foreign(d, plan: dict) -> list:
    """What stands inside the plan's footprint that the plan doesn't have (poles aside)."""
    fp = plan.get("footprint") or footprint(plan)
    if not fp:
        return []
    items = [{"name": i["name"], "x": i["pos"]["x"], "y": i["pos"]["y"]} for i in plan.get("items") or []]
    r = d.lua(FOREIGN_LUA.format(items=json.dumps(items), x0=fp[0], y0=fp[1], x1=fp[2], y1=fp[3]))
    out = r if isinstance(r, list) else []
    for f in out:
        f["direction"] = NAMES.get(f.get("direction"), f.get("direction"))
    return out


def _rebuilding(state_dir: Path, controller: str, fp: list) -> bool:
    p = Path(state_dir) / "rebuilds.json"
    rows = json.loads(p.read_text()) if p.exists() else []
    for r in rows:
        a = r.get("area")
        if r.get("state") == "active" and r.get("by") == controller and a and len(a) == 2:
            ax0, ax1 = sorted((a[0]["x"], a[1]["x"]))
            ay0, ay1 = sorted((a[0]["y"], a[1]["y"]))
            if ax0 <= fp[2] and fp[0] <= ax1 and ay0 <= fp[3] and fp[1] <= ay1:
                return True
    return False


def _tiles(tool: str, a: dict) -> list:
    """[(entity, x, y, direction or None)] a placing job puts down."""
    d = a.get("direction")
    d = DIRS.get(d, d) if d is not None else None
    if tool == "place":
        p = a.get("position") or {}
        return [(a.get("entity", ""), p.get("x"), p.get("y"), d)]
    if tool == "place_many":
        return [(a.get("entity", ""), p.get("x"), p.get("y"), d) for p in a.get("positions") or []]
    if tool == "build_drill":
        p = a.get("position") or {}
        return [(a.get("entity") or "electric-mining-drill", p.get("x"), p.get("y"), d)]
    if tool == "place_underground":
        ent = a.get("entity") or "underground-belt"
        return [(ent, (a.get(k) or {}).get("x"), (a.get(k) or {}).get("y"), None) for k in ("entrance", "exit")]
    if tool == "place_pipe":
        import building as BL
        try:
            return [(e, p["x"], p["y"], dd) for e, p, dd in BL.pipe_route(a.get("waypoints") or [],
                                                                         into_underground=a.get("into_underground") is True)]
        except Exception:
            return []
    if tool == "place_belt":
        wp = a.get("waypoints") or []
        out = []
        for p, q in zip(wp, wp[1:]):
            x, y, qx, qy = float(p["x"]), float(p["y"]), float(q["x"]), float(q["y"])
            dx, dy = (qx > x) - (qx < x), (qy > y) - (qy < y)
            flow = {(1, 0): 4, (-1, 0): 12, (0, 1): 8, (0, -1): 0}.get((dx, dy))
            while (x, y) != (qx, qy):
                out.append((a.get("entity") or "transport-belt", x, y, flow))
                x, y = x + dx, y + dy
        if wp:
            out.append((a.get("entity") or "transport-belt", float(wp[-1]["x"]), float(wp[-1]["y"]), out[-1][3] if out else None))
        return out
    return []


def check(state_dir: Path, controller: str, tool: str, a: dict) -> str | None:
    """Why this job is refused (it takes a built block template away from its plan), or None."""
    if tool not in GUARDED or controller == "operator":
        return None
    plans = template_plans()
    if not plans:
        return None

    def owner(x, y):
        for p in plans:
            if x is not None and y is not None and _inside(p["footprint"], float(x), float(y)):
                return p
        return None

    def refuse(p, what):
        if _rebuilding(state_dir, controller, p["footprint"]):
            return None
        blk = BK.block_at(p["footprint"][0] + 1, p["footprint"][1] + 1)
        return (f"{what} Block {blk} is built from template {p['template']} (plan {p['id']}): inside it only the "
                f"template's own parts go, as drawn. A part that looks wrong means an input is wrong (a missing feed, "
                f"a lane, power): fix the feed, not the block. fac_plan_status {p['id']} lists what is missing, "
                f"turned or foreign. To change the block itself, fac_rebuild_start with an area covering it first.")

    if tool in PLACING:
        for ent, x, y, d in _tiles(tool, a):
            p = owner(x, y)
            if not p or ent in FREE:
                continue
            it = _index(p).get(_key(x, y))
            if not it or it["name"] != ent:
                return refuse(p, f"{ent} at ({x},{y}) is not in the template (it has "
                                 f"{it['name'] if it else 'nothing'} there).")
            if d is not None and it.get("direction") is not None and d != it["direction"] and tool != "place_belt":
                return refuse(p, f"{ent} at ({x},{y}) faces {NAMES.get(it['direction'])} in the template, "
                                 f"not {NAMES.get(d, d)}.")
        return None
    pos = a.get("position") or {}
    p = owner(pos.get("x"), pos.get("y"))
    if not p:
        return None
    it = _index(p).get(_key(pos.get("x"), pos.get("y")))
    if not it:
        return None                                   # a foreign entity: picking it up or fixing it is fine
    if tool == "pickup":
        return refuse(p, f"{it['name']} at ({pos.get('x')},{pos.get('y')}) is a template part.")
    if tool == "rotate":
        want = it.get("direction")
        d = a.get("direction")
        if want is not None and (d is None or DIRS.get(d, d) != want):
            return refuse(p, f"{it['name']} at ({pos.get('x')},{pos.get('y')}) faces {NAMES.get(want)} in the "
                             f"template: turn it only with direction={NAMES.get(want)}.")
        return None
    if tool == "set_inserter_filter":
        want = sorted(it.get("filters") or [])
        if sorted(a.get("items") or []) != want:
            return refuse(p, f"the template's inserter at ({pos.get('x')},{pos.get('y')}) has "
                             f"{'filters ' + str(want) if want else 'no filter'}.")
        return None
    if tool in ("set_splitter", "set_recipe"):
        if tool == "set_recipe" and it.get("recipe") and a.get("recipe") == it["recipe"]:
            return None
        return refuse(p, f"{it['name']} at ({pos.get('x')},{pos.get('y')}) is set as the template has it.")
    return None
