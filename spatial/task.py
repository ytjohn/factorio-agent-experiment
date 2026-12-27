"""Spatial tasks: load a task, set it up on a fresh surface of a grader instance, apply a model's placements, run the
game, read the checks, and show the area (JSON or a text grid). docs/spatial-tasks.md.

    t = load("belt-straight")
    with Instance() as g:
        a = Attempt(g, t)
        errs = a.place(t["solutions"][0]["placements"])
        a.run()
        print(a.grade())
        a.close()
"""

from __future__ import annotations

import itertools
import re
import json
import tomllib
from pathlib import Path

TASKS = Path(__file__).resolve().parent / "tasks"
DIRS = {"north": 0, "east": 4, "south": 8, "west": 12}
DIRNAME = {v: k for k, v in DIRS.items()}
_ids = itertools.count(1)


def load(task_id: str) -> dict:
    """A task by id. `base~op~op...` is a variant of the task in tasks/base.toml (see VARIANTS), made by transforming
    every position, direction and the goal text, so its fixtures check the transform too."""
    base, *ops = task_id.split("~")
    t = tomllib.loads((TASKS / f"{base}.toml").read_text())
    t.setdefault("given", [])
    t.setdefault("resource", [])
    t.setdefault("obstacle", [])
    t.setdefault("check", [])
    t.setdefault("solutions", [])
    t["resource"] = [r for res in t["resource"] for r in _ore_rects(res)]
    for op in ops:
        t = transform(t, op)
    t["id"], t["base"], t["variant"] = task_id, base, "~".join(ops)
    for sol in t["solutions"]:     # where the game isn't symmetric, a fixture states its variant: fields that replace its own
        sol.update(sol.pop("variant", {}).get(t["variant"], {}))
    return t


def _ore_rects(r: dict) -> list[dict]:
    """A resource as rectangles. `area` is one already; `map` (rows of text, `#` for ore, any other character for
    none) with `origin`, its top-left tile, is an irregular patch: one rectangle per run of ore in a row."""
    if "map" not in r:
        return [r]
    (ox, oy), out = r["origin"], []
    for dy, row in enumerate(r["map"]):
        for m in re.finditer(r"#+", row):
            out.append({k: v for k, v in r.items() if k not in ("map", "origin")}
                       | {"area": [[ox + m.start(), oy + dy], [ox + m.end(), oy + dy + 1]]})
    return out


def all_tasks() -> list[str]:
    return sorted(p.stem for p in TASKS.glob("*.toml"))


def with_variants(ids: list[str], variants: list[str]) -> list[str]:
    """Each task followed by its variants: with_variants(["a"], ["mx", "shift"]) -> ["a", "a~mx", "a~shift"]."""
    return [v for tid in ids for v in [tid, *(f"{tid}~{op}" for op in variants)]]


# ---------------------------------------------------------------------- variants
# mx mirrors left-right, my top-bottom (each across the task area's centre); shift moves the whole task, area and
# all, by SHIFT. A mirror swaps a belt's left and right lanes, so a check naming a lane swaps it too.
VARIANTS = ("mx", "my", "shift")
SHIFT = (23, 11)
_FLIP = {"mx": {"east": "west", "west": "east", "left": "right", "right": "left"},
         "my": {"north": "south", "south": "north", "top": "bottom", "bottom": "top"}}
_NUM = r"(-?\d+(?:\.\d+)?)"


def _fmt(v: float) -> str:
    return f"{v:g}"


