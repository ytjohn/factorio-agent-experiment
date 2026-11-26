"""Layout plans as ghosts: plan once, any agent fills, status from the world (E12 F/G).

Plans persist in state/plans.json. Ghosts in the world are the shared to-do list:
several agents can run build_plan on the same plan; each fills the ghosts it has
items for, nearest first, and skips ghosts that are already built.
"""

import json
import math
import time
from pathlib import Path

import actions as A
import belts as Bt
import layouts as L
from driver import ROOT, Driver

PLANS = ROOT / "state" / "plans.json"
LAYOUTS = {"smelting_column": L.smelting_column}
START_COAL_PER_FURNACE = 6  # input inserter tops a furnace up to 5 and keeps 1 itself


def _load() -> dict:
    return json.loads(PLANS.read_text()) if PLANS.exists() else {}


def _save(plans: dict) -> None:
    PLANS.parent.mkdir(exist_ok=True)
    PLANS.write_text(json.dumps(plans, indent=1))


def _new_id(plans: dict, name: str) -> str:
    """Next free id for `name`. Not len(plans)+1: plans get removed, and a reused id overwrote
    a live plan (E14: an iron column replaced by the copper one planned right after it)."""
    n = len(plans) + 1
    while f"{name}-{n}" in plans:
        n += 1
    return f"{name}-{n}"


def _items(plan: dict) -> list[dict]:
    return plan["items"]


def _build(layout: str, origin: dict, n: int, flow: int, ore: str) -> dict:
    col = LAYOUTS[layout](origin, n, flow, ore)
    items = [{"name": it.name, "pos": it.pos, "direction": it.direction, "role": it.role, "fuel": it.fuel}
             for it in col["items"]]
    return {"col": col, "items": items}


def find_site(d: Driver, layout: str, n: int, near: dict, flow: int = Bt.N, ore: str = "iron-ore",
              max_radius: int = 60) -> dict:
    """Nearest origin (spiralling out from `near`) where the whole layout can be placed off ore."""
    tried = 0
    for r in range(0, max_radius + 1, 4):
        ring = [(dx, dy) for dx in range(-r, r + 1, 4) for dy in range(-r, r + 1, 4) if max(abs(dx), abs(dy)) == r]
        for dx, dy in sorted(ring, key=lambda p: math.hypot(*p)):
            origin = {"x": math.floor(near["x"]) + dx, "y": math.floor(near["y"]) + dy}
            col = LAYOUTS[layout](origin, n, flow, ore)
            tried += 1
            if not L.dry_run(d, col["items"]):
                xs = [it.pos["x"] for it in col["items"]]
                ys = [it.pos["y"] for it in col["items"]]
                return {"origin": origin, "flow": flow, "bbox": [[min(xs), min(ys)], [max(xs), max(ys)]],
                        "distance_from_near": round(math.hypot(dx, dy)), "candidates_checked": tried}
    raise A.ActionError(f"no site for {layout} n={n} within {max_radius} of {near}")


def plan_layout(d: Driver, ghost_agent: str, layout: str, origin: dict, n: int, flow: int = Bt.N,
                ore: str = "iron-ore") -> dict:
    """Dry-run, place every entity as a ghost, and record the plan."""
    b = _build(layout, origin, n, flow, ore)
    bad = L.dry_run(d, b["col"]["items"])
    if bad:
        raise A.ActionError(f"layout doesn't fit at {origin}: {len(bad)} blocked positions (use find_site)")
    for it in b["items"]:
        A._ok(d.call(ghost_agent, "place_entity", it["name"], it["pos"], it["direction"], True), f"ghost {it['role']}")
    plans = _load()
    pid = _new_id(plans, layout)
    furnaces = sum(1 for it in b["items"] if it["name"] == "stone-furnace")
    plans[pid] = {"id": pid, "layout": layout, "origin": origin, "n": n, "flow": flow, "ore": ore,
                  "items": b["items"], "created_tick": d.tick()}
    _save(plans)
    start_coal = sum(it["fuel"] for it in b["items"]) + START_COAL_PER_FURNACE * furnaces
    return {"plan_id": pid, "ghosts": len(b["items"]), "bill_of_materials": b["col"]["bom"],
            "start_coal": start_coal, "plate_rate_per_s": b["col"]["plate_rate_per_s"],
            "note": f"Hoppers: per side {START_COAL_PER_FURNACE * n}+ coal and ore. Output and collector "
                    f"inserters burn ~1 coal per 15-20 plates; keep them fuelled."}


def _normalise_directions(d: Driver, payload: list[dict]) -> None:
    """Symmetric entities (e.g. steam engines) store a normalised direction; build to what the ghost says."""
    q = [{"pos": it["pos"]} for it in payload]
    dirs = d.lua("local out={} for _,it in pairs(helpers.json_to_table([==[" + json.dumps(q) + "]==])) do "
                 "local g=game.surfaces[1].find_entities_filtered{name='entity-ghost',position=it.pos,radius=0.3}[1] "
                 "out[#out+1]=g and g.direction or -1 end rcon.print(helpers.table_to_json(out))") or []
    for it, gd in zip(payload, dirs):
        if gd is not None and gd >= 0 and it["direction"] is not None:
            it["direction"] = gd


