"""The playbook: Nilaus's Nauvis base built block by block (blueprints/playbook/playbook.toml).

The book's phase bases were cut into city-block templates (scripts/split_phase.py); each knows its place in the
base ([column from the bus, row]). A world's anchor (state/<world>/playbook.json) is the city block where place
[0, 0] goes, so every step has a block. `next` returns the next step as a brief: the block, the template, the
ports in world coordinates and what each carries, the bill of materials, the commands in order and the check that
says it is done. That brief used to be the operator's (sessions 37-38: exact-tile briefs were done in one session,
vague ones were not); now the playbook writes it.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import blocks as BK
import plans as PL
import port_check as PC
import templates as TP
import template_guard as TG

DIR = TP.LIB / "playbook"
BOOK = DIR / "playbook.toml"

RUNNING_LUA = """
local s=game.surfaces[1] local o={{machines=0,working=0,statuses={{}}}}
for _,e in pairs(s.find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},
    type={{'assembling-machine','furnace','lab','boiler','generator'}}}}) do
  o.machines=o.machines+1
  local st=e.status local k='other'
  for n,v in pairs(defines.entity_status) do if v==st then k=n end end
  if k=='working' then o.working=o.working+1 end
  o.statuses[k]=(o.statuses[k] or 0)+1
end
rcon.print(helpers.table_to_json(o))
"""


def book() -> dict:
    return tomllib.loads(BOOK.read_text())


def _file(state_dir: Path) -> Path:
    return Path(state_dir) / "playbook.json"


def state(state_dir: Path) -> dict:
    f = _file(state_dir)
    return json.loads(f.read_text()) if f.exists() else {"anchor": None, "taken": {}}


def _save(state_dir: Path, s: dict) -> None:
    _file(state_dir).write_text(json.dumps(s, indent=1))


def set_anchor(state_dir: Path, block: str, by: str) -> dict:
    """The block where the phase base's place [0, 0] goes (the bus, row 0). The operator sets it with the layout."""
    BK.parse(block)
    s = state(state_dir)
    s["anchor"] = BK.normalize([block])[0]
    s["anchor_by"] = by
    _save(state_dir, s)
    return {"anchor": s["anchor"], "blocks": {st["template"]: block_of(s, st["template"]) for st in steps()}}


def steps(phase: int | None = None) -> list:
    out = []
    for ph in book()["phase"]:
        if phase is None or ph["n"] == phase:
            out += [{**st, "phase": ph["n"]} for st in ph.get("steps", [])]
    return out


def set_block(state_dir: Path, template: str, block: str, by: str) -> dict:
    """A step whose block isn't fixed by the base layout (the steam block, by the lake): the operator picks it."""
    st = next((x for x in steps() if x["template"] == template), None)
    if not st or not st.get("world_block"):
        raise ValueError(f"{template} is not a step whose block is chosen per world")
    BK.parse(block)
    s = state(state_dir)
    s.setdefault("blocks", {})[template] = BK.normalize([block])[0]
    _save(state_dir, s)
    return {"template": template, "block": s["blocks"][template]}


def block_of(s: dict, template: str) -> str | None:
    fixed = (s.get("blocks") or {}).get(template)
    if fixed:
        return fixed
    t = TP.load(template)
    if not s.get("anchor") or "place" not in t:
        return None
    col, row = t["place"]
    ax, ay = BK.parse(s["anchor"])
    return BK.name_of(ax + col, ay + row)


def _plan_for(template: str, block: str) -> dict | None:
    """The newest plan placed from this template in this block."""
    found = None
    for p in PL._load().values():
        if p.get("template") == template and TP.plan_block(p) == block:
            if not found or p.get("created_tick", 0) >= found.get("created_tick", 0):
                found = p
    return found


def _running(d, block: str) -> dict:
    x0, y0, x1, y1 = BK.bounds(block)
    r = d.lua(RUNNING_LUA.format(x0=x0 + 2, y0=y0 + 2, x1=x1 - 2, y1=y1 - 2))
    return r if isinstance(r, dict) else {}


