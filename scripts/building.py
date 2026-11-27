"""General building behaviours for the gateway (E14 follow-up).

Controllers could only build burner drills and registered smelting columns; they had crafted
electric drills and assemblers with nowhere to put them. These wrap the mod's verbs with
walking into reach, so any entity can be placed, configured, filled and emptied.
"""

import json
import math

import actions as A
import behaviors as B
from driver import Driver

DIRS = {"north": 0, "east": 4, "south": 8, "west": 12}

ENTITIES_LUA = """
local s=game.surfaces[1] local q=helpers.json_to_table([==[{q}]==])
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local f={{force='player', position=q.near, radius=q.radius}}
if q.names then f.name=q.names end
if q.type then f.type=q.type end
local out, counts = {{}}, {{}}
for _,e in pairs(s.find_entities_filtered(f)) do
  if e.type ~= 'character' then
    local key = e.name=='entity-ghost' and ('ghost:'..e.ghost_name) or e.name
    counts[key]=(counts[key] or 0)+1
    if #out < q.limit then
      local r={{name=key, pos={{x=e.position.x,y=e.position.y}}, dir=e.direction}}
      if e.status then r.status=names[e.status] end
      pcall(function() local rc=e.get_recipe() if rc then r.recipe=rc.name end end)
      pcall(function() if e.electric_buffer_size and e.electric_buffer_size>0 then r.energy=math.floor(e.energy) end end)
      if q.contents then
        local c={{}} local done={{}}
        for _,i in pairs({{defines.inventory.chest, defines.inventory.fuel, defines.inventory.crafter_input,
                          defines.inventory.crafter_output, defines.inventory.lab_input}}) do
          if not done[i] then done[i]=true    -- several defines share an index (chest = fuel = 1)
          pcall(function() local inv=e.get_inventory(i) if inv then for _,it in pairs(inv.get_contents()) do
            c[it.name]=(c[it.name] or 0)+it.count end end end) end
        end
        -- belts hold items on two lanes, not in an inventory (the viewer showed every belt as empty)
        if e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then
          local lanes={{}}
          for li=1,e.get_max_transport_line_index() do
            local t={{}} for _,it in pairs(e.get_transport_line(li).get_contents()) do t[it.name]=(t[it.name] or 0)+it.count
              c[it.name]=(c[it.name] or 0)+it.count end
            lanes[li]=t
          end
          r.lanes={{left=lanes[1] or {{}}, right=lanes[2] or {{}}}}
        end
        if next(c) then r.contents=c end
        pcall(function() if e.held_stack and e.held_stack.valid_for_read then r.holding={{[e.held_stack.name]=e.held_stack.count}} end end)
      end
      if e.type=='inserter' then pcall(function() if e.filter_slot_count>0 and e.use_filters then
        local fl={{}} for i=1,e.filter_slot_count do local x=e.get_filter(i) if x then fl[#fl+1]=x.name or x end end
        r.filters=fl r.filter_mode=e.inserter_filter_mode end end)
      end
      out[#out+1]=r
    end
  end
end
rcon.print(helpers.table_to_json({{counts=counts, entities=out}}))
"""


def entities(d: Driver, near: dict, radius: float = 40, names: list | None = None, type_: str | None = None,
             limit: int = 40, contents: bool = False) -> dict:
    q = {"near": near, "radius": min(float(radius), 400), "limit": int(limit), "contents": bool(contents)}
    if names:
        q["names"] = names
    if type_:
        q["type"] = type_
    r = d.lua(ENTITIES_LUA.format(q=json.dumps(q))) or {}
    ents = r.get("entities") or []
    for e in ents:
        e["distance"] = round(A.dist(e["pos"], near), 1)
    ents.sort(key=lambda e: e["distance"])
    return {"counts": r.get("counts") or {}, "entities": ents,
            "note": "counts cover the whole radius; entities lists the nearest up to limit"}


SPOTS_LUA = """
local s=game.surfaces[1] local q=helpers.json_to_table([==[{q}]==])
local proto=prototypes.entity[q.entity]
if not proto then rcon.print('{{"error":"unknown entity"}}') return end
local w,h=proto.tile_width,proto.tile_height
local ox = (w%2==1) and 0.5 or 0
local oy = (h%2==1) and 0.5 or 0
local step=math.max(w,h)
local found, taken = {{}}, {{}}
local function free(x,y)
  for _,t in pairs(taken) do if math.abs(t.x-x)<(w+t.w)/2 and math.abs(t.y-y)<(h+t.h)/2 then return false end end
  return true end
local cx,cy=math.floor(q.near.x)+ox, math.floor(q.near.y)+oy
for r=0,q.radius,1 do
  for dx=-r,r do for dy=-r,r do
    if (math.abs(dx)==r or math.abs(dy)==r) and #found<q.count then
      local x,y=cx+dx,cy+dy
      if free(x,y) and s.can_place_entity{{name=q.entity, position={{x,y}}, direction=q.direction, force='player', build_check_type=defines.build_check_type.manual}} then
        local ok=true
        if q.on_resource then
          local rad=(proto.mining_drill_radius or (w/2))
          local n=s.count_entities_filtered{{area={{{{x-rad,y-rad}},{{x+rad,y+rad}}}}, name=q.on_resource}}
          ok = n >= math.max(1, math.floor((2*rad)^2*0.6))
        end
        if ok then found[#found+1]={{x=x,y=y}} taken[#taken+1]={{x=x,y=y,w=w+(q.gap or 0)*2,h=h+(q.gap or 0)*2}} end
      end
    end
  end end
  if #found>=q.count then break end
end
rcon.print(helpers.table_to_json({{spots=found, size={{w,h}}}}))
"""