def register_plan(d: Driver, ghost_agent: str, name: str, items: list, extra: dict | None = None) -> dict:
    """Ghost an arbitrary item list (layouts.Item) as a plan."""
    payload = [{"name": it.name, "pos": it.pos, "direction": it.direction, "role": it.role, "fuel": it.fuel}
               for it in items]
    bad = L.dry_run(d, items)
    blocked = [i for i in bad if i > 0]
    if blocked:
        raise A.ActionError(f"{len(blocked)} positions blocked, e.g. {[payload[i - 1]['role'] + str(payload[i - 1]['pos']) for i in blocked[:3]]}")
    for it in payload:
        r = A._ok(d.call(ghost_agent, "place_entity", it["name"], it["pos"], it["direction"], True), f"ghost {it['role']}")
        it["pos"] = r.get("position") or it["pos"]
    _normalise_directions(d, payload)
    plans = _load()
    pid = _new_id(plans, name)
    plans[pid] = {"id": pid, "layout": name, "n": 0, "ore": (extra or {}).get("ore", "iron-ore"),
                  "items": payload, "created_tick": d.tick(), **(extra or {})}
    _save(plans)
    bom: dict = {}
    for it in payload:
        bom[it["name"]] = bom.get(it["name"], 0) + 1
    return {"plan_id": pid, "ghosts": len(payload), "bill_of_materials": bom,
            "start_coal": sum(it["fuel"] for it in payload)}


def resolve(plans: dict, plan_id: str) -> str:
    """A plan id, or a city block's name (the plan whose entities stand mostly in that block). Session 36: the brief
    said "the NN83 plan", a lead asked for plan "nn83", got "no plan nn83" and gave up on the brief's goal."""
    if plan_id in plans:
        return plan_id
    low = {k.lower(): k for k in plans}
    if plan_id.lower() in low:
        return low[plan_id.lower()]
    import blocks as BK
    try:
        BK.parse(plan_id)
        block = plan_id.upper()
    except ValueError:
        block = None
    if block:
        hits = []
        for k, p in plans.items():
            its = p.get("items") or []
            n = sum(BK.block_at(it["pos"]["x"], it["pos"]["y"]) == block for it in its)
            if its and n * 2 >= len(its):
                hits.append(k)
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise A.ActionError(f"block {block} has {len(hits)} plans: {hits}; pass one as plan_id")
    recent = list(plans)[-12:]
    raise A.ActionError(f"no plan {plan_id!r}. A plan id or a block name (e.g. NN83). Recent plans: {recent}")


def plan_status(d: Driver, plan_id: str) -> dict:
    plans = _load()
    plan_id = resolve(plans, plan_id)
    plan = plans[plan_id]
    payload = [{"name": it["name"], "pos": it["pos"], "role": it["role"], "direction": it.get("direction", 0)}
               for it in plan["items"]]
    st = d.lua(STATUS_LUA.format(items=json.dumps(payload)))
    where = st.pop("missing_at", None) or []
    names = {0: "north", 4: "east", 8: "south", 12: "west"}
    turned = st.pop("turned", None) or []
    if turned:
        for w in turned:
            w["direction"], w["wants"] = names.get(w["direction"], w["direction"]), names.get(w["wants"], w["wants"])
        st["facing_wrong_way"] = turned[:16]
        st["turn_note"] = "built, but facing another way than the plan: fac_rotate each to its 'wants' direction"
    if where:
        for w in where:
            w["direction"] = names.get(w.get("direction"), w.get("direction"))
        st["missing_at"] = where[:16]
        if any(not w.get("ghost") for w in where):
            st["note"] = ("missing_at: each missing entity's tile and direction, as fac_place takes them (an inserter's "
                          "direction is the side it picks up from). ghost=false: nothing marks the tile any more; "
                          "fac_place it there. Something else on the tile has to move first.")
    return {"plan_id": plan_id, **st}


