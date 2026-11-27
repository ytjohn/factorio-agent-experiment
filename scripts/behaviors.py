"""Build/gather behaviors for the lead (E11), on top of actions.py.

Each behavior is a blocking function (d, agent, **params) -> report dict and
raises actions.ActionError on failure. lead.py runs them in background threads.
Reports always include the agent's inventory at the end.
"""

import json
import math
import time

import actions as A
from driver import Driver
from world import World

COAL_PER_PLATE = 0.075     # stone furnace 90 kW * 3.2 s / 4 MJ
STRUCTURES = ["burner-mining-drill", "stone-furnace", "wooden-chest", "iron-chest"]

STRUCTURES_LUA = """
local s=game.surfaces[1] local out={}
local function inv(e,i) local ok,v=pcall(function() local x=e.get_inventory(i) if not x then return nil end
  local o={} for _,it in pairs(x.get_contents()) do o[it.name]=(o[it.name] or 0)+it.count end return o end) if ok then return v end end
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
for _,e in pairs(s.find_entities_filtered{force='player',name={'burner-mining-drill','stone-furnace','wooden-chest','iron-chest','steel-chest'}}) do
  local r={name=e.name, position=e.position, status=e.status and names[e.status] or nil}
  if e.type=='mining-drill' then r.fuel=inv(e,defines.inventory.fuel)
    r.mining=e.mining_target and e.mining_target.name or nil
    local dp=e.drop_position local t=nil
    for _,c in pairs(s.find_entities_filtered{position=dp, radius=1.5, force='player', name={'stone-furnace','wooden-chest','iron-chest','steel-chest','burner-mining-drill'}}) do
      if c ~= e then
      local hw,hh=c.prototype.tile_width/2,c.prototype.tile_height/2
      if math.abs(dp.x-c.position.x)<=hw and math.abs(dp.y-c.position.y)<=hh then t=c end end end
    r.output_into=t and (t.name..'@'..t.position.x..','..t.position.y) or 'ground' end
  if e.type=='furnace' then r.fuel=inv(e,defines.inventory.fuel) r.input=inv(e,defines.inventory.crafter_input) r.output=inv(e,defines.inventory.crafter_output) end
  if e.type=='container' then r.contents=inv(e,defines.inventory.chest) end
  out[#out+1]=r end
rcon.print(helpers.table_to_json(out))
"""

COVER_LUA = """
local s=game.surfaces[1] local proto=prototypes.entity[{name}] local hw,hh=proto.tile_width/2,proto.tile_height/2
local ox,oy=(proto.tile_width%2)*0.5,(proto.tile_height%2)*0.5
local px,py={px},{py} local best,bd=nil,1e9
for ix=math.floor(px)-2,math.ceil(px)+2 do for iy=math.floor(py)-2,math.ceil(py)+2 do local cx,cy=ix+ox,iy+oy
  if px>=cx-hw and px<=cx+hw and py>=cy-hh and py<=cy+hh
     and (s.can_place_entity{{name={name},position={{cx,cy}},force='player'}}
          or s.count_entities_filtered{{area={{{{cx-hw,cy-hh}},{{cx+hw,cy+hh}}}},type={{'item-entity','resource'}},invert=true}}==0) then
    local d=(cx-px)^2+(cy-py)^2 if d<bd then bd=d best={{x=cx,y=cy}} end end end end
rcon.print(helpers.table_to_json(best or {{}}))
"""

EAST, WEST = 4, 12  # defines.direction in 2.x (16-way)

# Two adjacent drill spots (cx,cy) and (cx+2,cy), each with >=3 tiles of the resource under it.
PAIR_SPOTS_LUA = """
local s=game.surfaces[1] local res={res} local ax,ay={ax},{ay} local seen={{}} local list={{}}
local function ok(cx,cy) return s.can_place_entity{{name='burner-mining-drill',position={{cx,cy}},force='player'}}
  and s.count_entities_filtered{{name=res,area={{{{cx-1,cy-1}},{{cx+1,cy+1}}}}}}>=3 end
for _,e in pairs(s.find_entities_filtered{{name=res,position={{ax,ay}},radius=16}}) do
  local cx,cy=math.floor(e.position.x+0.5),math.floor(e.position.y+0.5) local k=cx..','..cy
  if not seen[k] then seen[k]=true
    local far=((cx-ax)^2+(cy-ay)^2>=9) and ((cx+2-ax)^2+(cy-ay)^2>=9)
    if far and ok(cx,cy) and ok(cx+2,cy) then list[#list+1]={{x=cx,y=cy,d=(cx-ax)^2+(cy-ay)^2}} end end end
table.sort(list,function(a,b) return a.d<b.d end)
local top={{}} for i=1,math.min(6,#list) do top[i]=list[i] end
rcon.print(helpers.table_to_json(top))
"""


