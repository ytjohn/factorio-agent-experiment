"""Check a playbook block's input ports against what the template says each carries.

sa-2 session 3: the copper block's coal port carried copper ore (a splitter put both onto one belt), the iron
block's ore ports had nothing (the lead's belts reached its south rows; the block takes ore at the top), and the
copper drills had no power (big poles power only a 4x4 square). The template already lists every port's tile,
the way its belt flows and the items it carries; this compares that with the world.

For each input port: the belt on the port tile, then upstream from it (belt inputs, underground pairs, side-loads
and splitters) up to MAX tiles, every item on that belt network, the joins (a tile with more than one input), and
what drops onto it (drills and their ores, inserters). Lane-agnostic: a smelting port's item may ride either lane;
an item the port doesn't list is wrong.
"""

from __future__ import annotations

import json

MAX = 800
FLOW = {"north": 0, "east": 4, "south": 8, "west": 12}
DIRNAME = {0: "north", 4: "east", 8: "south", 12: "west"}
FLUIDS = {"water", "steam", "crude-oil", "heavy-oil", "light-oil", "petroleum-gas", "lubricant", "sulfuric-acid"}
STEP = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
BACK = {"north": "south", "south": "north", "east": "west", "west": "east"}

PORT_LUA = """
local s=game.surfaces[1]
local q=helpers.json_to_table([==[{q}]==])
local ST={{}} for k,v in pairs(defines.entity_status) do ST[v]=k end
local function items(b) local t={{}} for i=1,b.get_max_transport_line_index() do
  for _,it in pairs(b.get_transport_line(i).get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end end return t end
local function lane(b,i) local t={{}} if i>b.get_max_transport_line_index() then return t end
  for _,it in pairs(b.get_transport_line(i).get_contents()) do t[it.name]=(t[it.name] or 0)+it.count end return t end
local function inputs(e)
  if e.type=='underground-belt' and e.belt_to_ground_type=='output' then
    local n=e.underground_belt_neighbour return n and {{n}} or {{}} end
  return e.belt_neighbours.inputs or {{}} end
local out={{}}
for _,p in pairs(q.ports) do
  local b=s.find_entities_filtered{{position={{p.x,p.y}},type={{'transport-belt','underground-belt','splitter'}},radius=0.3}}[1]
  local r={{name=p.name}}
  if not b then r.missing=true
  else
    r.direction=b.direction r.kind=b.type r.left=lane(b,1) r.right=lane(b,2)
    local seen={{}} local queue={{b}} local head=1 local n=0 local all={{}} local joins={{}} local ends={{}}
    local x0,y0,x1,y1=b.position.x,b.position.y,b.position.x,b.position.y
    while queue[head] and n<q.max do
      local e=queue[head] head=head+1
      if e.valid and not seen[e.unit_number] then
        seen[e.unit_number]=true n=n+1
        for k,v in pairs(items(e)) do all[k]=(all[k] or 0)+v end
        local px,py=e.position.x,e.position.y
        if px<x0 then x0=px end if py<y0 then y0=py end if px>x1 then x1=px end if py>y1 then y1=py end
        local ins=inputs(e)
        if #ins==0 then ends[#ends+1]={{x=px,y=py,d=e.direction,kind=e.type,
          unpaired=e.type=='underground-belt' and e.belt_to_ground_type=='output' or nil}} end
        if #ins>1 then local fr={{}} for _,i in pairs(ins) do fr[#fr+1]={{x=i.position.x,y=i.position.y,items=items(i)}} end
          joins[#joins+1]={{x=px,y=py,kind=e.type,from=fr}} end
        for _,i in pairs(ins) do queue[#queue+1]=i end
      end
    end
    local src={{}}
    for _,m in pairs(s.find_entities_filtered{{area={{{{x0-4,y0-4}},{{x1+4,y1+4}}}},type={{'mining-drill','inserter'}}}}) do
      local t=m.drop_target
      if t and t.unit_number and seen[t.unit_number] then
        local o={{kind=m.type,name=m.name,x=m.position.x,y=m.position.y,status=ST[m.status] or 'other'}}
        if m.type=='mining-drill' then
          local rad=2.49 pcall(function() rad=m.prototype.get_mining_drill_radius() end)
          local res={{}} for _,rr in pairs(s.find_entities_filtered{{area={{{{m.position.x-rad,m.position.y-rad}},{{m.position.x+rad,m.position.y+rad}}}},type='resource'}}) do
            res[rr.name]=true end
          local l={{}} for k,_ in pairs(res) do l[#l+1]=k end o.mines=l
        else o.from=m.pickup_target and m.pickup_target.name or nil end
        src[#src+1]=o
      end
    end
    r.tiles=n r.items=all r.joins=joins r.ends=ends r.sources=src r.capped=n>=q.max
  end
  out[#out+1]=r
end
rcon.print(helpers.table_to_json(out))
"""


def _pos(p: dict) -> str:
    return f"({p['x']},{p['y']})"


