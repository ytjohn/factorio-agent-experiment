"""Blocking action primitives over the mod's async remote calls (E11).

Each function issues a call, polls last_results (mod >= 0.1.5) until the
matching action_id completes, and returns a small dict. Raises ActionError
on refusals and failures so a caller (script or behavior) can report them.
"""

import json
import math
import re
import time

from driver import Driver
from explore_leg import walk

REACH = 2.7        # character resource reach (prototype reach_resource_distance)
BUILD_DIST = 10.0  # character build distance


class ActionError(Exception):
    pass


def _ok(resp: dict, what: str):
    if not resp.get("ok"):
        raise ActionError(f"{what}: {resp.get('result')}")
    r = resp["result"]
    if isinstance(r, dict) and (r.get("error") or r.get("success") is False):
        raise ActionError(f"{what}: {r.get('error') or r}")
    return r


def _wait_result(d: Driver, agent: str, category: str, action_id: str, timeout_s: float) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        time.sleep(0.25)
        s = d.call(agent, "inspect", True, log=False)["result"]
        last = (s.get("last_results") or {}).get(category) or {}
        if last.get("action_id") == action_id and last.get("status") in ("completed", "failed", "cancelled"):
            return last
    raise ActionError(f"{category} {action_id} timed out after {timeout_s}s")


def position(d: Driver, agent: str) -> dict:
    return d.call(agent, "get_position", log=False)["result"]


def inventory(d: Driver, agent: str) -> dict:
    """Agent main inventory as {item: count} (all qualities summed)."""
    raw = d.call(agent, "get_inventory_items", log=False)["result"] or []
    if isinstance(raw, dict):
        return raw
    out: dict = {}
    for it in raw:
        out[it["name"]] = out.get(it["name"], 0) + it["count"]
    return out


def nearest_resource(d: Driver, agent: str, resource: str, near: dict | None = None, radius: float = 64) -> dict | None:
    """Nearest resource entity of that name to `near` (default: the agent)."""
    p = near or position(d, agent)
    return d.lua(
        f"local s=game.surfaces[1] local best,bd=nil,1e9 "
        f"for _,e in pairs(s.find_entities_filtered{{name={json.dumps(resource)},position={{x={p['x']},y={p['y']}}},radius={radius}}}) do "
        f"local dd=(e.position.x-({p['x']}))^2+(e.position.y-({p['y']}))^2 if dd<bd then bd=dd best=e end end "
        f"rcon.print(helpers.table_to_json(best and {{x=best.position.x,y=best.position.y,amount=best.amount}} or {{}}))"
    ) or None


def reach_resource(d: Driver, agent: str, resource: str, target: dict, tries: int = 3) -> dict:
    """Walk until within mining reach (< 2.4 tiles) of a resource tile, re-targeting the nearest tile
    each try (walk's 'close enough' tolerance is larger than mining reach)."""
    res = {}
    for _ in range(tries):
        res = walk(d, agent, {"x": target["x"], "y": target["y"]}, timeout_s=180)
        here = position(d, agent)
        near = nearest_resource(d, agent, resource, here, radius=4)
        if near and dist(here, near) < 2.4:
            return {"resource_at": near, "agent_at": here, "walk_ticks": res.get("ticks")}
        target = near or target
    raise ActionError(f"could not get within mining reach of {resource} near {target}: {res}")


def goto_resource(d: Driver, agent: str, resource: str, near: dict, radius: float = 64) -> dict:
    """Walk onto the resource nearest `near` (e.g. a patch center) until within reach."""
    target = nearest_resource(d, agent, resource, near, radius)
    if not target:
        raise ActionError(f"no {resource} within {radius} of {near}")
    return reach_resource(d, agent, resource, target)


