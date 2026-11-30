"""A workshop attempt: given machines, bodies that carry things, and a paused clock that runs on orders.

See docs/workshop-tasks.md. Bodies are the embodied mod's characters (mod-source/factorio-embodied), so the grader
loads the mod (Instance(mods=("fv_embodied_agent",))). The mod works on the first surface only, so an attempt is
laid out there, each at its own origin far from the others, with lab tiles; positions the model sees and gives are
the task's, and the origin is added here.

The model's orders are steps (the same steps a job is made of): walk, take, put, set_recipe, wait. Each body runs
its own queue. `advance` runs the game, 30 ticks at a time, until some body finishes its queue or fails a step, or
the time budget is used up; steps that take no game time (take, put, set_recipe) run between those ticks.
"""

import difflib
import json
import math
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "spatial"))
from instance import Instance  # noqa: E402,F401  (re-exported for callers)

TASKS = HERE / "tasks"
MODS = ("fv_embodied_agent",)
STEP_TICKS = 30
SPACING = 400                # attempt origins along x, far apart
FIRST_X = 3000               # well outside the start area the map generated before lab tiles were turned on
VERBS = ("walk", "take", "put", "set_recipe", "wait")


class StepError(Exception):
    pass


def load(task_id: str) -> dict:
    t = tomllib.loads((TASKS / f"{task_id}.toml").read_text())
    for k in ("given", "bodies", "check", "solutions"):
        t.setdefault(k, [])
    t["id"] = task_id
    ids = [g["id"] for g in t["given"] if "id" in g]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{task_id}: given ids repeat")
    return t


def all_tasks() -> list[str]:
    return sorted(p.stem for p in TASKS.glob("*.toml"))


def _j(v) -> str:
    return json.dumps(v)


SETUP_LUA = """
local T=helpers.json_to_table([==[{spec}]==])
local s=game.surfaces[1]
s.generate_with_lab_tiles=true s.always_day=true s.peaceful_mode=true
game.map_settings.enemy_expansion.enabled=false game.map_settings.pollution.enabled=false
s.request_to_generate_chunks({{T.ox+T.w/2,T.oy+T.h/2}},math.ceil(math.max(T.w,T.h)/64)+2) s.force_generate_chunk_requests()
local area={{{{T.ox-8,T.oy-8}},{{T.ox+T.w+8,T.oy+T.h+8}}}}
for _,e in pairs(s.find_entities_filtered{{area=area}}) do if e.type~='character' then e.destroy() end end
local ts={{}} for x=T.ox-8,T.ox+T.w+7 do for y=T.oy-8,T.oy+T.h+7 do
  ts[#ts+1]={{name=((x+y)%2==0) and 'lab-dark-1' or 'lab-dark-2',position={{x,y}}}} end end
s.set_tiles(ts)
game.forces.player.enable_all_recipes()
local errs={{}}
for i,g in pairs(T.given) do
  local e=s.create_entity{{name=g.name,position={{g.position[1]+T.ox,g.position[2]+T.oy}},force='player',raise_built=false}}
  if not e then errs[#errs+1]='given '..i..' '..g.name..' could not be created'
  else
    if g.recipe then e.set_recipe(g.recipe) end
    if g.fuel then for k,n in pairs(g.fuel) do e.insert{{name=k,count=n}} end end
    if g.items then for k,n in pairs(g.items) do e.insert{{name=k,count=n}} end end
    e.minable_flag=false e.destructible=false
  end
end
rcon.print(helpers.table_to_json({{errors=errs}}))
"""

CLEAR_LUA = """
local s=game.surfaces[1] local o=helpers.json_to_table([==[{box}]==])
for _,e in pairs(s.find_entities_filtered{{area=o}}) do if e.type~='character' then e.destroy() end end
rcon.print(1)
"""

