"""Connection check: find builds that look done but can't work (docs/experiments.md, session 6).

Read-only. Looks at what each inserter picks from and drops into, where each drill drops, which
belt lines get items and whether anything takes them off, whether machines are loaded and
unloaded, and whether electric machines reach a pole. Belts are judged as whole lines (joined
through splitters and undergrounds), not tile by tile.

Severity: broken (can't work as built), warn (works only by hand, or incomplete), info.
"""

import json

from driver import Driver

CONN_LUA = """
local s=game.surfaces[1] local q=helpers.json_to_table([==[{q}]==])
local f={{force='player'}} if q.area then f.area=q.area end
local ents=s.find_entities_filtered(f)
local out, counts = {{}}, {{broken=0, warn=0, info=0}}
local function P(p) return {{x=p.x, y=p.y}} end
local function add(sev, kind, e, extra)
  counts[sev]=counts[sev]+1
  local r={{sev=sev, kind=kind, name=e.name, x=e.position.x, y=e.position.y}}
  if extra then for k,v in pairs(extra) do r[k]=v end end
  out[#out+1]=r
end
local BELT={{['transport-belt']=true, ['underground-belt']=true, splitter=true}}
local MACHINE={{furnace=true, ['assembling-machine']=true, lab=true}}
local loaders, unloaders, beltIn, beltOut, beltDest, beltHeld = {{}}, {{}}, {{}}, {{}}, {{}}, {{}}
local research=game.forces.player.current_research
-- what a destination accepts: a set of item names, or nil for anything (chests, belts, furnaces…)
local function accepts(t)
  if t.type=='lab' then local s={{}}
    if research then for _,i in pairs(research.research_unit_ingredients) do s[i.name]=true end
    else for _,n in pairs(t.prototype.lab_inputs or {{}}) do s[n]=true end end return s end
  if t.type=='assembling-machine' then local s={{}} local r=t.get_recipe()
    if r then for _,i in pairs(r.ingredients) do if i.type=='item' then s[i.name]=true end end end return s end
  return nil
end
local function label(set) local o={{}} for n in pairs(set) do o[#o+1]=n end table.sort(o) return o end
local belts, machines = {{}}, {{}}
local function bump(t, u) if u then t[u]=(t[u] or 0)+1 end end
for _,e in pairs(ents) do
  local t=e.type
  if t=='inserter' then
    local pt, dt = e.pickup_target, e.drop_target
    if not dt then add('broken', 'inserter_drops_nowhere', e, {{at=P(e.drop_position)}})
    elseif BELT[dt.type] then bump(beltIn, dt.unit_number) else bump(loaders, dt.unit_number) end
    if not pt then
      if s.count_entities_filtered{{position=e.pickup_position, radius=0.5, type='item-entity'}}==0 then
        add('broken', 'inserter_picks_from_nothing', e, {{at=P(e.pickup_position)}}) end
    elseif BELT[pt.type] then bump(beltOut, pt.unit_number)
      -- the first tile of a belt (nothing flows into it) never sees the line's items
      if pt.type=='transport-belt' and #pt.belt_neighbours.inputs==0 then
        add('warn', 'inserter_at_belt_start', e, {{at=P(pt.position)}})
      else
        local u=pt.unit_number beltDest[u]=beltDest[u] or {{}} beltDest[u][#beltDest[u]+1]=dt or false
      end
    else bump(unloaders, pt.unit_number) end
    -- what it holds for a belt counts as on that belt (it is about to be)
    if dt and BELT[dt.type] and e.held_stack.valid_for_read then
      local u=dt.unit_number beltHeld[u]=beltHeld[u] or {{}} beltHeld[u][e.held_stack.name]=true end
    -- holding something its target won't take: it is stuck for good
    if dt and e.held_stack.valid_for_read then
      local acc=accepts(dt)
      if acc and not acc[e.held_stack.name] then
        add('broken', 'inserter_stuck_holding', e, {{item=e.held_stack.name, target=dt.name}}) end
    end
  elseif t=='mining-drill' then
    if e.name~='pumpjack' then
      local dt=e.drop_target
      if not dt then add('broken', 'drill_drops_on_ground', e, {{at=P(e.drop_position)}})
      elseif BELT[dt.type] then bump(beltIn, dt.unit_number) else bump(loaders, dt.unit_number) end
    end
  elseif BELT[t] then belts[#belts+1]=e
  elseif MACHINE[t] then machines[#machines+1]=e end
  if t~='electric-pole' and t~='character' and e.name~='entity-ghost' then
    local ok, el = pcall(function() return e.prototype.electric_energy_source_prototype ~= nil end)
    if ok and el and not e.is_connected_to_electric_network() then add('broken', 'no_power_connection', e) end
  end
end
for _,e in pairs(machines) do
  local u=e.unit_number
  if e.type=='assembling-machine' and not e.get_recipe() then add('warn', 'no_recipe', e) end
  if not loaders[u] then add('warn', 'nothing_loads', e) end
  if e.type=='lab' and research then
    local have={{}} for _,it in pairs(e.get_inventory(defines.inventory.lab_input).get_contents()) do have[it.name]=true end
    local miss={{}} local need={{}}
    for _,i in pairs(research.research_unit_ingredients) do need[#need+1]=i.name if not have[i.name] then miss[#miss+1]=i.name end end
    if #miss>0 then add('warn', 'lab_missing_packs', e, {{missing=miss, research=research.name, needs=need}}) end
  end
  if e.type~='lab' and not unloaders[u] then add('warn', 'nothing_unloads', e) end
end
-- belt lines: union belts that connect (neighbours both ways, underground pairs)
local idx, parent = {{}}, {{}}
for i,b in ipairs(belts) do idx[b.unit_number]=i parent[i]=i end
local function find(i) while parent[i]~=i do parent[i]=parent[parent[i]] i=parent[i] end return i end
local function union(a, b) local ra, rb = find(a), find(b) if ra~=rb then parent[ra]=rb end end
local function items(b) local n=0 for i=1,b.get_max_transport_line_index() do n=n+b.get_transport_line(i).get_item_count() end return n end
local ends={{}}
for i,b in ipairs(belts) do
  local nb=b.belt_neighbours
  for _,o in pairs(nb.outputs) do local j=idx[o.unit_number] if j then union(i,j) end end
  for _,o in pairs(nb.inputs) do local j=idx[o.unit_number] if j then union(i,j) end end
  local pair=nil
  if b.type=='underground-belt' then pair=b.underground_belt_neighbour if pair and idx[pair.unit_number] then union(i, idx[pair.unit_number]) end end
  if #nb.outputs==0 and not (b.type=='underground-belt' and b.belt_to_ground_type=='input' and pair) then ends[#ends+1]=i end
end
local comp={{}}
for i,b in ipairs(belts) do
  local r=find(i) local c=comp[r]
  if not c then c={{n=0, feed=0, take=0, items=0, ends={{}}, start=P(b.position)}} comp[r]=c end
  c.n=c.n+1 c.feed=c.feed+(beltIn[b.unit_number] or 0) c.take=c.take+(beltOut[b.unit_number] or 0)
  c.items=c.items+items(b)
  for _,dt in pairs(beltDest[b.unit_number] or {{}}) do
    if c.acc~='any' then
      local acc = dt and accepts(dt) or nil
      if acc==nil then c.acc='any' else c.acc=c.acc or {{}} for n in pairs(acc) do c.acc[n]=true end end
    end
  end
  for n in pairs(beltHeld[b.unit_number] or {{}}) do c.on=c.on or {{}} c.on[n]=true end
  for i=1,b.get_max_transport_line_index() do
    for _,it in pairs(b.get_transport_line(i).get_contents()) do c.on=c.on or {{}} c.on[it.name]=true end
  end
end
for _,i in pairs(ends) do local b=belts[i] local c=comp[find(i)]
  if #c.ends<3 then c.ends[#c.ends+1]={{x=b.position.x, y=b.position.y, items=items(b)}} end end
for r,c in pairs(comp) do
  local e={{name='transport-belt', position=c.ends[1] or c.start}}
  local full=false for _,x in pairs(c.ends) do if x.items>=6 then full=true end end
  local extra={{belts=c.n, items=c.items, feeders=c.feed, takers=c.take, ends=c.ends}}
  if c.items>=3*c.n then full=true end   -- mostly backed up, even if the last tile isn't
  if c.take>0 and type(c.acc)=='table' and c.on then
    local bad={{}} for n in pairs(c.on) do if not c.acc[n] then bad[#bad+1]=n end end
    if #bad>0 then add('broken', 'belt_contaminated', e, {{belts=c.n, items=c.items, bad=bad, wanted=label(c.acc), ends=c.ends}}) end
  end
  if c.feed>0 and c.take==0 then add(full and 'broken' or 'warn', 'belt_nothing_takes_off', e, extra)
  elseif c.take>0 and c.feed==0 and c.items==0 then add('warn', 'belt_nothing_feeds', e, extra)
  elseif c.feed==0 and c.take==0 and c.items==0 then add('info', 'belt_unused', e, extra) end
end
rcon.print(helpers.table_to_json({{counts=counts, problems=out, entities=#ents, belt_lines=(function() local n=0 for _ in pairs(comp) do n=n+1 end return n end)()}}))
"""

