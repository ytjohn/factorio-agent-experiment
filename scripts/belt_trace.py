"""Trace a belt line from any tile: where it goes, where the items are, and why it stops.

Session 11: the coal belt to the boilers was laid but delivered nothing; lead-b looked for the
break by scooping items off belts (about 30 probes) and never found it: one missing tile at
(44.5,-58.5). This follows the line tile by tile instead (belt_neighbours, underground pairs,
side-loads onto other lines) and reports, in a few lines:
  - the route as straight runs (from, to, direction, tiles, items on them)
  - the item front: the last tile that has items on it, and what is past it
  - the end: what is on the tile the last belt points at (nothing, a belt facing another way,
    a machine), and whether anything takes items off there
  - upstream: where the items come from (an inserter, drill or loader dropping onto the line)
"""

import json

from driver import Driver

DIRNAME = {0: "north", 4: "east", 8: "south", 12: "west"}

TRACE_LUA = """
local s=game.surfaces[1]
local q=helpers.json_to_table([==[{q}]==])
local BELT={{['transport-belt']=1,['underground-belt']=1,splitter=1}}
local function belt_at(x,y) return s.find_entities_filtered{{position={{x,y}}, type={{'transport-belt','underground-belt','splitter'}}, radius=0.3}}[1] end
local function items(b) local t={{}} for i=1,b.get_max_transport_line_index() do
  for _,it in pairs(b.get_transport_line(i).get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end end return t end
local function full(b) local n=0 for i=1,b.get_max_transport_line_index() do n=n+#b.get_transport_line(i) end return n end
local function row(b, how) return {{x=b.position.x, y=b.position.y, d=b.direction, k=b.type=='transport-belt' and b.belt_shape or b.type,
  items=items(b), n=full(b), how=how, ug=b.type=='underground-belt' and b.belt_to_ground_type or nil,
  unpaired=b.type=='underground-belt' and b.underground_belt_neighbour==nil or nil,
  sp=b.type=='splitter' and {{inp=b.splitter_input_priority, out=b.splitter_output_priority,
    filter=b.splitter_filter and b.splitter_filter.name and (type(b.splitter_filter.name)=='string' and b.splitter_filter.name or b.splitter_filter.name.name) or nil}} or nil}} end
local start=belt_at(q.x,q.y)
if not start then
  local near=belt_at(q.x,q.y) or s.find_entities_filtered{{position={{q.x,q.y}}, type={{'transport-belt','underground-belt','splitter'}}, radius=2}}[1]
  rcon.print(helpers.table_to_json({{error='no belt at that tile', nearest=near and {{x=near.position.x,y=near.position.y}} or nil}})) return
end
-- downstream
local down={{}} local seen={{}} local b=start local how='start' local branches={{}}
while b and b.valid and #down<q.max and not seen[b.unit_number] do
  seen[b.unit_number]=true down[#down+1]=row(b, how) how='belt'
  local outs=b.belt_neighbours.outputs or {{}}
  local nx=nil
  if b.type=='underground-belt' and b.belt_to_ground_type=='input' and b.underground_belt_neighbour then nx=b.underground_belt_neighbour how='underground'
  elseif #outs>0 then
    nx=outs[1]
    if #outs>1 then local o={{}} for _,e in pairs(outs) do o[#o+1]={{x=e.position.x,y=e.position.y}} end
      branches[#branches+1]={{x=b.position.x,y=b.position.y,outputs=#outs,outs=o}} end
    -- straight on, or a side-load onto another line?
    if nx.type=='transport-belt' and b.type=='transport-belt' and nx.direction~=b.direction then
      local ins=nx.belt_neighbours.inputs or {{}}
      if #ins>1 or nx.belt_shape=='straight' then how='side-load' end
    end
  end
  b=nx
end
if b and b.valid and seen[b.unit_number] then down[#down+1]={{loop=true, x=b.position.x, y=b.position.y}} end
-- what the last belt points at
local last=down[#down]
local endinfo={{}}
if last and not last.loop then
  local dx,dy=0,0 if last.d==0 then dy=-1 elseif last.d==4 then dx=1 elseif last.d==8 then dy=1 else dx=-1 end
  local tx,ty=last.x+dx,last.y+dy
  endinfo.next_tile={{x=tx,y=ty}}
  local there={{}}
  for _,e in pairs(s.find_entities_filtered{{position={{tx,ty}}, radius=0.45}}) do
    if e.type~='resource' and e.type~='character' and e.type~='corpse' then
      there[#there+1]={{name=e.name, type=e.type, d=e.direction}} end end
  endinfo.next_has=there
  -- a belt next to the gap pointing into it, or one tile off the line
  local near={{}}
  for _,e in pairs(s.find_entities_filtered{{area={{{{tx-1.5,ty-1.5}},{{tx+1.5,ty+1.5}}}}, type={{'transport-belt','underground-belt','splitter'}}}}) do
    if not seen[e.unit_number] then near[#near+1]={{x=e.position.x,y=e.position.y,d=e.direction}} end end
  endinfo.belts_near_gap=near
  local takers={{}}
  for _,i in pairs(s.find_entities_filtered{{area={{{{last.x-1.5,last.y-1.5}},{{last.x+1.5,last.y+1.5}}}}, type='inserter'}}) do
    local p=i.pickup_target if p and p.valid and p.position.x==last.x and p.position.y==last.y then takers[#takers+1]={{x=i.position.x,y=i.position.y}} end end
  endinfo.takers_at_end=takers
end
-- takers and feeders along the line
local on={{}} for _,r in pairs(down) do if r.x then on[r.x..','..r.y]=true end end
local tk,fd={{}},{{}}
local x0,y0,x1,y1=1e9,1e9,-1e9,-1e9
for _,r in pairs(down) do if r.x then x0=math.min(x0,r.x) y0=math.min(y0,r.y) x1=math.max(x1,r.x) y1=math.max(y1,r.y) end end
for _,i in pairs(s.find_entities_filtered{{area={{{{x0-2,y0-2}},{{x1+2,y1+2}}}}, type='inserter'}}) do
  local p=i.pickup_target local t=i.drop_target
  if p and p.valid and BELT[p.type] and on[p.position.x..','..p.position.y] then tk[#tk+1]={{x=i.position.x,y=i.position.y,into=t and t.valid and t.name or nil}} end
  if t and t.valid and BELT[t.type] and on[t.position.x..','..t.position.y] then fd[#fd+1]={{x=i.position.x,y=i.position.y,from=p and p.valid and p.name or nil}} end
end
for _,d in pairs(s.find_entities_filtered{{area={{{{x0-2,y0-2}},{{x1+2,y1+2}}}}, type='mining-drill'}}) do
  local t=d.drop_target if t and t.valid and BELT[t.type] and on[t.position.x..','..t.position.y] then fd[#fd+1]={{x=d.position.x,y=d.position.y,from=d.name}} end end
-- upstream: follow the input that continues the line, to its first tile
local up=0 local ub=start local useen={{}}
while ub and ub.valid and up<q.max and not useen[ub.unit_number] do
  useen[ub.unit_number]=true
  local ins=ub.belt_neighbours.inputs or {{}}
  local pick=nil
  for _,i in pairs(ins) do if i.direction==ub.direction then pick=i end end
  pick=pick or ins[1]
  if not pick and ub.type=='underground-belt' and ub.belt_to_ground_type=='output' then pick=ub.underground_belt_neighbour end
  if not pick then break end
  up=up+1 ub=pick
end
rcon.print(helpers.table_to_json({{down=down, endinfo=endinfo, takers=tk, feeders=fd, branches=branches,
  upstream_tiles=up, upstream_first=ub and ub.valid and {{x=ub.position.x,y=ub.position.y,d=ub.direction}} or nil}}))
"""