STATE_LUA = """
local T=helpers.json_to_table([==[{spec}]==])
local s=game.surfaces[1]
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
local function cont(inv) if not inv then return {{}} end local o={{}}
  for _,it in pairs(inv.get_contents()) do o[it.name]=(o[it.name] or 0)+it.count end return o end
local out={{entities={{}}, bodies={{}}, made={{}}, tick=game.tick}}
for _,g in pairs(T.given) do
  local e=s.find_entity(g.name,{{g.position[1]+T.ox,g.position[2]+T.oy}})
  local r={{id=g.id}}
  if e then
    r.status=e.status and names[e.status] or nil
    if e.type=='assembling-machine' or e.type=='furnace' then
      local rc=e.get_recipe() r.recipe=rc and rc.name or nil
      if e.type=='furnace' and not rc and e.previous_recipe then r.recipe=e.previous_recipe.name.name end
      r.input=cont(e.get_inventory(defines.inventory.crafter_input))
      r.output=cont(e.get_inventory(defines.inventory.crafter_output))
      if e.type=='furnace' then r.fuel=cont(e.get_inventory(defines.inventory.fuel)) end
      r.progress=e.crafting_progress
    elseif e.type=='container' then r.contents=cont(e.get_inventory(defines.inventory.chest)) end
  else r.missing=true end
  out.entities[#out.entities+1]=r
end
for _,b in pairs(T.bodies) do
  local ok,res=pcall(remote.call,b.iface,'get_position')
  local ok2,inv=pcall(remote.call,b.iface,'get_inventory_items')
  local items={{}} if ok2 and type(inv)=='table' then for _,it in pairs(inv) do items[it.name]=(items[it.name] or 0)+it.count end end
  out.bodies[#out.bodies+1]={{name=b.name, position=ok and {{res.x-T.ox,res.y-T.oy}} or nil, inventory=items}}
end
local st=game.forces.player.get_item_production_statistics(s)
for _,it in pairs(T.items) do out.made[it]=st.get_input_count(it) end
rcon.print(helpers.table_to_json(out))
"""

WALK_GOAL_LUA = """
local s=game.surfaces[1]
local p=s.find_non_colliding_position('character',{{{x},{y}}},{r},0.5)
rcon.print(helpers.table_to_json(p and {{p.x,p.y}} or false))
"""

CALL_LUA = ("local a=helpers.json_to_table([==[{args}]==]) or {{}} "
            "local ok,r=pcall(remote.call,'{iface}','{method}',table.unpack(a,1,{n})) "
            "rcon.print(helpers.table_to_json({{ok=ok, result=ok and r or tostring(r)}}))")

PARTIAL = "only (\\d+) of (\\d+)"


