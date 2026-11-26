#!/usr/bin/env python3
"""Stock a playbook world's starter kit (docs/playbook.md "The kit"). Admin setup, labelled as such.

  .venv/bin/python scripts/stock_kit.py WORLD BLOCK [--kit blueprints/playbook/kit-phase1.json] [--dry-run]

1. Marks BLOCK as the kit depot (blocks kind 'kit': no areas or building there; taking from it isn't hands).
2. Places steel chests in a row across the middle of BLOCK (not minable, so the depot stays put) and fills
   them with the kit's items. The depot chests are extra: the kit's own 54 steel chests are inside them.
3. Researches the kit's techs (with their prerequisites).
Logged to state/WORLD/setup.jsonl. Run on the live server (RCON), once, before the first session.
"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import blocks as BK  # noqa: E402

STOCK_LUA = r"""
local items=helpers.json_to_table(ITEMS) local x0,y0,dry=X0,Y0,DRY
local s=game.surfaces[1] local f=game.forces.player
s.request_to_generate_chunks({x0,y0}, 2) s.force_generate_chunk_requests()
local order={} for n,c in pairs(items) do order[#order+1]=n end table.sort(order)
local stacks=0 for _,n in pairs(order) do stacks=stacks+math.ceil(items[n]/prototypes.item[n].stack_size) end
local slots=prototypes.entity['steel-chest'].get_inventory_size(defines.inventory.chest)
local need=math.ceil(stacks/slots)+1
local out={stacks=stacks,chests=need,placed={},short={}}
if dry then rcon.print(helpers.table_to_json(out)) return end
local chests={}
for i=1,need do
  local pos={x0+2*(i-1)+0.5, y0+0.5}
  for _,e in pairs(s.find_entities_filtered{position=pos,radius=0.6,type={'tree','simple-entity','container'}}) do e.destroy() end
  local c=s.create_entity{name='steel-chest',position=pos,force=f}
  if not c then error('could not place a chest at '..pos[1]..','..pos[2]) end
  c.minable_flag=false c.destructible=false
  chests[#chests+1]=c out.placed[#out.placed+1]=pos
end
local ci=1
for _,n in pairs(order) do
  local left=items[n]
  while left>0 and ci<=#chests do
    local put=chests[ci].insert{name=n,count=left}
    left=left-put
    if left>0 then ci=ci+1 end
  end
  if left>0 then out.short[n]=left end
end
rcon.print(helpers.table_to_json(out))
"""

RESEARCH_LUA = r"""
local f=game.forces.player local out={}
for _,t in pairs(helpers.json_to_table(TECHS)) do
  local tech=f.technologies[t]
  if not tech then out[t]='unknown' else tech.research_recursive() out[t]=tech.researched end
end
rcon.print(helpers.table_to_json(out))
"""


def lua_str(v) -> str:
    return json.dumps(json.dumps(v))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("world")
    ap.add_argument("block")
    ap.add_argument("--kit", default=str(ROOT / "blueprints/playbook/kit-phase1.json"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    st = ROOT / "state" / a.world
    if not st.is_dir():
        sys.exit(f"no state for world {a.world}")
    kit = json.loads(Path(a.kit).read_text())
    block = BK.normalize([a.block])[0]
    x0, y0, x1, y1 = BK.bounds(block)
    from driver import Driver
    d = Driver("stock-kit")
    lua = (STOCK_LUA.replace("ITEMS", lua_str(kit["items"])).replace("X0", str(x0 + 5))
           .replace("Y0", str((y0 + y1) // 2)).replace("DRY", "true" if a.dry_run else "false"))
    stock = d.lua(lua)
    print(json.dumps({"block": block, "stacks": stock["stacks"], "chests": stock["chests"]}))
    if a.dry_run:
        return
    if stock.get("short"):
        sys.exit(f"items left over (chests full): {stock['short']}")
    research = d.lua(RESEARCH_LUA.replace("TECHS", lua_str(kit["research"])))
    bad = {t: v for t, v in research.items() if v is not True}
    BK.set_kind(st, [block], "kit", "operator")
    with (st / "setup.jsonl").open("a") as fh:
        fh.write(json.dumps({"t": round(time.time()), "admin_setup": "starter kit", "kit": Path(a.kit).name,
                             "block": block, "chests": stock["placed"], "items": sum(kit["items"].values()),
                             "research": sorted(research)}) + "\n")
    print(json.dumps({"chests": stock["placed"], "research": len(research), "research_failed": bad}))
    d.close()


if __name__ == "__main__":
    main()