def classify(port: dict, r: dict) -> dict:
    """One port's verdict from its upstream walk: fed, empty, unfed, wrong_item, wrong_direction or no_belt."""
    want = set(port["carries"])
    row = {"port": port["name"], "at": {"x": port["x"], "y": port["y"]}, "carries": port["carries"],
           "flow": port["flow"]}
    if r.get("missing"):
        return {**row, "state": "no_belt", "fix": "the template's own belt piece at this tile is missing: "
                f"fac_plan_status names it; build it before feeding the port"}
    if r.get("direction") != FLOW.get(port["flow"]):
        return {**row, "state": "wrong_direction",
                "fix": f"the belt here flows {DIRNAME.get(r.get('direction'), r.get('direction'))}, the block "
                       f"takes it flowing {port['flow']}"}
    items = {k: v for k, v in (r.get("items") or {}).items() if v}
    srcs = r.get("sources") or []
    drills = [s for s in srcs if s["kind"] == "mining-drill"]
    mined = {m for s in drills for m in (s.get("mines") or [])}
    seen = set(items) | mined
    foreign = sorted(seen - want)
    unpowered = [s for s in drills if s["status"] in ("no_power", "low_power")]
    row.update({"belt_tiles_upstream": r.get("tiles"), "items_upstream": items,
                "drills": len(drills), "drills_unpowered": len(unpowered)})
    hints = []
    if unpowered:
        hints.append(f"{len(unpowered)} of {len(drills)} drills feeding it have no power (first at "
                     f"{_pos(unpowered[0])}): a big pole powers only a 4x4 square around itself; put medium "
                     "poles among the drills (fac_place_pole_line pole=medium-electric-pole)")
    if foreign:
        where = []
        for j in r.get("joins") or []:
            for f in j["from"]:
                bad = sorted(set(f.get("items") or {}) - want)
                if bad:
                    where.append(f"{', '.join(bad)} joins at {_pos(j)} ({j['kind']}) from {_pos(f)}")
        for s in drills:
            bad = sorted(set(s.get("mines") or []) - want)
            if bad:
                where.append(f"drill at {_pos(s)} mines {', '.join(bad)}")
        for s in srcs:
            if s["kind"] == "inserter" and s.get("from"):
                where.append(f"inserter at {_pos(s)} drops from a {s['from']}")
        return {**row, "state": "wrong_item", "foreign": foreign, "where": where[:6],
                "fix": f"this port takes only {', '.join(port['carries'])} (either lane). Keep "
                       f"{', '.join(foreign)} off this belt: give each item its own belt to its own port (a "
                       "splitter puts its input on both outputs, it doesn't sort). fac_pickup_area the mixed "
                       "part, then re-route.", **({"also": hints} if hints else {})}
    if items:
        return {**row, "state": "fed", **({"also": hints} if hints else {})}
    end = (r.get("ends") or [None])[0]
    if not srcs and end and end.get("unpaired"):
        dx, dy = STEP[port["flow"]]
        ent = {"x": end["x"] - 5 * dx, "y": end["y"] - 5 * dy}
        return {**row, "state": "unfed", "fix": f"the block's underground exit at {_pos(end)} has no entrance yet: "
                f"fac_place_underground entrance={_pos(ent)} exit={_pos(end)} (it keeps the exit and pairs with it; "
                f"any tile 2-5 {BACK[port['flow']]} works), then end your {'/'.join(port['carries'])} belt on the "
                f"entrance, flowing {port['flow']}"}
    if not srcs:
        fix = (f"nothing feeds it: the belt into this port starts at {_pos(end)} ({end['kind']}); end your "
               f"belt from the {'/'.join(port['carries'])} on that tile, flowing {DIRNAME.get(end['d'], end['d'])}"
               if end else "nothing feeds it")
        return {**row, "state": "unfed", "fix": fix}
    return {**row, "state": "empty", "fix": "connected, but nothing on the belt yet" + (": " + hints[0] if hints else
                                                                                       " (drills just started?)"),
            **({"also": hints[1:]} if len(hints) > 1 else {})}


def check(d, template: str, block: str, ports: list) -> dict:
    """ports: playbook._ports rows (world coordinates). Input ports only."""
    ins = [p for p in ports if p["dir"] == "in" and p.get("carries") and not set(p["carries"]) & FLUIDS]
    if not ins:
        return {"template": template, "block": block, "ports": [], "fed": 0, "of": 0}
    q = {"max": MAX, "ports": [{"name": p["name"], "x": p["x"], "y": p["y"]} for p in ins]}
    res = d.lua(PORT_LUA.format(q=json.dumps(q)))
    if not isinstance(res, list):
        raise RuntimeError(f"port check failed: {res}")
    rows = [classify(p, r) for p, r in zip(ins, res)]
    return {"template": template, "block": block, "ports": rows,
            "fed": sum(1 for r in rows if r["state"] == "fed"), "of": len(rows)}


def short(res: dict) -> dict:
    """A one-line-per-problem summary for fac_playbook status and checkpoints."""
    bad = [f"{r['port']} {r['state']}" + (f" ({', '.join(r['foreign'])})" if r.get("foreign") else "")
           for r in res["ports"] if r["state"] != "fed"]
    unpowered = max([r.get("drills_unpowered") or 0 for r in res["ports"]] or [0])   # ports often share one drill field
    out = {"fed": f"{res['fed']}/{res['of']}"}
    if bad:
        out["problems"] = bad[:8]
    if unpowered:
        out["drills_unpowered"] = unpowered
    if bad or unpowered:
        out["how"] = f"fac_check_ports {res['template']} names the tile and the fix"
    return out