class Attempt:
    """One attempt at a workshop task on grader `g` (an Instance started with mods=MODS)."""

    counter = 0

    def __init__(self, g, task: dict):
        self.g, self.t = g, task
        (x0, y0), (x1, y1) = task["area"]
        Attempt.counter += 1
        self.ox, self.oy = FIRST_X + SPACING * Attempt.counter - x0, -y0
        self.w, self.h = x1 - x0, y1 - y0
        self.ids = {gv["id"]: gv for gv in task["given"] if "id" in gv}
        self.items = sorted({c["item"] for c in task["check"] if "item" in c})
        self.budget = int(task["ticks"])
        out = g.lua(SETUP_LUA.format(spec=_j({"ox": self.ox, "oy": self.oy, "w": self.w, "h": self.h,
                                              "given": task["given"]})))
        if out["errors"]:
            raise RuntimeError(f"{task['id']}: {out['errors']}")
        self.names = g.lua("local i,r={},{} for n in pairs(prototypes.item) do i[#i+1]=n end "
                           "for n in pairs(prototypes.recipe) do r[#r+1]=n end "
                           "rcon.print(helpers.table_to_json({items=i,recipes=r}))")
        self.bodies: dict[str, dict] = {}
        for i, b in enumerate(task["bodies"]):
            r = self._call("agent", "create_agent")
            if not r["ok"]:
                raise RuntimeError(f"create_agent: {r['result']}")
            iface = r["result"]["interface_name"]
            name = f"agent_{i + 1}"
            self.bodies[name] = {"name": name, "iface": iface, "id": r["result"]["agent_id"], "queue": [],
                                 "current": None, "log": []}
            r = self._call(iface, "teleport", self._gpos(b["start"]))
            if not r["ok"]:
                raise RuntimeError(f"teleport {name}: {r['result']}")
        g.run_ticks(2)                  # power settles, so machines don't start as no_power
        self.start_tick = int(g.lua("rcon.print(game.tick)"))
        self.made0 = self.state()["made"]

    # ------------------------------------------------------------------ plumbing
    def _call(self, iface: str, method: str, *args) -> dict:
        return self.g.lua(CALL_LUA.format(args=_j(list(args)), iface=iface, method=method, n=len(args)))

    def _gpos(self, p) -> dict:
        return {"x": p[0] + self.ox, "y": p[1] + self.oy}

    def used(self) -> int:
        return int(self.g.lua("rcon.print(game.tick)")) - self.start_tick

    def state(self) -> dict:
        spec = {"ox": self.ox, "oy": self.oy, "given": [g for g in self.t["given"] if "id" in g],
                "bodies": [{"name": b["name"], "iface": b["iface"]} for b in self.bodies.values()],
                "items": self.items}
        s = self.g.lua(STATE_LUA.format(spec=_j(spec)))
        for k in ("entities", "bodies"):         # Lua's empty tables come back as {}
            if isinstance(s.get(k), dict):
                s[k] = []
        for e in s["entities"]:
            for f in ("input", "output", "fuel", "contents"):
                if f in e and not isinstance(e[f], dict):
                    e[f] = {}
        for b in s["bodies"]:
            if not isinstance(b.get("inventory"), dict):
                b["inventory"] = {}
        return s

    def made(self) -> dict:
        now = self.state()["made"]
        return {k: now.get(k, 0) - self.made0.get(k, 0) for k in self.items}

    # ------------------------------------------------------------------ orders
    def order(self, body: str, step: dict) -> int:
        """Queue one step for a body; returns its index in that body's log. Checked here, run by advance()."""
        b = self.bodies.get(body)
        if not b:
            raise StepError(f"no body {body!r}: the bodies are {', '.join(self.bodies)}")
        self._check(step)
        entry = {"step": step, "status": "queued"}
        b["log"].append(entry)
        b["queue"].append(entry)
        return len(b["log"]) - 1

    def _name(self, kind: str, name, verb: str) -> None:
        """Refuse an item or recipe name the game doesn't have (a wait on "iron-plates" would wait to the end)."""
        known = (getattr(self, "names", None) or {}).get(kind)
        if known is None or name in known:
            return
        close = difflib.get_close_matches(str(name), known, n=1, cutoff=0.6)
        hint = f"; did you mean {close[0]}?" if close else (
            "; a recipe is named for what it makes, e.g. iron-gear-wheel" if kind == "recipes" else "")
        raise StepError(f"{verb}: there is no {'recipe' if kind == 'recipes' else 'item'} called {name!r}{hint}")

    def _check(self, step: dict) -> None:
        if not isinstance(step, dict) or len([k for k in step if k in VERBS]) != 1:
            raise StepError(f"a step is one of {', '.join(VERBS)}, e.g. {{\"walk\": \"furnace\"}}")
        verb = next(k for k in step if k in VERBS)
        arg = step[verb]
        # numbers sent as strings ("2"): the model meant the number
        if isinstance(arg, str) and arg.strip().isdigit() and verb == "wait":
            arg = step[verb] = int(arg)
        if isinstance(arg, dict):
            for k in ("count", "at_least"):
                if isinstance(arg.get(k), str) and arg[k].strip().isdigit():
                    arg[k] = int(arg[k])
        if verb == "walk":
            if not (isinstance(arg, str) and arg in self.ids) and not _is_pos(arg):
                raise StepError(f"walk to a given id ({', '.join(self.ids)}) or a position [x, y]")
        elif verb in ("take", "put"):
            if not isinstance(arg, dict):
                raise StepError(f"{verb} takes {{\"{'from' if verb == 'take' else 'into'}\": id, \"item\": name, "
                                f"\"count\": n or \"all\"}}")
            where = arg.get("from" if verb == "take" else "into")
            if where not in self.ids:
                raise StepError(f"{verb}: no {where!r} here; the ids are {', '.join(self.ids)}")
            if not isinstance(arg.get("item"), str):
                raise StepError(f"{verb}: item must be an item name")
            self._name("items", arg["item"], verb)
            c = arg.get("count", "all")
            ok = ("all",) if verb == "take" else ("all", "half")
            if not (c in ok or (isinstance(c, int) and not isinstance(c, bool) and c > 0)):
                raise StepError(f"{verb}: count must be a positive number or one of {', '.join(ok)}")
        elif verb == "set_recipe":
            if not isinstance(arg, dict) or arg.get("machine") not in self.ids or not isinstance(arg.get("recipe"), str):
                raise StepError("set_recipe takes {\"machine\": id, \"recipe\": name}")
            self._name("recipes", arg["recipe"], verb)
        elif verb == "wait":
            if isinstance(arg, int) and not isinstance(arg, bool) and arg > 0:
                return
            if (isinstance(arg, dict) and arg.get("machine") in self.ids and isinstance(arg.get("output"), str)
                    and isinstance(arg.get("at_least"), int)):
                self._name("items", arg["output"], verb)
                return
            raise StepError("wait takes a number of ticks (60 a second), or {\"machine\": id, \"output\": item, "
                            "\"at_least\": n}")

    def _entity(self, gid: str) -> dict:
        return self.ids[gid]

    def _inv_for(self, gv: dict, verb: str, item: str) -> str:
        name = gv["name"]
        if "chest" in name:
            return "chest"
        if verb == "take":
            return "output"
        if item in ("coal", "wood", "solid-fuel") and "furnace" in name:
            return "fuel"
        return "input"

    def _instant(self, b: dict, verb: str, arg) -> str:
        """Run a step that takes no game time; returns its result text, raises StepError."""
        if verb in ("take", "put"):
            gv = self._entity(arg["from" if verb == "take" else "into"])
            item, count = arg["item"], arg.get("count", "all")
            inv = self._inv_for(gv, verb, item)
            if verb == "put":
                carried = self._carried(b).get(item, 0)
                if carried == 0:
                    raise StepError(f"put: {b['name']} carries no {item}")
                n = carried if count == "all" else carried // 2 if count == "half" else min(count, carried)
                if n == 0:
                    raise StepError(f"put: half of {carried} {item} is none")
            else:
                there = self._contents(gv, inv).get(item, 0)
                if there == 0:
                    raise StepError(f"take: no {item} in {gv['id']}")
                n = there if count == "all" else min(count, there)
            r = self._call(b["iface"], "put_inventory_item" if verb == "put" else "take_inventory_item",
                           gv["name"], self._gpos(gv["position"]), inv, item, n)
            if not r["ok"]:
                m = re.search(PARTIAL, str(r["result"]))
                if m:
                    return f"{verb} {m.group(1)} of {m.group(2)} {item}: {gv['id']} is full; the rest stays with {b['name']}"
                raise StepError(f"{verb}: {self._why(gv, verb, item, r['result'])}")
            return f"{'put' if verb == 'put' else 'took'} {n} {item} {'into' if verb == 'put' else 'from'} {gv['id']}"
        if verb == "set_recipe":
            gv = self._entity(arg["machine"])
            r = self._call(b["iface"], "set_entity_recipe", gv["name"], self._gpos(gv["position"]), arg["recipe"])
            if not r["ok"]:
                raise StepError(f"set_recipe: {_short(r['result'])}")
            return f"{gv['id']} now makes {arg['recipe']}"
        raise AssertionError(verb)

    def _why(self, gv: dict, verb: str, item: str, err) -> str:
        """A refused put or take, said as what to do about it."""
        if verb == "put" and "assembling" in gv["name"]:
            e = next(e for e in self.state()["entities"] if e["id"] == gv["id"])
            if not e.get("recipe"):
                return f"{gv['id']} has no recipe, so it takes no ingredients: set_recipe first"
            ing = self.g.lua(f"local r=prototypes.recipe['{e['recipe']}'] local t={{}} "
                             "for _,i in pairs(r.ingredients) do t[#t+1]=i.name end rcon.print(helpers.table_to_json(t))")
            if isinstance(ing, list) and item not in ing:
                return f"{gv['id']} makes {e['recipe']}, which takes {', '.join(ing)}, not {item}"
            return f"{gv['id']} has no room for more {item}"
        if verb == "put" and "furnace" in gv["name"]:
            return f"{gv['id']} can't take {item}: a furnace takes ore (or plates for steel) and fuel"
        return _short(err)

    def _carried(self, b: dict) -> dict:
        r = self._call(b["iface"], "get_inventory_items")
        out: dict = {}
        for it in (r["result"] if r["ok"] and isinstance(r["result"], list) else []):
            out[it["name"]] = out.get(it["name"], 0) + it["count"]
        return out

    def _contents(self, gv: dict, inv: str) -> dict:
        e = next(e for e in self.state()["entities"] if e["id"] == gv["id"])
        return e.get({"chest": "contents", "output": "output", "input": "input", "fuel": "fuel"}[inv], {})

    def _start(self, b: dict, entry: dict) -> None:
        verb = next(k for k in entry["step"] if k in VERBS)
        arg = entry["step"][verb]
        entry["status"], entry["t0"] = "running", self.used()
        if verb == "walk":
            p = self._entity(arg)["position"] if isinstance(arg, str) else arg
            gp = self._gpos(p)
            goal = self.g.lua(WALK_GOAL_LUA.format(x=gp["x"], y=gp["y"], r=6))
            if not goal:
                raise StepError(f"walk: nowhere to stand near {arg}")
            entry["goal"] = goal
            r = self._call(b["iface"], "walk_to", {"x": goal[0], "y": goal[1]})
            if not r["ok"] or not (isinstance(r["result"], dict) and r["result"].get("success")):
                raise StepError(f"walk: {_short(r['result'])}")
            entry["action_id"] = r["result"].get("action_id")

    def _done(self, b: dict, entry: dict) -> bool:
        verb = next(k for k in entry["step"] if k in VERBS)
        arg = entry["step"][verb]
        if verb == "wait":
            if isinstance(arg, int):
                return self.used() - entry["t0"] >= arg
            gv = self._entity(arg["machine"])
            return self._contents(gv, "output").get(arg["output"], 0) >= arg["at_least"]
        if verb == "walk":
            s = self._call(b["iface"], "inspect", True)
            last = ((s["result"] or {}).get("last_results") or {}).get("walking") if s["ok"] else None
            if isinstance(last, dict) and last.get("action_id") == entry["action_id"]:
                if last.get("status") == "completed":
                    return True
                if last.get("status") in ("failed", "cancelled"):
                    raise StepError(f"walk: {last.get('status')} ({_short(last.get('error') or last)})")
            pos = self._call(b["iface"], "get_position")["result"]
            return math.dist((pos["x"], pos["y"]), entry["goal"]) < 0.6
        raise AssertionError(verb)

    def advance(self, max_ticks: int | None = None) -> list[str]:
        """Run the bodies' queues until one of the bodies that had orders finishes or fails, or the budget (or
        max_ticks) runs out. Returns what happened, one line per event."""
        events: list[str] = []
        active = [b for b in self.bodies.values() if b["queue"]]
        stop_at = min(self.budget, self.used() + max_ticks) if max_ticks else self.budget
        while active:
            for b in active:
                self._step_through(b, events)
            if any(not b["queue"] for b in active):
                events += [f"{b['name']} has done its orders" for b in active
                           if not b["queue"] and b["log"][-1]["status"] == "done"]
                break
            if self.used() >= stop_at:
                events.append("time is up" if self.used() >= self.budget else f"{max_ticks} ticks passed")
                break
            self.g.run_ticks(min(STEP_TICKS, stop_at - self.used()))
        return events

    def _step_through(self, b: dict, events: list[str]) -> None:
        while b["queue"]:
            entry = b["queue"][0]
            verb = next(k for k in entry["step"] if k in VERBS)
            try:
                if verb in ("walk", "wait"):
                    if entry["status"] == "queued":
                        self._start(b, entry)
                    if not self._done(b, entry):
                        return
                    entry["result"] = ("arrived" if verb == "walk" else "waited") + f" at {self.used() / 60:.1f} s"
                else:
                    entry["result"] = self._instant(b, verb, entry["step"][verb])
                entry["status"] = "done"
                b["queue"].pop(0)
            except StepError as exc:
                entry["status"], entry["result"] = "failed", str(exc)
                for rest in b["queue"][1:]:
                    rest["status"], rest["result"] = "not run", "an earlier step failed"
                b["queue"].clear()
                events.append(f"{b['name']}: {exc}")
                return

    # ------------------------------------------------------------------ the model's view and the grade
    def view(self) -> str:
        s = self.state()
        lines = [f"Game time: {self.used() / 60:.1f} s used of {self.budget / 60:.0f} s."]
        by = {e["id"]: e for e in s["entities"]}
        machines = [g for g in self.t["given"] if "id" in g and "chest" not in g["name"]]
        chests = [g for g in self.t["given"] if "id" in g and "chest" in g["name"]]
        if machines:
            lines.append("Machines:")
            for g in machines:
                e = by[g["id"]]
                parts = [f"  {g['id']}: {g['name']} at {_p(g['position'])}", f"status {e.get('status') or '-'}"]
                if e.get("recipe") or "assembling" in g["name"]:
                    parts.append(f"recipe {e.get('recipe') or 'none'}")
                for f in ("fuel", "input", "output"):
                    if f in e:
                        parts.append(f"{f} {_items(e[f])}")
                lines.append(", ".join(parts))
        if chests:
            lines.append("Chests:")
            for g in chests:
                lines.append(f"  {g['id']}: {g['name']} at {_p(g['position'])}, {_items(by[g['id']].get('contents', {}))}")
        lines.append("Bodies:")
        for b in s["bodies"]:
            q = self.bodies[b["name"]]["queue"]
            doing = f"doing {_say(q[0]['step'])}" + (f", {len(q) - 1} more queued" if len(q) > 1 else "") if q else "idle"
            lines.append(f"  {b['name']} at {_p(b['position'])}, carrying {_items(b['inventory'])}, {doing}")
        return "\n".join(lines)

    def grade(self) -> dict:
        s = self.state()
        by = {e["id"]: e for e in s["entities"]}
        made = self.made()
        checks = []
        for i, c in enumerate(self.t["check"], 1):
            if c["kind"] == "items_in":
                n = by[c["at"]].get("contents", {}).get(c["item"], 0)
                r = {"i": i, "kind": "items_in", "count": n, "ok": n >= c.get("at_least", 1)}
            elif c["kind"] == "made":
                n = made.get(c["item"], 0)
                r = {"i": i, "kind": "made", "count": n, "ok": n >= c.get("at_least", 1)}
            else:
                raise ValueError(f"unknown check {c['kind']}")
            if c.get("credit"):
                r["credit"] = True
            checks.append(r)
        scored = [c for c in checks if not c.get("credit")]
        credit = [c for c in checks if c.get("credit")]
        return {"passed": all(c["ok"] for c in scored), "checks": checks, "ticks": self.used(),
                "credit": [sum(c["ok"] for c in credit), len(credit)] if credit else None}

    def close(self) -> None:
        ids = [b["id"] for b in self.bodies.values()]
        if ids:
            self._call("agent", "destroy_agents", ids, False)
        self.g.lua(CLEAR_LUA.format(box=_j([[self.ox - 8, self.oy - 8], [self.ox + self.w + 8, self.oy + self.h + 8]])))


def _is_pos(p) -> bool:
    return isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p)


def _p(p) -> str:
    if not p:
        return "?"
    return "(" + ",".join(f"{v:g}" if isinstance(v, int) or float(v).is_integer() else f"{v:.1f}" for v in p) + ")"


def _items(d: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items())) if d else "nothing"


def _say(step: dict) -> str:
    verb = next(k for k in step if k in VERBS)
    return f"{verb} {json.dumps(step[verb])}"


def _short(x) -> str:
    s = str(x).split("\nstack traceback")[0].split(" stack traceback")[0]
    for cut in ("Agent: ", "EntityInterface: "):
        s = s.split(cut)[-1]
    return s[:200]
