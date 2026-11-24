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
        r = A.place(d, agent, entity, pos, _dir(direction))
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
        r = A.place(d, agent, entity, pos, _dir(direction))
    return {"placed": entity, "at": r["position"], "inventory_left": A.inventory(d, agent).get(entity, 0)}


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
    B._need(d, agent, {entity: 2})
    place(d, agent, entity, a, flow)
    place(d, agent, entity, b, OPPOSITE[flow])
    st = d.lua("local o={} for _,p in pairs(helpers.json_to_table([==[" + json.dumps([a, b]) + "]==])) do "
               f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(entity)},position={{p.x,p.y}},radius=0.3}}[1] "
               "o[#o+1]=e and {t=e.belt_to_ground_type, d=e.direction, paired=e.underground_belt_neighbour~=nil} or {} end "
               "rcon.print(helpers.table_to_json(o))") or [{}, {}]
    ok = (st[0].get("t") == "input" and st[1].get("t") == "output" and st[0].get("paired")
          and st[0].get("d") == flow and st[1].get("d") == flow)
    out = {"entrance": a, "exit": b, "flow": DIRWORD.get(flow), "paired": bool(ok)}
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


def place_pole_line(d: Driver, agent: str, start: dict, end: dict, pole: str = "small-electric-pole",
                    spacing: float = 7.0) -> dict:
    """Small electric poles from start to end, at most `spacing` apart (wire reach 7.5), each on a
    free tile centre near the straight line. Placed in order so every pole connects to the last."""
    dist = math.hypot(end["x"] - start["x"], end["y"] - start["y"])
    n = max(1, math.ceil(dist / spacing))
    B._need(d, agent, {pole: 1})   # reused poles need none; each placement checks its own
    placed, prev = [], None
    for i in range(n + 1):
        f = i / n
        ideal = {"x": start["x"] + (end["x"] - start["x"]) * f, "y": start["y"] + (end["y"] - start["y"]) * f}
        # Tile-centred candidates checked with can_place_entity (find_spots). Snapping a
        # find_non_colliding_position result to a tile centre could land on a drill (E14).
        # A pole already near this point (e.g. from an earlier, interrupted run) is reused.
        existing = d.lua(f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(pole)},force='player',"
                         f"position={{({ideal['x']}),({ideal['y']})}},radius=2}}[1] "
                         f"rcon.print(helpers.table_to_json(e and {{x=e.position.x,y=e.position.y}} or {{}}))")
        if existing and (prev is None or math.hypot(existing["x"] - prev["x"], existing["y"] - prev["y"]) <= 7.4):
            placed.append({**existing, "reused": True})
            prev = existing
            continue
        spot = None
        for c in find_spots(d, pole, ideal, count=8, radius=2).get("spots") or []:
            if prev is None or math.hypot(c["x"] - prev["x"], c["y"] - prev["y"]) <= 7.4:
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
        f"local e=game.surfaces[1].find_entities_filtered{{name={json.dumps(entity)},position=it.pos,radius=0.3}}[1] "
        "o[#o+1]=e and e.direction or -1 end rcon.print(helpers.table_to_json(o))")
    have = d.lua(dirs_lua) or []
    # An existing belt facing the wrong way must be rotated: placing the same belt over it
    # (fast replace) keeps its old direction (session 9: corners and starts stayed wrong).
    turn = [it for it, h in zip(items, have) if h is not None and h >= 0 and h != it.direction]
    todo = [it for it, h in zip(items, have) if h is None or h < 0]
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
    final = d.lua(dirs_lua) or []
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