def find_spots(d: Driver, entity: str, near: dict, count: int = 1, radius: int = 30, direction: int = 0,
               on_resource: str | None = None, gap: int | None = None) -> dict:
    """Free positions for `entity` near a point (tile-aligned, non-overlapping). With on_resource,
    only spots whose mining area is mostly that resource (drills). gap defaults to 1 tile around
    anything bigger than 1x1, so bodies keep a walkable lane (E14: a builder walled itself in
    with edge-to-edge electric drills)."""
    if gap is None:
        size = d.lua(f"local p=prototypes.entity[{json.dumps(entity)}] rcon.print(p and math.max(p.tile_width,p.tile_height) or 1)")
        gap = 1 if isinstance(size, (int, float)) and size > 1 else 0
    q = {"entity": entity, "near": near, "count": int(count), "radius": int(min(radius, 80)),
         "direction": int(direction), "gap": int(gap)}
    if on_resource:
        q["on_resource"] = on_resource
    return d.lua(SPOTS_LUA.format(q=json.dumps(q))) or {}


def _dir(direction) -> int | None:
    if direction is None:
        return None
    if isinstance(direction, str):
        if direction not in DIRS:
            raise A.ActionError(f"direction must be one of {list(DIRS)} or 0/4/8/12")
        return DIRS[direction]
    return int(direction)


def place(d: Driver, agent: str, entity: str, pos: dict, direction=None) -> dict:
    B._need(d, agent, {entity: 1})
    B._near(d, agent, pos)
    try:
        r = A.place(d, agent, entity, pos, _dir(direction), exact="snap")
    except A.ActionError as exc:
        if "Cannot place" not in str(exc):
            raise
        # Usually the body itself stands on the footprint after walking into reach: step clear, retry once.
        here = A.position(d, agent)
        dx, dy = here["x"] - pos["x"], here["y"] - pos["y"]
        n = math.hypot(dx, dy) or 1.0
        away = {"x": pos["x"] + dx / n * 4, "y": pos["y"] + dy / n * 4}
        spot = A.free_spot(d, "character", away, radius=3) or away
        A.walk(d, agent, spot, timeout_s=30)
        r = A.place(d, agent, entity, pos, _dir(direction), exact="snap")
    out = {"placed": entity, "at": r["position"], "inventory_left": A.inventory(d, agent).get(entity, 0)}
    if r.get("snapped_from"):
        out["snapped_from"] = r["snapped_from"]
        out["NOTE"] = (f"the game put it at ({r['position']['x']},{r['position']['y']}), the nearest tile grid it "
                       f"fits (a {entity} can't sit at ({pos['x']},{pos['y']})): it is placed. If that spot is "
                       "wrong, pick it up there.")
    return out


def place_many(d: Driver, agent: str, entity: str, positions: list, direction=None) -> dict:
    """Place one entity at each position, farthest from the group's edge first, so the body works its
    way out of the area instead of building walls around itself; stops at the first error."""
    B._need(d, agent, {entity: len(positions)})
    done, todo = [], list(positions)
    cx = sum(p["x"] for p in todo) / len(todo)
    cy = sum(p["y"] for p in todo) / len(todo)
    here = A.position(d, agent)
    # Exit side: where the body is now (it came from outside). Place the far side of the group first.
    todo.sort(key=lambda p: -A.dist(here, p))
    while todo:
        p = todo.pop(0)
        try:
            place(d, agent, entity, p, direction)
            done.append(p)
        except A.ActionError as exc:
            return {"placed": len(done), "failed_at": p, "error": str(exc)[:200], "remaining": len(todo) + 1}
    return {"placed": len(done), "positions": done}


def pickup(d: Driver, agent: str, entity: str, pos: dict) -> dict:
    B._near(d, agent, pos)
    r = A._ok(d.call(agent, "pickup_entity", entity, pos), f"pickup {entity}")
    return {"picked_up": entity, "items": r.get("extracted_items"), "inventory": A.inventory(d, agent)}


def set_recipe(d: Driver, agent: str, entity: str, pos: dict, recipe: str | None) -> dict:
    B._near(d, agent, pos)
    A._ok(d.call(agent, "set_entity_recipe", entity, pos, recipe), f"set recipe on {entity}")
    return {"entity": entity, "at": pos, "recipe": recipe}


def insert(d: Driver, agent: str, entity: str, pos: dict, inventory: str, item: str, count: int) -> dict:
    B._need(d, agent, {item: count})
    B._near(d, agent, pos)
    r = A.put(d, agent, entity, pos, inventory, item, count)
    out = {"inserted": {item: r["inserted"]}, "into": f"{entity}.{inventory}", "at": pos}
    if r.get("partial"):
        out["partial"] = A.partial_hint(r, entity)
    return out


def extract(d: Driver, agent: str, entity: str, pos: dict, inventory: str, item: str, count: int | None) -> dict:
    B._near(d, agent, pos)
    st = A.entity_state(d, entity, pos)
    if count is None:
        count = 10_000
    r = A.take(d, agent, entity, pos, inventory, item, count)
    return {"extracted": item, "from": f"{entity}.{inventory}", "at": pos, "result": r, "state_before": st}


DIRWORD = {v: k for k, v in DIRS.items()}


def _facing(d: Driver, entity: str, pos: dict) -> int | None:
    v = d.lua(f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(entity)},"
              f"position={{{pos['x']},{pos['y']}}},radius=0.5}}[1] rcon.print(e and e.direction or -1)")
    return None if v is None or v == -1 else int(v)


