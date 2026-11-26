"""Critical infrastructure: what the whole factory stops without, measured, by game stage.

Science work sits on top of power and fuel. In sa-1 the leads were into green science after ten
sessions and still fed the boilers by hand (a fuel keeper), so every session began with the power
out (the user, 2026-11-23). The rule to automate fuel was in the shared rules from the start; it
lost to whatever the checkpoint put first. So these checks are measured and shown above everything
else in every checkpoint, and the reviewer's first improvement goes to an open one.

What counts as critical shifts as the game moves on. Each check names the mission from which it
applies (`after`: that mission is done or active) and optionally the one that retires it
(`until`: done). Later stages add checks here, e.g. once oil starts: pumpjacks and refineries
powered and their outputs drained (a full petroleum tank stops everything behind it); once
electric furnaces or solar replace coal, `furnace_fuel` / `power_fuel` retire.

Fuel source, per boiler and burner furnace (the best one any feeder gives it):
  belt         an inserter takes from a belt with fuel on it (traced upstream)    automated
  chest_auto   an inserter takes from a chest a drill or inserter fills            automated
  drill        a drill on a fuel resource drops straight in                        automated
  belt_no_fuel an inserter takes from a belt with no fuel anywhere upstream         not yet
  chest_hand   an inserter takes from a chest nothing fills (a body tops it up)     manual
  hand         nothing feeds it: a body (the fuel keeper) does                      manual
"""

import json
from pathlib import Path

from driver import Driver