def _items(d: dict) -> str:
    return ", ".join(f"{n} {k}" for k, n in sorted(d.items(), key=lambda kv: -kv[1])) if d else "empty"


def trace(d: Driver, pos: dict, max_tiles: int = 400, _depth: int = 0) -> dict:
    q = {"x": pos["x"], "y": pos["y"], "max": int(max_tiles)}
    r = d.lua(TRACE_LUA.format(q=json.dumps(q))) or {}
    if r.get("error"):
        return r
    tiles = [t for t in r.get("down") or [] if "loop" not in t]
    loop = next((t for t in r.get("down") or [] if t.get("loop")), None)
    # straight runs
    runs: list = []
    for t in tiles:
        items = t.get("items") or {}
        if runs and runs[-1]["direction"] == DIRNAME.get(t["d"]) and t["how"] == "belt":
            ru = runs[-1]
            ru["to"], ru["tiles"] = {"x": t["x"], "y": t["y"]}, ru["tiles"] + 1
            for k, v in items.items():
                ru["_items"][k] = ru["_items"].get(k, 0) + v
        else:
            runs.append({"from": {"x": t["x"], "y": t["y"]}, "to": {"x": t["x"], "y": t["y"]},
                         "direction": DIRNAME.get(t["d"], t["d"]), "tiles": 1, "_items": dict(items),
                         **({"joined_by": t["how"]} if t["how"] in ("side-load", "underground") else {})})
    for ru in runs:
        ru["items"] = _items(ru.pop("_items"))
    with_items = [i for i, t in enumerate(tiles) if t.get("items")]
    out: dict = {"tiles": len(tiles), "upstream_tiles": r.get("upstream_tiles", 0),
                 "source": r.get("upstream_first"), "runs": runs[:30]}
    if len(runs) > 30:
        out["runs_more"] = len(runs) - 30
    if with_items:
        fi = with_items[-1]
        ft = tiles[fi]
        out["item_front"] = {"x": ft["x"], "y": ft["y"], "tile": fi + 1, "of": len(tiles),
                             "note": "the last tile with items on it" + (
                                 "; the line is full to its end" if fi == len(tiles) - 1 and ft.get("n", 0) >= 7 else "")}
    else:
        out["item_front"] = None
    e = r.get("endinfo") or {}
    last = tiles[-1] if tiles else None
    problems: list = []
    if last and last.get("ug") == "input" and last.get("unpaired"):
        problems.append(f"the line goes into an underground entrance at ({last['x']},{last['y']}) that has no exit: "
                        f"an exit placed facing the flow is a second entrance. Pick both up and use fac_place_underground.")
    ug_dead = bool(last and last.get("ug") == "input" and last.get("unpaired"))
    if loop:
        problems.append(f"the line loops back on itself at ({loop['x']},{loop['y']}): items circle forever")
    elif last and not ug_dead:
        nt = e.get("next_tile") or {}
        has = e.get("next_has") or []
        takers = e.get("takers_at_end") or []
        endd = {"x": last["x"], "y": last["y"], "direction": DIRNAME.get(last["d"]), "items_on_end_tile": last.get("n", 0),
                "points_at": nt, "there": [h["name"] for h in has] or "nothing", "takers_at_end": len(takers)}
        out["end"] = endd
        if not has and not takers:
            near = e.get("belts_near_gap") or []
            msg = f"the line ends at ({last['x']},{last['y']}) pointing {DIRNAME.get(last['d'])} at an empty tile ({nt.get('x')},{nt.get('y')})"
            if near:
                msg += "; belts next to that tile that aren't part of this line: " + ", ".join(
                    f"({b['x']},{b['y']}) facing {DIRNAME.get(b['d'])}" for b in near[:4]) + \
                    " (a missing tile, or one placed one tile off?)"
            problems.append(msg)
        elif has and not takers and has[0]["type"] in ("transport-belt", "underground-belt", "splitter"):
            problems.append(f"the line ends against a belt at ({nt.get('x')},{nt.get('y')}) facing "
                            f"{DIRNAME.get(has[0]['d'])}, which doesn't take from it (head-on or facing away)")
        if last.get("n", 0) >= 7 and not takers and has and has[0]["type"] not in ("transport-belt",):
            problems.append("the end tile is full and nothing takes items off there")
    splits = []
    for b in r.get("branches") or []:
        sp = next((t.get("sp") for t in tiles if t["x"] == b["x"] and t["y"] == b["y"]), None) or {}
        outs = b.get("outs") or []
        row = {"at": {"x": b["x"], "y": b["y"]}, "input_priority": sp.get("inp"), "output_priority": sp.get("out"),
               "filter": sp.get("filter"), "followed": outs[0] if outs else None}
        if len(outs) > 1 and _depth == 0:          # the other output, traced once (not its own splits)
            o = trace(d, outs[1], max_tiles=max(50, max_tiles // 2), _depth=1)
            if o.get("error"):
                row["other_output"] = {"from": outs[1], "error": o["error"]}
            else:
                row["other_output"] = {"from": outs[1], "tiles": o.get("tiles"), "end": o.get("end"),
                                       "items": ", ".join(ru["items"] for ru in (o.get("runs") or [])[:3]),
                                       "problems": [p for p in o.get("problems") or [] if not p.startswith("nothing drops")][:3]}
        splits.append(row)
    if splits:
        out["splitters"] = splits[:6]
    if with_items and last and with_items[-1] < len(tiles) - 1:
        ft = tiles[with_items[-1]]
        out["note"] = (f"items reach tile {with_items[-1] + 1} of {len(tiles)} at ({ft['x']},{ft['y']}); past it the "
                       f"belt is empty. On a belt that's still filling, the front moves; if it stays put across two "
                       f"traces, look at the tile after it.")
    out["takers"] = (r.get("takers") or [])[:12]
    out["feeders"] = (r.get("feeders") or [])[:12]
    if not out["feeders"]:
        problems.append("nothing drops items onto this line (no inserter, drill or loader feeds it) upstream of the end")
    out["problems"] = problems
    return out
