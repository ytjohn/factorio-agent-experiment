"""Blueprint templates and ghost plans: build tested layouts instead of designing them tile by tile.

Templates live in blueprints/<name>.toml: a blueprint string plus named ports (where belts come in
and go out) and a power point, in tile coordinates from the template's top-left corner. Placing
one lays the whole layout as ghosts (recipes, splitters and undergrounds included) and records it
as a plan; build_plan then fills the ghosts from any body's inventory.

Ghosts a human laid in the world work the same way: ghost_groups finds them, adopt_ghosts records
a group as a plan.

Placement rule (measured on sa-1, 2026-11-22): build_blueprint puts an entity at
position + (blueprint position - centre of the blueprint's tile bounding box). So a template's
top-left corner lands at position - half its size.
"""

import base64
import json
import math
import tomllib
import zlib
from pathlib import Path

import actions as A
import behaviors as B
import plans as PL
from driver import ROOT, Driver

LIB = ROOT / "blueprints"
DIRS = {0: "north", 4: "east", 8: "south", 12: "west"}


def decode(bp_string: str) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(bp_string[1:])))["blueprint"]


def _sizes(d: Driver, names: list) -> dict:
    q = json.dumps(sorted(set(names)))
    return d.lua("local o={} for _,n in pairs(helpers.json_to_table([==[" + q + "]==])) do local p=prototypes.entity[n] "
                 "if p then o[n]={p.tile_width,p.tile_height} end end rcon.print(helpers.table_to_json(o))") or {}


def load(name: str) -> dict:
    f = LIB / f"{name}.toml"
    if not f.exists() or "/" in name:
        raise A.ActionError(f"no template {name}; see fac_templates")
    return tomllib.loads(f.read_text())