def transform(t: dict, op: str) -> dict:
    import copy
    import re
    if op not in VARIANTS:
        raise ValueError(f"unknown variant {op!r} (known: {', '.join(VARIANTS)})")
    t = copy.deepcopy(t)
    (x0, y0), (x1, y1) = t["area"]
    if op == "mx":
        pt = lambda x, y: (x0 + x1 - x, y)            # noqa: E731
    elif op == "my":
        pt = lambda x, y: (x, y0 + y1 - y)            # noqa: E731
    else:
        pt = lambda x, y: (x + SHIFT[0], y + SHIFT[1])  # noqa: E731
    flip = _FLIP.get(op, {})

    def P(p):
        x, y = _pos(p)
        return list(pt(x, y))

    def R(r):                                         # a rectangle of tile corners, [[xa, ya], [xb, yb]]
        (ax, ay), (bx, by) = pt(*r[0]), pt(*r[1])
        return [[min(ax, bx), min(ay, by)], [max(ax, bx), max(ay, by)]]

    def D(d):
        return flip.get(d, d)

    def words(text: str) -> str:
        text = re.sub(r"\(" + _NUM + r",\s*" + _NUM + r"\)",
                      lambda m: "({},{})".format(*map(_fmt, pt(float(m[1]), float(m[2])))), text)
        text = re.sub(r"\b([xy])=" + _NUM,
                      lambda m: f"{m[1]}=" + _fmt(pt(float(m[2]), 0)[0] if m[1] == "x" else pt(0, float(m[2]))[1]),
                      text)
        if flip:
            text = re.sub(r"\b(" + "|".join(flip) + r")\b", lambda m: flip[m[1]], text)
        return text

    t["area"] = R(t["area"]) if op == "shift" else t["area"]
    t["goal"], t["title"] = words(t["goal"]), words(t.get("title", ""))
    for g in t["given"]:
        g["position"] = P(g["position"])
        if "direction" in g:
            g["direction"] = D(g["direction"])
    for r in t["resource"]:
        r["area"] = R(r["area"])
    for o in t["obstacle"]:
        if "area" in o:
            o["area"] = R(o["area"])
        if "position" in o:
            o["position"] = P(o["position"])
    for c in t["check"]:
        if "at" in c:
            c["at"] = P(c["at"])
        if "area" in c:
            c["area"] = R(c["area"])
        if "lane" in c:
            c["lane"] = {"left": "right", "right": "left"}[c["lane"]] if op in ("mx", "my") else c["lane"]
    for sol in t["solutions"]:
        for p in sol.get("placements", []):
            p["position"] = P(p["position"])
            if "direction" in p:
                p["direction"] = D(p["direction"])
            if "output_priority" in p and op in ("mx", "my"):
                p["output_priority"] = {"left": "right", "right": "left"}[p["output_priority"]]
        for ln in sol.get("lines", []):
            d = ln.get("direction") or _line_direction(ln)
            ln["from"], ln["to"], ln["direction"] = P(ln["from"]), P(ln["to"]), D(d)
    return t


def _lua_val(v) -> str:
    return "helpers.json_to_table([==[" + json.dumps(v) + "]==])"


SETUP_LUA = """
local T={t}
game.forces.player.enable_all_recipes()
local s=game.create_surface(T.surface,{{width=T.w,height=T.h}})
s.generate_with_lab_tiles=true s.always_day=true
s.request_to_generate_chunks({{T.cx,T.cy}},T.r) s.force_generate_chunk_requests()
for _,r in pairs(T.resources) do
  for x=r.area[1][1],r.area[2][1]-1 do for y=r.area[1][2],r.area[2][2]-1 do
    s.create_entity{{name=r.name,position={{x+0.5,y+0.5}},amount=r.amount or 1000000}} end end end
for _,o in pairs(T.obstacles) do
  if o.tile then local ts={{}} for x=o.area[1][1],o.area[2][1]-1 do for y=o.area[1][2],o.area[2][2]-1 do
      ts[#ts+1]={{name=o.tile,position={{x,y}}}} end end s.set_tiles(ts)
  else s.create_entity{{name=o.name,position=o.position}} end end
local errs={{}}
for i,g in pairs(T.given) do
  local e=s.create_entity{{name=g.name,position=g.position,direction=g.dir,type=g.type,force='player',raise_built=false}}
  if not e then errs[#errs+1]='given '..i..' '..g.name..' could not be created'
  else
    if g.fuel then for k,n in pairs(g.fuel) do e.insert{{name=k,count=n}} end end
    if g.items then for k,n in pairs(g.items) do e.insert{{name=k,count=n}} end end
    if g.recipe then e.set_recipe(g.recipe) end
    if g.fluid then e.set_infinity_pipe_filter{{name=g.fluid,percentage=1,mode='at-least'}} end
    if g.infinity then local j=1 for k,n in pairs(g.infinity) do
        e.set_infinity_container_filter(j,{{name=k,count=n,mode='exactly'}}) j=j+1 end end
    if g.locked~=false then e.minable_flag=false e.destructible=false end
  end
end
rcon.print(helpers.table_to_json({{errors=errs}}))
"""