def rotate(d: Driver, agent: str, entity: str, pos: dict, reverse: bool = False, direction=None) -> dict:
    """Turn an entity. With `direction` (north/east/south/west) it turns until it faces that way, so
    nobody has to count quarter turns (session 11: a tile turned the wrong way twice). Without it, one
    quarter turn like the R key (reverse: shift-R). Says which way it faced before and after."""
    B._near(d, agent, pos)
    before = _facing(d, entity, pos)
    if before is None:
        raise A.ActionError(f"no {entity} at ({pos['x']},{pos['y']})")
    want = _dir(direction)
    if want is None:
        A._ok(d.call(agent, "rotate_entity", entity, pos, bool(reverse)), f"rotate {entity}")
        after = _facing(d, entity, pos)
        return {"rotated": entity, "at": pos, "was": DIRWORD.get(before, before), "now": DIRWORD.get(after, after)}
    now, turns = before, 0
    while now != want and turns < 3:
        # the shorter way round: a half turn is two steps either way
        back = (now - want) % 16 == 4
        A._ok(d.call(agent, "rotate_entity", entity, pos, back), f"rotate {entity}")
        turns += 1
        now = _facing(d, entity, pos)
    out = {"rotated": entity, "at": pos, "was": DIRWORD.get(before, before), "now": DIRWORD.get(now, now), "turns": turns}
    if now != want:
        out["WARNING"] = f"wanted {DIRWORD.get(want, want)} but it faces {DIRWORD.get(now, now)} (this entity may not turn that way)"
    return out


def set_inserter_filter(d: Driver, agent: str, pos: dict, items: list, mode: str = "whitelist") -> dict:
    """Set an inserter's item filter, as a player does in its window: the body walks within reach, then
    the filter is set (whitelist: moves only these items; blacklist: never these). items=[] clears it.
    Session 16: an unfiltered inserter unloading a mixed belt grabbed a stray plate and jammed, three times."""
    if mode not in ("whitelist", "blacklist"):
        raise A.ActionError("mode must be whitelist or blacklist")
    items = [str(i) for i in (items or [])][:5]
    B._near(d, agent, pos)
    q = {"x": pos["x"], "y": pos["y"], "items": items, "mode": mode, "agent": agent}
    r = d.lua("local q=helpers.json_to_table([==[" + json.dumps(q) + "]==]) local s=game.surfaces[1] "
              "local e=s.find_entities_filtered{position={q.x,q.y}, type='inserter', radius=0.5}[1] "
              "if not e then rcon.print(helpers.table_to_json({error='no inserter there'})) return end "
              "for _,n in pairs(q.items) do if not prototypes.item[n] then "
              "rcon.print(helpers.table_to_json({error='unknown item '..n})) return end end "
              "if e.filter_slot_count==0 then rcon.print(helpers.table_to_json({error=e.name..' takes no filters'})) return end "
              "for i=1,e.filter_slot_count do e.set_filter(i, nil) end "
              "for i,n in ipairs(q.items) do e.set_filter(i, n) end "
              "e.use_filters = #q.items>0 e.inserter_filter_mode = q.mode "
              "local f={} for i=1,e.filter_slot_count do local x=e.get_filter(i) if x then f[#f+1]=x.name or x end end "
              "rcon.print(helpers.table_to_json({inserter=e.name, at=e.position, filters=f, mode=e.inserter_filter_mode, "
              "use_filters=e.use_filters}))") or {}
    if r.get("error"):
        raise A.ActionError(r["error"])
    return r


UG_REACH = {"underground-belt": 5, "fast-underground-belt": 7, "express-underground-belt": 9}
OPPOSITE = {0: 8, 4: 12, 8: 0, 12: 4}