RANK = {"broken": 0, "warn": 1, "info": 2}


def _p(p) -> str:
    return f"({p['x']:g},{p['y']:g})"


def describe(pr: dict) -> str:
    k, at = pr["kind"], _p(pr)
    if k == "inserter_drops_nowhere":
        return f"{pr['name']} at {at} drops onto empty ground at {_p(pr['at'])}: turn it (fac_rotate) or put a chest, belt or machine there"
    if k == "inserter_picks_from_nothing":
        return f"{pr['name']} at {at} picks up from nothing at {_p(pr['at'])}: turn it, or put the source there"
    if k == "drill_drops_on_ground":
        return f"{pr['name']} at {at} drops ore on the ground at {_p(pr['at'])}: put a chest, belt or furnace there"
    if k == "no_power_connection":
        return f"{pr['name']} at {at} is not connected to a power pole"
    if k == "no_recipe":
        return f"{pr['name']} at {at} has no recipe (fac_set_recipe)"
    if k == "inserter_stuck_holding":
        return (f"{pr['name']} at {at} is stuck holding {pr['item']}, which the {pr['target']} it feeds won't take: "
                f"take it out of the inserter (fac_extract) and remove {pr['item']} from where it picks up")
    if k == "inserter_at_belt_start":
        return (f"{pr['name']} at {at} picks from the first tile of a belt at {_p(pr['at'])}, where the belt's items never "
                "pass (they flow away from it): it may be turned the wrong way (fac_rotate)")
    if k == "lab_missing_packs":
        return (f"{pr['name']} at {at} is missing {', '.join(pr['missing'])} (research {pr['research']} needs "
                f"{' + '.join(pr['needs'])}): make more of the missing packs; the feed itself may be fine")
    if k == "belt_contaminated":
        return (f"belt line of {pr['belts']} belts carries (or is being loaded with) {', '.join(pr['bad'])}, which nothing taking from it can use "
                f"(they take {', '.join(pr['wanted'][:6]) or 'nothing'}): it will block the belt. Remove it, and find "
                f"what puts it on (an unfiltered inserter from a mixed chest?)")
    if k == "nothing_loads":
        return f"{pr['name']} at {at}: no inserter or drill puts anything in (hand-fed)"
    if k == "nothing_unloads":
        return f"{pr['name']} at {at}: nothing takes its output out"
    ends = ", ".join(f"{_p(e)}{' FULL' if e['items'] >= 6 else ''}" for e in pr.get("ends") or []) or "nowhere (a loop)"
    if k == "belt_nothing_takes_off":
        return (f"belt line of {pr['belts']} belts ({pr['items']} items) is fed by {pr['feeders']} but nothing takes items "
                f"off it; it ends at {ends}. Put an inserter at the end into a chest or machine, or run it on to one")
    if k == "belt_nothing_feeds":
        return f"belt line of {pr['belts']} belts ending at {ends} has {pr['takers']} inserters taking from it but nothing puts items on it"
    if k == "belt_unused":
        return f"belt line of {pr['belts']} belts ending at {ends} carries nothing and nothing uses it"
    return f"{k} {pr.get('name')} at {at}"


