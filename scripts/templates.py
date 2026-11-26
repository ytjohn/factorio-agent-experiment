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
import re
import tomllib
import zlib
from pathlib import Path

import actions as A
import behaviors as B
import blocks as BK
import building as BL
import plans as PL
from driver import ROOT, Driver

LIB = ROOT / "blueprints"
DIRS = {0: "north", 4: "east", 8: "south", 12: "west"}


def decode(bp_string: str) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(bp_string[1:])))["blueprint"]


def decode_any(bp_string: str) -> dict:
    """A blueprint or a blueprint book, as the game exports it ({"blueprint": ...} or {"blueprint_book": ...})."""
    return json.loads(zlib.decompress(base64.b64decode(bp_string.strip()[1:])))


def encode(bp: dict) -> str:
    return "0" + base64.b64encode(zlib.compress(json.dumps({"blueprint": bp}, separators=(",", ":")).encode(), 9)).decode()


# Never laid as ghosts: decoration, and the constant combinators Nilaus's blocks use as lane labels on the road.
SKIP_ALWAYS = {"small-lamp", "constant-combinator"}

MAKEABLE_LUA = """
local o={} local r=game.forces.player.recipes
for _,n in pairs(helpers.json_to_table([==[NAMES]==])) do
  local p=prototypes.entity[n] local ok=false
  if p and p.items_to_place_this then
    for _,it in pairs(p.items_to_place_this) do
      local nm=type(it)=='string' and it or it.name
      if r[nm] and r[nm].enabled then ok=true end
    end
  end
  o[n]=ok
end
rcon.print(helpers.table_to_json(o))
"""


def buildable(d: Driver, bp: dict) -> tuple:
    """The blueprint with only what this force can make (an enabled recipe for the item that places it), without
    lamps and label combinators, ground tiles (concrete/stone path is optional) or grid snapping; and what was left
    out, by name. The user: they place what they can actually make items for."""
    names = sorted({e["name"] for e in bp.get("entities", [])})
    ok = d.lua(MAKEABLE_LUA.replace("NAMES", json.dumps(names))) or {}
    keep, skipped = [], {}
    for e in bp.get("entities", []):
        if e["name"] in SKIP_ALWAYS or not ok.get(e["name"]):
            why = "decoration/label" if e["name"] in SKIP_ALWAYS else "not researched yet"
            skipped[f"{e['name']} ({why})"] = skipped.get(f"{e['name']} ({why})", 0) + 1
            continue
        keep.append(e)
    nums = {e["entity_number"] for e in keep if "entity_number" in e}
    out = {k: v for k, v in bp.items() if k not in ("tiles", "snap-to-grid", "absolute-snapping",
                                                    "position-relative-to-grid", "entities", "wires")}
    out["entities"] = keep
    if bp.get("wires"):
        out["wires"] = [w for w in bp["wires"] if w[0] in nums and w[2] in nums]
    return out, skipped


def _sizes(d: Driver, names: list) -> dict:
    q = json.dumps(sorted(set(names)))
    return d.lua("local o={} for _,n in pairs(helpers.json_to_table([==[" + q + "]==])) do local p=prototypes.entity[n] "
                 "if p then o[n]={p.tile_width,p.tile_height} end end rcon.print(helpers.table_to_json(o))") or {}


AGENT_LIB = LIB / "agents"          # templates the leads saved from their own working builds