def _build_pair(d: Driver, agent: str, p: dict, fuel: int) -> dict:
    """Two coal drills facing each other: each drops coal into the other's fuel slot."""
    here = A.position(d, agent)
    spots = d.lua(PAIR_SPOTS_LUA.format(res=json.dumps(p["name"]), ax=f"({here['x']})", ay=f"({here['y']})")) or []
    tried = []
    for sp in spots:
        a_pos, b_pos = {"x": sp["x"], "y": sp["y"]}, {"x": sp["x"] + 2, "y": sp["y"]}
        me = A.position(d, agent)
        if A.dist(a_pos, me) < 2.5 or A.dist(b_pos, me) < 2.5:
            continue
        placed = []
        try:
            placed.append(A.place(d, agent, "burner-mining-drill", a_pos, EAST)["position"])
            placed.append(A.place(d, agent, "burner-mining-drill", b_pos, WEST)["position"])
            sts = [s for s in structures(d) if s["name"] == "burner-mining-drill"
                   and any(A.dist(s["position"], q) < 0.1 for q in placed)]
            into = sorted(s.get("output_into") or "" for s in sts)
            if not all(x.startswith("burner-mining-drill@") for x in into):
                raise A.ActionError(f"drills don't feed each other: {into}")
            break
        except A.ActionError as exc:
            tried.append([a_pos, str(exc)[:100]])
            for q in placed:
                A._ok(d.call(agent, "pickup_entity", "burner-mining-drill", q), "pick drill back up")
    else:
        raise A.ActionError(f"no spot for a drill pair on patch {p['id']}: {tried[:3]}")
    for q in placed:
        A.put(d, agent, "burner-mining-drill", q, "fuel", "coal", fuel)
    time.sleep(3)
    return {"pair": placed, "patch": p["id"], "statuses": [A.entity_state(d, "burner-mining-drill", q).get("status") for q in placed],
            "spots_tried": len(tried) + 1, "inventory": A.inventory(d, agent)}


# Drill spots on a resource: 2x2 centers on the tile grid with >=3 resource tiles under them, nearest first.
DRILL_SPOTS_LUA = """
local s=game.surfaces[1] local res={res} local ax,ay={ax},{ay} local out={{}}
for _,e in pairs(s.find_entities_filtered{{name=res,position={{ax,ay}},radius=14}}) do
  local cx,cy=math.floor(e.position.x+0.5),math.floor(e.position.y+0.5)
  local k=cx..','..cy
  if not out[k] and (cx-ax)^2+(cy-ay)^2>=9 and s.can_place_entity{{name='burner-mining-drill',position={{cx,cy}},force='player'}} then
    local n=s.count_entities_filtered{{name=res,area={{{{cx-1,cy-1}},{{cx+1,cy+1}}}}}}
    if n>=3 then out[k]={{x=cx,y=cy,d=(cx-ax)^2+(cy-ay)^2,n=n}} end end end
local list={{}} for _,v in pairs(out) do list[#list+1]=v end
table.sort(list,function(a,b) return a.d<b.d end)
local top={{}} for i=1,math.min(8,#list) do top[i]=list[i] end
rcon.print(helpers.table_to_json(top))
"""


def structures(d: Driver) -> list:
    return d.lua(STRUCTURES_LUA) or []


def _patch(world: World, resource: str, patch_id: int | None, near: dict) -> dict:
    patches = world.patches()
    if patch_id is not None:
        for p in patches:
            if p["id"] == patch_id:
                return p
        raise A.ActionError(f"no patch id {patch_id}")
    cands = [p for p in patches if p["name"] == resource]
    if not cands:
        raise A.ActionError(f"no known {resource} patch")
    return min(cands, key=lambda p: A.dist(p["center"], near))


class MissingItems(A.ActionError):
    """A job needs items the body doesn't carry. The gateway fetches them from the kit depot and retries."""

    def __init__(self, short: dict, inv: dict):
        super().__init__(f"missing items: {short} (have {inv})")
        self.short = short


def _need(d: Driver, agent: str, items: dict) -> None:
    inv = A.inventory(d, agent)
    short = {k: v - inv.get(k, 0) for k, v in items.items() if inv.get(k, 0) < v}
    if short:
        raise MissingItems(short, inv)


KIT_LUA = """
local s=game.surfaces[1] local boxes=helpers.json_to_table([==[{boxes}]==]) local want=helpers.json_to_table([==[{items}]==])
local out={{chests={{}}, stack={{}}}}
for n,_ in pairs(want) do local p=prototypes.item[n] out.stack[n]=p and p.stack_size or 50 end
for _,b in pairs(boxes) do
  for _,c in pairs(s.find_entities_filtered{{area={{{{b[1],b[2]}},{{b[3],b[4]}}}},type='container',force='player'}}) do
    local inv=c.get_inventory(defines.inventory.chest) local has={{}} local any=false
    for n,_ in pairs(want) do local k=inv.get_item_count(n) if k>0 then has[n]=k any=true end end
    if any then out.chests[#out.chests+1]={{name=c.name, position=c.position, has=has}} end
  end
end
rcon.print(helpers.table_to_json(out))
"""
MAIN_SLOTS = 80       # a character's main inventory