PLACE_LUA = """
local s=game.surfaces[{surface}]
local out={{}}
for i,p in pairs({placements}) do
  local spec={{name=p.name,position=p.position,direction=p.dir,force='player',type=p.type}}
  local r={{i=i,name=p.name}}
  if p.replace then
    for _,e in pairs(s.find_entities_filtered{{name=p.name,position=p.position,radius=0.3}}) do
      if e.unit_number==p.replace then e.destroy() r.replaced=true end end
  end
  if not prototypes.entity[p.name] then r.error='unknown entity '..tostring(p.name)
  elseif not s.can_place_entity{{name=p.name,position=p.position,direction=p.dir,force='player'}} then
    local hit={{}} local proto=prototypes.entity[p.name]
    local bb=proto.collision_box local px,py=p.position[1],p.position[2]
    for _,e in pairs(s.find_entities_filtered{{area={{{{px+bb.left_top.x+0.05,py+bb.left_top.y+0.05}},{{px+bb.right_bottom.x-0.05,py+bb.right_bottom.y-0.05}}}}}}) do
      if e.type~='resource' then hit[#hit+1]=e.name end end
    r.error='cannot place there'..(#hit>0 and (': '..table.concat(hit,', ')..' in the way') or '')
  elseif prototypes.entity[p.name].type=='mining-drill' and not s.can_place_entity{{name=p.name,position=p.position,direction=p.dir,force='player',build_check_type=defines.build_check_type.manual}} then
    r.error='cannot place there: no ore in its mining area'
  else
    local e=s.create_entity(spec)
    if e and (p.out_pri or p.filter) then
      local ok=e.type=='splitter' and pcall(function() if p.out_pri then e.splitter_output_priority=p.out_pri end if p.filter then e.splitter_filter=p.filter end end)
      if ok then r.output_priority=p.out_pri r.filter=p.filter else r.error=e.type=='splitter' and ('cannot set filter '..tostring(p.filter)) or 'only a splitter takes output_priority or filter' e.destroy() e=nil end
    end
    if e and p.recipe then
      local ok=e.type=='assembling-machine' and pcall(function() e.set_recipe(p.recipe) end)
      if ok then r.recipe=p.recipe else e.destroy() e=nil r.error='cannot set recipe '..tostring(p.recipe)..' on '..p.name end
    end
    if r.error then
    elseif e then r.position=e.position r.direction=e.direction r.unit=e.unit_number
      if e.type=='underground-belt' then r.type=e.belt_to_ground_type r.paired=e.underground_belt_neighbour~=nil end
    else r.error='cannot place there' end
  end
  out[#out+1]=r
end
rcon.print(helpers.table_to_json(out))
"""

REMOVE_LUA = """
local s=game.surfaces[{surface}] local mine={units} local out={{}}
for _,p in pairs({positions}) do
  local done=false
  for _,e in pairs(s.find_entities_filtered{{position=p,radius=0.6}}) do
    if e.unit_number and mine[tostring(e.unit_number)] then out[#out+1]={{removed=e.name,position=e.position,unit=e.unit_number}} e.destroy() done=true break end end
  if not done then out[#out+1]={{error='none of your placements at '..p[1]..','..p[2]}} end
end
rcon.print(helpers.table_to_json(out))
"""