def step_state(d, s: dict, st: dict, ports: bool = False) -> dict:
    block = block_of(s, st["template"])
    row = {"phase": st["phase"], "template": st["template"], "block": block,
           "taken_by": (s.get("taken") or {}).get(st["template"])}
    if not block:
        return {**row, "state": "no block yet (the operator sets it: fac_playbook anchor)"}
    plan = _plan_for(st["template"], block)
    if not plan:
        return {**row, "state": "not started"}
    ps = PL.plan_status(d, plan["id"])
    missing = sum((ps.get("missing") or {}).values())
    foreign = len(TG.foreign(d, plan))
    run = _running(d, block)
    row.update({"plan_id": plan["id"], "built": ps.get("built"), "missing": missing, "foreign": foreign,
                "machines": run.get("machines", 0), "working": run.get("working", 0)})
    if missing or foreign:
        row["state"] = "building"
    elif run.get("machines") and run.get("working", 0) * 2 >= run["machines"]:
        row["state"] = "running"
    else:
        row["state"] = "built, not running"
    if row["state"] != "running" and ports:
        try:
            row["ports"] = PC.short(check_ports(d, s, st["template"]))
        except Exception as exc:                      # a status row must not fail on the port check
            row["ports"] = {"error": str(exc)[:200]}
    return row


def check_ports(d, s: dict, template: str) -> dict:
    """Each input port of a placed step against what the template says it carries (scripts/port_check.py)."""
    block = block_of(s, template)
    if not block:
        raise ValueError(f"{template} has no block yet")
    return PC.check(d, template, block, _ports(s, TP.load(template), block))


def ports_near(d, state_dir: Path, pos: dict, radius: float = 8) -> list:
    """Port checks for input ports within radius of pos, on steps already placed (a belt job ending at one)."""
    s = state(state_dir)
    out = []
    for st in steps():
        block = block_of(s, st["template"])
        if not block or not _plan_for(st["template"], block):
            continue
        ps = [p for p in _ports(s, TP.load(st["template"]), block) if p["dir"] == "in"
              and abs(p["x"] - pos["x"]) <= radius and abs(p["y"] - pos["y"]) <= radius]
        if ps:
            res = PC.check(d, st["template"], block, ps)
            out += [{"template": st["template"], **r} for r in res["ports"]]
    return out


def status(d, state_dir: Path) -> dict:
    s = state(state_dir)
    rows = [step_state(d, s, st, ports=True) for st in steps()]
    done = sum(1 for r in rows if r["state"] == "running")
    return {"anchor": s.get("anchor"), "steps": rows, "running": done, "of": len(rows),
            "how": "fac_playbook next: the next step as a brief (block, template, ports, materials, commands, check)"}


def take(state_dir: Path, controller: str, template: str) -> dict:
    if template not in {st["template"] for st in steps()}:
        raise ValueError(f"{template} is not a playbook step (fac_playbook status lists them)")
    s = state(state_dir)
    other = (s.get("taken") or {}).get(template)
    if other and other != controller:
        raise ValueError(f"{template} is {other}'s step; take another (fac_playbook next skips it)")
    s.setdefault("taken", {})[template] = controller
    _save(state_dir, s)
    return {"taken": template, "by": controller, "block": block_of(s, template)}


def _ports(s: dict, t: dict, block: str) -> list:
    x0, y0 = BK.bounds(block)[:2]
    out = []
    for p in t.get("ports", []):
        other = p.get("to") or p.get("from") or ""
        try:
            ob = block_of(s, other) if other.startswith("p") and "approach" not in other and TP._file(other) else None
        except Exception:
            ob = None
        out.append({"name": p["name"], "x": x0 + p["x"], "y": y0 + p["y"], "flow": p["flow"], "dir": p["dir"],
                    "carries": p.get("carries", []),
                    ("to" if p["dir"] == "out" else "from"): (f"{other} ({ob})" if ob else "outside the base: your belt"
                                                             + (f" (Nilaus routes it via {other})" if "approach" in other else "")),
                    "note": p.get("note", "")})
    return out