def kit_fetch(d: Driver, agent: str, items: dict, boxes: list, slots: int = MAIN_SLOTS) -> dict:
    """Walk to the kit depot (boxes: [x0,y0,x1,y1] of kit blocks) and take `items` ({name: count}), as much as fits
    in the body's free slots. Returns what it took and what the kit doesn't have."""
    items = {k: int(v) for k, v in items.items() if int(v) > 0}
    if not items or not boxes:
        return {"took": {}, "kit_lacks": items}
    k = d.lua(KIT_LUA.format(boxes=json.dumps(boxes), items=json.dumps(items))) or {}
    stack = k.get("stack") or {}
    inv = A.inventory(d, agent)
    used = 0
    for n, c in inv.items():
        p = stack.get(n)
        used += math.ceil(c / (p or 50))
    free = max(0, slots - used - 1)
    took, lacks, errors = {}, {}, []
    for n, want in items.items():
        got = 0
        for ch in k.get("chests") or []:
            have = (ch.get("has") or {}).get(n, 0)
            if got >= want or have <= 0:
                continue
            fit = free * stack.get(n, 50)
            take = min(want - got, have, fit)
            if take <= 0:
                break
            try:
                _near(d, agent, ch["position"])
                A.take(d, agent, ch["name"], ch["position"], "chest", n, take)
            except A.ActionError as exc:
                errors.append(f"{n} from {ch['position']}: {str(exc)[:120]}")
                continue
            ch["has"][n] = have - take
            got += take
            free -= math.ceil(take / stack.get(n, 50))
        if got:
            took[n] = got
        if got < want:
            lacks[n] = want - got
    return {"took": took, **({"not_taken": lacks} if lacks else {}), **({"errors": errors[:4]} if errors else {})}


REACH_OK = 8.0   # character reach is 10 tiles; keep a margin


def _near(d: Driver, agent: str, pos: dict) -> None:
    """Get within reach of an entity at pos. Reach is 10 tiles, so stop short on open ground on the
    side the body is coming from, rather than squeezing next to the target (sa-1: a body spent 20 s
    wedged in a pocket between labs, inserters and poles to reach a chest it could reach from 5 tiles)."""
    here = A.position(d, agent)
    if A.dist(here, pos) <= REACH_OK:
        return
    dx, dy = here["x"] - pos["x"], here["y"] - pos["y"]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    res = {}
    for back in (5, 7, 3):
        ap = {"x": pos["x"] + ux * back, "y": pos["y"] + uy * back}
        goal = A.free_spot(d, "character", ap, radius=2)
        if not goal or A.dist(goal, pos) > REACH_OK:
            continue
        res = A.walk(d, agent, goal, timeout_s=90)
        if A.dist(A.position(d, agent), pos) <= REACH_OK:
            return
    for off in ((0, 2), (2, 0), (0, -2), (-2, 0)):   # fallback: try each side of the target
        goal = A.free_spot(d, "character", {"x": pos["x"] + off[0], "y": pos["y"] + off[1]}, radius=5) or pos
        res = A.walk(d, agent, goal, timeout_s=90)
        if A.dist(A.position(d, agent), pos) <= REACH_OK:
            return
    raise A.ActionError(f"could not get within reach of {pos}: {res}")


def gather(d: Driver, agent: str, resource: str, count: int, patch_id: int | None = None) -> dict:
    """Hand-mine `count` items. resource: iron-ore, copper-ore, coal, stone, or wood (from trees)."""
    t0 = time.time()
    if resource in ("wood", "tree"):
        trees = math.ceil(count / 4)
        for _ in range(trees):
            here = A.position(d, agent)
            tree = d.lua(f"local s=game.surfaces[1] local best,bd=nil,1e9 for _,e in pairs(s.find_entities_filtered{{type='tree',position={{({here['x']}),({here['y']})}},radius=60}}) do "
                         f"local dd=(e.position.x-({here['x']}))^2+(e.position.y-({here['y']}))^2 if dd<bd then bd=dd best=e end end "
                         f"rcon.print(helpers.table_to_json(best and best.position or {{}}))")
            if not tree:
                raise A.ActionError("no trees within 60 tiles")
            A.walk(d, agent, tree, timeout_s=60)
            A.mine(d, agent, "tree", 1)
        return {"gathered": "wood", "trees": trees, "secs": round(time.time() - t0), "inventory": A.inventory(d, agent)}
    world = World.load()
    p = _patch(world, resource, patch_id, A.position(d, agent))
    target = A.nearest_resource(d, agent, resource, A.position(d, agent), radius=12) \
        or A.nearest_resource(d, agent, resource, p["center"], radius=80)
    if not target:
        raise A.ActionError(f"no {resource} found at patch {p['id']}")
    A.reach_resource(d, agent, resource, target)
    try:
        r = A.mine(d, agent, resource, count)
    except A.ActionError as exc:
        if "within reach" not in str(exc) and "no progress" not in str(exc):
            raise
        # tile exhausted or drifted out of reach mid-way: re-target once and continue
        here = A.position(d, agent)
        nxt = A.nearest_resource(d, agent, resource, here, radius=12)
        if not nxt:
            raise
        A.reach_resource(d, agent, resource, nxt)
        r = A.mine(d, agent, resource, count)
    return {"gathered": resource, "patch": p["id"], "mined": r["mined"], "secs": round(time.time() - t0),
            "inventory": A.inventory(d, agent)}