VIEW_LUA = """
local s=game.surfaces[{surface}] local A={area}
local ST={{}} for k,v in pairs(defines.entity_status) do ST[v]=k end
local function cont(inv) local t={{}} if inv then for _,it in pairs(inv.get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end end return t end
local function lane(l) local t={{}} for _,it in pairs(l.get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end return t end
local ents={{}} local res={{}} local ground={{}}
for _,e in pairs(s.find_entities_filtered{{area=A}}) do
  if e.type=='resource' then res[#res+1]={{e.name,e.position.x,e.position.y}}
  elseif e.type=='item-entity' then ground[#ground+1]={{item=e.stack.name,count=e.stack.count,x=e.position.x,y=e.position.y}}
  elseif e.type~='character' then
    local bb=e.bounding_box
    local o={{name=e.name,type=e.type,position=e.position,direction=e.direction,locked=not e.minable_flag,
      box={{bb.left_top.x,bb.left_top.y,bb.right_bottom.x,bb.right_bottom.y}},status=e.status and ST[e.status] or nil}}
    if e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then
      o.left=lane(e.get_transport_line(1)) o.right=lane(e.get_transport_line(2))
      local bn=e.belt_neighbours o.outs=#bn.outputs o.ins={{}}
      for _,n in pairs(bn.inputs) do o.ins[#o.ins+1]=n.position end end
    if e.type=='underground-belt' then o.ug=e.belt_to_ground_type o.paired=e.underground_belt_neighbour~=nil end
    if e.type=='splitter' then o.out_pri=e.splitter_output_priority local f=e.splitter_filter
      if f then o.filter=type(f.name)=='string' and f.name or f.name.name end end
    if e.type=='inserter' then o.pickup=e.pickup_position o.drop=e.drop_position
      o.held=e.held_stack.valid_for_read and e.held_stack.name or nil end
    if e.type=='mining-drill' then o.drop=e.drop_position end
    if e.type=='container' or e.type=='infinity-container' then o.contents=cont(e.get_inventory(defines.inventory.chest)) end
    if e.type=='pipe' or e.type=='pipe-to-ground' or e.type=='storage-tank' or e.type=='infinity-pipe' then
      local t={{}} for k,v in pairs(e.get_fluid_contents()) do t[k]=math.floor(v+0.5) end o.fluid=t end
    if e.type=='assembling-machine' then local r=e.get_recipe() o.recipe=r and r.name or nil
      o.input=cont(e.get_inventory(defines.inventory.crafter_input)) o.output=cont(e.get_inventory(defines.inventory.crafter_output)) end
    if e.type=='furnace' then o.fuel=cont(e.get_fuel_inventory()) o.input=cont(e.get_inventory(defines.inventory.crafter_input))
      o.output=cont(e.get_inventory(defines.inventory.crafter_output)) end
    if e.type=='mining-drill' or e.type=='inserter' then local f=e.get_fuel_inventory() if f then o.fuel=cont(f) end end
    ents[#ents+1]=o
  end
end
local water={{}}
for _,t in pairs(s.find_tiles_filtered{{area=A,name={{'water','deepwater'}}}}) do water[#water+1]={{t.position.x,t.position.y}} end
rcon.print(helpers.table_to_json({{entities=ents,resources=res,ground=ground,water=water,tick=game.tick}}))
"""