def brief(d, state_dir: Path, template: str) -> dict:
    s = state(state_dir)
    st = next((x for x in steps() if x["template"] == template), None)
    if not st:
        raise ValueError(f"{template} is not a playbook step")
    t = TP.load(template)
    block = block_of(s, template)
    row = step_state(d, s, st, ports=True)
    bp, skipped = TP.buildable(d, TP.decode(t["string"]))
    ports = _ports(s, t, block)
    outside = [p for p in ports if p["dir"] == "in" and "outside" in (p.get("from") or "")]
    for p in outside:
        p["feed"] = ("yours to build: an offshore pump at the lake, then fac_place_pipe from it to this tile "
                     "(into_underground=true)" if "water" in p["carries"] else
                     "yours to build: from the mines (or the bus edge) to this tile, arriving flowing " + p["flow"])
    x0, y0 = BK.bounds(block)[:2]
    power = {**t["power"], "x": x0 + t["power"]["x"], "y": y0 + t["power"]["y"]} if t.get("power") else None
    do = []
    if row["state"] == "not started":
        do += [f"fac_playbook take {template} (so the other lead builds something else)",
               f"fac_place_template name={template} block={block} (lays the whole block as ghosts)",
               "fac_build_plan with the plan id it returns, on a body carrying the bill of materials "
               "(fetch it from the kit chests: fac_stocks)"]
    elif row["state"] == "building":
        do += [f"fac_plan_status {row['plan_id']}: place every missing part at its tile and direction"
               + (", and pick up the foreign entities it lists (nothing but the template goes inside the block)"
                  if row.get("foreign") else ""),
               f"fac_build_plan {row['plan_id']} again fills the remaining ghosts"]
    if power and template == "nilaus-steam-power":
        do.append(f"power: this block makes it; pole lines from its power point ({power['x']}, {power['y']}) "
                  "to every other block's power point")
    elif power:
        do.append(f"power: a pole line to the block's power point ({power['x']}, {power['y']}): big poles to cross "
                  "distance, medium poles near the block and among drills (a big pole powers only a 4x4 square)")
    if outside:
        do.append(f"feed: {st.get('feed') or 'belts from outside the base to the input ports marked outside'} "
                  f"({len(outside)} ports; each takes only what it carries, so one belt per item), then "
                  f"fac_check_ports {template}")
    do.append("the blocks next door connect by themselves (underground pairs under the street, one end in each "
              "template): build no belts between playbook blocks")
    return {"step": template, "phase": st["phase"], "block": block, "state": row["state"],
            "title": t.get("title"), "description": (t.get("description") or "").strip(),
            "plan_id": row.get("plan_id"), "ports": ports, "power": power,
            "bill_of_materials": TP._bom(bp["entities"]), **({"left_out": skipped} if skipped else {}),
            "do": do,
            "done_when": f"fac_plan_status {row.get('plan_id') or '<plan id>'}: nothing missing, nothing foreign; "
                         "every port that carries something from a block next door, or from outside, is fed "
                         "(fac_trace_belt); fac_playbook status shows the step running (half its machines working "
                         "with no hands)",
            "rule": "Build the template as drawn. Don't add, filter, rotate or remove anything inside the block: "
                    "a template part that looks wrong is the input that is wrong (a missing feed, a lane, power). "
                    "Fix the feed, not the block."}


def next_step(d, state_dir: Path, controller: str) -> dict:
    s = state(state_dir)
    if not s.get("anchor"):
        return {"next": None, "why": "the operator hasn't set the playbook's anchor block yet"}
    for st in steps():
        owner = (s.get("taken") or {}).get(st["template"])
        if owner and owner != controller:
            continue
        row = step_state(d, s, st)
        if row["state"] != "running":
            return brief(d, state_dir, st["template"])
    return {"next": None, "why": "every step of the playbook runs; the next phase's steps aren't written yet"}
