"""Parameterised layouts (E12 F): entity lists in world coordinates + bill of materials.

Local frame: `v` runs along the flow direction, `u` across it from left to right
(relative to the flow). origin is the world point of local (0, 0), a tile corner.

smelting_column cross-section (u = 0..10), JDPlays-style:
    u0 feed belt | u1 input ins | u2-3 furnace | u4 output ins | u5 OUTPUT belt
    u6 output ins | u7-8 furnace | u9 input ins | u10 feed belt
Head (v < 0, feed belts start at v = -4): per feed belt, coal is sideloaded from the outside and ore from the
inside (two hopper chests -> burner inserters -> one-tile feeders), giving one
coal lane and one ore lane. Tail: output belt end -> collector inserter -> chest.
Inserter direction = the side it picks up from.
"""

import json
from dataclasses import dataclass

from belts import E, N, S, W

FLOW = {N: ((0, -1), (1, 0)), E: ((1, 0), (0, 1)), S: ((0, 1), (-1, 0)), W: ((-1, 0), (0, -1))}
TURN = {N: {"flow": N, "back": S, "left": W, "right": E},
        E: {"flow": E, "back": W, "left": N, "right": S},
        S: {"flow": S, "back": N, "left": E, "right": W},
        W: {"flow": W, "back": E, "left": S, "right": N}}


@dataclass
class Item:
    name: str
    pos: dict
    direction: int | None
    role: str          # e.g. "feed-belt", "input-inserter", "hopper-coal"
    fuel: int = 0      # coal to load after building (burner inserters)
    contents: dict | None = None  # items to load into a chest after building


def _world(origin, flow, u, v):
    (fx, fy), (rx, ry) = FLOW[flow]
    return {"x": origin["x"] + u * rx + v * fx, "y": origin["y"] + u * ry + v * fy}


def smelting_column(origin: dict, n_per_side: int, flow: int = N, ore: str = "iron-ore",
                    output_inserter_coal: int = 10, hopper_ore: int = 0, hopper_coal: int = 0) -> dict:
    t = TURN[flow]
    items: list[Item] = []

    def add(name, u, v, local_dir, role, **kw):
        items.append(Item(name, _world(origin, flow, u, v), None if local_dir is None else t[local_dir], role, **kw))

    length = 2 * n_per_side
    for side, (feed_u, in_u, fur_u, out_u, out_pick) in {
            "left": (0, 1, 3, 4, "left"), "right": (10, 9, 8, 6, "right")}.items():
        outward = side                                   # the side away from the centre
        inward = "right" if side == "left" else "left"
        for i in range(n_per_side):
            v = 2 * i
            add("stone-furnace", fur_u, v + 1, None, f"{side}-furnace")
            add("burner-inserter", in_u + 0.5, v + 0.5, outward, f"{side}-input-inserter", fuel=1)
            add("burner-inserter", out_u + 0.5, v + 0.5, outward,       # picks from its own furnace
                f"{side}-output-inserter", fuel=output_inserter_coal)
        # feed belt from the head (v = -4) to the last furnace; both feeders join mid-belt
        for v in range(-4, length):
            add("transport-belt", feed_u + 0.5, v + 0.5, "flow", f"{side}-feed-belt")
        # head: coal from outside at v=-2, ore from inside at v=-3
        out_sign = -1 if side == "left" else 1
        cu = feed_u + out_sign                               # outside feeder tile
        add("transport-belt", cu + 0.5, -2 + 0.5, inward, f"{side}-coal-feeder")
        add("burner-inserter", cu + out_sign + 0.5, -2 + 0.5, outward, f"{side}-coal-hopper-inserter", fuel=2)
        add("wooden-chest", cu + 2 * out_sign + 0.5, -2 + 0.5, None, f"{side}-coal-hopper",
            contents={"coal": hopper_coal} if hopper_coal else None)
        iu = feed_u - out_sign                               # inside feeder tile
        add("transport-belt", iu + 0.5, -3 + 0.5, outward, f"{side}-ore-feeder")
        add("burner-inserter", iu - out_sign + 0.5, -3 + 0.5, inward, f"{side}-ore-hopper-inserter",
            fuel=output_inserter_coal)  # carries only ore, so it can't refuel itself
        add("wooden-chest", iu - 2 * out_sign + 0.5, -3 + 0.5, None, f"{side}-ore-hopper",
            contents={ore: hopper_ore} if hopper_ore else None)
    # output belt down the middle, collector at the end
    for v in range(0, length):
        add("transport-belt", 5.5, v + 0.5, "flow", "output-belt")
    add("burner-inserter", 5.5, length + 0.5, "back", "collector-inserter", fuel=output_inserter_coal)
    add("wooden-chest", 5.5, length + 1.5, None, "collector-chest")

    bom: dict = {}
    for it in items:
        bom[it.name] = bom.get(it.name, 0) + 1
    coal = sum(it.fuel for it in items) + sum((it.contents or {}).get("coal", 0) for it in items)
    return {"items": items, "bom": bom, "fuel_coal": coal, "footprint": {"across": 11 + 6, "along": length + 6},
            "plate_rate_per_s": round(2 * n_per_side * 0.3125, 3)}


