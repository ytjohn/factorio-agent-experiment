"""Belt / inserter helpers and observation (E12).

Directions are Factorio 2.x 16-way values: north 0, east 4, south 8, west 12.
Transport line 1 is the belt's left lane and line 2 its right lane, relative to
the direction of travel.
"""

import json
import math

import actions as A
from driver import Driver

N, E, S, W = 0, 4, 8, 12
STEP = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
DIR_NAME = {N: "north", E: "east", S: "south", W: "west"}

BELT_STATE_LUA = """
local s=game.surfaces[1] local out={{}}
local function lane(l) local o={{}} for _,it in pairs(l.get_contents()) do o[it.name]=(o[it.name] or 0)+it.count end return o end
for _,p in pairs(helpers.json_to_table([==[{positions}]==])) do
  local e=s.find_entities_filtered{{type={{'transport-belt','underground-belt','splitter'}},position=p,radius=0.4}}[1]
  if e then local n=e.belt_neighbours
    out[#out+1]={{position=e.position, direction=e.direction, left=lane(e.get_transport_line(1)), right=lane(e.get_transport_line(2)),
      inputs=#n.inputs, outputs=#n.outputs}}
  else out[#out+1]={{position=p, missing=true}} end end
rcon.print(helpers.table_to_json(out))
"""

INSERTER_LUA = """
local e=game.surfaces[1].find_entities_filtered{{type='inserter',position={{({x}),({y})}},radius=0.4}}[1]
if not e then rcon.print('{{"missing":true}}') return end
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local f=e.get_fuel_inventory() local fuel={{}} if f then for _,it in pairs(f.get_contents()) do fuel[it.name]=(fuel[it.name] or 0)+it.count end end
local function at(p) local t=e.surface.find_entities_filtered{{position=p,radius=0.3}} local n={{}} for _,x in pairs(t) do if x~=e then n[#n+1]=x.name end end return n end
rcon.print(helpers.table_to_json({{name=e.name, direction=e.direction, pickup=e.pickup_position, drop=e.drop_position,
  pickup_target=e.pickup_target and e.pickup_target.name or nil, drop_target=e.drop_target and e.drop_target.name or nil,
  at_pickup=at(e.pickup_position), at_drop=at(e.drop_position),
  status=e.status and names[e.status], fuel=fuel, held=e.held_stack.valid_for_read and e.held_stack.name or nil,
  energy=e.energy}}))
"""


def belt_state(d: Driver, positions: list[dict]) -> list[dict]:
    return d.lua(BELT_STATE_LUA.format(positions=json.dumps(positions)))


def inserter_state(d: Driver, pos: dict) -> dict:
    return d.lua(INSERTER_LUA.format(x=pos["x"], y=pos["y"]))


def tiles(start: dict, direction: int, n: int) -> list[dict]:
    dx, dy = STEP[direction]
    return [{"x": start["x"] + dx * i, "y": start["y"] + dy * i} for i in range(n)]


def place_run(d: Driver, agent: str, entity: str, start: dict, direction: int, n: int, placed: list) -> list[dict]:
    """Place n entities in a straight line from start, all facing `direction`. Walks along as needed."""
    out = []
    for p in tiles(start, direction, n):
        if A.dist(A.position(d, agent), p) > 7:
            spot = A.free_spot(d, "character", {"x": p["x"], "y": p["y"] + 2}, radius=4) or p
            A.walk(d, agent, spot, timeout_s=60)
        r = A.place(d, agent, entity, p, direction)
        placed.append((entity, r["position"]))
        out.append(r["position"])
    return out


def place_one(d: Driver, agent: str, entity: str, pos: dict, direction: int | None, placed: list) -> dict:
    if A.dist(A.position(d, agent), pos) > 7:
        spot = A.free_spot(d, "character", {"x": pos["x"], "y": pos["y"] + 2}, radius=4) or pos
        A.walk(d, agent, spot, timeout_s=60)
    r = A.place(d, agent, entity, pos, direction)
    placed.append((entity, r["position"]))
    return r["position"]


def fixture(d: Driver, agent: str, items: dict) -> dict:
    """Admin test fixture: give items directly (only for mechanics tests; logged as a fixture)."""
    agent_id = int(agent.split("_")[1])
    r = d.call("admin", "add_items", agent_id, items)
    d.log("fixture", agent=agent, items=items, response=r)
    return r


def cleanup(d: Driver, agent: str, placed: list) -> dict:
    """Pick everything in `placed` back up (newest first), walking as needed."""
    got, failed = {}, []
    for entity, pos in reversed(placed):
        try:
            if A.dist(A.position(d, agent), pos) > 7:
                spot = A.free_spot(d, "character", {"x": pos["x"], "y": pos["y"] + 2}, radius=4) or pos
                A.walk(d, agent, spot, timeout_s=60)
            r = A._ok(d.call(agent, "pickup_entity", entity, pos), f"pickup {entity}")
            for k, v in (r.get("extracted_items") or {}).items():
                got[k] = got.get(k, 0) + v
        except Exception as exc:
            failed.append([entity, pos, str(exc)[:80]])
    placed.clear()
    return {"picked_up": got, "failed": failed}