def place_underground(d: Driver, agent: str, entrance: dict, exit_: dict, entity: str = "underground-belt") -> dict:
    """An underground belt pair from entrance to exit (same row or column), flowing entrance -> exit.
    The entrance is placed facing the flow; the exit facing the other way, which Factorio pairs as the
    output (session 12: both ends placed facing the flow were two inputs and passed nothing)."""
    a = {"x": math.floor(entrance["x"]) + 0.5, "y": math.floor(entrance["y"]) + 0.5}
    b = {"x": math.floor(exit_["x"]) + 0.5, "y": math.floor(exit_["y"]) + 0.5}
    if a["x"] != b["x"] and a["y"] != b["y"]:
        raise A.ActionError("entrance and exit must be in the same row or column")
    gap = abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])
    reach = UG_REACH.get(entity, 5)
    if gap < 1 or gap > reach:
        raise A.ActionError(f"{entity} spans at most {reach} tiles from entrance to exit (this is {gap:g})")
    flow = (4 if b["x"] > a["x"] else 12) if a["y"] == b["y"] else (8 if b["y"] > a["y"] else 0)
    B._need(d, agent, {entity: 2})   # (one comes back unused when the exit is already there)
    # What stands on the two end tiles. A plain belt is replaced, as a player's placement over it does
    # (fast replace; its items go to the body). Anything else is named (session 24: 16 placements failed
    # with the mod's bare "Cannot place entity", most on a belt tile).
    occ = d.lua("local o={} for _,p in pairs(helpers.json_to_table([==[" + json.dumps([a, b]) + "]==])) do local t={} "
                "for _,e in pairs(game.surfaces[1].find_entities_filtered{position={p.x,p.y},radius=0.45}) do "
                "if e.type~='resource' and e.type~='character' and e.type~='corpse' then local c={} "
                "if e.type=='transport-belt' then for i=1,2 do for _,x in pairs(e.get_transport_line(i).get_contents()) do c[#c+1]=x.name end end end "
                "t[#t+1]={name=e.name,type=e.type,d=e.direction,items=c,ug=e.type=='underground-belt' and e.belt_to_ground_type or nil,"
                "paired=e.type=='underground-belt' and e.underground_belt_neighbour~=nil or nil} end end "
                "o[#o+1]=t end rcon.print(helpers.table_to_json(o))") or [[], []]
    replaced = []
    # An unpaired exit already there (a playbook block's port: the block ends in the exit, the feed brings the
    # entrance) is kept and the entrance pairs with it.
    # Likewise an entrance already there facing this way (an earlier, interrupted try; sa-2 s4: two refusals).
    # A pair already joined end to end is fine as it is.
    exit_there = [t for t in (occ[1] if len(occ) > 1 else []) or [] if t.get("name") == entity
                  and t.get("ug") == "output" and t.get("d") == flow]
    entrance_there = [t for t in (occ[0] if occ else []) or [] if t.get("name") == entity
                      and t.get("ug") == "input" and t.get("d") == flow]
    if exit_there and entrance_there and exit_there[0].get("paired") and entrance_there[0].get("paired"):
        return {"entrance": a, "exit": b, "flow": DIRWORD.get(flow), "paired": True, "already_there": True}
    exit_there = [t for t in exit_there if not t.get("paired")]
    entrance_there = [t for t in entrance_there if not t.get("paired")]
    if exit_there or entrance_there:
        occ = [[t for t in occ[0] if t not in entrance_there], [t for t in occ[1] if t not in exit_there]]
    for p, label, things in ((a, "entrance", occ[0] if occ else []), (b, "exit", occ[1] if len(occ) > 1 else [])):
        hard = [t for t in things or [] if t.get("type") != "transport-belt"]
        if hard:
            raise A.ActionError(f"the {label} tile ({p['x']},{p['y']}) holds {', '.join(t['name'] for t in hard)}: an underground "
                                "end can only go on an empty tile or a plain belt (which it replaces). Move that, or pick "
                                "other end tiles (the pair can be up to " + str(reach) + " tiles apart).")
        other = [t for t in things or [] if t.get("d") != flow]
        if other:
            carried = sorted({n for t in other for n in t.get("items") or []})
            raise A.ActionError(f"the {label} tile ({p['x']},{p['y']}) holds a belt facing {DIRWORD.get(other[0].get('d'))}, "
                                f"not this pair's way ({DIRWORD.get(flow)})" + (f", carrying {', '.join(carried)}" if carried else "")
                                + ": it belongs to another line, and replacing it would cut that line. Pick end tiles off it "
                                "(fac_trace_belt shows the line).")
        if things:
            pickup(d, agent, "transport-belt", p)
            replaced.append({"x": p["x"], "y": p["y"]})
    if not entrance_there:
        place(d, agent, entity, a, flow)
    if not exit_there:
        place(d, agent, entity, b, OPPOSITE[flow])
    st = d.lua("local o={} for _,p in pairs(helpers.json_to_table([==[" + json.dumps([a, b]) + "]==])) do "
               f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(entity)},position={{p.x,p.y}},radius=0.3}}[1] "
               "o[#o+1]=e and {t=e.belt_to_ground_type, d=e.direction, paired=e.underground_belt_neighbour~=nil} or {} end "
               "rcon.print(helpers.table_to_json(o))") or [{}, {}]
    ok = (st[0].get("t") == "input" and st[1].get("t") == "output" and st[0].get("paired")
          and st[0].get("d") == flow and st[1].get("d") == flow)
    out = {"entrance": a, "exit": b, "flow": DIRWORD.get(flow), "paired": bool(ok)}
    if replaced:
        out["replaced_belts"] = replaced
    if not ok:
        out["WARNING"] = f"the pair did not connect as entrance->exit: {st}"
    return out


def place_blueprint(d: Driver, agent: str, blueprint: str, pos: dict, direction=None) -> dict:
    B._near(d, agent, pos)
    return A._ok(d.call(agent, "build_blueprint", blueprint, pos, _dir(direction) or 0, False), "build_blueprint")


def capture_blueprint(d: Driver, agent: str, area: list) -> dict:
    c = {"x": (area[0]["x"] + area[1]["x"]) / 2, "y": (area[0]["y"] + area[1]["y"]) / 2}
    B._near(d, agent, c)
    return A._ok(d.call(agent, "create_blueprint", [[area[0]["x"], area[0]["y"]], [area[1]["x"], area[1]["y"]]]),
                 "create_blueprint")


POLE_REACH = {"small-electric-pole": 7.5, "medium-electric-pole": 9.0, "big-electric-pole": 30.0, "substation": 18.0}