DRY_RUN_LUA = """
local s=game.surfaces[1] local bad={{}}
for i,e in pairs(helpers.json_to_table([==[{items}]==])) do
  if not s.can_place_entity{{name=e.name,position=e.pos,direction=e.direction,force='player',build_check_type=defines.build_check_type.manual_ghost}} then
    bad[#bad+1]=i end
  if s.count_entities_filtered{{area={{{{e.pos.x-0.4,e.pos.y-0.4}},{{e.pos.x+0.4,e.pos.y+0.4}}}},type='resource'}}>0 then bad[#bad+1]=-i end end
rcon.print(helpers.table_to_json(bad))
"""


def dry_run(d, items: list[Item]) -> list:
    """Indices of items that can't be placed (negative index = sits on ore)."""
    payload = [{"name": it.name, "pos": it.pos, "direction": it.direction} for it in items]
    return d.lua(DRY_RUN_LUA.format(items=json.dumps(payload))) or []


# ---------------------------------------------------------------------------
# Belt routes and drill lines (E12 step 2: belt-fed column)

def _dir_between(a: dict, b: dict) -> int:
    if b["x"] > a["x"]:
        return E
    if b["x"] < a["x"]:
        return W
    return S if b["y"] > a["y"] else N


def belt_route(points: list[dict], role: str = "ore-belt") -> list[Item]:
    """Axis-aligned belt through tile-centre waypoints. Each tile faces toward the next tile;
    the last tile keeps the final segment's direction."""
    tiles: list[dict] = []
    for a, b in zip(points, points[1:]):
        d = _dir_between(a, b)
        dx, dy = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}[d]
        n = int(abs(b["x"] - a["x"]) + abs(b["y"] - a["y"]))
        for i in range(n):
            tiles.append(({"x": a["x"] + dx * i, "y": a["y"] + dy * i}, d))
    last_dir = tiles[-1][1] if tiles else N
    tiles.append((points[-1], last_dir))
    return [Item("transport-belt", p, d, role) for p, d in tiles]


DRILL_LINE_LUA = """
local s=game.surfaces[1] local out={{}}
for _,c in pairs(helpers.json_to_table([==[{cands}]==])) do
  local ok=s.can_place_entity{{name='burner-mining-drill',position=c.pos,direction=c.dir,force='player',build_check_type=defines.build_check_type.manual_ghost}}
  local n=s.count_entities_filtered{{name={ore},area={{{{c.pos.x-1,c.pos.y-1}},{{c.pos.x+1,c.pos.y+1}}}}}}
  out[#out+1]={{ok=ok,n=n}} end
rcon.print(helpers.table_to_json(out))
"""


def drills_along(d, belt: list[Item], ore: str, max_drills: int, fuel: int = 10) -> list[Item]:
    """Burner drills on both sides of straight belt runs, facing the belt, wherever they can be
    placed with >= 3 ore tiles under them (2-tile pitch, alternating sides)."""
    cands = []
    for i, it in enumerate(belt):
        if it.direction in (N, S) and i % 2 == 0:
            for side, face in ((-1.5, E), (1.5, W)):
                cands.append({"pos": {"x": it.pos["x"] + side, "y": it.pos["y"] + 0.5}, "dir": face})
        elif it.direction in (E, W) and i % 2 == 0:
            for side, face in ((-1.5, S), (1.5, N)):
                cands.append({"pos": {"x": it.pos["x"] + 0.5, "y": it.pos["y"] + side}, "dir": face})
    res = d.lua(DRILL_LINE_LUA.format(cands=json.dumps(cands), ore=json.dumps(ore))) or []
    out, taken = [], []
    for c, r in zip(cands, res):
        if not (r["ok"] and r["n"] >= 3):
            continue
        if any(abs(c["pos"]["x"] - t["x"]) < 2 and abs(c["pos"]["y"] - t["y"]) < 2 for t in taken):
            continue
        taken.append(c["pos"])
        out.append(Item("burner-mining-drill", c["pos"], c["dir"], "ore-drill", fuel=fuel))
        if len(out) >= max_drills:
            break
    return out