FUEL_LUA = """
local s=game.surfaces[1]
local function is_fuel(n) local p=prototypes.item[n] return p and p.fuel_value and p.fuel_value>0 end
local BELT={['transport-belt']=1,['underground-belt']=1,splitter=1}
local CHEST={container=1,['logistic-container']=1}
local function k(e) return e.unit_number end
-- what feeds each chest (drill or inserter dropping into it)
-- TODO logistic robots (docs/experiments.md, Parked): a requester chest is filled by robots; count it as filled.
local filled={}
for _,e in pairs(s.find_entities_filtered{force='player', type={'inserter','mining-drill'}}) do
  local t=e.drop_target if t and t.valid and CHEST[t.type] then filled[k(t)]=true end end
-- what feeds fuel onto each belt tile: 'auto' (a coal drill, an inserter from another belt or from a
-- chest something fills) or 'hand' (an inserter from a chest nothing fills: a body tops it up).
-- Session 13: hand-topped hopper chests made furnace_fuel pass, then fail as they ran dry.
local feeds={}
local function mark(b, how) if how=='auto' or not feeds[k(b)] then feeds[k(b)]=how end end
for _,i in pairs(s.find_entities_filtered{force='player', type='inserter'}) do
  local t=i.drop_target local p=i.pickup_target
  if t and t.valid and BELT[t.type] and p and p.valid then
    if BELT[p.type] then mark(t,'auto')
    elseif CHEST[p.type] then mark(t, filled[k(p)] and 'auto' or 'hand')
    else mark(t,'auto') end
  end
end
for _,d in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local t=d.drop_target local m=d.mining_target
  if t and t.valid and BELT[t.type] and m and m.valid then
    for _,pr in pairs(m.prototype.mineable_properties.products or {}) do if is_fuel(pr.name) then mark(t,'auto') end end
  end
end
-- does a belt carry fuel, and from where? it and up to 120 tiles upstream:
-- 'belt' (fuel on it, fed automatically), 'belt_hand' (fuel on it, fed only from hand-filled chests),
-- 'belt_no_fuel'
local cache={}
local function belt_fuel(b)
  if cache[k(b)]~=nil then return cache[k(b)] end
  local q={b} local seen={} local n=0 local fuel=false local auto=false local hand=false
  while #q>0 and n<120 do
    local e=table.remove(q,1)
    if e and e.valid and not seen[k(e)] then seen[k(e)]=true n=n+1
      for i=1,e.get_max_transport_line_index() do
        for _,it in pairs(e.get_transport_line(i).get_contents()) do if is_fuel(it.name) then fuel=true end end end
      if feeds[k(e)]=='auto' then auto=true elseif feeds[k(e)]=='hand' then hand=true end
      for _,u in pairs(e.belt_neighbours.inputs or {}) do q[#q+1]=u end
      if e.type=='underground-belt' and e.belt_to_ground_type=='output' and e.underground_belt_neighbour then q[#q+1]=e.underground_belt_neighbour end
    end
  end
  local r = auto and 'belt' or (hand and 'belt_hand') or (fuel and 'belt' or 'belt_no_fuel')
  cache[k(b)]=r return r
end
local RANK={belt=7, chest_auto=6, drill=5, belt_no_fuel=4, belt_hand=3, chest_hand=2, hand=1}
local src={}
local function better(t, how) local cur=src[k(t)] if not cur or RANK[how]>RANK[cur] then src[k(t)]=how end end
for _,i in pairs(s.find_entities_filtered{force='player', type='inserter'}) do
  local t=i.drop_target
  if t and t.valid and t.burner then
    local p=i.pickup_target
    if p and p.valid and BELT[p.type] then better(t, belt_fuel(p))
    elseif p and p.valid and CHEST[p.type] then better(t, filled[k(p)] and 'chest_auto' or 'chest_hand') end
  end
end
for _,d in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local t=d.drop_target local m=d.mining_target
  if t and t.valid and t.burner and m and m.valid and m.prototype.mineable_properties.products then
    for _,pr in pairs(m.prototype.mineable_properties.products) do if is_fuel(pr.name) then better(t,'drill') end end
  end
end
local AUTO={belt=true, chest_auto=true, drill=true}
local out={}
for cat,filter in pairs({boilers={type='boiler'}, furnaces={type='furnace'}}) do
  local o={total=0, automated=0, by_source={}, manual_examples={}}
  for _,e in pairs(s.find_entities_filtered{force='player', type=filter.type}) do
    if e.burner then
      o.total=o.total+1
      local how=src[k(e)] or 'hand'
      o.by_source[how]=(o.by_source[how] or 0)+1
      if AUTO[how] then o.automated=o.automated+1
      elseif #o.manual_examples<4 then o.manual_examples[#o.manual_examples+1]={x=e.position.x, y=e.position.y, source=how} end
    end
  end
  out[cat]=o
end
local low=0 local nofuel=0
for _,e in pairs(s.find_entities_filtered{force='player'}) do
  if e.status==defines.entity_status.low_power then low=low+1 end end
for _,e in pairs(s.find_entities_filtered{force='player', type='boiler'}) do
  if e.status==defines.entity_status.no_fuel then nofuel=nofuel+1 end end
out.low_power=low out.boilers_no_fuel=nofuel
rcon.print(helpers.table_to_json(out))
"""