def place_pole_line(d: Driver, agent: str, start: dict, end: dict, pole: str = "medium-electric-pole",
                    spacing: float | None = None) -> dict:
    """Poles of one kind from start to end, each within wire reach of the last (small 7.5, medium 9, big 30),
    on a free spot near the straight line. Placed in order so every pole connects to the last."""
    if pole not in POLE_REACH:
        raise A.ActionError(f"pole: one of {', '.join(POLE_REACH)}")
    reach = POLE_REACH[pole] - 0.1
    spacing = spacing or POLE_REACH[pole] - 0.5
    dist = math.hypot(end["x"] - start["x"], end["y"] - start["y"])
    n = max(1, math.ceil(dist / spacing))
    B._need(d, agent, {pole: n + 1})   # the whole line up front (reused poles come back as spares)
    placed, prev = [], None
    for i in range(n + 1):
        f = i / n
        ideal = {"x": start["x"] + (end["x"] - start["x"]) * f, "y": start["y"] + (end["y"] - start["y"]) * f}
        # Tile-centred candidates checked with can_place_entity (find_spots). Snapping a
        # find_non_colliding_position result to a tile centre could land on a drill (E14).
        # A pole already near this point (e.g. from an earlier, interrupted run) is reused.
        existing = d.lua(f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(pole)},force='player',"
                         f"position={{({ideal['x']}),({ideal['y']})}},radius={3 if reach > 10 else 2}}}[1] "
                         f"rcon.print(helpers.table_to_json(e and {{x=e.position.x,y=e.position.y}} or {{}}))")
        if existing and (prev is None or math.hypot(existing["x"] - prev["x"], existing["y"] - prev["y"]) <= reach):
            placed.append({**existing, "reused": True})
            prev = existing
            continue
        spot = None
        for c in find_spots(d, pole, ideal, count=8, radius=3 if reach > 10 else 2).get("spots") or []:
            if prev is None or math.hypot(c["x"] - prev["x"], c["y"] - prev["y"]) <= reach:
                spot = c
                break
        if not spot:
            return {"placed": len(placed), "error": f"no pole spot near {ideal}", "poles": placed}
        place(d, agent, pole, spot)
        placed.append(spot)
        prev = spot
    return {"placed": len(placed), "poles": placed}


def place_belt(d: Driver, agent: str, waypoints: list, entity: str = "transport-belt", clear: bool = True,
               turn_existing: bool = False) -> dict:
    """Lay a belt through axis-aligned waypoints (snapped to tile centres); each tile faces the
    next, the last keeps the final direction. The whole route is checked first. Trees, rocks and
    items on the ground in the way are cleared first (clear=False: report them); anything else
    blocking (buildings, ghosts, water) is reported by name and nothing is placed. Tiles that
    already hold a belt are kept. One facing another way belongs to some other line: turning it
    re-routes that line into this one (session 22: an ore line turned the green-pack belt and sent
    the packs to an ore chest), so the route is refused, naming those tiles and what they carry,
    unless turn_existing=True."""
    import layouts as L
    if len(waypoints) < 2:
        raise A.ActionError("need at least two waypoints")
    pts = [{"x": math.floor(p["x"]) + 0.5, "y": math.floor(p["y"]) + 0.5} for p in waypoints]
    for a, b in zip(pts, pts[1:]):
        if a["x"] != b["x"] and a["y"] != b["y"]:
            raise A.ActionError(f"segment {a} -> {b} is diagonal; add a corner waypoint")
    items = L.belt_route(pts)
    for it in items:
        it.name = entity
    dirs_lua = ("local o={} for _,it in pairs(helpers.json_to_table([==[" + json.dumps(
        [{"pos": it.pos} for it in items]) + "]==])) do "
        "local e=game.surfaces[1].find_entities_filtered{type={'transport-belt','underground-belt','splitter'},position=it.pos,radius=0.3}[1] "
        "o[#o+1]=e and {e.type, e.direction} or {'', -1} end rcon.print(helpers.table_to_json(o))")
    raw = d.lua(dirs_lua) or []
    # An underground end or splitter already on the route is part of the line (session 36: a belt laid from an
    # underground exit replaced the exit with a plain belt, and the coal line stopped there). Same direction: kept.
    # Another direction: refused, it can't be turned like a belt.
    odd = [(it, r) for it, r in zip(items, raw) if r and r[0] in ("underground-belt", "splitter") and r[1] != it.direction]
    if odd:
        raise A.ActionError(
            f"{len(odd)} tiles on this route hold an underground-belt or splitter facing another way, e.g. "
            + ", ".join(f"({it.pos['x']},{it.pos['y']}) {r[0]}" for it, r in odd[:6])
            + ". Nothing placed. Start or end the belt next to it, or move it first.")
    have = [(-2 if r[0] in ("underground-belt", "splitter") else r[1]) if r else -1 for r in raw]
    # An existing belt facing the wrong way must be rotated: placing the same belt over it
    # (fast replace) keeps its old direction (session 9: corners and starts stayed wrong).
    turn = [it for it, h in zip(items, have) if h is not None and h >= 0 and h != it.direction]
    todo = [it for it, h in zip(items, have) if h is None or h == -1]
    if turn and not turn_existing:
        carry_lua = ("local o={} for _,p in pairs(helpers.json_to_table([==[" + json.dumps([it.pos for it in turn[:8]])
                     + "]==])) do local c={} for _,e in pairs(game.surfaces[1].find_entities_filtered"
                     "{type='transport-belt',position=p,radius=0.3}) do for i=1,2 do "
                     "for _,x in pairs(e.get_transport_line(i).get_contents()) do c[x.name]=(c[x.name] or 0)+x.count end "
                     "end end o[#o+1]=c end rcon.print(helpers.table_to_json(o))")
        try:
            carry = d.lua(carry_lua) or []
        except Exception:
            carry = []
        names = sorted({n for c in carry if isinstance(c, dict) for n in c})
        raise A.ActionError(
            f"{len(turn)} tiles on this route already hold a belt facing another way, e.g. "
            + ", ".join(f"({it.pos['x']},{it.pos['y']})" for it in turn[:6])
            + (f", carrying {', '.join(names)}" if names else "")
            + ". That belt is part of another line: turning it sends that line's items into yours and cuts off where "
              "they went. Nothing placed. fac_trace_belt it first; route around it, cross it with "
              "fac_place_underground, or pass turn_existing=true if the old line is yours to re-route.")
    cleared = None
    if todo:
        # what blocks each tile: trees/rocks/items can be cleared; buildings, ghosts, water can't
        # (session 11: trees don't show in entity reads, and three detours ran into tree patches)
        import templates as TP
        world = [{"name": entity, "x": it.pos["x"], "y": it.pos["y"], "w": 1, "h": 1, "direction": it.direction}
                 for it in todo]
        chk = d.lua(TP.CHECK_LUA.format(items=json.dumps(world))) or {}
        hard = [b for b in chk.get("blocked") or [] if isinstance(b, dict)]
        if chk.get("blocked"):
            raise A.ActionError(
                f"{len(chk['blocked'])} of {len(todo)} belt tiles are blocked by things that can't be cleared: "
                + ", ".join(f"({b['x']},{b['y']}) {b['by']}" for b in hard[:8])
                + ". Nothing placed. Route around them, or cross with fac_place_underground (entrance and exit up to 5 tiles apart).")
        obstacles = chk.get("clear") or []
        if obstacles:
            if not clear:
                raise A.ActionError(f"{len(obstacles)} trees/rocks/items on the route, e.g. "
                                    + ", ".join(f"{o['name']} ({o['x']},{o['y']})" for o in obstacles[:5])
                                    + "; pass clear=true to clear them first")
            if len(obstacles) > TP.MAX_CLEAR:
                raise A.ActionError(f"{len(obstacles)} trees/rocks on the route (more than {TP.MAX_CLEAR}); route elsewhere")
            cleared = TP._clear(d, agent, obstacles)
    bad = [i for i in L.dry_run(d, todo) if i > 0]
    if bad:
        blocked = [todo[i - 1].pos for i in bad[:8]]
        raise A.ActionError(f"{len(bad)} of {len(todo)} belt tiles are still blocked, e.g. {blocked}"
                            + (f" after clearing {cleared['cleared']} trees/rocks (failed: {cleared['failed'][:3]})" if cleared else "")
                            + "; route around them (or use underground belts)")
    if todo:
        B._need(d, agent, {entity: len(todo)})
    for it in todo:          # in route order, so the body walks along the line
        place(d, agent, entity, it.pos, it.direction)
    turned = 0
    for it in turn:
        for _ in range(3):                      # a belt rotates a quarter turn at a time
            rotate(d, agent, entity, it.pos)
            now = d.lua(f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(entity)},"
                        f"position={{{it.pos['x']},{it.pos['y']}}},radius=0.3}}[1] rcon.print(e and e.direction or -1)")
            if now == it.direction:
                turned += 1
                break
    final = [r[1] if r else -1 for r in (d.lua(dirs_lua) or [])]
    wrong = [{"x": it.pos["x"], "y": it.pos["y"], "wants": it.direction, "is": f}
             for it, f in zip(items, final) if f != it.direction]
    out = {"placed": len(todo), "turned": turned, "kept": len(items) - len(todo) - len(turn), "tiles": len(items),
           "start": pts[0], "end": pts[-1], "flow": "from start (first waypoint) to end (last waypoint)",
           "end_direction": items[-1].direction}
    if cleared:
        out["cleared_first"] = cleared
    if wrong:
        out["WRONG_DIRECTION"] = wrong[:6]
    return out