STATUS_LUA = """
local s=game.surfaces[1] local missing={{}} local missing_at={{}} local turned={{}} local built=0 local fstat={{}} local hoppers={{}} local collector={{}} local inserter_fuel={{low=0,total=0}}
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local function contents(inv) local o={{}} if inv then for _,it in pairs(inv.get_contents()) do o[it.name]=(o[it.name] or 0)+it.count end end return o end
for _,it in pairs(helpers.json_to_table([==[{items}]==])) do
  local e=s.find_entities_filtered{{name=it.name,position=it.pos,radius=0.3}}[1]
  if not e then missing[it.name]=(missing[it.name] or 0)+1
    local g=s.count_entities_filtered{{name='entity-ghost',ghost_name=it.name,position=it.pos,radius=0.3}}
    missing_at[#missing_at+1]={{name=it.name,x=it.pos.x,y=it.pos.y,direction=it.direction,ghost=g>0}}
  else built=built+1
    if it.direction and e.supports_direction and e.direction~=it.direction and e.type~='assembling-machine' then
      turned[#turned+1]={{name=it.name,x=it.pos.x,y=it.pos.y,direction=e.direction,wants=it.direction}} end
    if it.name=='stone-furnace' then local k=names[e.status] or '?' fstat[k]=(fstat[k] or 0)+1 end
    if it.name=='wooden-chest' then local c=contents(e.get_inventory(defines.inventory.chest))
      if it.role=='collector-chest' then collector=c else hoppers[it.role]=c end end
    if it.name=='burner-inserter' then inserter_fuel.total=inserter_fuel.total+1
      local f=contents(e.get_fuel_inventory()) if (f.coal or 0)==0 then inserter_fuel.low=inserter_fuel.low+1 end end end end
rcon.print(helpers.table_to_json({{built=built, missing=missing, missing_at=missing_at, turned=turned, furnaces=fstat, hoppers=hoppers, collector=collector,
  inserters_without_coal=inserter_fuel.low, inserters=inserter_fuel.total}}))
"""


def build_plan(d: Driver, agent: str, plan_id: str) -> dict:
    """Fill the plan's ghosts the agent has items for, nearest first; skip ones already built."""
    plan = _load().get(plan_id)
    if not plan:
        raise A.ActionError(f"no plan {plan_id}")
    built, skipped, errors = 0, 0, []
    todo = list(plan["items"])
    while todo:
        inv = A.inventory(d, agent)
        here = A.position(d, agent)
        todo = [it for it in todo if inv.get(it["name"], 0) > 0]
        if not todo:
            break
        todo.sort(key=lambda it: A.dist(here, it["pos"]))
        it = todo.pop(0)
        ghost = d.lua(f"rcon.print(game.surfaces[1].count_entities_filtered{{name='entity-ghost',ghost_name={json.dumps(it['name'])},"
                      f"position={{({it['pos']['x']}),({it['pos']['y']})}},radius=0.3}})")
        if not ghost:
            skipped += 1
            continue
        try:
            Bt.place_one(d, agent, it["name"], it["pos"], it["direction"], [])
            built += 1
        except Exception as exc:
            errors.append(f"{it['role']}@{it['pos']}: {str(exc)[:80]}")
            if len(errors) > 5:
                break
    st = plan_status(d, plan_id)
    return {"plan_id": plan_id, "built_now": built, "already_built_skipped": skipped, "errors": errors[:5],
            "still_missing": st["missing"], "inventory": A.inventory(d, agent)}


def load_plan(d: Driver, agent: str, plan_id: str, coal_per_side: int | None = None, ore_per_side: int = 0) -> dict:
    """Fuel inserters (to their target coal) and top hoppers up to target levels, emptiest first,
    from the agent's inventory. Targets: coal_per_side (default 6 per furnace), ore_per_side."""
    plan = _load().get(plan_id)
    if not plan:
        raise A.ActionError(f"no plan {plan_id}")
    coal_target = coal_per_side if coal_per_side is not None else START_COAL_PER_FURNACE * plan["n"]
    done = {"inserters_fuelled": 0, "coal_added": 0, "ore_added": 0}
    for it in sorted((i for i in plan["items"] if i["name"] == "burner-inserter"),
                     key=lambda i: (i["pos"]["y"], i["pos"]["x"])):
        have = A.inventory(d, agent).get("coal", 0)
        fuel = (Bt.inserter_state(d, it["pos"]).get("fuel") or {}).get("coal", 0)
        want = min(max(0, it["fuel"] - fuel), have)
        if want:
            _go(d, agent, it["pos"])
            A.put(d, agent, "burner-inserter", it["pos"], "fuel", "coal", want)
            done["inserters_fuelled"] += 1
    hoppers = plan_status(d, plan_id)["hoppers"]
    for item, target, suffix in (("coal", coal_target, "coal-hopper"), (plan["ore"], ore_per_side, "ore-hopper")):
        if not target:
            continue
        hs = [i for i in plan["items"] if i["role"].endswith(suffix)]
        hs.sort(key=lambda i: (hoppers.get(i["role"]) or {}).get(item, 0))   # emptiest first
        for it in hs:
            have = A.inventory(d, agent).get(item, 0)
            current = (hoppers.get(it["role"]) or {}).get(item, 0)
            # share what the agent carries fairly between hoppers that still need it
            give = min(max(0, target - current), have)
            if give <= 0:
                continue
            _go(d, agent, it["pos"])
            A.put(d, agent, "wooden-chest", it["pos"], "chest", item, give)
            done["coal_added" if item == "coal" else "ore_added"] += give
    return {"plan_id": plan_id, **done, "status": plan_status(d, plan_id), "inventory": A.inventory(d, agent)}


def _go(d: Driver, agent: str, pos: dict) -> None:
    import behaviors
    behaviors._near(d, agent, pos)