ORE_LUA = """
local s=game.surfaces[1] local out={}
for _,n in pairs(helpers.json_to_table([==[ORES]==])) do out[n]={n=0, working=0} end
for _,dr in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local m=dr.mining_target local x=m and m.valid and out[m.name]
  if x then x.n=x.n+1 if dr.status==defines.entity_status.working then x.working=x.working+1 end end
end
rcon.print(helpers.table_to_json(out))
"""
# Session 19: the queue ran out and nobody queued more; four labs stood idle with ~780 packs in them and no
# check said so. Next: researchable now (prerequisites done), on the rocket-silo path, using only packs the
# labs already hold or the factory makes, cheapest first.
RESEARCH_LUA = """
local f=game.forces.player local s=game.surfaces[1]
local labs=s.count_entities_filtered{force='player', type='lab'}
local cur=f.current_research
local out={labs=labs, current=cur and cur.name or nil, next={}}
if labs==0 then rcon.print(helpers.table_to_json(out)) return end
local path={} local q={'rocket-silo'}
while #q>0 do local n=table.remove(q) if not path[n] and f.technologies[n] then path[n]=true
  for p in pairs(f.technologies[n].prerequisites) do q[#q+1]=p end end end
out.on_path = cur and path[cur.name] or false
local st=f.get_item_production_statistics(s) local have={}
for _,l in pairs(s.find_entities_filtered{force='player', type='lab'}) do
  for _,it in pairs(l.get_inventory(defines.inventory.lab_input).get_contents()) do have[it.name]=true end end
local cand={} out.triggers={}
for n,t in pairs(f.technologies) do
  if path[n] and t.enabled and not t.researched then
    local ready=true for p,pt in pairs(t.prerequisites) do if not pt.researched then ready=false end end
    local tr=t.prototype.research_trigger
    if ready and tr then
      local what=tr.type
      if tr.type=='mine-entity' then what='mine '..(tr.entity and (tr.entity.name or tr.entity) or (tr.entities and table.concat(tr.entities, ',')) or '?')
      elseif tr.type=='craft-item' then what='craft '..tostring(tr.item and (tr.item.name or tr.item) or '?')
      elseif tr.type=='build-entity' then what='build '..tostring(tr.entity and (tr.entity.name or tr.entity) or '?') end
      out.triggers[#out.triggers+1]={name=n, trigger=what}
      ready=false
    end
    local packs=true local names={}
    for _,i in pairs(t.research_unit_ingredients) do names[#names+1]=i.name
      if not have[i.name] and st.get_input_count(i.name)==0 then packs=false end end
    if ready and packs then cand[#cand+1]={name=n, cost=t.research_unit_count*#t.research_unit_ingredients, packs=names} end
  end
end
table.sort(cand, function(a,b) return a.cost<b.cost end)
for i=1,math.min(3,#cand) do out.next[i]=cand[i] end
rcon.print(helpers.table_to_json(out))
"""

# the ores every science pack so far is made from (coal is the power_fuel check's)
SCIENCE_ORES = ["iron-ore", "copper-ore"]

DEPLETED_LUA = """
local o={n=0, by_name={}, examples={}}
for _,e in pairs(game.surfaces[1].find_entities_filtered{type='mining-drill'}) do
  if e.status==defines.entity_status.no_minable_resources then
    o.n=o.n+1 o.by_name[e.name]=(o.by_name[e.name] or 0)+1
    if #o.examples<6 then o.examples[#o.examples+1]={x=e.position.x, y=e.position.y, name=e.name} end
  end
end
rcon.print(helpers.table_to_json(o))
"""


# Burner drills and inserters still standing once electric ones are available (they need coal by hand or belt,
# and stop between sessions when nobody fuels them). near_power: within a small pole's reach of one.
BURNER_LUA = """
local s=game.surfaces[1]
local o={drills=0, inserters=0, near_power=0, examples={}, electric_drill=game.forces.player.recipes['electric-mining-drill'].enabled}
for _,e in pairs(s.find_entities_filtered{name={'burner-mining-drill','burner-inserter'}}) do
  if e.name=='burner-mining-drill' then o.drills=o.drills+1 else o.inserters=o.inserters+1 end
  if s.count_entities_filtered{type='electric-pole', position=e.position, radius=4}>0 then o.near_power=o.near_power+1 end
  if #o.examples<6 then o.examples[#o.examples+1]={x=e.position.x, y=e.position.y, name=e.name} end
end
rcon.print(helpers.table_to_json(o))
"""