# ------------------------------------------------------------------ splitters
# Left and right are as seen looking the way the splitter faces (the way items flow), as in the game.
SPLITTER_LUA = """
local q=helpers.json_to_table([==[{q}]==]) local s=game.surfaces[1]
local e=s.find_entities_filtered{{position={{q.x,q.y}}, type='splitter', radius=1}}[1]
if not e then rcon.print(helpers.table_to_json({{error='no splitter there'}})) return end
if q.set then
  if q.inp then e.splitter_input_priority=q.inp end
  if q.out then e.splitter_output_priority=q.out end
  if q.filter=='' then e.splitter_filter=nil
  elseif q.filter then
    if not prototypes.item[q.filter] then rcon.print(helpers.table_to_json({{error='unknown item '..q.filter}})) return end
    e.splitter_filter=q.filter end
end
local V={{[0]={{0,-1}},[4]={{1,0}},[8]={{0,1}},[12]={{-1,0}}}}
local f=V[e.direction] local lx,ly=f[2],-f[1]
local sides={{}}
for _,side in pairs({{'left','right'}}) do
  local k=side=='left' and 0.5 or -0.5
  local tx,ty=e.position.x+lx*k, e.position.y+ly*k
  local function at(x,y) local o={{}} for _,n in pairs(s.find_entities_filtered{{position={{x,y}}, radius=0.45}}) do
    if n.type~='resource' and n.type~='character' and n.type~='corpse' and n~=e then o[#o+1]={{name=n.name,type=n.type,d=n.direction}} end end return o end
  local fin,fout=false,false
  for _,i in pairs(e.belt_neighbours.inputs or {{}}) do if math.abs(i.position.x-(tx-f[1]))<0.6 and math.abs(i.position.y-(ty-f[2]))<0.6 then fin=true end end
  for _,o in pairs(e.belt_neighbours.outputs or {{}}) do if math.abs(o.position.x-(tx+f[1]))<0.6 and math.abs(o.position.y-(ty+f[2]))<0.6 then fout=true end end
  sides[side]={{tile={{x=tx,y=ty}}, input_tile={{x=tx-f[1],y=ty-f[2]}}, input_has=at(tx-f[1],ty-f[2]), fed=fin,
    output_tile={{x=tx+f[1],y=ty+f[2]}}, output_has=at(tx+f[1],ty+f[2]), carries_on=fout}}
end
local fl=e.splitter_filter
rcon.print(helpers.table_to_json({{at=e.position, d=e.direction, input_priority=e.splitter_input_priority,
  output_priority=e.splitter_output_priority, filter=fl and fl.name and (type(fl.name)=='string' and fl.name or fl.name.name) or nil, sides=sides}}))
"""
SIDE_WORD = {0: ("west", "east"), 4: ("north", "south"), 8: ("east", "west"), 12: ("south", "north")}


