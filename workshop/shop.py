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
JOB_KEYS = ("name", "steps", "repeat", "stop_when")
MAX_JOB_STEPS = 30
JOB_TRIES = 3                # a job step that fails this many times in a row ends the job as stuck
JOB_RETRY_TICKS = 300        # and after each failure the job waits 5 s and tries that step again
REACH = 10                   # a character's reach_distance
STOPPED = ("item_ingredient_shortage", "no_ingredients", "no_recipe", "no_fuel", "no_power")
# What changed last in the text view() builds: part of run.py's prompt hash, so rows across a change of view differ.
VIEW = "2: a body on a wait shows what it waits for and for how long"

# What every recipe makes, and what each given machine could ever make (any recipe of its crafting categories).
# cats: a recipe has one category or several, under a key that differs between game versions. (No Lua comments:
# the code is sent as one line.)
MAKES_LUA = """
local T=helpers.json_to_table([==[{names}]==])
local rec,cat,ent={{}},{{}},{{}}
local function cats(r)
  local ok,c=pcall(function() return r.category end) if ok and c then return {{c}} end
  local o={{}} ok,c=pcall(function() return r.categories end)
  for k,v in pairs(ok and c or {{}}) do o[#o+1]=type(k)=='string' and k or v end
  return o
end
for n,r in pairs(prototypes.recipe) do
  local p={{}} for _,x in pairs(r.products) do p[#p+1]=x.name end
  for _,c in pairs(cats(r)) do cat[c]=cat[c] or {{}} for _,x in pairs(p) do cat[c][x]=true end end
  rec[n]=p
end
for _,n in pairs(T) do
  local e=prototypes.entity[n]
  if e and e.crafting_categories then
    local s={{}} for c in pairs(e.crafting_categories) do for x in pairs(cat[c] or {{}}) do s[#s+1]=x end end
    ent[n]=s
  end
end
rcon.print(helpers.table_to_json({{recipes=rec, machines=ent}}))
"""