CHECK_LUA = """
local s=game.surfaces[{surface}] local A={area} local out={{}}
local function at(p,name) local f={{position=p,radius=0.6}} if name then f.name=name end
  local best,bd=nil,9 for _,e in pairs(s.find_entities_filtered(f)) do if e.type~='resource' and e.type~='item-entity' then
    local d=math.abs(e.position.x-p[1])+math.abs(e.position.y-p[2]) if d<bd then best,bd=e,d end end end return best end
local function lane(l) local t={{}} for _,it in pairs(l.get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end return t end
local ST={{}} for k,v in pairs(defines.entity_status) do ST[v]=k end
for i,c in pairs({checks}) do
  local r={{i=i,kind=c.kind}}
  if c.kind=='items_in' then
    local e=at(c.at,c.entity)
    if not e then r.ok=false r.why='no '..tostring(c.entity)..' there'
    else r.count=e.get_item_count(c.item) if c.at_most then r.ok=r.count<=c.at_most else r.ok=r.count>=(c.at_least or 1) end end
  elseif c.kind=='lane_only' then
    local e=at(c.at)
    if not e or (e.type~='transport-belt' and e.type~='underground-belt' and e.type~='splitter') then r.ok=false r.why='no belt there'
    else
      local want={{}} for _,n in pairs(c.items) do want[n]=true end
      r.left=lane(e.get_transport_line(1)) r.right=lane(e.get_transport_line(2))
      local foreign,total={{}},0
      for _,side in pairs({{'left','right'}}) do if not c.lane or c.lane==side then
        for n,k in pairs(r[side]) do if want[n] then total=total+k else foreign[#foreign+1]=n end end end end
      if c.lane then local other=c.lane=='left' and 'right' or 'left' for n,_ in pairs(r[other]) do if want[n] then foreign[#foreign+1]=n..' on the '..other..' lane' end end end
      r.foreign=foreign r.total=total r.ok=(#foreign==0) and total>=(c.at_least or 1)
    end
  elseif c.kind=='lanes_split' then
    local e=at(c.at)
    if not e or (e.type~='transport-belt' and e.type~='underground-belt' and e.type~='splitter') then r.ok=false r.why='no belt there'
    else
      r.left=lane(e.get_transport_line(1)) r.right=lane(e.get_transport_line(2))
      local function only(t,n) local any=false for k,_ in pairs(t) do if k~=n then return false end any=true end return any end
      r.ok=(only(r.left,c.items[1]) and only(r.right,c.items[2])) or (only(r.left,c.items[2]) and only(r.right,c.items[1]))
    end
  elseif c.kind=='powered' or c.kind=='working' then
    local f={{area=c.area or A}} if c.names then f.name=c.names end
    local n,good,bad=0,0,{{}}
    for _,e in pairs(s.find_entities_filtered(f)) do if e.status then n=n+1
      local st=ST[e.status]
      if (c.kind=='working' and st=='working') or (c.kind=='powered' and st~='no_power' and st~='low_power') then good=good+1
      else bad[#bad+1]={{name=e.name,x=e.position.x,y=e.position.y,status=st}} end end end
    r.of=n r.good=good r.bad=bad
    r.ok=n>0 and good>=(c.at_least or n)
  elseif c.kind=='fluid_in' then
    local e=at(c.at)
    if not e then r.ok=false r.why='nothing there'
    else local t={{}} local other={{}} for k,v in pairs(e.get_fluid_contents()) do t[k]=v if k~=c.fluid then other[#other+1]=k end end
      r.fluids=t r.ok=#other==0 and (t[c.fluid] or 0)>=(c.at_least or 1) end
  elseif c.kind=='lanes_filled' then
    local e=at(c.at)
    if not e or (e.type~='transport-belt' and e.type~='underground-belt' and e.type~='splitter') then r.ok=false r.why='no belt there'
    else r.left=lane(e.get_transport_line(1)) r.right=lane(e.get_transport_line(2))
      local n=c.at_least or 1 r.ok=(r.left[c.item] or 0)>=n and (r.right[c.item] or 0)>=n end
  elseif c.kind=='drills_feed' then
    local n,good,bad=0,0,{{}}
    for _,e in pairs(s.find_entities_filtered{{area=A,type='mining-drill'}}) do n=n+1
      local why
      local st=ST[e.status]
      if st=='no_power' or st=='low_power' then why='no power'
      elseif #s.find_entities_filtered{{position=e.drop_position,type={{'transport-belt','underground-belt','splitter'}}}}==0 then why='no belt where it drops'
      end
      if why then bad[#bad+1]={{x=e.position.x,y=e.position.y,why=why}} else good=good+1 end end
    r.of=n r.good=good r.bad=bad r.ok=#bad==0 and good>=(c.at_least or 1)
  elseif c.kind=='belt_full' then
    local e=at(c.at) local want=c.tiles or 1 local full=0
    local V={{[0]={{0,-1}},[4]={{1,0}},[8]={{0,1}},[12]={{-1,0}}}}
    while e and full<want do
      if e.type~='transport-belt' then break end
      local ins=e.belt_neighbours.inputs local v=V[e.direction] local nxt=nil
      for _,b in pairs(ins) do if math.abs(b.position.x-(e.position.x-v[1]))<0.1 and math.abs(b.position.y-(e.position.y-v[2]))<0.1 then nxt=b end end
      if not nxt and e.belt_shape~='straight' and #ins==1 then nxt=ins[1] end
      local l1,l2=e.get_transport_line(1),e.get_transport_line(2)
      if not nxt and #ins>0 then
        if #l1<2 or #l2<2 then r.not_full={{e.position.x,e.position.y}} break end
        full=full+1 r.starts={{e.position.x,e.position.y}} r.from_the_side=true break
      end
      if l1.can_insert_at_back() or l2.can_insert_at_back() then
        r.not_full={{e.position.x,e.position.y}} break end
      full=full+1
      if not nxt and full<want then r.starts={{e.position.x,e.position.y}} end
      e=nxt
    end
    r.full=full r.ok=full>=want or (r.from_the_side==true and r.not_full==nil)
  elseif c.kind=='ore_covered' then
    local covered,total={{}},0
    for _,o in pairs(s.find_entities_filtered{{area=A,type='resource'}}) do total=total+1 end
    for _,d in pairs(s.find_entities_filtered{{area=A,type='mining-drill'}}) do
      local ok,rad=pcall(function() return d.prototype.get_mining_drill_radius() end) if not ok then rad=2.49 end
      for _,o in pairs(s.find_entities_filtered{{area={{{{d.position.x-rad,d.position.y-rad}},{{d.position.x+rad,d.position.y+rad}}}},type='resource'}}) do
        covered[o.position.x..','..o.position.y]=true end end
    local n=0 for _ in pairs(covered) do n=n+1 end
    r.covered=n r.of=total r.share=total>0 and math.floor(100*n/total+0.5)/100 or 0
    r.ok=total>0 and n/total>=(c.at_least or 1)
  elseif c.kind=='placed' then
    r.count=s.count_entities_filtered{{area=A,name=c.name}} r.ok=r.count>=(c.at_least or 1)
  elseif c.kind=='made' then
    r.count=game.forces.player.get_item_production_statistics(s).get_input_count(c.item) r.ok=r.count>=(c.at_least or 1)
  elseif c.kind=='nothing_on_ground' then
    local n=0 for _,e in pairs(s.find_entities_filtered{{area=A,type='item-entity'}}) do n=n+e.stack.count end
    r.on_ground=n r.ok=n==0
  else r.ok=false r.why='unknown check kind' end
  out[#out+1]=r
end
rcon.print(helpers.table_to_json(out))
"""