def craft(d: Driver, agent: str, recipe: str, count: int) -> dict:
    r = A.craft(d, agent, recipe, count)
    return {"crafted": r["products"], "inventory": A.inventory(d, agent)}


def _free_furnace(d: Driver, near: dict) -> dict | None:
    """Nearest furnace within 40 tiles that no drill feeds and whose input is empty."""
    sts = structures(d)
    fed = set()
    for s in sts:
        into = s.get("output_into") or ""
        if into.startswith("stone-furnace@"):
            x, y = into.split("@")[1].split(",")
            fed.add((round(float(x), 2), round(float(y), 2)))
    cands = [s for s in sts if s["name"] == "stone-furnace"
             and (round(s["position"]["x"], 2), round(s["position"]["y"], 2)) not in fed
             and not (s.get("input") or {}) and A.dist(s["position"], near) <= 40]
    return min(cands, key=lambda s: A.dist(s["position"], near)) if cands else None


def smelt(d: Driver, agent: str, ore: str, count: int) -> dict:
    """Smelt `count` ore from the agent's inventory into plates and take them back."""
    plate = {"iron-ore": "iron-plate", "copper-ore": "copper-plate"}.get(ore)
    if not plate:
        raise A.ActionError(f"can't smelt {ore}")
    if count > 50:
        raise A.ActionError("smelt at most 50 at a time")
    fuel = max(1, math.ceil(count * COAL_PER_PLATE))
    _need(d, agent, {ore: count, "coal": fuel})
    t0 = time.time()
    here = A.position(d, agent)
    f = _free_furnace(d, here)
    if f:
        pos = f["position"]
        _near(d, agent, pos)
        out = (A.entity_state(d, "stone-furnace", pos).get("output") or {})
        for item, n in out.items():  # empty leftovers first
            A.take(d, agent, "stone-furnace", pos, "output", item, n)
        placed = False
    else:
        _need(d, agent, {"stone-furnace": 1})
        spot = A.free_spot(d, "stone-furnace", {"x": here["x"] + 3, "y": here["y"]})
        pos = A.place(d, agent, "stone-furnace", spot)["position"]
        placed = True
    A.put(d, agent, "stone-furnace", pos, "fuel", "coal", fuel)
    A.put(d, agent, "stone-furnace", pos, "input", ore, count)
    deadline = time.time() + count * 3.3 + 30
    while True:
        st = A.entity_state(d, "stone-furnace", pos)
        if (st.get("output") or {}).get(plate, 0) >= count:
            break
        if time.time() > deadline:
            raise A.ActionError(f"smelting stalled: {st}")
        time.sleep(2)
    A.take(d, agent, "stone-furnace", pos, "output", plate, count)
    return {"smelted": {plate: count}, "furnace": pos, "placed_new_furnace": placed, "secs": round(time.time() - t0),
            "inventory": A.inventory(d, agent)}