def mine(d: Driver, agent: str, resource: str, count: int) -> dict:
    """Mine within reach until `count` mining operations' worth of products arrive.

    For ores the product is the ore itself (count = items). For trees/rocks the
    count is entities mined and products (wood, stone) are reported as-is.
    Re-targets when a tile or tree is exhausted."""
    done, ticks, products = 0, 0, {}
    entity_mode = resource in ("tree", "rock")
    while done < count:
        want = 1 if entity_mode else count - done
        r = _ok(d.call(agent, "mine_resource", resource, want), f"mine {resource}")
        last = _wait_result(d, agent, "mining", r["action_id"], timeout_s=want * 4 + 30)
        ticks += last.get("actual_ticks") or 0
        got = last.get("actual_products") or {}
        if not got:
            raise ActionError(f"mining {resource} made no progress ({last})")
        for k, v in got.items():
            products[k] = products.get(k, 0) + v
        done += 1 if entity_mode else got.get(resource, sum(got.values()))
    return {"mined": done, "products": products, "ticks": ticks}


def craft(d: Driver, agent: str, recipe: str, count: int) -> dict:
    r = _ok(d.call(agent, "craft_enqueue", recipe, count), f"craft {recipe}")
    last = _wait_result(d, agent, "crafting", r["action_id"], timeout_s=count * 10 + 30)
    if last.get("status") != "completed":
        raise ActionError(f"craft {recipe}: {last}")
    return {"crafted": last.get("count_crafted"), "products": last.get("products"),
            "ticks": last.get("actual_ticks")}


def free_spot(d: Driver, entity: str, near: dict, radius: float = 8) -> dict | None:
    return d.lua(
        f"local p=game.surfaces[1].find_non_colliding_position({json.dumps(entity)},{{x={near['x']},y={near['y']}}},{radius},1) "
        f"rcon.print(helpers.table_to_json(p or {{}}))"
    ) or None


def place(d: Driver, agent: str, entity: str, pos: dict, direction: int | None = None,
          exact: bool | str = True) -> dict:
    """Place from inventory. With exact=True, a placement the engine/mod moved elsewhere is an error.
    exact="snap": a move of up to half a tile on each axis (the entity's grid) is fine and reported as snapped_from
    (sa-2 s4: splitters asked at a half tile landed beside it and were reported failed, then placed again)."""
    args = [entity, pos] + ([direction] if direction is not None else [])
    r = _ok(d.call(agent, "place_entity", *args), f"place {entity}")
    got = r.get("position") or pos
    moved = dist(got, pos) > 0.01
    if moved and exact == "snap" and abs(got["x"] - pos["x"]) <= 0.51 and abs(got["y"] - pos["y"]) <= 0.51:
        return {"position": got, "raw": r, "snapped_from": {"x": pos["x"], "y": pos["y"]}}
    if exact and moved:
        raise ActionError(f"{entity} placed at {got}, not requested {pos}: it stands there now (pick it up there "
                          "if that spot is wrong)")
    return {"position": got, "raw": r}


CLEAR_AND_PLACE_LUA = """
local p=helpers.json_to_table([==[{pos}]==])
for _,it in pairs(game.surfaces[1].find_entities_filtered{{name='item-on-ground',position=helpers.json_to_table([==[{drop}]==]),radius=0.7}}) do
  remote.call({agent},'pickup_entity','item-on-ground',it.position) end
local ok,r=pcall(remote.call,{agent},'place_entity',{entity},p)
rcon.print(helpers.table_to_json({{tick=game.tick, ok=ok, result=ok and r or tostring(r)}}))
"""


def clear_and_place(d: Driver, agent: str, entity: str, pos: dict, drop: dict) -> dict:
    """Pick up items lying at `drop` and place `entity` at `pos` in the same game tick
    (a working drill refills its drop point within a second)."""
    resp = d.lua(CLEAR_AND_PLACE_LUA.format(pos=json.dumps(pos), drop=json.dumps(drop),
                                            agent=json.dumps(agent), entity=json.dumps(entity)))
    r = _ok(resp, f"clear and place {entity}")
    got = r.get("position") or pos
    if dist(got, pos) > 0.01:
        raise ActionError(f"{entity} placed at {got}, not requested {pos}")
    return {"position": got, "raw": r}