def _pos(p) -> list:
    return [float(p[0]), float(p[1])] if isinstance(p, (list, tuple)) else [float(p["x"]), float(p["y"])]


class Attempt:
    """One attempt at a task on its own surface. place / remove / run / view / grade, then close."""

    def __init__(self, g, task: dict):
        self.g, self.t = g, task
        self.surface = f"{task['id']}-{next(_ids)}"
        (x0, y0), (x1, y1) = task["area"]
        self.area = [[x0, y0], [x1, y1]]
        self.mine: dict[int, dict] = {}          # unit -> placement record (the model's own entities)
        self.errors: list[dict] = []
        pad = 64
        # a surface of width w spans -w/2..w/2, so a shifted area needs a bigger one
        w = max(int(x1 - x0) + pad, 2 * int(max(abs(x0), abs(x1))) + 8)
        h = max(int(y1 - y0) + pad, 2 * int(max(abs(y0), abs(y1))) + 8)
        spec = {"surface": self.surface, "w": w, "h": h,
                "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2, "r": 2,
                "resources": task["resource"], "obstacles": task["obstacle"],
                "given": [{**gv, "position": _pos(gv["position"]), "dir": DIRS.get(gv.get("direction"))}
                          for gv in task["given"]]}
        r = g.lua(SETUP_LUA.format(t=_lua_val(spec)))
        if r and r.get("errors"):
            raise RuntimeError(f"task {task['id']} setup: {r['errors']}")
        g.run_ticks(1)      # power sources charge and statuses settle, so the first view doesn't show false alerts

    # ------------------------------------------------------------------ the model's moves
    def _counts(self) -> dict:
        c: dict = {}
        for p in self.mine.values():
            c[p["name"]] = c.get(p["name"], 0) + 1
        return c

    def place(self, placements: list[dict]) -> list[dict]:
        """Apply placements in order, one at a time, as a player would: each is checked against the allowance left
        after the ones before it were placed or refused, so a batch gives the same result as the same placements
        sent one by one. Returns one result per placement (where it went, or why not); refused ones count as errors.
        Malformed input is an error result, never an exception."""
        results = [self._place_one(i + 1, p)
                   for i, p in enumerate(placements if isinstance(placements, list) else [placements])]
        self.errors += [r for r in results if r.get("error")]
        out = []
        for r in results:                       # as a player would read it: where it went, which way, or why not
            o = {k: v for k, v in r.items() if k not in ("unit", "paired")}
            if isinstance(o.get("direction"), int):
                o["direction"] = DIRNAME.get(o["direction"], o["direction"])
            if isinstance(o.get("position"), dict):
                o["position"] = [o["position"]["x"], o["position"]["y"]]
            out.append(o)
        return out

    def _place_one(self, i: int, p) -> dict:
        allowed = self.t.get("allowed", {})
        (x0, y0), (x1, y1) = self.area
        if not isinstance(p, dict):
            return {"i": i, "error": "each placement must be an object with name, position, direction"}
        name = p.get("name")
        if not isinstance(name, str):
            return {"i": i, "error": "name must be a string"}
        if name not in allowed:      # first: a splitter that isn't allowed was told 17 times that its filter needs a side
            return {"i": i, "name": name, "error": f"not allowed here (allowed: {', '.join(allowed)})"}
        try:
            pos = _pos(p.get("position"))
        except (TypeError, KeyError, ValueError, IndexError, AttributeError):
            return {"i": i, "name": name, "error": "position must be [x, y]"}
        d = p.get("direction")
        if d is not None and (not isinstance(d, str) or d not in DIRS):
            return {"i": i, "name": name, "error": f"direction must be one of {list(DIRS)}"}
        typ = p.get("type")
        if typ is not None and typ not in ("input", "output"):
            return {"i": i, "name": name, "error": 'type must be "input" or "output"'}
        recipe = p.get("recipe")
        if recipe is not None and not isinstance(recipe, str):
            return {"i": i, "name": name, "error": "recipe must be a string"}
        pri, filt = p.get("output_priority"), p.get("filter")
        if pri is not None and pri not in ("left", "right"):
            return {"i": i, "name": name, "error": 'output_priority must be "left" or "right"'}
        if filt is not None and not isinstance(filt, str):
            return {"i": i, "name": name, "error": "filter must be an item name"}
        if filt and not pri:
            return {"i": i, "name": name, "error": "a filter needs output_priority: the side the filtered item goes to"}
        # Placing over your own entity of the same kind replaces it (turns a belt, swaps an underground's type),
        # as in the game; it doesn't use up the allowance.
        old = next((u for u, m in self.mine.items() if m["name"] == name
                    and abs(m["position"]["x"] - pos[0]) < 0.01 and abs(m["position"]["y"] - pos[1]) < 0.01), None)
        if old is None and self._counts().get(name, 0) >= allowed[name]:
            return {"i": i, "name": name, "error": f"no {name} left (allowed {allowed[name]})"}
        if not (x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1):
            return {"i": i, "name": name, "error": f"outside the area {self.area}"}
        spec = {"name": name, "position": pos, "dir": DIRS.get(d)}
        if old is not None:
            spec["replace"] = old
        if typ:
            spec["type"] = typ
        if recipe:
            spec["recipe"] = recipe
        if pri:
            spec["out_pri"] = pri
        if filt:
            spec["filter"] = filt
        r = self.g.lua(PLACE_LUA.format(surface=json.dumps(self.surface), placements=_lua_val([spec])))[0]
        r["i"] = i
        if r.get("replaced"):                  # the old one is gone whether or not the new one went down
            self.mine.pop(old, None)
        if not r.get("error"):
            if abs(r["position"]["x"] - pos[0]) > 0.01 or abs(r["position"]["y"] - pos[1]) > 0.01:
                r["snapped_from"] = pos
            self.mine[r["unit"]] = {"name": name, **r}
        return r

    def remove(self, positions: list) -> list[dict]:
        good, bad = [], []
        for p in positions if isinstance(positions, list) else [positions]:
            try:
                good.append(_pos(p))
            except (TypeError, KeyError, ValueError, IndexError, AttributeError):
                bad.append({"position": p, "error": "position must be [x, y]"})
        res = self.g.lua(REMOVE_LUA.format(surface=json.dumps(self.surface),
                                           units=_lua_val({str(u): True for u in self.mine}),
                                           positions=_lua_val(good))) if good else []
        for r in res:
            self.mine.pop(r.get("unit"), None)
        return [{k: v for k, v in r.items() if k != "unit"} for r in res] + bad

    def run(self, ticks: int | None = None) -> int:
        return self.g.run_ticks(ticks or self.t.get("ticks", 1800))

    # ------------------------------------------------------------------ reading back
    def view(self) -> dict:
        v = self.g.lua(VIEW_LUA.format(surface=json.dumps(self.surface), area=_lua_val(self.area)))
        for e in v["entities"]:
            e["direction"] = DIRNAME.get(e.get("direction"), e.get("direction"))
        return v

    def grade(self) -> dict:
        res = self.g.lua(CHECK_LUA.format(surface=json.dumps(self.surface), area=_lua_val(self.area),
                                          checks=_lua_val(self.t["check"])))
        budget = {"kind": "within_budget", "placed": self._counts(), "ok": True}
        res.append(budget)
        # a check with `credit = true` is partial credit only: reported, not needed to pass
        for r in res:
            if r.get("i") and self.t["check"][r["i"] - 1].get("credit"):
                r["credit"] = True
        credit = [r for r in res if r.get("credit")]
        return {"task": self.t["id"], "passed": all(r.get("ok") for r in res if not r.get("credit")), "checks": res,
                "credit": [sum(bool(r.get("ok")) for r in credit), len(credit)] if credit else None,
                "placement_errors": len(self.errors)}

    def placements(self) -> list[dict]:
        """The model's current placements, as place() takes them."""
        return [{"name": p["name"], "position": [p["position"]["x"], p["position"]["y"]],
                 "direction": DIRNAME.get(p.get("direction")), **({"type": p["type"]} if p.get("type") else {}),
                 **({"recipe": p["recipe"]} if p.get("recipe") else {}),
                 **({"output_priority": p["output_priority"]} if p.get("output_priority") else {}),
                 **({"filter": p["filter"]} if p.get("filter") else {})}
                for p in self.mine.values()]

    def reset(self) -> "Attempt":
        """The same placements on a fresh surface: every item gone from belts, the ground and machines, the given
        entities as at the start. Returns the new attempt; this one is closed."""
        b = Attempt(self.g, self.t)
        b.place(self.placements())
        b.errors = self.errors
        self.close()
        return b

    def close(self) -> None:
        self.g.lua(f"game.delete_surface({json.dumps(self.surface)}) rcon.print(1)")


def _line_direction(ln: dict) -> str:
    """The way a `lines` run faces when it doesn't say: from `from` to `to`, east for a single tile."""
    (x0, y0), (x1, y1) = ln["from"], ln["to"]
    dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
    return {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}.get((dx, dy), "east")


def expand(solution: dict) -> list[dict]:
    """A solution's placements: explicit `placements`, plus `lines` (a straight run of one entity, each facing the
    way the run goes from `from` to `to`; corners are written as two lines)."""
    out = [dict(p) for p in solution.get("placements", [])]
    for ln in solution.get("lines", []):
        (x0, y0), (x1, y1) = ln["from"], ln["to"]
        if x0 != x1 and y0 != y1:
            raise ValueError(f"line {ln} is not straight")
        n = int(round(abs(x1 - x0) + abs(y1 - y0)))
        dx = (x1 > x0) - (x1 < x0)
        dy = (y1 > y0) - (y1 < y0)
        d = ln.get("direction") or _line_direction(ln)
        out += [{"name": ln["name"], "position": [x0 + dx * i, y0 + dy * i], "direction": d} for i in range(n + 1)]
    return out