# The mall: an assembler making a construction item whose output an inserter puts into a chest, so bodies can
# take it instead of hand-crafting. Counts per item; an assembler feeding a belt, or a chest an inserter
# unloads (a science-chain buffer), isn't one.
MALL_ITEMS = ["iron-gear-wheel", "inserter", "transport-belt", "small-electric-pole"]
MALL_LUA = """
local want={} for _,n in pairs(ITEMS) do want[n]=true end
local o={by_item={}, examples={}}
local ins=game.surfaces[1].find_entities_filtered{type='inserter'}
local unloaded={}
for _,i in pairs(ins) do local p=i.pickup_target if p and p.unit_number then unloaded[p.unit_number]=true end end
for _,i in pairs(ins) do
  local p, dr = i.pickup_target, i.drop_target
  if p and dr and p.type=='assembling-machine' and (dr.type=='container' or dr.type=='logistic-container')
     and not unloaded[dr.unit_number] then
    local r = p.get_recipe()
    if r and want[r.name] then
      local b=o.by_item[r.name] or {n=0, working=0}
      b.n=b.n+1
      if p.status==defines.entity_status.working or p.status==defines.entity_status.full_output then b.working=b.working+1 end
      o.by_item[r.name]=b
      if #o.examples<6 then o.examples[#o.examples+1]={x=p.position.x, y=p.position.y, name=r.name, chest={x=dr.position.x, y=dr.position.y}} end
    end
  end
end
rcon.print(helpers.table_to_json(o))
"""


# Ordered: the first open one is the one to fix first.
# The drills that put coal on the boilers' feed: traced upstream from every boiler's feeding inserter (belts, through
# undergrounds and splitters, up to 400 tiles), plus drills dropping straight into a boiler or into a chest a boiler
# inserter takes from. Session 33: a pole gap left all 9 electric coal drills unpowered; the boilers went out and
# could not restart, because the drills that fuel them need the power they make.
RESTART_LUA = """
local s=game.surfaces[1]
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
local BELT={['transport-belt']=1,['underground-belt']=1,splitter=1}
local function k(e) return e.unit_number end
local dropping={}   -- belt/chest/boiler unit -> drills dropping into it
for _,d in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local t=d.drop_target local m=d.mining_target
  if t and t.valid and m and m.valid and m.name=='coal' then
    dropping[k(t)]=dropping[k(t)] or {} table.insert(dropping[k(t)], d) end
end
local found={} local seen={} local n=0
local function take(u) for _,d in pairs(dropping[u] or {}) do found[k(d)]=d end end
for _,b in pairs(s.find_entities_filtered{force='player', type='boiler'}) do
  take(k(b))
  for _,i in pairs(s.find_entities_filtered{force='player', type='inserter', area={{b.position.x-3,b.position.y-3},{b.position.x+3,b.position.y+3}}}) do
    if i.drop_target==b and i.pickup_target and i.pickup_target.valid then
      local q={i.pickup_target}
      while #q>0 and n<400 do
        local e=table.remove(q,1)
        if e and e.valid and not seen[k(e)] then seen[k(e)]=true n=n+1 take(k(e))
          if BELT[e.type] then
            for _,u in pairs(e.belt_neighbours.inputs or {}) do q[#q+1]=u end
            if e.type=='underground-belt' and e.belt_to_ground_type=='output' and e.underground_belt_neighbour then q[#q+1]=e.underground_belt_neighbour end
          end
          for _,j in pairs(s.find_entities_filtered{force='player', type='inserter', position=e.position, radius=1.6}) do
            if j.drop_target==e and j.pickup_target and j.pickup_target.valid then q[#q+1]=j.pickup_target end
          end
        end
      end
    end
  end
end
local o={burner=0, electric=0, unpowered=0, unpowered_examples={}}
for _,d in pairs(found) do
  if d.burner then o.burner=o.burner+1 else
    o.electric=o.electric+1
    local st=names[d.status]
    if st=='no_power' or st=='low_power' then o.unpowered=o.unpowered+1
      if #o.unpowered_examples<4 then o.unpowered_examples[#o.unpowered_examples+1]={x=d.position.x,y=d.position.y,status=st} end end
  end
end
rcon.print(helpers.table_to_json(o))
"""