def splitter_info(d: Driver, pos: dict, set_: dict | None = None) -> dict:
    """A splitter's settings and both sides: what feeds each input and where each output goes, with
    the warnings a lead needs (an input fed by nothing, an output that goes nowhere)."""
    q = {"x": pos["x"], "y": pos["y"], **({"set": True, **set_} if set_ else {})}
    r = d.lua(SPLITTER_LUA.format(q=json.dumps(q))) or {}
    if r.get("error"):
        raise A.ActionError(r["error"])
    words = SIDE_WORD.get(r.get("d"), ("left", "right"))
    out = {"at": r["at"], "facing": DIRWORD.get(r.get("d"), r.get("d")),
           "input_priority": r.get("input_priority"), "output_priority": r.get("output_priority"),
           "filter": r.get("filter"),
           "left_is": f"the {words[0]} half", "right_is": f"the {words[1]} half"}
    warn = []
    for side, word in zip(("left", "right"), words):
        sd = (r.get("sides") or {}).get(side) or {}
        it, ot = sd.get("input_tile") or {}, sd.get("output_tile") or {}
        out[side] = {"input_from": it if sd.get("fed") else None, "output_to": ot if sd.get("carries_on") else None}
        if not sd.get("fed"):
            has = [h["name"] for h in sd.get("input_has") or []]
            out[side]["input_from"] = None
            if has:
                warn.append(f"{side} ({word}) input: {', '.join(has)} at ({it.get('x')},{it.get('y')}) doesn't feed in "
                            "(a belt there must face the splitter's way)")
        if not sd.get("carries_on"):
            has = [h["name"] for h in sd.get("output_has") or []]
            warn.append(f"{side} ({word}) output goes nowhere: " + (f"{', '.join(has)} at ({ot.get('x')},{ot.get('y')}) "
                        "doesn't take from it" if has else f"nothing at ({ot.get('x')},{ot.get('y')})")
                        + " — items sent that way stop there and block that half")
    if not out["left"]["input_from"] and not out["right"]["input_from"]:
        warn.append("nothing feeds this splitter")
    if out["filter"] and out["output_priority"] == "none":
        warn.append("a filter needs output_priority left or right (the side filtered items leave by)")
    if warn:
        out["WARNINGS"] = warn
    return out


def set_splitter(d: Driver, agent: str, pos: dict, input_priority: str | None = None,
                 output_priority: str | None = None, filter_: str | None = None) -> dict:
    """Set a splitter's input priority, output priority and filter, like a player in its window: the
    body walks within reach first. A filter sends that item out the output_priority side and
    everything else out the other, so a filter needs output_priority left or right."""
    for name, v in (("input_priority", input_priority), ("output_priority", output_priority)):
        if v is not None and v not in ("left", "right", "none"):
            raise A.ActionError(f"{name} must be left, right or none (as seen looking the way the splitter faces)")
    if filter_ and output_priority in (None, "none"):
        cur = splitter_info(d, pos)
        if output_priority == "none" or cur["output_priority"] == "none":
            raise A.ActionError("a filter needs output_priority left or right: filtered items leave by that side, "
                                f"everything else by the other ({cur['left_is']} is left, {cur['right_is']} is right)")
    B._near(d, agent, pos)
    return splitter_info(d, pos, {"inp": input_priority, "out": output_priority, "filter": filter_})



# ------------------------------------------------------------------ machine outputs
NO_OUTPUT_SIDE = ("A furnace or assembler has no output side: it keeps what it makes until an inserter takes "
                  "it out (the inserter picks up from the machine and drops into the chest or onto the belt). "
                  "Only drills drop their output by themselves.")
UNLOADED_NEXT_LUA = """
local q=helpers.json_to_table([==[{q}]==]) local s=game.surfaces[1] local o={{}}
for _,m in pairs(s.find_entities_filtered{{area={{{{q.x-2.5,q.y-2.5}},{{q.x+2.5,q.y+2.5}}}}, type={{'furnace','assembling-machine'}}}}) do
  local b=m.bounding_box
  if q.x>b.left_top.x-1 and q.x<b.right_bottom.x+1 and q.y>b.left_top.y-1 and q.y<b.right_bottom.y+1 then
    local takes=false
    for _,i in pairs(s.find_entities_filtered{{area={{{{b.left_top.x-1,b.left_top.y-1}},{{b.right_bottom.x+1,b.right_bottom.y+1}}}}, type='inserter'}}) do
      if i.pickup_target==m then takes=true end end
    if not takes then o[#o+1]={{name=m.name,x=m.position.x,y=m.position.y}} end
  end
end rcon.print(helpers.table_to_json(o))
"""


def unloaded_machines_next_to(d: Driver, pos: dict) -> list:
    """Furnaces and assemblers touching pos that no inserter takes from."""
    return d.lua(UNLOADED_NEXT_LUA.format(q=json.dumps({"x": pos["x"], "y": pos["y"]}))) or []