def build_drill(d: Driver, agent: str, patch_id: int, output: str, fuel: int = 3) -> dict:
    """Place a burner drill on a patch with a chest or furnace at its output, and fuel it.
    output='pair' (coal only): two drills facing each other that fuel one another."""
    out_item = {"chest": None, "furnace": "stone-furnace", "pair": None}.get(output, "missing")
    if out_item == "missing":
        raise A.ActionError("output must be 'chest', 'furnace' or 'pair'")
    if output == "pair":
        _need(d, agent, {"burner-mining-drill": 2, "coal": 2 * fuel})
        p = _patch(World.load(), "", patch_id, A.position(d, agent))
        if p["name"] != "coal":
            raise A.ActionError(f"a drill pair only works on coal, not {p['name']}")
        target = A.nearest_resource(d, agent, "coal", p["center"], radius=80)
        A.walk(d, agent, target, timeout_s=240)
        return _build_pair(d, agent, p, fuel)
    inv = A.inventory(d, agent)
    if output == "chest":
        out_item = "iron-chest" if inv.get("iron-chest") else "wooden-chest"
    need = {"burner-mining-drill": 1, out_item: 1, "coal": fuel + (5 if output == "furnace" else 0)}
    _need(d, agent, need)
    world = World.load()
    p = _patch(world, "", patch_id, A.position(d, agent))
    if output == "furnace" and p["name"] not in ("iron-ore", "copper-ore"):
        raise A.ActionError(f"a furnace output only makes sense on iron or copper ore, not {p['name']}")
    t0 = time.time()
    target = A.nearest_resource(d, agent, p["name"], p["center"], radius=80)
    A.walk(d, agent, target, timeout_s=240)
    here = A.position(d, agent)
    spots = d.lua(DRILL_SPOTS_LUA.format(res=json.dumps(p["name"]), ax=f"({here['x']})", ay=f"({here['y']})")) or []
    tried = []
    for spot in spots:
        pos = {"x": spot["x"], "y": spot["y"]}
        if A.dist(pos, A.position(d, agent)) < 2.5:
            continue  # don't build on top of ourselves
        try:
            drill = A.place(d, agent, "burner-mining-drill", pos)["position"]
        except A.ActionError as exc:
            tried.append([pos, str(exc)[:80]])
            continue
        st = A.entity_state(d, "burner-mining-drill", drill)
        cover = d.lua(COVER_LUA.format(name=json.dumps(out_item), px=f"({st['drop_position']['x']})",
                                       py=f"({st['drop_position']['y']})"))
        if cover:
            try:
                out_pos = A.clear_and_place(d, agent, out_item, cover, st["drop_position"])["position"]
                break
            except A.ActionError as exc:
                tried.append([pos, str(exc)[:80]])
                stray = d.lua(f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(out_item)},position={{({cover['x']}),({cover['y']})}},radius=2}}[1] "
                              f"rcon.print(helpers.table_to_json(e and e.position or {{}}))")
                if stray:
                    A._ok(d.call(agent, "pickup_entity", out_item, stray), f"pick {out_item} back up")
        else:
            tried.append([pos, "no room for output"])
        A._ok(d.call(agent, "pickup_entity", "burner-mining-drill", drill), "pick drill back up")
    else:
        raise A.ActionError(f"no workable drill spot on patch {patch_id}: {tried[:4]}")
    A.put(d, agent, "burner-mining-drill", drill, "fuel", "coal", fuel)
    if output == "furnace":
        A.put(d, agent, out_item, out_pos, "fuel", "coal", 5)
    time.sleep(3)
    st = A.entity_state(d, "burner-mining-drill", drill)
    return {"drill": drill, "patch": p["id"], "resource": p["name"], output: out_pos, "output_item": out_item,
            "drill_status": st.get("status"), "spots_tried": len(tried) + 1, "secs": round(time.time() - t0),
            "inventory": A.inventory(d, agent)}


def collect(d: Driver, agent: str, position: dict, item: str, count: int | None = None) -> dict:
    """Take items from the chest or furnace output at position (count None = all)."""
    s = next((s for s in structures(d) if A.dist(s["position"], position) < 0.6 and s["name"] != "burner-mining-drill"), None)
    if not s:
        raise A.ActionError(f"no chest or furnace at {position}")
    _near(d, agent, s["position"])
    inv_name = "chest" if s["name"].endswith("chest") else "output"
    st = A.entity_state(d, s["name"], s["position"])
    have = ((st.get("chest") if inv_name == "chest" else st.get("output")) or {}).get(item, 0)
    n = have if count is None else min(count, have)
    if n <= 0:
        raise A.ActionError(f"no {item} in {s['name']} at {s['position']}")
    A.take(d, agent, s["name"], s["position"], inv_name, item, n)
    return {"collected": {item: n}, "from": s["name"], "at": s["position"], "inventory": A.inventory(d, agent)}


def refuel(d: Driver, agent: str, position: dict, coal: int) -> dict:
    s = next((s for s in structures(d) if A.dist(s["position"], position) < 0.6
              and s["name"] in ("burner-mining-drill", "stone-furnace")), None)
    if not s:
        raise A.ActionError(f"no drill or furnace at {position}")
    _need(d, agent, {"coal": coal})
    _near(d, agent, s["position"])
    r = A.put(d, agent, s["name"], s["position"], "fuel", "coal", coal)
    return {"refuelled": s["name"], "at": s["position"], "coal_put": r["inserted"],
            **({"partial": A.partial_hint(r, s["name"])} if r.get("partial") else {}), "fuel_now": A.entity_state(d, s["name"], s["position"]).get("fuel"),
            "inventory": A.inventory(d, agent)}