CHECKS = [
    # Session 34: the labs ran physical-projectile-damage-2; military research does nothing for the rocket.
    {"id": "research_queued", "after": "M0",
     "what": "the labs research something on the rocket path",
     "fix": "Queue research with fac_research: the labs stop the moment the queue is empty, and every pack made "
            "meanwhile only piles up. Queue the next techs on the path to the rocket silo (listed in measured); "
            "queue two or three so it doesn't run dry again. Packs spent on anything else (military, damage "
            "upgrades) don't bring the rocket closer."},
    {"id": "power_fuel", "after": "M0",
     "what": "every boiler's fuel arrives by belt, drill or an automatically filled chest",
     "fix": "Run coal to the boiler row: coal drills -> belt along the boilers -> an inserter into each boiler "
            "(or a coal drill -> chest -> inserter per boiler). Then the fuel keeper is free, and the base keeps "
            "power between sessions. Until then the power goes out whenever the keeper stops."},
    # The user, after session 33: burner drills aren't needed for a restart (hand-feeding the boilers powers the
    # grid and the drills come back); the failure is a pole gap that cuts the coal drills off while power is on.
    {"id": "power_restart", "after": "M0",
     "what": "every electric coal drill feeding the boilers has power (a pole gap there starves the boilers)",
     "fix": "Find the gap in the pole line to those drills (fac_entities around the positions listed) and close it: "
            "the boilers live on what they mine. If the power is already out, hand-feed coal into the boilers to "
            "restart the grid; the drills come back with it."},
    {"id": "power_capacity", "after": "M0",
     "what": "no machine is on low power (steam supply covers demand)",
     "fix": "Add boilers and steam engines at 1 boiler : 2 engines next to the existing ones, fuelled the same way "
            "(fac_guide power)."},
    # Session 18: the copper drills were picked up in session 12 and never rebuilt; copper ran on banked ore
    # for six sessions and nothing said so. Ok = at least one drill stands on each ore (working or not:
    # burner drills stop between sessions when nobody fuels them).
    {"id": "ore_supply", "after": "M1",
     "what": "every ore the science chain is made from (iron, copper) has drills mining it",
     "fix": "Build mining drills on that ore's nearest patch (electric if the poles reach, else burner drills fed "
            "with coal) and a belt or chest + inserter to the furnaces. Banked ore in chests runs out: it is not a "
            "supply. Never pick up the drills on an ore without building them back elsewhere first."},
    # Not critical: an advisory. As "90% of furnaces fuelled automatically" in the critical list it was
    # passed by REMOVING the hand-fuelled furnaces (session 12: lead-a picked up 32, the iron column
    # that fed science and the whole copper cluster; copper fell to 0). So it counts the furnaces still
    # fuelled by hand, never a share, and the fix says to bring coal to them.
    # Session 25 (the user): several drills had gone dark on mined-out ore and nothing said so. Low priority:
    # a dead drill costs nothing but the drill, and redeploying it is free output.
    {"id": "depleted_drills", "after": "M0", "level": "advisory",
     "what": "mining drills standing on mined-out ground (no ore left under them)",
     "fix": "Pick them up and place them again on ore (fac_world_summary lists the patches; fac_build_drill or fac_place on one with ore left), "
            "with their output going where the old drill's did. A drill on mined-out ground isn't working "
            "production: picking it up isn't counted as a removal."},
    # The user, after session 28: past M1 the starters (burner drills and inserters, hand-fed machines) should
    # be replaced by electric, automated ones, and construction items should come from a mall, not hand-crafting.
    {"id": "electrify", "after": "M1", "level": "advisory",
     "what": "no burner mining drills or burner inserters left (electric ones replace them)",
     "fix": "Run power poles to them and put an electric mining drill / inserter in each one's place (same "
            "direction, same output), then pick the burner one up. Do it a row at a time with the replacement "
            "standing before the pickup, so the output never stops. Electric machines don't stop for want of fuel "
            "between sessions, but their coal is burned at the boilers instead: more electric machines means more "
            "boiler coal (the coal patch empties faster) and more steam engines. Check power_capacity and the "
            "boiler coal supply before switching more over."},
    {"id": "mall", "after": "M1", "level": "advisory",
     "what": "a mall: an assembler for each construction item (gears, inserters, belts, small poles) filling a chest",
     "fix": "Build a small mall beside the main iron and copper plates: one assembler per item (iron-gear-wheel, "
            "inserter, transport-belt, small-electric-pole), each fed by inserters from a plate belt (and the gear "
            "and circuit assemblers for inserters and belts), each with an output inserter into its own chest. "
            "Make it a production area (fac_area define) so it is measured. Then bodies take building materials "
            "from the chests instead of crafting them, and hand-crafting stops costing build time."},
    {"id": "furnace_fuel", "after": "M1", "level": "advisory",
     "what": "burner furnaces still fuelled by hand (a count to bring down by bringing coal to them)",
     "fix": "Bring coal to those furnaces: side-load a coal belt onto the ore belt's second lane so the furnace "
            "inserters take ore and coal from one belt, or run a coal belt along the row (fac_guide smelting). "
            "Never remove furnaces to make this number smaller: they are the factory's plates."},
]