def _bom(entities: list) -> dict:
    out: dict = {}
    for e in entities:
        out[e["name"]] = out.get(e["name"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def templates() -> dict:
    out = []
    for f in sorted(LIB.glob("*.toml")):
        t = tomllib.loads(f.read_text())
        bp = decode(t["string"])
        out.append({"name": t["name"], "title": t.get("title", ""), "size": t["size"],
                    "description": t.get("description", "").strip(), "ports": t.get("ports", []),
                    "power": t.get("power"), "bill_of_materials": _bom(bp["entities"])})
    return {"templates": out,
            "how": "fac_place_template{name, at: top-left corner} lays it out as ghosts (it checks the space first) "
                   "and returns a plan id; fac_build_plan fills the ghosts from a body's inventory. Ports and power "
                   "come back in world coordinates: connect belts to the ports, a pole near the power point."}


def _layout(d: Driver, t: dict, at: dict):
    """World position for build_blueprint so the top-left lands on `at`, and every entity's world spot."""
    bp = decode(t["string"])
    ents = bp["entities"]
    size = _sizes(d, [e["name"] for e in ents])
    boxes = []
    for e in ents:
        w, h = size.get(e["name"], [1, 1])
        if e.get("direction", 0) in (4, 12) and w != h:
            w, h = h, w
        boxes.append((e["position"]["x"] - w / 2, e["position"]["y"] - h / 2,
                      e["position"]["x"] + w / 2, e["position"]["y"] + h / 2))
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    left, top = math.floor(at["x"]), math.floor(at["y"])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pos = {"x": left + (cx - x0), "y": top + (cy - y0)}
    world = [{"name": e["name"], "x": left + (e["position"]["x"] - x0), "y": top + (e["position"]["y"] - y0),
              "direction": e.get("direction", 0), "type": e.get("type"),
              "w": bx[2] - bx[0], "h": bx[3] - bx[1]} for e, bx in zip(ents, boxes)]
    return pos, world, (left, top), (x1 - x0, y1 - y0)


CHECK_LUA = """
local s=game.surfaces[1] local bad={{}} local n=0
for _,e in pairs(helpers.json_to_table([==[{items}]==])) do
  n=n+1
  local ok=s.can_place_entity{{name=e.name, position={{e.x,e.y}}, direction=e.direction, force='player',
                               build_check_type=defines.build_check_type.manual}}
  local box={{{{e.x-e.w/2+0.1,e.y-e.h/2+0.1}},{{e.x+e.w/2-0.1,e.y+e.h/2-0.1}}}}
  if ok and s.count_entities_filtered{{area=box, name='entity-ghost'}}>0 then ok=false end
  if not ok then
    local why=nil
    local w=s.count_tiles_filtered{{area=box, collision_mask='water_tile'}}
    if w>0 then why='water' else
      for _,x in pairs(s.find_entities_filtered{{area=box}}) do
        if x.type~='resource' and x.type~='character' then why=x.name break end end
    end
    -- only a body in the way: a ghost can go there, and building steps the body aside
    if why then
      if #bad<8 then bad[#bad+1]={{name=e.name,x=e.x,y=e.y,by=why}} else bad[#bad+1]=1 end
    end
  end
end
rcon.print(helpers.table_to_json({{checked=n, blocked=bad}}))
"""


def place_template(d: Driver, agent: str, name: str, at: dict) -> dict:
    t = load(name)
    pos, world, (left, top), (w, h) = _layout(d, t, at)
    chk = d.lua(CHECK_LUA.format(items=json.dumps(world))) or {}
    blocked = chk.get("blocked") or []
    if blocked:
        shown = [b for b in blocked if isinstance(b, dict)]
        raise A.ActionError(
            f"{len(blocked)} of {len(world)} tiles blocked for {name} at top-left ({left},{top}) "
            f"({w:g}x{h:g}), e.g. {[(b['name'], b['x'], b['y'], b['by']) for b in shown[:4]]}. Nothing placed. "
            f"Clear them (trees and rocks: mark_deconstruct or pick up) or choose another spot (fac_find_site).")
    B._near(d, agent, {"x": left + w / 2, "y": top + h / 2})
    r = A._ok(d.call(agent, "build_blueprint", t["string"], pos, 0, False), "build_blueprint")
    items = [{"name": g["name"], "pos": g["position"], "direction": g.get("direction"), "role": g["name"], "fuel": 0}
             for g in r.get("entities") or []]
    plan = _record(d, f"template-{name}", items, {"template": name, "top_left": {"x": left, "y": top}})
    return {**plan, "template": name, "top_left": {"x": left, "y": top}, "size": [w, h],
            "ghosts_placed": r.get("ghosts"), "not_placed": r.get("not_placed"),
            "ports": [{**p, "x": left + p["x"], "y": top + p["y"]} for p in t.get("ports", [])],
            "power": {**t["power"], "x": left + t["power"]["x"], "y": top + t["power"]["y"]} if t.get("power") else None,
            "next": f"fac_build_plan with {plan['plan_id']} on a body carrying the bill of materials; "
                    "then belts to the ports and a pole to the power point"}


def _record(d: Driver, name: str, items: list, extra: dict) -> dict:
    plans = PL._load()
    pid = PL._new_id(plans, name)
    plans[pid] = {"id": pid, "layout": name, "n": 0, "items": items, "created_tick": d.tick(), **extra}
    PL._save(plans)
    return {"plan_id": pid, "ghosts": len(items), "bill_of_materials": _bom(items)}


GHOSTS_LUA = """
local s=game.surfaces[1] local q=helpers.json_to_table([==[{q}]==])
local f={{name='entity-ghost', force='player'}}
if q.area then f.area=q.area end
local out={{}}
for _,g in pairs(s.find_entities_filtered(f)) do
  local r={{g.ghost_name, g.position.x, g.position.y, g.direction}}
  out[#out+1]=r
end
rcon.print(helpers.table_to_json(out))
"""


def _ghosts(d: Driver, area=None) -> list:
    return d.lua(GHOSTS_LUA.format(q=json.dumps({"area": area} if area else {}))) or []


def ghost_groups(d: Driver, gap: float = 6.0) -> dict:
    """Unbuilt ghosts in the world, grouped by proximity (gap tiles), with what each group needs."""
    gs = _ghosts(d)
    cell = {}
    for i, g in enumerate(gs):
        cell.setdefault((math.floor(g[1] / gap), math.floor(g[2] / gap)), []).append(i)
    seen, groups = set(), []
    for start in list(cell):
        if start in seen:
            continue
        stack, members = [start], []
        seen.add(start)
        while stack:
            cx, cy = stack.pop()
            members.extend(cell[(cx, cy)])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (cx + dx, cy + dy)
                    if nb in cell and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        es = [gs[i] for i in members]
        xs, ys = [e[1] for e in es], [e[2] for e in es]
        groups.append({"area": [{"x": math.floor(min(xs)), "y": math.floor(min(ys))},
                                {"x": math.ceil(max(xs)), "y": math.ceil(max(ys))}],
                       "centre": {"x": round(sum(xs) / len(xs)), "y": round(sum(ys) / len(ys))},
                       "ghosts": len(es), "bill_of_materials": _bom([{"name": e[0]} for e in es])})
    groups.sort(key=lambda g: -g["ghosts"])
    plans = PL._load()
    adopted = {json.dumps(p.get("area")): pid for pid, p in plans.items() if p.get("area")}
    for g in groups:
        g["plan_id"] = adopted.get(json.dumps(g["area"]))
    return {"groups": groups[:20], "total_ghosts": len(gs),
            "how": "fac_adopt_ghosts{area} records a group as a plan (keeps its recipes and settings); "
                   "fac_build_plan fills it from a body's inventory, nearest ghosts first."}


def adopt_ghosts(d: Driver, area: list, name: str = "ghosts") -> dict:
    a = [[area[0]["x"] - 0.5, area[0]["y"] - 0.5], [area[1]["x"] + 0.5, area[1]["y"] + 0.5]]
    gs = _ghosts(d, a)
    if not gs:
        raise A.ActionError("no ghosts in that area (fac_ghosts lists them)")
    items = [{"name": g[0], "pos": {"x": g[1], "y": g[2]}, "direction": g[3], "role": g[0], "fuel": 0} for g in gs]
    plan = _record(d, name, items, {"area": area})
    return {**plan, "next": f"fac_build_plan with {plan['plan_id']}; fac_plan_status shows what is still missing"}