def goto(d: Driver, agent: str, x: float, y: float) -> dict:
    """Walk to a free spot near (x, y)."""
    goal = A.free_spot(d, "character", {"x": x, "y": y}, radius=8)
    if not goal:
        raise A.ActionError(f"no free spot near ({x}, {y})")
    start = A.position(d, agent)
    # Already there: the pathfinder answers no_path for a goal under the body's feet, which failed the job and
    # stopped its chain (lesson L60; sa-2: 9 such goto failures at distance 0-1).
    if A.dist(start, goal) <= 1.5 or A.dist(start, {"x": x, "y": y}) <= 1.5:
        return {"arrived": start, "distance": 0, "inventory": A.inventory(d, agent)}
    res = A.walk(d, agent, goal, timeout_s=A.dist(start, goal) / 5 + 60)
    if res["status"] != "completed":
        raise A.ActionError(f"goto failed: {res}")
    return {"arrived": res["pos"], "distance": round(A.dist(start, res["pos"]), 1),
            **({"unsticks": res["unsticks"]} if res.get("unsticks") else {}),
            **({"boxed_in_moved": res["boxed_in_moved"]} if res.get("boxed_in_moved") else {}),
            "inventory": A.inventory(d, agent)}


TECH_LUA = """
local f=game.forces.player local done={} local nxt={}
local function unlocks(t) local r={} for _,e in pairs(t.prototype.effects) do if e.type=='unlock-recipe' then r[#r+1]=e.recipe end end return r end
for name,t in pairs(f.technologies) do
  if t.researched then done[#done+1]={name=name, unlocks=unlocks(t)}
  elseif t.enabled then local ok=true for _,p in pairs(t.prerequisites) do if not p.researched then ok=false end end
    if ok then local tr=t.prototype.research_trigger
      local how='science packs: '..#t.research_unit_ingredients..' kinds x'..t.research_unit_count
      if tr then how='trigger: '..tr.type..(tr.item and (' '..tr.item.name) or '')..(tr.entity and (' '..tr.entity) or '')..(tr.count and (' x'..tr.count) or '') end
      nxt[#nxt+1]={name=name, how=how, unlocks=unlocks(t)} end end end
table.sort(done,function(a,b) return a.name<b.name end) table.sort(nxt,function(a,b) return a.name<b.name end)
rcon.print(helpers.table_to_json({researched=done, next=nxt, current=f.current_research and f.current_research.name or 'none'}))
"""

RECIPE_LUA = """
local r=game.forces.player.recipes[{name}]
if not r then rcon.print('{{"error":"no such recipe"}}') return end
local ing={{}} for _,i in pairs(r.ingredients) do ing[#ing+1]={{name=i.name,amount=i.amount,type=i.type}} end
local prod={{}} for _,p in pairs(r.products) do prod[#prod+1]={{name=p.name,amount=p.amount}} end
local cats=r.prototype.categories or {{r.prototype.category}}
local hand=false for _,c in pairs(cats) do if c=='crafting' or c=='hand-crafting' then hand=true end end
local unlocked_by={{}} for tn,t in pairs(game.forces.player.technologies) do for _,e in pairs(t.prototype.effects) do
  if e.type=='unlock-recipe' and e.recipe==r.name then unlocked_by[#unlocked_by+1]=tn end end end
rcon.print(helpers.table_to_json({{name=r.name, enabled=r.enabled, seconds=r.energy, ingredients=ing, products=prod,
  categories=cats, handcraftable=hand, unlocked_by=unlocked_by}}))
"""


def technology(d: Driver) -> dict:
    return d.lua(TECH_LUA)


def recipe(d: Driver, name: str) -> dict:
    return d.lua(RECIPE_LUA.format(name=json.dumps(name)))


def deposit(d: Driver, agent: str, position: dict, item: str, count: int) -> dict:
    """Put items from the agent's inventory into the chest at position (a handoff point for other agents)."""
    s = next((s for s in structures(d) if A.dist(s["position"], position) < 0.6 and s["name"].endswith("chest")), None)
    if not s:
        raise A.ActionError(f"no chest at {position}")
    _need(d, agent, {item: count})
    _near(d, agent, s["position"])
    r = A.put(d, agent, s["name"], s["position"], "chest", item, count)
    return {"deposited": {item: r["inserted"]}, **({"partial": f"only {r['inserted']} of {r['asked']} fit: the chest is full"}
                                                   if r.get("partial") else {}), "into": s["name"], "at": s["position"], "inventory": A.inventory(d, agent)}


LOW_FUEL_LUA = """
local s=game.surfaces[1] local out={}
for _,e in pairs(s.find_entities_filtered{force='player',name={'burner-mining-drill','stone-furnace','burner-inserter','boiler'}}) do
  local inv=e.get_fuel_inventory() if inv then local n=inv.get_item_count('coal')
    if n < (e.name=='burner-inserter' and 2 or %d) then out[#out+1]={name=e.name,position=e.position,coal=n} end end end
rcon.print(helpers.table_to_json(out))
"""