SOURCE_WORDS = {"belt": "by belt", "chest_auto": "from an auto-filled chest", "drill": "by a coal drill",
                "belt_no_fuel": "on a belt with no coal", "belt_hand": "on a belt fed from a hand-filled chest",
                "chest_hand": "from a hand-filled chest", "hand": "by hand"}


def _sources(by: dict | None) -> str:
    return ", ".join(f"{n} {SOURCE_WORDS.get(k, k)}" for k, n in sorted((by or {}).items(), key=lambda kv: -kv[1]))


def _state(missions: list) -> dict:
    return {m["id"]: m["state"] for m in missions}


# The playbook ladder (docs/missions-playbook.toml) has no M0/M1: its first mission stands for both
# (sa-2 session 3: no critical check ran, so 'every boiler fed by belt' couldn't be seen).
STAGE_ALIASES = {"M0": "P1a", "M1": "P1a"}


def check(d: Driver, missions: list, state_dir=None) -> list:
    """Open and passing checks for the current stage; open ones first, in CHECKS order. With state_dir: the power
    checks wait until the world's first steam block has run once (state_dir/power.json, written by the gateway):
    before that the block is being built, not failing."""
    st = _state(missions)

    def stage(k):
        return st.get(k) if k in st else st.get(STAGE_ALIASES.get(k, k))
    powered = state_dir is None or (Path(state_dir) / "power.json").exists()
    live = [c for c in CHECKS if stage(c["after"]) in ("active", "done")
            and not (c.get("until") and stage(c["until"]) == "done")
            and (powered or not c["id"].startswith("power_"))
            and not (c["id"] == "mall" and "P1a" in st)]    # the playbook builds its mall as a step, in order
    if not live:
        return []
    f = d.lua(FUEL_LUA) or {}
    out = []
    for c in live:
        row = {"id": c["id"], "what": c["what"]}
        if c["id"] == "power_fuel":
            b = f.get("boilers") or {}
            if not b.get("total"):
                continue
            row.update(ok=b["automated"] == b["total"], measured=f"{b['automated']}/{b['total']} boilers fed automatically ({_sources(b.get('by_source'))})",
                       examples=b.get("manual_examples"))
        elif c["id"] == "power_restart":
            r = d.lua(RESTART_LUA) or {}
            if not (r.get("burner") or r.get("electric")):
                continue                     # no drill feeds the boilers yet: power_fuel says so
            bits = [f"{r.get('burner', 0)} burner and {r.get('electric', 0)} electric coal drills feed the boilers"]
            if r.get("unpowered"):
                bits.append(f"{r['unpowered']} of the electric ones have NO POWER (a pole gap?)")
            row.update(ok=not r.get("unpowered"), measured="; ".join(bits),
                       examples=r.get("unpowered_examples"))
        elif c["id"] == "power_capacity":
            row.update(ok=not f.get("low_power"), measured=f"{f.get('low_power', 0)} machines on low power")
        elif c["id"] == "research_queued":
            r = d.lua(RESEARCH_LUA) or {}
            if not r.get("labs"):
                continue
            nxt = ", ".join(f"{t['name']} ({'+'.join(p.replace('-science-pack', '') for p in t['packs'])})"
                            for t in r.get("next") or [])
            cur = r.get("current")
            trig = "; ".join(f"{t['name']} is unlocked by doing, not in the labs: {t['trigger']}"
                             + (" (a powered pumpjack on a crude-oil well)" if "crude-oil" in t["trigger"] else "")
                             for t in r.get("triggers") or [])
            if cur and r.get("on_path"):
                row.update(ok=True, measured=f"researching {cur} (on the rocket path)" + (f". Also: {trig}" if trig else ""))
            elif cur and not r.get("next") and trig:
                # nothing on the path can be researched in the labs yet: the gate is a trigger
                row.update(ok=True, measured=f"researching {cur}; nothing on the rocket path can be researched in the "
                                             f"labs until: {trig}")
            else:
                row.update(ok=False, measured=(f"researching {cur}, which is NOT on the rocket path" if cur else
                                               f"NOTHING is being researched: {r['labs']} labs idle")
                           + (f"; next on the rocket path: {nxt}" if nxt else "") + (f"; {trig}" if trig else ""))
        elif c["id"] == "ore_supply":
            o = d.lua(ORE_LUA.replace("ORES", json.dumps(SCIENCE_ORES))) or {}
            none = [n for n in SCIENCE_ORES if not (o.get(n) or {}).get("n")]
            row.update(ok=not none, measured="; ".join(
                f"{n}: {(o.get(n) or {}).get('n', 0)} drills ({(o.get(n) or {}).get('working', 0)} working)" for n in SCIENCE_ORES)
                + (f". NOTHING mines {', '.join(none)}" if none else ""))
        elif c["id"] == "depleted_drills":
            dd = d.lua(DEPLETED_LUA) or {}
            n = int(dd.get("n") or 0)
            row.update(ok=n == 0, measured=f"{n} drills on mined-out ground" + (
                " (" + ", ".join(f"{k} {v}" for k, v in sorted((dd.get("by_name") or {}).items())) + ")" if n else ""),
                       examples=dd.get("examples"))
        elif c["id"] == "electrify":
            b = d.lua(BURNER_LUA) or {}
            if not b.get("electric_drill"):
                continue
            n = int(b.get("drills") or 0) + int(b.get("inserters") or 0)
            row.update(ok=n == 0, measured=f"{b.get('drills', 0)} burner mining drills, {b.get('inserters', 0)} burner "
                       f"inserters ({b.get('near_power', 0)} of them already within reach of a power pole)",
                       examples=b.get("examples"))
        elif c["id"] == "mall":
            m = d.lua(MALL_LUA.replace("ITEMS", json.dumps(MALL_ITEMS).replace("[", "{").replace("]", "}"))) or {}
            by = m.get("by_item") if isinstance(m.get("by_item"), dict) else {}
            missing = [n for n in MALL_ITEMS if not (by.get(n) or {}).get("n")]
            row.update(ok=not missing, measured="; ".join(
                f"{n}: {(by.get(n) or {}).get('n', 0)} assemblers into shop chests ({(by.get(n) or {}).get('working', 0)} running)" for n in MALL_ITEMS)
                + (f". NO mall assembler for {', '.join(missing)}" if missing else ""),
                       examples=m.get("examples") or None)
        elif c["id"] == "furnace_fuel":
            fu = f.get("furnaces") or {}
            if not fu.get("total"):
                continue
            manual = fu["total"] - fu["automated"]
            row.update(ok=manual == 0,
                       measured=f"{manual} burner furnaces fuelled by hand or with no coal ({_sources(fu.get('by_source'))})",
                       examples=fu.get("manual_examples"))
        row["level"] = c.get("level", "critical")
        if not row.get("ok"):
            row["fix"] = c["fix"]
        out.append(row)
    out.sort(key=lambda r: r["ok"])
    return out