def _repeat(rep):
    """A job's repeat as given, or read from text: "true"/"false" and "4" mean true, false and 4 (Qwen4 sends them
    as strings, docs/workshop-tasks.md); anything else is left for the check to refuse."""
    if isinstance(rep, str):
        t = rep.strip().lower()
        if t in ("true", "yes"):
            return True
        if t in ("false", "no", "once"):
            return False
        if t.isdigit():
            return int(t)
    if isinstance(rep, float) and rep.is_integer():
        return int(rep)
    return rep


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
        self.makes = g.lua(MAKES_LUA.format(names=_j(sorted({gv["name"] for gv in task["given"]}))))
        self.bodies: dict[str, dict] = {}
        self.job_ends = 0
        for i, b in enumerate(task["bodies"]):
            r = self._call("agent", "create_agent")
            if not r["ok"]:
                raise RuntimeError(f"create_agent: {r['result']}")
            iface = r["result"]["interface_name"]
            name = f"agent_{i + 1}"
            self.bodies[name] = {"name": name, "iface": iface, "id": r["result"]["agent_id"], "queue": [],
                                 "current": None, "log": [], "job": None, "jobs": []}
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
        if b.get("job"):
            raise StepError(f"{body} is on job {b['job']['name']!r}: cancel it first, or give the order to another body")
        self._check(step)
        self._wait_can_end(step)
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

    def _wait_can_end(self, step: dict, before: tuple = ()) -> None:
        """Refuse a wait on a machine's output that certainly cannot end (bodies stood on such waits for 44 to 90%
        of a game, docs/workshop-tasks.md 2026-12-27): on a chest, which has no output; for an item no recipe of
        the machine's kind makes (a furnace and gears); or for an item an assembler's recipe does not make, a
        set_recipe ordered for it counting as its recipe too (queued for any body, in a job, or `before` this
        step in the job being given). A wait for more than the machine can make from what it holds is left
        alone: another body may yet feed it."""
        w = step.get("wait")
        if not isinstance(w, dict):
            return
        gv, item = self.ids[w["machine"]], w["output"]
        never = f"its output will never hold {item}, and the wait would never end"
        if "chest" in gv["name"]:
            raise StepError(f"wait: {gv['id']} is a chest and a wait watches a machine's output, so the wait would "
                            f"never end: wait on the machine that makes {item}, or a number of ticks")
        makes = getattr(self, "makes", None)
        if not isinstance(makes, dict):
            return
        if "assembling" not in gv["name"]:      # a furnace takes its recipe from what is put in
            kind = (makes.get("machines") or {}).get(gv["name"])
            if kind is not None and item not in kind:
                raise StepError(f"wait: {gv['id']} is a {gv['name']}, which cannot make {item}: {never}")
            return
        now = next(e for e in self.state()["entities"] if e["id"] == gv["id"]).get("recipe")
        steps = [e["step"] for b in self.bodies.values() for e in b["queue"]] + list(before) \
            + [st for b in self.bodies.values() if b.get("job") for st in b["job"]["steps"]]
        recipes = ([now] if now else []) + [st["set_recipe"]["recipe"] for st in steps
                                            if "set_recipe" in st and st["set_recipe"].get("machine") == gv["id"]]
        if not recipes:      # left alone: another body may set it later, even later in this same turn
            return
        if not any(item in (makes.get("recipes") or {}).get(r, ()) for r in recipes):
            raise StepError(f"wait: {gv['id']} makes {' and then '.join(dict.fromkeys(recipes))}, not {item}: {never}")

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
                if inv != "chest":     # from a machine: its output first, else what was put in (as a player can)
                    e = next(e for e in self.state()["entities"] if e["id"] == gv["id"])
                    inv = next((k for k in ("output", "input", "fuel") if (e.get(k) or {}).get(item)), "output")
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
                raise StepError(f"{verb}: {self._why(b, gv, verb, item, r['result'])}")
            return f"{'put' if verb == 'put' else 'took'} {n} {item} {'into' if verb == 'put' else 'from'} {gv['id']}"
        if verb == "set_recipe":
            gv = self._entity(arg["machine"])
            m = next(e for e in self.state()["entities"] if e["id"] == gv["id"])
            if m.get("recipe") and m["recipe"] != arg["recipe"]:
                # The game hands a changed machine's contents back and the mod drops them: refuse instead.
                held = {**(m.get("input") or {})}
                for k, v in (m.get("output") or {}).items():
                    held[k] = held.get(k, 0) + v
                if held or (m.get("progress") or 0) > 0:
                    what = ", ".join(f"{v} {k}" for k, v in sorted(held.items())) or "a craft in progress"
                    raise StepError(f"set_recipe: {gv['id']} holds {what}, which a new recipe would lose: take "
                                    f"them out first{' (and let the craft finish)' if (m.get('progress') or 0) > 0 else ''}")
            r = self._call(b["iface"], "set_entity_recipe", gv["name"], self._gpos(gv["position"]), arg["recipe"])
            if not r["ok"]:
                raise StepError(f"set_recipe: {_short(r['result'])}")
            return f"{gv['id']} now makes {arg['recipe']}"
        raise AssertionError(verb)

    def _why(self, b: dict, gv: dict, verb: str, item: str, err) -> str:
        """A refused put or take, said as what to do about it."""
        if "out of reach" in str(err):      # first: a put from too far used to be explained as a full machine
            at = next((bb["position"] for bb in self.state()["bodies"] if bb["name"] == b["name"]), None)
            far = f"{b['name']} is {math.dist(at, gv['position']):.1f} tiles from it and " if at else ""
            return f"{gv['id']} is out of reach: {far}a body reaches about {REACH}; walk to {gv['id']} first"
        if verb == "put" and "assembling" in gv["name"]:
            e = next(e for e in self.state()["entities"] if e["id"] == gv["id"])
            if not e.get("recipe"):
                return f"{gv['id']} has no recipe, so it takes no ingredients: set_recipe first"
            ing = self.g.lua(f"local r=prototypes.recipe['{e['recipe']}'] local t={{}} "
                             "for _,i in pairs(r.ingredients) do t[#t+1]=i.name end rcon.print(helpers.table_to_json(t))")
            if isinstance(ing, list) and item not in ing:
                return f"{gv['id']} makes {e['recipe']}, which takes {', '.join(ing)}, not {item}"
            return f"{gv['id']} has no room for more {item}" if "insufficient space" in str(err) else _short(err)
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
            if "already walking" in str(r["result"]):   # the last walk ended (by distance, or a cancel) but the
                self._call(b["iface"], "stop_walking")    # character still moves; a stop takes hold on the next tick
                self.g.run_ticks(1)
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
            m = next(e for e in self.state()["entities"] if e["id"] == arg["machine"])
            got = (m.get("output") or {}).get(arg["output"], 0)
            return got >= arg["at_least"]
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

    # ------------------------------------------------------------------ jobs
    def give_job(self, body: str, job: dict) -> str:
        """Give a body a job: steps it runs in order, once or over and over (docs/workshop-tasks.md, Jobs). Checked
        here and refused with the reason; run by advance(), which reports when the job ends."""
        b = self.bodies.get(body)
        if not b:
            raise StepError(f"no body {body!r}: the bodies are {', '.join(self.bodies)}")
        if b.get("job"):
            raise StepError(f"{body} is already on job {b['job']['name']!r}: cancel it first")
        if not isinstance(job, dict):
            raise StepError("a job is {\"steps\": [step, ...], \"repeat\": true or a number, \"stop_when\": ...}")
        unknown = set(job) - set(JOB_KEYS)
        if unknown:
            raise StepError(f"a job has only {', '.join(JOB_KEYS)}, not {', '.join(sorted(unknown))}")
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps or len(steps) > MAX_JOB_STEPS:
            raise StepError(f"a job's steps are a list of 1 to {MAX_JOB_STEPS} steps")
        clean = []
        for i, st in enumerate(steps, 1):
            if isinstance(st, dict) and "wait_until" in st and "wait" not in st:
                st = {("wait" if k == "wait_until" else k): v for k, v in st.items()}
            st = json.loads(json.dumps(st))
            try:
                self._check(st)
            except StepError as exc:
                raise StepError(f"step {i}: {exc}") from None
            clean.append(st)
        for i, st in enumerate(clean, 1):
            try:
                self._wait_can_end(st, tuple(clean[:i - 1]))
            except StepError as exc:
                raise StepError(f"step {i}: {exc}") from None
        rep = _repeat(job.get("repeat", False))
        if not (isinstance(rep, bool) or (isinstance(rep, int) and rep >= 1)):
            raise StepError("repeat is true (until stop_when or time is up), false (once), or a number of passes")
        stop = job.get("stop_when")
        if stop is not None:
            self._check_stop(stop)
        self._check_reach(b, clean, rep)
        name = str(job.get("name") or f"job {len(b['jobs']) + 1}")[:40]
        b["job"] = {"name": name, "steps": clean, "repeat": rep, "stop_when": stop, "passes": 0, "fails": 0,
                    "status": "running", "t0": self.used(), "trace": [], "retry_at": 0}
        b["jobs"].append(b["job"])
        return (f"{name} started on {body}: {len(clean)} steps, "
                + ("repeating" + (f" until {_say_stop(stop)}" if stop else " until time is up") if rep is True
                   else f"{rep} passes" if rep is not False and rep > 1 else "once"))

    def _check_stop(self, stop) -> None:
        if isinstance(stop, dict) and set(stop) <= {"made", "at_least"} and isinstance(stop.get("made"), str) \
                and isinstance(stop.get("at_least"), int):
            self._name("items", stop["made"], "stop_when")
            return
        if isinstance(stop, dict) and set(stop) <= {"in", "item", "at_least"} and stop.get("in") in self.ids \
                and isinstance(stop.get("item"), str) and isinstance(stop.get("at_least"), int):
            self._name("items", stop["item"], "stop_when")
            return
        raise StepError("stop_when is {\"made\": item, \"at_least\": n} (made since the start) or "
                        "{\"in\": chest id, \"item\": item, \"at_least\": n}")

    def _check_reach(self, b: dict, steps: list, rep) -> None:
        """Refuse a step that can't reach its machine from where the step before it leaves the body. A wait is not
        checked: it only watches the machine, from anywhere, as a wait ordered by hand does (half the refused
        jobs of 2026-12-26 were refused for a wait out of reach)."""
        def where(st):
            arg = st["walk"]
            return self.ids[arg]["position"] if isinstance(arg, str) else arg
        queued_walks = [e["step"]["walk"] for e in b["queue"] if "walk" in e["step"]]
        here = ((self.ids[queued_walks[-1]]["position"] if isinstance(queued_walks[-1], str) else queued_walks[-1])
                if queued_walks else
                next((bb["position"] for bb in self.state()["bodies"] if bb["name"] == b["name"]), None))
        last_walk = next((where(st) for st in reversed(steps) if "walk" in st), None)
        starts = [here] + ([last_walk] if rep is not False and last_walk is not None else [])
        for start in starts:
            pos = start
            for i, st in enumerate(steps, 1):
                verb = next(k for k in st if k in VERBS)
                if verb == "walk":
                    pos = where(st)
                    continue
                if verb == "wait":
                    continue
                gid = st[verb].get("from") or st[verb].get("into") or st[verb].get("machine") \
                    if isinstance(st[verb], dict) else None
                if gid and pos is not None and math.dist(pos, self.ids[gid]["position"]) > REACH:
                    after = "where the body starts" if pos is here else "the walk before it"
                    raise StepError(f"step {i} ({verb} {gid}) is out of reach from {after} "
                                    f"({math.dist(pos, self.ids[gid]['position']):.0f} tiles; a body reaches {REACH}): "
                                    f"walk to {gid} first")

    def cancel(self, body: str) -> str:
        b = self.bodies.get(body)
        if not b:
            raise StepError(f"no body {body!r}: the bodies are {', '.join(self.bodies)}")
        had_job = bool(b.get("job"))
        if had_job:
            self._end_job(b, "cancelled", "cancelled", [])
        orders = [e for e in b["queue"] if not e.get("job")]
        for e in orders:
            e["status"], e["result"] = "cancelled", "cancelled"
        b["queue"].clear()
        self._call(b["iface"], "stop_walking")
        said = (["its job"] if had_job else []) + ([f"{len(orders)} order{'s' * (len(orders) != 1)}"] if orders else [])
        return f"{body} stopped " + (" and ".join(said) if said else "nothing (it was idle)")

    def _refill(self, b: dict) -> None:
        job = b["job"]
        b["queue"] = [{"step": json.loads(json.dumps(st)), "status": "queued", "job": True, "k": k}
                      for k, st in enumerate(job["steps"], 1)]

    def _stop_met(self, stop) -> bool:
        if stop is None:
            return False
        if "made" in stop:
            now = self.state()["made"]
            return now.get(stop["made"], 0) - self.made0.get(stop["made"], 0) >= stop["at_least"]
        return self._contents(self.ids[stop["in"]], "chest").get(stop["item"], 0) >= stop["at_least"]

    def _end_job(self, b: dict, status: str, why: str, events: list) -> None:
        job = b["job"]
        job["status"], job["why"], job["t1"] = status, why, self.used()
        b["job"] = None
        b["queue"].clear()
        self.job_ends += 1
        if status != "cancelled":
            events.append(f"{b['name']}'s job {job['name']!r} {status} after {job['passes']} pass"
                          f"{'' if job['passes'] == 1 else 'es'} at {self.used() / 60:.1f} s: {why}")

    def _job_step_failed(self, b: dict, entry: dict, exc: StepError, events: list) -> None:
        job = b["job"]
        job["fails"] += 1
        job["trace"].append(f"{self.used() / 60:.1f} s pass {job['passes'] + 1} step {entry['k']} failed: {exc}")
        if job["fails"] >= JOB_TRIES:
            self._end_job(b, "stuck", f"step {entry['k']} ({_say(entry['step'])}) failed {JOB_TRIES} times "
                                      f"in a row: {exc}", events)
        else:
            # the failed step stays at the head of the queue: a retry from step 1 took and fed again (W6 jobs)
            entry["status"] = "queued"
            job["retry_at"] = self.used() + JOB_RETRY_TICKS

    def _pass_done(self, b: dict, events: list) -> None:
        job = b["job"]
        job["passes"] += 1
        job["fails"] = 0
        if self._stop_met(job["stop_when"]):
            self._end_job(b, "finished", f"{_say_stop(job['stop_when'])} is met", events)
        elif job["repeat"] is False or (job["repeat"] is not True and job["passes"] >= job["repeat"]):
            self._end_job(b, "finished", "all its passes are done", events)
        else:
            job["retry_at"] = self.used() + 1       # the next pass starts after the game has run a little

    # ------------------------------------------------------------------ the clock
    def advance(self, max_ticks: int | None = None, check_in: int | None = None) -> list[str]:
        """Run the bodies until one that had plain orders finishes or fails them, a job ends, or the budget (or
        max_ticks) runs out. With check_in and no max_ticks, a run where only jobs work also stops after check_in
        ticks, so the model gets a turn. Returns what happened, one line per event."""
        events: list[str] = []
        plain = [b for b in self.bodies.values() if b["queue"] and not b.get("job")]
        if not plain and not any(b.get("job") for b in self.bodies.values()) and not max_ticks:
            return events
        ends0 = self.job_ends
        checking = bool(check_in) and not max_ticks and not plain
        if checking:
            max_ticks = check_in
        stop_at = min(self.budget, self.used() + max_ticks) if max_ticks else self.budget
        while True:
            for b in self.bodies.values():
                if b["queue"] or b.get("job"):
                    self._step_through(b, events)
            done = [b for b in plain if not b["queue"]]
            if done:
                events += [f"{b['name']} has done its orders" for b in done if b["log"][-1]["status"] == "done"]
                break
            if self.job_ends > ends0:
                break
            if self._deadlocked(events):
                if not any(b["queue"] or b.get("job") for b in self.bodies.values()) or self.job_ends > ends0 \
                        or any(not b["queue"] for b in plain):
                    break
            if self.used() >= stop_at:
                if self.used() >= self.budget:
                    events.append("time is up")
                elif checking:
                    events.append(f"check-in after {max_ticks / 60:g} s, jobs still running: " + "; ".join(
                        f"{b['name']} on '{b['job']['name']}'" for b in self.bodies.values() if b.get("job")))
                else:
                    events.append(f"{max_ticks} ticks passed")
                break
            self.g.run_ticks(min(STEP_TICKS, stop_at - self.used()))
        return events

    def _step_through(self, b: dict, events: list[str]) -> None:
        job = b.get("job")
        if job and self.used() < job["retry_at"]:
            return
        if job and not b["queue"]:
            self._refill(b)
        was_job = bool(b["queue"]) and bool(b["queue"][0].get("job"))   # else orders given before the job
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
                if entry.get("job"):
                    job["fails"] = 0        # "in a row": only the step being retried counts
            except StepError as exc:
                self._fail(b, entry, exc, events)
                return
        if job and was_job:
            self._pass_done(b, events)

    def _fail(self, b: dict, entry: dict, exc: StepError, events: list) -> None:
        if entry.get("job"):
            self._job_step_failed(b, entry, exc, events)
            return
        entry["status"], entry["result"] = "failed", str(exc)
        for rest in b["queue"][1:]:
            rest["status"], rest["result"] = "not run", "an earlier step failed"
        b["queue"].clear()
        events.append(f"{b['name']}: {exc}")
        if b.get("job"):
            self._end_job(b, "stuck", f"it never started: an order before it failed ({exc})", events)

    def _short(self, m: dict) -> list[str]:
        """The ingredients an assembler lacks for one more craft (its status can read full_output while it does)."""
        if not m.get("recipe") or "assembling" not in m.get("name", "assembling"):
            return []
        ing = self.g.lua(f"local r=prototypes.recipe['{m['recipe']}'] local t={{}} "
                         "for _,i in pairs(r.ingredients) do t[i.name]=i.amount end rcon.print(helpers.table_to_json(t))")
        have = m.get("input") or {}
        return sorted(k for k, n in (ing or {}).items() if have.get(k, 0) < n) if isinstance(ing, dict) else []

    def _deadlocked(self, events: list) -> bool:
        """Every busy body waits on a machine's output, and every one of those machines has stopped for want of
        something no body is bringing (ingredients, a recipe, fuel, power): the waits would last to the end of the
        time, so they fail now, with the reason. A body between job passes, walking or running anything else
        counts as busy, so a wait that another body may yet feed is left alone."""
        busy = [b for b in self.bodies.values() if b["queue"] or b.get("job")]
        if not busy or any(not b["queue"] for b in busy):
            return False
        heads = [b["queue"][0] for b in busy]
        if not all(isinstance(e["step"].get("wait"), dict) and e["status"] == "running"
                   and self.used() - e["t0"] >= 60 for e in heads):      # a machine's status lags a put by a tick
            return False
        by = {e["id"]: e for e in self.state()["entities"]}
        stalled = {}
        for e in heads:
            m = by[e["step"]["wait"]["machine"]]
            if (m.get("progress") or 0) > 0 or (m.get("status") not in STOPPED and not self._short(m)):
                return False
            stalled[m["id"]] = m
        for b, e in zip(busy, heads):
            m = stalled[e["step"]["wait"]["machine"]]
            have = ", ".join(f"{k} {v}" for k, v in sorted((m.get("input") or {}).items())) or "nothing"
            w = e["step"]["wait"]
            got = (m.get("output") or {}).get(w["output"], 0)
            short = self._short(m)
            status = m["status"] if m.get("status") in STOPPED else "short of " + ", ".join(short)
            self._fail(b, e, StepError(
                f"wait: {m['id']} has stopped ({status}; input {have}) with {got} of {w['at_least']} "
                f"{w['output']}, and no body is bringing it anything: the wait would never end"), events)
        return True

    # ------------------------------------------------------------------ the model's view and the grade
    def _waiting(self, e: dict, by: dict) -> str | None:
        """A wait in progress, said with what it waits for, what is there now and how long it has run."""
        w = e["step"].get("wait")
        if w is None or e.get("status") != "running":
            return None
        so_far = f"{(self.used() - e['t0']) / 60:.1f} s so far"
        if not isinstance(w, dict):
            return f"waiting {w} ticks ({w / 60:g} s), {so_far}"
        got = (by[w["machine"]].get("output") or {}).get(w["output"], 0)
        return f"waiting for {w['at_least']} {w['output']} in {w['machine']}'s output (it has {got}), {so_far}"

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
                status = e.get("status") or "-"
                if status in ("full_output", "item_ingredient_shortage") and self._short(e):   # the game can say
                    # full_output when an ingredient has run out (with a few items in the output, it says shortage)
                    status = "short of " + ", ".join(self._short(e))
                parts = [f"  {g['id']}: {g['name']} at {_p(g['position'])}", f"status {status}"]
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
            jb = self.bodies[b["name"]].get("job")
            wait = self._waiting(q[0], by) if q else None
            if jb and q and not q[0].get("job"):
                doing = (f"{wait or 'doing ' + _say(q[0]['step'])}, {len(q) - 1} more orders queued, "
                         f"then job {jb['name']!r}")
            elif jb:
                doing = (f"on job {jb['name']!r} (pass {jb['passes'] + 1}"
                         + (f", step {q[0]['k']})" if q else ", between passes)") + (f", {wait}" if wait else ""))
            elif q:
                doing = (wait or f"doing {_say(q[0]['step'])}") + (f", {len(q) - 1} more queued" if len(q) > 1 else "")
            else:
                doing = "idle"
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


def _say_stop(stop) -> str:
    if "made" in stop:
        return f"{stop['at_least']} {stop['made']} made"
    return f"{stop['at_least']} {stop['item']} in {stop['in']}"


def _short(x) -> str:
    s = str(x).split("\nstack traceback")[0].split(" stack traceback")[0]
    for cut in ("Agent: ", "EntityInterface: "):
        s = s.split(cut)[-1]
    return s[:200]