COAL_SOURCES_LUA = """
local s=game.surfaces[1] local out={}
for _,e in pairs(s.find_entities_filtered{force='player',name='burner-mining-drill'}) do
  if e.mining_target and e.mining_target.name=='coal' then
    local n=e.get_fuel_inventory().get_item_count('coal') if n>15 then out[#out+1]={kind='drill-fuel',position=e.position,coal=n-10} end end end
for _,e in pairs(s.find_entities_filtered{force='player',name={'wooden-chest','iron-chest','steel-chest'}}) do
  local n=e.get_inventory(defines.inventory.chest).get_item_count('coal')
  if n>0 then out[#out+1]={kind='chest',position=e.position,coal=n} end end
rcon.print(helpers.table_to_json(out))
"""


def _fetch_coal(d: Driver, agent: str, want: int, avoid: list) -> int:
    """Get up to `want` coal from coal-drill fuel banks (keeping 10) or chests not in `avoid` (e.g. hoppers)."""
    got = 0
    here = A.position(d, agent)
    srcs = [s for s in (d.lua(COAL_SOURCES_LUA) or []) if not any(A.dist(s["position"], p) < 0.6 for p in avoid)]
    srcs.sort(key=lambda s: A.dist(here, s["position"]))
    for src in srcs:
        if got >= want:
            break
        n = min(src["coal"], want - got)
        _near(d, agent, src["position"])
        if src["kind"] == "drill-fuel":
            A.take(d, agent, "burner-mining-drill", src["position"], "fuel", "coal", n)
        else:
            name = next(s["name"] for s in structures(d) if A.dist(s["position"], src["position"]) < 0.6)
            A.take(d, agent, name, src["position"], "chest", "coal", n)
        got += n
    return got


def upkeep(d: Driver, agent: str, min_coal: int = 4, fill_to: int = 10, coal_source: dict | None = None) -> dict:
    """One maintenance round: top up every drill/furnace below min_coal (burner inserters below 2) to fill_to.
    Coal-mining drills are refuelled first (they restart the supply). Coal comes from the agent's
    inventory, then coal chests and the fuel banks of self-feeding coal drills (never plan hoppers)."""
    import plans
    hoppers = [it["pos"] for p in plans._load().values() for it in p["items"] if it["role"].endswith("hopper")]
    low = d.lua(LOW_FUEL_LUA % min_coal) or []
    coal_drills = {(round(s["position"]["x"], 2), round(s["position"]["y"], 2)) for s in structures(d)
                   if s["name"] == "burner-mining-drill" and s.get("mining") == "coal"}
    total_need = sum((fill_to if e["name"] != "burner-inserter" else 5) - e["coal"] for e in low)
    done, skipped, fetched = [], [], 0
    have = A.inventory(d, agent).get("coal", 0)
    if have < total_need:
        fetched = _fetch_coal(d, agent, total_need - have, hoppers)
    while low:
        here = A.position(d, agent)
        low.sort(key=lambda e: ((round(e["position"]["x"], 2), round(e["position"]["y"], 2)) not in coal_drills,
                                A.dist(here, e["position"])))
        e = low.pop(0)
        need = (fill_to if e["name"] != "burner-inserter" else 5) - e["coal"]
        give = min(need, A.inventory(d, agent).get("coal", 0))
        if give <= 0:
            skipped.append(f"{e['name']}@{e['position']}: out of coal")
            continue
        try:
            _near(d, agent, e["position"])
            A.put(d, agent, e["name"], e["position"], "fuel", "coal", give)
            done.append({"entity": e["name"], "at": e["position"], "coal": give})
        except A.ActionError as exc:
            skipped.append(f"{e['name']}@{e['position']}: {str(exc)[:60]}")
    return {"refuelled": len(done), "needed_coal": total_need, "coal_fetched": fetched, "details": done[:12],
            "skipped": skipped[:6], "inventory": A.inventory(d, agent)}