def check(d: Driver, near: dict | None = None, radius: float | None = None, area: list | None = None,
          limit: int = 25, min_sev: str = "warn") -> dict:
    q = {}
    if area:
        q["area"] = [[area[0]["x"], area[0]["y"]], [area[1]["x"], area[1]["y"]]]
    elif near:
        r = float(radius or 20)
        q["area"] = [[near["x"] - r, near["y"] - r], [near["x"] + r, near["y"] + r]]
    res = d.lua(CONN_LUA.format(q=json.dumps(q))) or {}
    probs = [p for p in res.get("problems") or [] if RANK[p["sev"]] <= RANK[min_sev]]
    probs.sort(key=lambda p: RANK[p["sev"]])
    return {"counts": res.get("counts"), "checked": res.get("entities"), "belt_lines": res.get("belt_lines"),
            "problems": [{"sev": p["sev"], "kind": p["kind"], "x": p["x"], "y": p["y"], "what": describe(p)}
                         for p in probs[:limit]],
            **({"more": len(probs) - limit} if len(probs) > limit else {})}


def brief(d: Driver, area: list, limit: int = 6) -> dict | str:
    """For job results: 'ok' or the problems in the area just built (broken and warn)."""
    r = check(d, area=area, limit=limit)
    c = r.get("counts") or {}
    if not c.get("broken") and not c.get("warn"):
        return "ok"
    return {"broken": c.get("broken", 0), "warn": c.get("warn", 0), "problems": [p["what"] for p in r["problems"]]}


def job_area(args: dict, body_pos: dict | None, plan_items: list | None = None, pad: float = 6) -> list | None:
    """The area a build job touched: its positions (and the plan's, for build_plan), padded."""
    pts = []
    def take(v):
        if isinstance(v, dict) and isinstance(v.get("x"), (int, float)) and isinstance(v.get("y"), (int, float)):
            pts.append(v)
        elif isinstance(v, list):
            for x in v:
                take(x)
    if isinstance(args.get("x"), (int, float)) and isinstance(args.get("y"), (int, float)):
        pts.append({"x": args["x"], "y": args["y"]})
    for v in args.values():
        take(v)
    for it in plan_items or []:
        take(it.get("pos"))
    if not pts and body_pos:
        pts.append(body_pos)
    if not pts:
        return None
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    return [{"x": min(xs) - pad, "y": min(ys) - pad}, {"x": max(xs) + pad, "y": max(ys) + pad}]