PIPE_REACH = 10          # prototypes.entity['pipe-to-ground'].max_underground_distance

PIPE_STATE_LUA = """
local s=game.surfaces[1] local o={{}}
for _,p in pairs(helpers.json_to_table([==[{tiles}]==])) do
  local e=s.find_entities_filtered{{type={{'pipe','pipe-to-ground','offshore-pump','boiler','storage-tank','pump'}},position={{p.x,p.y}},radius=0.45}}[1]
  local seg=nil
  if e and (e.fluids_count or 0)>0 then local ok,v=pcall(function() return e.get_fluid_segment_id(1) end) if ok then seg=v end end
  o[#o+1]={{name=e and e.name or nil, seg=seg}}
end
rcon.print(helpers.table_to_json(o))
"""


def pipe_route(waypoints: list, reach: int = PIPE_REACH, into_underground: bool = False) -> list:
    """[(entity, {x, y}, direction or None)] for a pipe run through axis-aligned waypoints: plain pipe at the ends
    and corners, the straight stretches between as pipe-to-ground pairs (up to `reach` tiles apart) so bodies and
    belts can cross. A pipe-to-ground's direction is its pipe side: the entrance's faces back along the run, the
    exit's forward. into_underground: the last waypoint is an existing pipe-to-ground whose underground side faces
    the run (a template's water port): the run ends with an entrance within reach of it, nothing on top."""
    pts = [{"x": math.floor(p["x"]) + 0.5, "y": math.floor(p["y"]) + 0.5} for p in waypoints]
    if len(pts) < 2:
        raise A.ActionError("a pipe run needs two waypoints or more")
    out = []

    def step(a, b):
        if a["x"] != b["x"] and a["y"] != b["y"]:
            raise A.ActionError(f"waypoints ({a['x']},{a['y']}) -> ({b['x']},{b['y']}) aren't in one row or column")
        dx, dy = (b["x"] > a["x"]) - (b["x"] < a["x"]), (b["y"] > a["y"]) - (b["y"] < a["y"])
        return dx, dy, int(abs(b["x"] - a["x"]) + abs(b["y"] - a["y"]))

    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        dx, dy, n = step(a, b)
        flow = {(1, 0): 4, (-1, 0): 12, (0, 1): 8, (0, -1): 0}[(dx, dy)]
        last_seg = i == len(pts) - 2
        if i == 0:
            out.append(("pipe", a, None))
        # interior tiles a+1 .. b-1; b is a corner (pipe) or, into_underground, the port itself
        k, end = 1, n - 1
        if last_seg and into_underground:
            end = n - 1
            # the last entrance must be within reach of the port: entrances chain until one is
        while k <= end:
            left = end - k + 1
            if last_seg and into_underground and n - k <= reach:
                out.append(("pipe-to-ground", {"x": a["x"] + dx * k, "y": a["y"] + dy * k}, OPPOSITE[flow]))
                k = end + 1
                break
            if left == 1:
                out.append(("pipe", {"x": a["x"] + dx * k, "y": a["y"] + dy * k}, None))
                k += 1
                continue
            j = min(k + reach, end)
            if last_seg and into_underground:
                j = min(k + reach, end - 1)      # leave room for the final entrance toward the port
            out.append(("pipe-to-ground", {"x": a["x"] + dx * k, "y": a["y"] + dy * k}, OPPOSITE[flow]))
            out.append(("pipe-to-ground", {"x": a["x"] + dx * j, "y": a["y"] + dy * j}, flow))
            k = j + 1
        if not (last_seg and into_underground):
            out.append(("pipe", b, None))
    return out


def place_pipe(d: Driver, agent: str, waypoints: list, into_underground: bool = False) -> dict:
    """Lay a pipe run (pipe_route) from the first waypoint to the last, then check it is one fluid system."""
    route = pipe_route(waypoints, into_underground=into_underground)
    need = {}
    for ent, _, _ in route:
        need[ent] = need.get(ent, 0) + 1
    B._need(d, agent, need)
    tiles = [p for _, p, _ in route]
    occ = d.lua(PIPE_STATE_LUA.format(tiles=json.dumps(tiles))) or []
    taken = [(r.get("name"), t) for r, t in zip(occ, tiles) if r.get("name")]
    if taken:
        raise A.ActionError(f"{len(taken)} tiles on the route already hold fluid entities, e.g. "
                            f"{[(n, t['x'], t['y']) for n, t in taken[:3]]}. Nothing placed. Start or end the run "
                            "next to them instead.")
    for ent, p, dirn in route:
        place(d, agent, ent, p, dirn)
    ends = [tiles[0], tiles[-1]]
    if into_underground:
        last = {"x": math.floor(waypoints[-1]["x"]) + 0.5, "y": math.floor(waypoints[-1]["y"]) + 0.5}
        ends.append(last)
    st = d.lua(PIPE_STATE_LUA.format(tiles=json.dumps(tiles + ends[2:]))) or []
    segs = {r.get("seg") for r in st if r.get("seg") is not None}
    ok = len(segs) == 1 and all(r.get("name") for r in st)
    return {"placed": need, "pieces": len(route), "connected": ok,
            **({} if ok else {"problem": f"the run is {len(segs)} separate fluid systems, not one: a pipe-to-ground "
                                         "pair didn't connect or a piece is missing"}),
            "next": "the run carries fluid end to end" if ok else "pick the run up and lay it again with other waypoints"}