def load_labs(d: Driver, agent: str, pack: str = "automation-science-pack") -> dict:
    """Split the agent's science packs between all labs."""
    labs = d.lua("local o={} for _,e in pairs(game.surfaces[1].find_entities_filtered{name='lab',force='player'}) do o[#o+1]=e.position end rcon.print(helpers.table_to_json(o))") or []
    have = A.inventory(d, agent).get(pack, 0)
    if not labs or not have:
        raise A.ActionError(f"labs={len(labs)}, {pack} in inventory={have}")
    per = max(1, have // len(labs))
    loaded = 0
    for lp in labs:
        n = min(per, A.inventory(d, agent).get(pack, 0))
        if n <= 0:
            break
        _near(d, agent, lp)
        A.put(d, agent, "lab", lp, "lab", pack, n)
        loaded += n
    return {"loaded": loaded, "labs": len(labs), "inventory": A.inventory(d, agent)}


# ---------------------------------------------------------------- stocks and fetch
STOCKS_LUA = """
local s=game.surfaces[1] local out={}
local function add(e, inv, kind)
  if not inv then return end
  for _,it in pairs(inv.get_contents()) do
    out[#out+1]={item=it.name, count=it.count, name=e.name, kind=kind, pos={x=e.position.x,y=e.position.y}} end end
for _,e in pairs(s.find_entities_filtered{force='player', type={'container','logistic-container'}}) do
  add(e, e.get_inventory(defines.inventory.chest), 'chest') end
for _,e in pairs(s.find_entities_filtered{force='player', type='furnace'}) do
  add(e, e.get_inventory(defines.inventory.crafter_output or defines.inventory.furnace_result), 'furnace-output') end
rcon.print(helpers.table_to_json(out))
"""
RAW = {"iron-ore", "copper-ore", "coal", "stone", "wood"}


def _hopper_positions() -> list[dict]:
    import plans
    return [it["pos"] for p in plans._load().values() for it in p["items"] if it["role"].endswith("hopper")]


def stocks(d: Driver, item: str | None = None, near: dict | None = None, top: int = 5) -> dict:
    """What is already stored (chests, furnace outputs), excluding plan hoppers.
    Per item: total and the nearest/largest stores (position, count, kind)."""
    rows = d.lua(STOCKS_LUA) or []
    hoppers = _hopper_positions()
    rows = [r for r in rows if not any(A.dist(r["pos"], h) < 0.6 for h in hoppers)]
    if item:
        rows = [r for r in rows if r["item"] == item]
    by: dict = {}
    for r in rows:
        by.setdefault(r["item"], []).append(r)
    out = {}
    for it, rs in sorted(by.items()):
        if near:
            for r in rs:
                r["distance"] = round(A.dist(r["pos"], near))
            rs.sort(key=lambda r: (r["distance"], -r["count"]))
        else:
            rs.sort(key=lambda r: -r["count"])
        out[it] = {"total": sum(r["count"] for r in rs), "stores": len(rs),
                   "where": [{k: r[k] for k in ("pos", "count", "kind", "name", "distance") if k in r} for r in rs[:top]]}
    return {"stocks": out, "note": "plan hoppers excluded"}


def fetch(d: Driver, agent: str, item: str, count: int, max_stores: int = 6, mine_rest: bool = True) -> dict:
    """Get `count` of `item` into the agent's inventory: collect from the nearest stores first,
    then (for raw resources) hand-mine only the shortfall."""
    start = A.inventory(d, agent).get(item, 0)
    target = start + count
    taken, visits = 0, []
    here = A.position(d, agent)
    for r in stocks(d, item, here, top=max_stores)["stocks"].get(item, {}).get("where", []):
        need = target - A.inventory(d, agent).get(item, 0)
        if need <= 0:
            break
        try:
            res = collect(d, agent, r["pos"], item, min(need, r["count"]))
            n = res["collected"][item]
            taken += n
            visits.append({"at": r["pos"], "took": n, "from": r["name"]})
        except A.ActionError as exc:
            visits.append({"at": r["pos"], "error": str(exc)[:80]})
    short = target - A.inventory(d, agent).get(item, 0)
    mined = 0
    if short > 0 and mine_rest and item in RAW:
        g = gather(d, agent, item, short, None)
        mined = g.get("mined", short) if isinstance(g, dict) else short
    have = A.inventory(d, agent).get(item, 0)
    return {"item": item, "wanted": count, "got": have - start, "from_stores": taken, "hand_mined": mined,
            "short": max(0, target - have), "visits": visits, "inventory": A.inventory(d, agent)}


def keep_fueled(d: Driver, agent: str, minutes: float = 30, interval_s: float = 120, min_coal: int = 5,
                fill_to: int = 12) -> dict:
    """Standing duty: an upkeep round every interval_s for `minutes` (cancel the job to stop early).
    Ends early after 3 failed rounds in a row. One job, one report: keeps drills fed without a
    controller turn per round."""
    t_end = time.time() + max(1.0, min(float(minutes), 60.0)) * 60
    rounds, refuelled, coal, fails, errors = 0, 0, 0, 0, []
    while time.time() < t_end:
        t0 = time.time()
        try:
            r = upkeep(d, agent, min_coal, fill_to)
            rounds += 1
            refuelled += r.get("refuelled", 0)
            coal += r.get("coal_fetched", 0) or 0
            fails = 0
        except A.ActionError as exc:
            fails += 1
            errors.append(str(exc)[:160])
            if fails >= 3:
                return {"stopped": "3 failed rounds in a row", "rounds": rounds, "refuelled": refuelled,
                        "coal_fetched": coal, "errors": errors[-3:], "inventory": A.inventory(d, agent)}
        time.sleep(max(5.0, interval_s - (time.time() - t0)))
    return {"stopped": "duty time over", "rounds": rounds, "refuelled": refuelled, "coal_fetched": coal,
            "errors": errors[-3:], "inventory": A.inventory(d, agent)}
