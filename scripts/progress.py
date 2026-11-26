#!/usr/bin/env python3
"""Evaluate docs/missions.toml against the live game.

One RCON round trip reads every criterion; prints each mission as done / active / blocked with
the criteria still failing. --json for controllers (this becomes the gateway's `progress` tool).

  .venv/bin/python scripts/progress.py [--json] [--mission M1]
"""

import argparse
import json
import tomllib

from driver import ROOT, Driver

MISSIONS = ROOT / "docs" / "missions.toml"
STATE_DIR = None        # the gateway sets it: playbook criteria read state/<world>/playbook.json


def configure(state_dir) -> None:
    """A world picks its ladder in state/<world>/world-config.json ({"missions": "docs/missions-playbook.toml"})."""
    global MISSIONS, STATE_DIR
    from pathlib import Path
    STATE_DIR = Path(state_dir)
    cfg = STATE_DIR / "world-config.json"
    if cfg.exists():
        m = json.loads(cfg.read_text()).get("missions")
        if m:
            MISSIONS = ROOT / m

# Rates are per-minute averages over ten minutes (LuaFlowStatistics.get_flow_count without
# count=true). Entity status names come from defines.entity_status.
EVAL_LUA = """
local f=game.forces.player local s=game.surfaces[1]
local st=f.get_item_production_statistics(s) local p=defines.flow_precision_index.ten_minutes
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
local out={}
for i,c in pairs(helpers.json_to_table([==[%s]==])) do
  local v
  if c.tech then local t=f.technologies[c.tech] v=t and t.researched or false
  elseif c.rate then v=st.get_flow_count{name=c.rate,category='input',precision_index=p}
  elseif c.consumed then v=st.get_flow_count{name=c.consumed,category='output',precision_index=p}
  elseif c.research_path then
    local seen, stack, done = {}, {c.research_path}, 0
    while #stack>0 do local n=table.remove(stack)
      if not seen[n] then seen[n]=true local t=f.technologies[n]
        if t then if t.researched then done=done+1 end
          for pn,_ in pairs(t.prerequisites) do stack[#stack+1]=pn end end end end
    v=done
  elseif c.produced then v=st.get_input_count(c.produced)
  elseif c.rockets then v=f.rockets_launched
  elseif c.built then
    if c.status then v=0 for _,e in pairs(s.find_entities_filtered{name=c.built,force=f}) do
        if names[e.status]==c.status then v=v+1 end end
    else v=s.count_entities_filtered{name=c.built,force=f} end
  end
  out[i]=v
end
rcon.print(helpers.table_to_json(out))
"""


def describe(c: dict) -> str:
    if "playbook_running" in c:
        return (f"{c['playbook_running']} playbook steps" + (f" of phase {c['phase']}" if c.get("phase") else "")
                + " running (fac_playbook status)")
    if "tech" in c:
        return f"research {c['tech']}"
    if "rate" in c:
        return f"{c['rate']} >= {c['per_min']}/min"
    if "consumed" in c:
        return f"{c['consumed']} used by labs >= {c['per_min']}/min"
    if "research_path" in c:
        return f"{c['count']} techs on the path to {c['research_path']} researched"
    if "produced" in c:
        return f"{c['produced']} produced >= {c['count']}"
    if "rockets" in c:
        return f"rockets launched >= {c['rockets']}"
    return f"{c['built']} x{c['count']}" + (f" {c['status']}" if c.get("status") else "")


def passes(c: dict, v) -> bool:
    if "tech" in c:
        return bool(v)
    want = c.get("per_min", c.get("count", c.get("rockets", c.get("playbook_running", 0))))
    return (v or 0) >= want


def evaluate(d: Driver) -> list[dict]:
    missions = tomllib.loads(MISSIONS.read_text())["mission"]
    flat = [c for m in missions for c in m["criteria"]]
    values = d.lua(EVAL_LUA % json.dumps(flat)) or []
    if isinstance(values, dict):   # table_to_json may key a sparse array by index
        values = [values.get(str(i + 1)) for i in range(len(flat))]
    values = list(values) + [None] * (len(flat) - len(values))
    if any("playbook_running" in c for c in flat) and STATE_DIR is not None:
        import playbook as PB
        rows = PB.status(d, STATE_DIR)["steps"]
        for k, c in enumerate(flat):
            if "playbook_running" in c:
                values[k] = sum(1 for r in rows if r["state"] == "running"
                                and (not c.get("phase") or r["phase"] == c["phase"]))
    i, done, result = 0, set(), []
    for m in missions:
        crit = []
        for c in m["criteria"]:
            v = values[i] if i < len(values) else None
            i += 1
            crit.append({"what": describe(c), "value": round(v, 2) if isinstance(v, float) else v, "ok": passes(c, v),
                         "spec": c})
        ok = all(c["ok"] for c in crit)
        if ok:
            done.add(m["id"])
        result.append({"id": m["id"], "title": m["title"], "needs": m.get("needs", []),
                       "claimed_by": m.get("claimed_by"), "verbs": m.get("verbs", []), "criteria": crit,
                       "_ok": ok})
    for r in result:
        unmet = [n for n in r["needs"] if n not in done]
        r["state"] = "done" if r.pop("_ok") else ("blocked" if unmet else "active")
        if unmet:
            r["blocked_by"] = unmet
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--mission")
    args = ap.parse_args()
    d = Driver("progress")
    res = evaluate(d)
    d.close()
    if args.mission:
        res = [r for r in res if r["id"] == args.mission]
    if args.json:
        print(json.dumps(res, indent=1))
        return
    for r in res:
        claim = f"  [{r['claimed_by']}]" if r["claimed_by"] else ""
        print(f"{r['id']} {r['state']:8} {r['title']}{claim}")
        if r["state"] != "blocked":
            for c in r["criteria"]:
                print(f"     {'x' if c['ok'] else ' '} {c['what']:42} {c['value']}")


if __name__ == "__main__":
    main()