def _file(name: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", name or ""):
        return None
    for f in (LIB / f"{name}.toml", LIB / "playbook" / f"{name}.toml", AGENT_LIB / f"{name}.toml"):
        if f.exists():
            return f
    return None


def load(name: str) -> dict:
    f = _file(name)
    if not f:
        raise A.ActionError(f"no template {name}; see fac_templates")
    return tomllib.loads(f.read_text())


def _bom(entities: list) -> dict:
    out: dict = {}
    for e in entities:
        out[e["name"]] = out.get(e["name"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def templates() -> dict:
    out = []
    for f in sorted(LIB.glob("*.toml")) + sorted(AGENT_LIB.glob("*.toml")):
        t = tomllib.loads(f.read_text())
        bp = decode(t["string"])
        out.append({"name": t["name"], "title": t.get("title", ""), "size": t["size"],
                    **({"fills": "one city block (place with block=...)"} if t.get("block") else {}),
                    "by": t.get("author", "human"), "verified": t.get("verified"),
                    "description": t.get("description", "").strip(), "ports": t.get("ports", []),
                    "power": t.get("power"), "bill_of_materials": _bom(bp["entities"])})
    return {"templates": out,
            "how": "fac_place_template{name, at: top-left corner} (or {name, block: \"NN83\"} for a template that fills "
                   "a city block) lays it out as ghosts (it checks the space first, and clears trees and rocks); only what "
                   "your force can make is laid (research-locked parts, lamps and labels are left out) "
                   "and returns a plan id; fac_build_plan fills the ghosts from a body's inventory. Ports and power "
                   "come back in world coordinates: connect belts to the ports, a pole near the power point."}


def _layout(d: Driver, t: dict, at: dict):
    return _layout_bp(d, decode(t["string"]), at)


def _bbox(d: Driver, ents: list) -> tuple:
    size = _sizes(d, [e["name"] for e in ents])
    boxes = []
    for e in ents:
        w, h = size.get(e["name"], [1, 1])
        if e.get("direction", 0) in (4, 12) and w != h:
            w, h = h, w
        boxes.append((e["position"]["x"] - w / 2, e["position"]["y"] - h / 2,
                      e["position"]["x"] + w / 2, e["position"]["y"] + h / 2))
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def plan_world(d: Driver, name: str, at: dict | None = None, block: str | None = None) -> dict:
    """What placing template `name` would lay down: the buildable blueprint, where its top-left goes, and every
    entity's world spot. A block template (block = true in its file, coordinates from the block's corner) goes at
    the named city block; any other at `at`, its top-left corner."""
    t = load(name)
    bp, skipped = buildable(d, decode(t["string"]))
    if not bp["entities"]:
        raise A.ActionError(f"nothing in {name} can be made yet (all of it needs research): {skipped}")
    corner = None
    if t.get("block"):
        if not block:
            raise A.ActionError(f"{name} fills a city block: pass block (e.g. \"NN83\", a free block you claimed; "
                                "fac_blocks), not at")
        try:
            corner = BK.bounds(BK.normalize([block])[0])[:2]
        except ValueError as exc:
            raise A.ActionError(str(exc))
        x0, y0, _, _ = _bbox(d, bp["entities"])
        at = {"x": corner[0] + x0, "y": corner[1] + y0}
    elif at is None:
        raise A.ActionError(f"pass at: where {name}'s top-left corner goes")
    pos, world, (left, top), (w, h) = _layout_bp(d, bp, at)
    return {"t": t, "bp": bp, "skipped": skipped, "corner": corner, "pos": pos, "world": world,
            "left": left, "top": top, "w": w, "h": h}


def _layout_bp(d: Driver, bp: dict, at: dict):
    """World position for build_blueprint so the top-left lands on `at`, and every entity's world spot."""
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
local s=game.surfaces[1] local bad={{}} local clear={{}} local seen={{}} local n=0
local CLEARABLE={{tree=true, ['simple-entity']=true, ['item-entity']=true}}
for _,e in pairs(helpers.json_to_table([==[{items}]==])) do
  n=n+1
  local box={{{{e.x-e.w/2+0.1,e.y-e.h/2+0.1}},{{e.x+e.w/2-0.1,e.y+e.h/2-0.1}}}}
  local ok=s.can_place_entity{{name=e.name, position={{e.x,e.y}}, direction=e.direction, force='player',
                               build_check_type=defines.build_check_type.manual}}
  if ok and s.count_entities_filtered{{area=box, name='entity-ghost'}}>0 then ok=false end
  if not ok then
    local hard=nil
    if s.count_tiles_filtered{{area=box, collision_mask='water_tile'}}>0 then hard='water' end
    for _,x in pairs(s.find_entities_filtered{{area=box}}) do
      if CLEARABLE[x.type] then
        local k=x.position.x..','..x.position.y
        if not seen[k] then seen[k]=true clear[#clear+1]={{type=x.type, name=x.name, x=x.position.x, y=x.position.y}} end
      elseif x.type~='resource' and x.type~='character' and x.type~='corpse' then hard=hard or x.name end
    end
    -- only a body in the way: a ghost can go there, and building steps the body aside
    if hard then
      if #bad<8 then bad[#bad+1]={{name=e.name,x=e.x,y=e.y,by=hard}} else bad[#bad+1]=1 end
    end
  end
end
rcon.print(helpers.table_to_json({{checked=n, blocked=bad, clear=clear}}))
"""

MAX_CLEAR = 80


def _clear(d: Driver, agent: str, obstacles: list) -> dict:
    """Mine trees and rocks, pick up items on the ground: nearest first, re-checking each still exists."""
    cleared, failed = 0, []
    todo = list(obstacles)
    while todo:
        here = A.position(d, agent)
        todo.sort(key=lambda o: A.dist(here, o))
        o = todo.pop(0)
        alive = d.lua(f"rcon.print(game.surfaces[1].count_entities_filtered{{position={{{o['x']},{o['y']}}},radius=0.2,"
                      f"type={json.dumps(o['type'])}}})")
        if not alive:
            continue
        try:
            if o["type"] == "item-entity":
                if A.dist(here, o) > 8:
                    A.walk(d, agent, o, timeout_s=60)
                A._ok(d.call(agent, "pickup_entity", "item-on-ground", {"x": o["x"], "y": o["y"]}), "pick up item")
            else:
                kind = "tree" if o["type"] == "tree" else "rock"
                for _ in range(4):
                    if A.dist(A.position(d, agent), o) > 2.2:
                        A.walk(d, agent, o, timeout_s=60)
                    A.mine(d, agent, kind, 1)
                    if not d.lua(f"rcon.print(game.surfaces[1].count_entities_filtered{{position={{{o['x']},{o['y']}}},"
                                 f"radius=0.2,type={json.dumps(o['type'])}}})"):
                        break
            cleared += 1
        except Exception as exc:
            failed.append(f"{o['name']}@({o['x']},{o['y']}): {str(exc)[:60]}")
            if len(failed) > 4:
                break
    return {"cleared": cleared, "failed": failed}


def plan_block(plan: dict) -> str | None:
    """The city block a block template's plan was placed in (older plans: from the middle of its footprint)."""
    if plan.get("block"):
        return plan["block"]
    tl = plan.get("top_left")
    if not tl:
        return None
    try:
        w, h = plan.get("size") or load(plan["template"])["size"]
    except Exception:
        w, h = 50, 50
    return BK.block_at(tl["x"] + w / 2, tl["y"] + h / 2)


def place_template(d: Driver, agent: str, name: str, at: dict | None = None, clear: bool = True,
                   block: str | None = None) -> dict:
    pw = plan_world(d, name, at, block)
    t, pos, world, left, top, w, h = pw["t"], pw["pos"], pw["world"], pw["left"], pw["top"], pw["w"], pw["h"]
    chk = d.lua(CHECK_LUA.format(items=json.dumps(world))) or {}
    blocked = chk.get("blocked") or []
    if blocked:
        shown = [b for b in blocked if isinstance(b, dict)]
        raise A.ActionError(
            f"{len(blocked)} parts of {name} at top-left ({left},{top}) ({w:g}x{h:g}) are blocked by buildings, "
            f"ghosts or water, e.g. {[(b['name'], b['x'], b['y'], b['by']) for b in shown[:4]]}. Nothing placed. "
            f"Choose another spot (fac_find_site), or move what is in the way.")
    obstacles = chk.get("clear") or []
    cleared = None
    if obstacles:
        if not clear:
            raise A.ActionError(f"{len(obstacles)} trees/rocks/items in the area; pass clear=true to clear them first")
        if len(obstacles) > MAX_CLEAR:
            raise A.ActionError(f"{len(obstacles)} trees/rocks in the area (more than {MAX_CLEAR}); pick a clearer spot")
        cleared = _clear(d, agent, obstacles)
        chk = d.lua(CHECK_LUA.format(items=json.dumps(world))) or {}
        if chk.get("blocked") or chk.get("clear"):
            raise A.ActionError(f"area still blocked after clearing {cleared['cleared']} obstacles "
                                f"({len(chk.get('clear') or [])} left; failures: {cleared['failed'][:3]}). Nothing placed.")
    B._near(d, agent, {"x": left + w / 2, "y": top + h / 2})
    r = A._ok(d.call(agent, "build_blueprint", encode(pw["bp"]), pos, 0, False), "build_blueprint")
    # the template's own settings per tile (filters, recipe), so the guard and plan_status know what "as drawn" is
    drawn = {}
    for e, wp in zip(pw["bp"]["entities"], pw["world"]):
        extra = {}
        if e.get("filters"):
            extra["filters"] = sorted(f["name"] for f in e["filters"] if f.get("name"))
        if e.get("recipe"):
            extra["recipe"] = e["recipe"]
        if extra:
            drawn[(round(wp["x"] * 2), round(wp["y"] * 2))] = extra
    items = [{"name": g["name"], "pos": g["position"], "direction": g.get("direction"), "role": g["name"], "fuel": 0,
              **drawn.get((round(g["position"]["x"] * 2), round(g["position"]["y"] * 2)), {})}
             for g in r.get("entities") or []]
    ox, oy = pw["corner"] if pw["corner"] else (left, top)     # block templates: ports from the block's corner
    meta = {"template": name, "top_left": {"x": left, "y": top}, "size": [w, h]}
    if pw["corner"]:
        meta["block"] = BK.block_at(ox + 25, oy + 25)        # top_left can sit on the street of the block before
    plan = _record(d, f"template-{name}", items, meta)
    return {**plan, "template": name, "top_left": {"x": left, "y": top}, "size": [w, h],
            **({"block": BK.block_at(ox + 25, oy + 25)} if pw["corner"] else {}),
            **({"cleared_first": cleared} if cleared else {}),
            "ghosts_placed": r.get("ghosts"), "not_placed": r.get("not_placed"),
            **({"left_out": pw["skipped"]} if pw["skipped"] else {}),
            "ports": [{**p, "x": ox + p["x"], "y": oy + p["y"]} for p in t.get("ports", [])],
            "power": {**t["power"], "x": ox + t["power"]["x"], "y": oy + t["power"]["y"]} if t.get("power") else None,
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


VERIFY_LUA = """
local s=game.surfaces[1] local a=helpers.json_to_table([==[{area}]==])
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local MACHINE={{['mining-drill']=true, furnace=true, ['assembling-machine']=true, lab=true}}
local machines, working, ghosts, st = 0, 0, 0, {{}}
local x0,y0=1e9,1e9 local x1,y1=-1e9,-1e9 local n=0
for _,e in pairs(s.find_entities_filtered{{area=a, force='player'}}) do
  if e.name=='entity-ghost' then ghosts=ghosts+1
  elseif e.type~='character' then
    n=n+1
    local w,h=e.tile_width,e.tile_height
    x0=math.min(x0,e.position.x-w/2) y0=math.min(y0,e.position.y-h/2)
    x1=math.max(x1,e.position.x+w/2) y1=math.max(y1,e.position.y+h/2)
    if MACHINE[e.type] then machines=machines+1
      local k=names[e.status] or '?' st[k]=(st[k] or 0)+1
      if e.status==defines.entity_status.working then working=working+1 end end
  end
end
rcon.print(helpers.table_to_json({{entities=n, machines=machines, working=working, ghosts=ghosts, status=st,
  box={{x0,y0,x1,y1}}, tick=game.tick}}))
"""

FLOWS = {"north", "east", "south", "west"}


def _toml_str(v) -> str:
    return json.dumps(v, ensure_ascii=False)          # a JSON string is a valid TOML basic string


def save_template(d: Driver, agent: str, author: str, name: str, area: list, ports: list,
                  description: str, power: dict | None = None, replace: bool = False) -> dict:
    """Capture a working build as a template. Refused unless at least half its machines are working."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", name or ""):
        raise A.ActionError("name: lowercase letters, digits and dashes, e.g. iron-smelter-8")
    f = _file(name)
    if f and (f.parent != AGENT_LIB or not replace):
        raise A.ActionError(f"template {name} exists" + ("" if f.parent == AGENT_LIB else " (a human's; pick another name)")
                            + ("" if replace else "; pass replace=true to overwrite your own"))
    if f and tomllib.loads(f.read_text()).get("author") != author:
        raise A.ActionError(f"template {name} belongs to another lead; pick another name")
    if not ports:
        raise A.ActionError("give the ports: where belts come in and go out ({name, x, y, flow, carries})")
    for p in ports:
        if p.get("flow") not in FLOWS or not isinstance(p.get("x"), (int, float)) or not isinstance(p.get("y"), (int, float)):
            raise A.ActionError(f"port {p}: needs name, x, y (world tile centre) and flow (north/east/south/west)")
    a = [[area[0]["x"], area[0]["y"]], [area[1]["x"], area[1]["y"]]]
    v = d.lua(VERIFY_LUA.format(area=json.dumps(a))) or {}
    if v.get("ghosts"):
        raise A.ActionError(f"{v['ghosts']} unbuilt ghosts in the area: finish the build first")
    if not v.get("machines"):
        raise A.ActionError("no machines (drills, furnaces, assemblers, labs) in the area")
    if v["working"] * 2 < v["machines"]:
        raise A.ActionError(f"only {v['working']} of {v['machines']} machines are working ({v['status']}). "
                            "A template must be proven: fix it and save it once it runs.")
    cap = BL.capture_blueprint(d, agent, area)
    bp_string = cap.get("blueprint_string")
    if not bp_string:
        raise A.ActionError(f"capture failed: {cap}")
    x0, y0, x1, y1 = v["box"]
    rel = lambda p: {"x": p["x"] - x0, "y": p["y"] - y0}
    lines = [f"# Saved by {author} from a working build at ({x0:g},{y0:g}); {v['working']}/{v['machines']} machines working.",
             f"name = {_toml_str(name)}", f"title = {_toml_str((description or name).splitlines()[0][:120])}",
             f"size = [{x1 - x0:g}, {y1 - y0:g}]", f"author = {_toml_str(author)}",
             f"description = {_toml_str(description or '')}", f"string = {_toml_str(bp_string)}",
             f"verified = {{ working = {v['working']}, machines = {v['machines']}, tick = {v['tick']}, "
             f"at = {{ x = {x0:g}, y = {y0:g} }} }}", ""]
    for p in ports:
        r = rel(p)
        lines += ["[[ports]]", f"name = {_toml_str(str(p.get('name') or 'port'))}", f"x = {r['x']:g}", f"y = {r['y']:g}",
                  f"flow = {_toml_str(p['flow'])}",
                  f"carries = [{', '.join(_toml_str(str(c)) for c in (p.get('carries') or []))}]",
                  f"note = {_toml_str(str(p.get('note') or ''))}", ""]
    if power:
        r = rel(power)
        lines += ["[power]", f"x = {r['x']:g}", f"y = {r['y']:g}", f"note = {_toml_str(str(power.get('note') or ''))}", ""]
    text = "\n".join(lines)
    tomllib.loads(text)                                  # never write a file we can't read back
    AGENT_LIB.mkdir(parents=True, exist_ok=True)
    (AGENT_LIB / f"{name}.toml").write_text(text)
    return {"saved": name, "size": [x1 - x0, y1 - y0], "machines_working": f"{v['working']}/{v['machines']}",
            "entities": v["entities"], "file": f"blueprints/agents/{name}.toml",
            "next": "fac_place_template with this name builds a copy anywhere (ports come back in world coordinates)"}