PARTIAL = re.compile(r"only (\d+) of (\d+) items inserted")


def put(d: Driver, agent: str, entity: str, pos: dict, inv: str, item: str, count: int) -> dict:
    """Put items into an entity. If only some fit, the mod raises 'Partial transfer failed - only N of M
    items inserted' but keeps the N that went in (it hands back only the rest): that is a partial
    success, returned as {inserted, asked, partial} (session 18: 500 ore into a stone furnace that takes 50
    counted as a failed job, ~90 times)."""
    try:
        r = _ok(d.call(agent, "put_inventory_item", entity, pos, inv, item, count), f"put {item} into {entity}.{inv}")
    except ActionError as exc:
        m = PARTIAL.search(str(exc))
        if not m:
            raise
        return {"inserted": int(m.group(1)), "asked": int(m.group(2)), "partial": True}
    return {"inserted": count, "asked": count, "raw": r} if not isinstance(r, dict) else {"inserted": count, "asked": count, **r}


def partial_hint(r: dict, entity: str) -> str:
    s = f"only {r['inserted']} of {r['asked']} fit; the rest stays with the body."
    if "chest" in entity:
        return s + " The chest is full."
    return s + (f" A {entity} holds only a little: for a steady supply put a chest + inserter in front of it (stock the "
                "chest once, the inserter feeds it) or bring a belt, rather than coming back to top it up by hand.")


def take(d: Driver, agent: str, entity: str, pos: dict, inv: str, item: str, count: int) -> dict:
    return _ok(d.call(agent, "take_inventory_item", entity, pos, inv, item, count), f"take {item} from {entity}.{inv}")


ENTITY_STATE_LUA = """
local e=game.surfaces[1].find_entity({name},{{x={x},y={y}}})
if not e then rcon.print('{{"missing":true}}') return end
local function try(f) local ok,v=pcall(f) if ok then return v end end
local function inv(i) return try(function() local v=e.get_inventory(i) if not v then return nil end
  local o={{}} for _,it in pairs(v.get_contents()) do o[it.name]=(o[it.name] or 0)+it.count end return o end) end
local st=nil for k,v in pairs(defines.entity_status) do if v==e.status then st=k end end
local out={{name=e.name, type=e.type, status=st, position=e.position, fuel=inv(defines.inventory.fuel)}}
if e.type=='furnace' or e.type=='assembling-machine' then
  out.input=inv(defines.inventory.crafter_input) out.output=inv(defines.inventory.crafter_output)
  out.products_finished=try(function() return e.products_finished end) end
if e.type=='mining-drill' then
  out.mining_target=try(function() return e.mining_target and e.mining_target.name end)
  out.drop_target=try(function() return e.drop_target and e.drop_target.name end)
  out.drop_position=try(function() return e.drop_position end)
  out.resources_under=try(function() local n=0 for _,r in pairs(e.surface.find_entities_filtered{{type='resource',area=e.mining_area}}) do n=n+1 end return n end)
  out.items_on_ground_at_drop=try(function() local n={{}} for _,it in pairs(e.surface.find_entities_filtered{{name='item-on-ground',position=e.drop_position,radius=0.7}}) do n[it.stack.name]=(n[it.stack.name] or 0)+it.stack.count end return n end) end
if e.type=='container' then out.chest=inv(defines.inventory.chest) end
rcon.print(helpers.table_to_json(out))
"""


def entity_state(d: Driver, entity: str, pos: dict) -> dict:
    """Status and inventories of the entity at pos (furnace, drill, chest)."""
    return d.lua(ENTITY_STATE_LUA.format(name=json.dumps(entity), x=pos["x"], y=pos["y"]))


def dist(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])
