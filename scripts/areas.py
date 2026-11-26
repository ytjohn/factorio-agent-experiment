"""Production areas: is each part of the factory dependable?

A lead's success used to be "the wiring commitment is done". Sessions 18-24 showed where that leads: the
green science corner was repaired every session, packs moved for a while, and it never ran on its own
(30 belt lines in the corner, 13 of them dead). An area record changes the question to "does this area run
unattended at its target rate?", measured, not reported:

  output         what the area's own machines finished between checkpoints (products_finished deltas,
                 times the recipe's yield of the area's product), per minute
  hands          body jobs inside the area in the same window that feed, empty or refuel it
                 (MANUAL_TOOLS: insert, deposit, collect, extract, refuel, upkeep, scoop...)
  repairs        build jobs inside the area (place, belts, rotate, pickup...) in the current session

  status         unattended    output >= WORKING_SHARE of target, no hands in this window or the one before
                 assisted      output >= WORKING_SHARE of target, with hands
                 below_target  output between STALLED_SHARE and WORKING_SHARE of target
                 stalled       output under STALLED_SHARE of target
                 regressed     below_target or stalled after having worked (unattended or assisted)
                               at an earlier checkpoint; stays until the area works again
                 commissioning a parallel replacement being built and tested (measured, not judged)
                 retired       replaced; its machines may be picked up without counting as removals

  mode           repair or replace, chosen by the owner (fac_area decide). A REDESIGN REVIEW is due when the
                 area had repair work in REVIEW_AFTER sessions without one unattended checkpoint since the
                 last decision: the owner chooses again, saying why. A repair chosen at a review gets one
                 session; if the review comes back with no unattended checkpoint since, repair is closed and
                 the choice is replace. No review while mode is replace and a replacement area is defined
                 (the old area is kept running while it is built, however long that takes). A replace with
                 no replacement defined is flagged (REPLACEMENT NOT DEFINED) from the first checkpoint, and
                 after the session it was chosen in the review comes back: define the replacement, or
                 choose repair if it is open. A replace made while repair was closed keeps it closed.
                 A replacement must not overlap the area it replaces (define refuses it; one drawn
                 before that rule is flagged OVERLAPS and doesn't count).

Replacement: define a new area with stage commissioning and replaces=<old>, built beside the old one
(which keeps running). When the new one runs unattended at a checkpoint, switch over: the old one is
retired. A replacement that hasn't run unattended after COMMISSION_SESSIONS finished sessions is reviewed
itself (COMMISSIONING OVERDUE): keep building it (repair: one more session) or abandon it (replace: it is
retired and the old area's review comes back). Sessions 33-38: five replacements sat in commissioning for
35-64 checkpoints with zero output, because defining one ended the old area's reviews. One live replacement
per product; replacing a replacement takes the operator.

State: state/<world>/areas.json. Recorded at each checkpoint (record), snapshot reset at session start.
"""

import json
import threading
import time
from pathlib import Path

import blocks as BK

WORKING_SHARE = 0.8
STALLED_SHARE = 0.25
REVIEW_AFTER = 2
COMMISSION_SESSIONS = 2     # finished sessions a replacement gets to run unattended before its own review
MIN_WINDOW_S = 120
HISTORY_KEEP = 80
STAGES = ("active", "commissioning", "retired")   # and "archived": retired with nothing left standing
MODES = ("repair", "replace")
KINDS = ("production", "mall", "workshop")
# A mall and a workshop make the items blocks are built from; a mall is fed by belts (judged like production), a
# workshop by bodies (hands expected). Neither feeds science (the user): a science area makes its own.
CONSTRUCTION = {"iron-gear-wheel", "inserter", "burner-inserter", "fast-inserter", "long-handed-inserter",
                "transport-belt", "underground-belt", "splitter", "small-electric-pole", "medium-electric-pole",
                "pipe", "pipe-to-ground", "stone-furnace", "assembling-machine-1", "assembling-machine-2",
                "electric-mining-drill", "wooden-chest", "iron-chest"}

MANUAL = {"insert", "deposit", "collect", "extract", "fetch", "refuel", "upkeep", "keep_fueled", "load_labs", "scoop",
          "smelt", "workshop_load", "workshop_collect"}
REPAIR = {"place", "place_many", "place_belt", "place_underground", "rotate", "pickup", "set_recipe",
          "set_inserter_filter", "set_splitter", "build_plan", "build_drill", "place_pole_line"}


# ------------------------------------------------------------------ storage
def _file(state_dir: Path) -> Path:
    return Path(state_dir) / "areas.json"


def load(state_dir: Path) -> dict:
    p = _file(state_dir)
    if not p.exists():
        return {"areas": {}}
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError:
        return {"areas": {}}
    _link_replacements(data)
    return data


def _overlap(b1: list, b2: list) -> bool:
    """Two [x1,y1,x2,y2] rectangles share some area (touching edges don't count)."""
    ax1, ax2 = sorted((b1[0], b1[2])); ay1, ay2 = sorted((b1[1], b1[3]))
    bx1, bx2 = sorted((b2[0], b2[2])); by1, by2 = sorted((b2[1], b2[3]))
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def boxes_overlap(boxes1: list, boxes2: list) -> bool:
    return any(_overlap(p, q) for p in boxes1 or [] for q in boxes2 or [])


def _link_replacements(data: dict) -> None:
    """replaced_by on each old area: the live (not retired) area that replaces it, if any. One whose boxes cover
    the old area's is not a parallel section (session 30: green-science-2 was drawn over green's own machines):
    it is marked overlaps_replaced and doesn't count (the old area gets overlapped_by instead)."""
    areas = data.get("areas") or {}
    for a in areas.values():
        for k in ("replaced_by", "overlapped_by", "overlaps_replaced"):
            a.pop(k, None)
    for n, a in areas.items():
        old = areas.get(a.get("replaces") or "")
        if old is None or a.get("stage") == "retired":
            continue
        if boxes_overlap(a.get("boxes"), old.get("boxes")):
            a["overlaps_replaced"] = True
            old["overlapped_by"] = n
        else:
            old["replaced_by"] = n


_SAVE_LOCK = threading.Lock()


def save(state_dir: Path, data: dict) -> None:
    p = _file(state_dir)
    with _SAVE_LOCK:
        tmp = p.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, indent=1))
        tmp.replace(p)


def in_boxes(boxes: list, x: float, y: float) -> bool:
    return any(min(b[0], b[2]) <= x <= max(b[0], b[2]) and min(b[1], b[3]) <= y <= max(b[1], b[3]) for b in boxes or [])


def area_at(data: dict, x: float, y: float, stages=("active", "commissioning")) -> str | None:
    for name, a in data.get("areas", {}).items():
        if a.get("stage", "active") in stages and in_boxes(a.get("boxes"), x, y):
            return name
    return None


# ------------------------------------------------------------------ definitions and decisions
def define(state_dir: Path, by: str, name: str, title: str | None, products: dict | None, boxes: list | None,
           owner: str | None, inputs: list | None, outputs: list | None, stage: str | None,
           replaces: str | None, blocks: list | None = None, kind: str | None = None) -> dict:
    data = load(state_dir)
    a = data["areas"].get(name) if name else None
    if a is not None and a.get("stage") == "archived":
        raise ValueError(f"{name} is archived (retired and picked up): use a new name")
    new = a is None
    bs = BK.load(state_dir)
    missing = []
    if not name or not name.replace("-", "").replace("_", "").isalnum():
        missing.append("name (letters, digits and dashes, e.g. green-science-2)")
    if new and not products:
        missing.append("products ({item: target per min})")
    if new and not (boxes or blocks):
        missing.append("blocks ([\"NN73\"], or up to 4 forming a rectangle; fac_blocks shows them)" if bs["enforce"] != "off"
                       else "boxes ([[x1,y1,x2,y2], ...])")
    if missing:
        raise ValueError(("a new area needs " if new else "") + "; ".join(missing)
                         + (". All of them in one call" if len(missing) > 1 else ""))
    if stage == "retired" and by != "operator":
        raise ValueError("an area is retired by fac_area switch, once its replacement runs unattended")
    if blocks is not None:
        blocks = BK.normalize(blocks)
        boxes = BK.area_boxes(blocks)
        cl = BK.claims(data)
        for b in blocks:
            if bs["kinds"].get(b) == "bus":
                raise ValueError(f"{b} is the bus (belts only): pick a free block beside it (fac_blocks)")
            if bs["kinds"].get(b) == "kit":
                raise ValueError(f"{b} is the kit depot (the build materials' chests), not a production area")
            if bs["kinds"].get(b) == "starter" and bs["enforce"] != "off":
                raise ValueError(f"{b} is in the starter district: a new area goes in a free block (fac_blocks), "
                                 "so the starter keeps running until it is replaced")
            if b in cl and cl[b][0] != name:
                raise ValueError(f"{b} belongs to area {cl[b][0]} ({cl[b][1]})")
    elif boxes is not None and bs["enforce"] != "off":
        outside = sorted({BK.block_at(x, y) for b in boxes for x, y in ((b[0], b[1]), (b[2] - 0.5, b[3] - 0.5))}
                         - {n for n, k in bs["kinds"].items() if k == "starter"})
        if outside:
            raise ValueError(f"boxes reach {', '.join(outside)}, outside the starter district: areas there are "
                             "defined by blocks (blocks=[...], fac_blocks), not boxes")
    if new:
        a = {"name": name, "title": title or name, "stage": stage or "active", "mode": "repair",
             "owner": owner or by, "products": {}, "boxes": [], "inputs": [], "outputs": [], "history": [],
             "decisions": [], "created": round(time.time()), "created_by": by}
    if products is not None:
        bad = [k for k, v in products.items() if not isinstance(v, (int, float)) or v <= 0]
        if bad or not products:
            raise ValueError("products: {item: target per minute > 0}")
        a["products"] = {k: float(v) for k, v in products.items()}
    if boxes is not None:
        if not boxes or any(len(b) != 4 for b in boxes):
            raise ValueError("boxes: [[x1,y1,x2,y2], ...], each a rectangle in tile coordinates")
        a["boxes"] = [[float(v) for v in b] for b in boxes]
    if blocks is not None:
        a["blocks"] = blocks
    if kind is not None:
        if kind not in KINDS:
            raise ValueError(f"kind: {', '.join(KINDS)}")
        if (replaces or a.get("replaces")) and kind == "workshop":
            raise ValueError("a replacement is fully automated: production or mall, not a workshop")
        a["kind"] = kind
    if title:
        a["title"] = title
    if owner:
        a["owner"] = owner
    if inputs is not None:
        a["inputs"] = [str(s)[:160] for s in inputs][:8]
    if outputs is not None:
        a["outputs"] = [str(s)[:160] for s in outputs][:8]
    if stage:
        if stage not in STAGES:
            raise ValueError(f"stage: one of {', '.join(STAGES)}")
        # commissioning is a replacement under test; anything else is judged as built (session 34: a new circuit
        # block defined as commissioning was never measured against running unattended, so no review could come)
        if stage == "commissioning" and not (replaces or a.get("replaces")):
            stage = "active"
        a["stage"] = stage
    if replaces:
        if replaces not in data["areas"] or replaces == name:
            raise ValueError(f"replaces: no area {replaces!r}")
        target = data["areas"][replaces]
        if by != "operator" and (target.get("replaces") or target.get("was")):
            raise ValueError(f"{replaces} is itself a replacement ({target.get('replaces') or target.get('was')} "
                             "came first): replacing a replacement takes the operator. Make this one run, or ask "
                             "the operator (fac_message) with what went wrong twice")
        rival = [o["name"] for o in data["areas"].values()
                 if o.get("stage") == "commissioning" and o["name"] != name
                 and set(o.get("products") or {}) & set(products or a.get("products") or {})]
        if rival:
            raise ValueError(f"{', '.join(rival)} already replaces something making the same product and isn't "
                             "running yet: one replacement per product at a time. Finish it (or abandon it at its "
                             "review) first")
        a["replaces"] = replaces
    if (replaces or boxes is not None) and a.get("replaces") in data["areas"] \
            and boxes_overlap(a["boxes"], data["areas"][a["replaces"]].get("boxes")):
        old = data["areas"][a["replaces"]]
        raise ValueError(
            f"{name}'s boxes overlap {old['name']}'s ({old.get('boxes')}): a replacement is a parallel section on "
            f"clear ground beside the old one, with its own machines, so the old one keeps running until the switch. "
            "Give it boxes that don't overlap (fac_find_spot for clear ground).")
    if replaces:
        a["stage"] = stage or ("commissioning" if new else a["stage"])
    data["areas"][name] = a
    save(state_dir, data)
    return {k: v for k, v in a.items() if k not in ("history", "snapshot")}


def decide(state_dir: Path, by: str, name: str, choice: str, why: str) -> dict:
    if choice not in MODES:
        raise ValueError(f"choice: {' or '.join(MODES)}")
    if not why or len(why.strip()) < 10:
        raise ValueError("why: say what makes this the right choice (what was tried, what will be different)")
    data = load(state_dir)
    a = data["areas"].get(name)
    if not a:
        raise ValueError(f"no area {name!r}")
    session = session_start(state_dir)
    at_review = review_due(a, session)
    if a.get("stage") == "commissioning":
        a.setdefault("decisions", []).append({"t": round(time.time()), "by": by, "choice": choice, "why": why[:400],
                                              "at_review": at_review, "session": session})
        if choice == "replace":                    # abandon this replacement
            a.update(stage="retired", retired={"t": round(time.time()), "by": by, "for": None, "abandoned": True,
                                                "was_replacing": a.get("replaces")})
            save(state_dir, data)
            return {"area": name, "abandoned": True, "next": (
                f"{name} is retired (its parts may be picked up without counting as removals). "
                f"{a.get('replaces')} is back to its own review: repair it, or replace it with one design that "
                "will run (a playbook template where one fits)")}
        save(state_dir, data)
        return {"area": name, "keep_building": True, "next": (
            "keep building: it must run unattended at a checkpoint by the end of next session, or the review "
            "comes back")}
    if choice == "replace" and a.get("mode") == "replace" and not a.get("replaced_by"):
        raise ValueError(
            f"{name} is already replace, and no area replaces it yet. The next step is the replacement itself: "
            f"fac_area define a new area (stage commissioning, replaces={name}, its boxes beside this one, its "
            "products), then build it fully automated while this one keeps running.")
    if choice == "repair" and repair_closed(a):
        raise ValueError(
            f"repair is closed for {name}: it was chosen at the last review and the area still hasn't run "
            "unattended. Choose replace: build a parallel, fully automated section beside it (fac_area define "
            f"stage commissioning, replaces={name}) while the old one keeps running, and switch when the new "
            "one runs unattended.")
    closed = choice == "replace" and repair_closed(a)
    a["mode"] = choice
    a.setdefault("decisions", []).append({"t": round(time.time()), "by": by, "choice": choice, "why": why[:400],
                                          "at_review": at_review, "session": session, "repair_closed": closed})
    save(state_dir, data)
    return {"area": name, "mode": choice, "next": (
        "replace: now define the new area beside this one (fac_area define, stage commissioning, replaces=" + name +
        ", boxes, products), build it while this one keeps running, and switch when it runs unattended at a "
        "checkpoint. Until it is defined this area is flagged REPLACEMENT NOT DEFINED, and next session the "
        "review comes back"
        if choice == "replace" else
        "repair: success is this area running unattended at its target at a checkpoint; " + (
            "chosen at a review, so the review comes back next session unless it runs unattended in this one"
            if at_review else f"another review comes after {REVIEW_AFTER} sessions of repairs without that"))}


def switch(state_dir: Path, by: str, name: str) -> dict:
    data = load(state_dir)
    new = data["areas"].get(name)
    if not new or not new.get("replaces"):
        raise ValueError(f"{name!r} is not a replacement area (define it with replaces=<old area>)")
    if new.get("overlaps_replaced"):
        raise ValueError(f"{name}'s boxes overlap {new['replaces']}'s: it measures the old machines, so it can't take "
                         "over from them. Move its boxes onto its own machines (fac_area define name, boxes)")
    last = (new.get("history") or [{}])[-1]
    running = last.get("running") if last.get("status") == "commissioning" else last.get("status")
    if running != "unattended":
        raise ValueError(f"{name} has not run unattended at a checkpoint yet (last: {running or 'not measured'}); "
                         "switch over once it does, so the old area keeps the labs fed meanwhile")
    old_name = new["replaces"]
    old = data["areas"].pop(old_name)
    # the name moves to the new area, so notes and reports keep meaning the working one; the old one is kept
    # as <name>-old-<date>, retired (session 30, the user: names should stay stable as areas are replaced)
    stamp = time.strftime("%m%d")
    retired_name = f"{old_name}-old-{stamp}"
    i = 2
    while retired_name in data["areas"]:
        retired_name, i = f"{old_name}-old-{stamp}-{i}", i + 1
    old.update(name=retired_name, stage="retired",
               retired={"t": round(time.time()), "by": by, "for": old_name, "was": old_name})
    data["areas"].pop(name)
    new.update(name=old_name, stage="active", was=name, switched={"t": round(time.time()), "by": by, "from": name})
    new.pop("replaces", None)
    data["areas"][old_name] = new
    data["areas"][retired_name] = old
    save(state_dir, data)
    return {"switched": f"{name} is now {old_name}", "retired": retired_name,
            "next": f"pick up {retired_name}'s machines and belts when its output is no longer needed: inside a retired "
                    "area that isn't counted as removing working production. Once nothing is left there it is archived "
                    "and its ground is free"}


def in_retired(data: dict, x: float, y: float) -> bool:
    return area_at(data, x, y, stages=("retired",)) is not None


# ------------------------------------------------------------------ measuring
MEASURE_LUA = """
local q=helpers.json_to_table([==[QUERY]==]) local s=game.surfaces[1]
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
local function recipe(e)
  local ok,rc=pcall(function() return e.get_recipe() end)
  if (not ok or not rc) and e.type=='furnace' and e.previous_recipe then rc=e.previous_recipe.name end
  if not rc then return nil end
  if type(rc)=='string' then rc=prototypes.recipe[rc] end
  return rc
end
local out={}
for name,boxes in pairs(q) do
  local seen={} local ms={}
  for _,b in pairs(boxes) do
    for _,e in pairs(s.find_entities_filtered{area={{math.min(b[1],b[3]),math.min(b[2],b[4])},{math.max(b[1],b[3]),math.max(b[2],b[4])}},
                                               type={'assembling-machine','furnace'}}) do
      if not seen[e.unit_number] then seen[e.unit_number]=true
        local rc=recipe(e) local prod={}
        if rc then for _,p in pairs(rc.products) do if p.type=='item' then prod[p.name]=(p.amount or p.amount_max or 1) end end end
        ms[#ms+1]={u=e.unit_number, n=e.products_finished, prod=prod, st=names[e.status] or tostring(e.status)}
      end
    end
  end
  out[name]=ms
end
rcon.print(helpers.table_to_json(out))
"""


def _measure_machines(d, data: dict, names: list) -> dict:
    q = {n: data["areas"][n]["boxes"] for n in names}
    if not q:
        return {}
    r = d.lua(MEASURE_LUA.replace("QUERY", json.dumps(q))) or {}
    return {n: (r.get(n) if isinstance(r.get(n), list) else []) for n in names}


def _job_points(j: dict) -> list:
    """Where a logged job touched the world: its position args and, for refuel rounds, each spot refuelled."""
    a, r = j.get("args") or {}, j.get("result") or {}
    pts = []
    for k in ("position", "entrance", "exit"):
        p = a.get(k)
        if isinstance(p, dict) and "x" in p:
            pts.append(p)
    for p in (a.get("positions") or []) + (a.get("waypoints") or []):
        if isinstance(p, dict) and "x" in p:
            pts.append(p)
    if isinstance(r, dict):
        for det in r.get("details") or []:
            p = det.get("at") if isinstance(det, dict) else None
            if isinstance(p, dict) and "x" in p:
                pts.append(p)
    return pts


def job_counts(jobs: list, boxes: list, since: float, kinds: set) -> dict:
    """Jobs of the given tools done (or partly done) inside the boxes since `since`, by tool."""
    out: dict = {}
    for j in jobs:
        if j.get("t", 0) < since or j.get("tool") not in kinds or j.get("state") not in ("done", "failed"):
            continue
        if j.get("state") == "failed" and j.get("tool") in MANUAL:
            continue
        if any(in_boxes(boxes, p["x"], p["y"]) for p in _job_points(j)):
            out[j["tool"]] = out.get(j["tool"], 0) + 1
    return out


def is_science(a: dict) -> bool:
    return a.get("kind", "production") == "production" and any(p.endswith("-science-pack") for p in a.get("products") or {})


def construction_fed(jobs: list, a: dict, since: float, data: dict) -> dict:
    """Construction items (what a mall or workshop makes) put into a science area by hand: {item: count}."""
    if not is_science(a):
        return {}
    made = set(CONSTRUCTION)
    for o in (data.get("areas") or {}).values():
        if o.get("kind") in ("mall", "workshop"):
            made |= set(o.get("products") or {})
    out: dict = {}
    for j in jobs:
        if j.get("t", 0) < since or j.get("tool") not in ("deposit", "insert") or j.get("state") != "done":
            continue
        item = (j.get("args") or {}).get("item")
        if item in made and any(in_boxes(a["boxes"], p["x"], p["y"]) for p in _job_points(j)):
            n = int((j.get("args") or {}).get("count") or 1)
            out[item] = out.get(item, 0) + n
    return out


def read_jobs(state_dir: Path, since: float) -> list:
    p = Path(state_dir) / "jobs.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            continue
        if j.get("t", 0) >= since:
            out.append(j)
    return out


def classify(rates: dict, targets: dict, hands: int, history: list, stage: str = "active",
             kind: str = "production") -> dict:
    """Status from output against target and hands; regressed if it worked at an earlier checkpoint. A workshop
    is hand-fed by design: it is only making or idle."""
    if stage == "retired":
        return {"status": "retired", "share": None}
    if kind == "workshop":
        return {"status": "workshop", "running": "making" if any(v > 0 for v in rates.values()) else "idle",
                "share": None}
    shares = [min(rates.get(item, 0.0) / t, 9.9) for item, t in targets.items() if t > 0]
    share = min(shares) if shares else 0.0
    if share >= WORKING_SHARE:
        # Unattended = sustained: no hands in this window AND the one before. A window right after bodies
        # stocked the buffers runs on what they brought (session 25's end: green read 'unattended' for the
        # 16 minutes after the leads stopped, on chests they had just filled).
        prev = history[-1] if history else None
        clean_before = prev is not None and not (prev.get("hands") or {})
        status = "unattended" if hands == 0 and clean_before else "assisted"
    else:
        status = "below_target" if share >= STALLED_SHARE else "stalled"
        # it worked at an earlier checkpoint and doesn't now: regressed, until it works again
        if stage == "active" and any(h.get("status") in ("unattended", "assisted") for h in history):
            status = "regressed"
    if stage == "commissioning":
        return {"status": "commissioning", "running": status, "share": round(share, 2)}
    return {"status": status, "share": round(share, 2)}


def measure(d, state_dir: Path, now: float | None = None, names: list | None = None) -> dict:
    """Each area's output, hands and machines since its snapshot (not stored)."""
    now = now or time.time()
    data = load(state_dir)
    live = [n for n, a in data["areas"].items() if a.get("stage", "active") not in ("retired", "archived") and (names is None or n in names)]
    ms = _measure_machines(d, data, live)
    snap_t = min((data["areas"][n].get("snapshot") or {}).get("t", now) for n in live) if live else now
    jobs = read_jobs(state_dir, min(snap_t, now - 6 * 3600))
    start = session_start(state_dir)
    out = {}
    for n in live:
        a = data["areas"][n]
        snap = a.get("snapshot") or {}
        dt = now - snap.get("t", now)
        prev = {str(k): v for k, v in (snap.get("crafts") or {}).items()}
        rates: dict = {item: 0.0 for item in a["products"]}
        statuses: dict = {}
        for m in ms.get(n, []):
            statuses[m["st"]] = statuses.get(m["st"], 0) + 1
            before = prev.get(str(m["u"]), 0)
            done = max(0, (m.get("n") or 0) - before)
            for item, amount in (m.get("prod") or {}).items():
                if item in rates:
                    rates[item] += done * float(amount)
        if dt >= MIN_WINDOW_S:
            rates = {k: round(v / (dt / 60), 1) for k, v in rates.items()}
        else:
            rates = None
        hands = job_counts(jobs, a["boxes"], snap.get("t", now), MANUAL)
        repairs = job_counts(jobs, a["boxes"], start or now, REPAIR)
        fed = construction_fed(jobs, a, snap.get("t", now), data)
        out[n] = {"t": round(now), "window_min": round(dt / 60, 1) if dt else 0, "rates": rates,
                  "hands": hands, "hands_n": sum(hands.values()), "repairs_this_session": sum(repairs.values()),
                  "machines": statuses, "crafts": {str(m["u"]): m.get("n") or 0 for m in ms.get(n, [])},
                  **({"construction_fed": fed} if fed else {})}
    return out


def session_start(state_dir: Path) -> float | None:
    try:
        return json.loads((Path(state_dir) / "session.json").read_text()).get("started")
    except (OSError, json.JSONDecodeError):
        return None


def snapshot(d, state_dir: Path) -> None:
    """Start a fresh measuring window for every area (session start: overnight hours aren't one window)."""
    data = load(state_dir)
    m = measure(d, state_dir)
    now = round(time.time())
    for n, r in m.items():
        data["areas"][n]["snapshot"] = {"t": now, "crafts": r["crafts"]}
    save(state_dir, data)


def record(d, state_dir: Path) -> dict:
    """At a checkpoint: measure every area, classify, append to its history, start the next window."""
    m = measure(d, state_dir)
    data = load(state_dir)
    start = session_start(state_dir)
    for n, r in m.items():
        a = data["areas"][n]
        if r["rates"] is None:
            continue
        c = classify(r["rates"], a["products"], r["hands_n"], a.get("history") or [], a.get("stage", "active"),
                     a.get("kind", "production"))
        entry = {"t": r["t"], "session": start, "window_min": r["window_min"], "rates": r["rates"],
                 "hands": r["hands"], "repairs_this_session": r["repairs_this_session"], "machines": r["machines"],
                 **({"construction_fed": r["construction_fed"]} if r.get("construction_fed") else {}), **c}
        a.setdefault("history", []).append(entry)
        a["history"] = a["history"][-HISTORY_KEEP:]
        a["snapshot"] = {"t": r["t"], "crafts": r["crafts"]}
    try:
        sup = [n for n, a in data["areas"].items() if a.get("kind") in ("mall", "workshop")
               and a.get("stage", "active") in ("active", "commissioning")]
        for n, k in _leaks(d, data, sup).items():
            data["areas"][n]["leaks"] = k
    except Exception:
        pass
    try:
        for n, left in _standing(d, data, [n for n, a in data["areas"].items() if a.get("stage") == "retired"]).items():
            if left == 0:
                data["areas"][n]["stage"] = "archived"
                data["areas"][n]["archived"] = round(time.time())
    except Exception:
        pass
    save(state_dir, data)
    return data


STANDING_LUA = """
local s=game.surfaces[1] local out={}
local T={'assembling-machine','furnace','mining-drill','lab','inserter','container','boiler','generator'}
for n,boxes in pairs(helpers.json_to_table([==[QUERY]==])) do
  local c=0 for _,b in pairs(boxes) do c=c+s.count_entities_filtered{area={{b[1],b[2]},{b[3],b[4]}},force='player',type=T} end
  out[n]=c
end
rcon.print(helpers.table_to_json(out))
"""


LEAKS_LUA = """
local s=game.surfaces[1] local out={}
local function inside(boxes,p) for _,b in pairs(boxes) do if p.x>=b[1] and p.x<b[3] and p.y>=b[2] and p.y<b[4] then return true end end return false end
for n,boxes in pairs(helpers.json_to_table([==[QUERY]==])) do
  local c=0 local seen={}
  for _,b in pairs(boxes) do
    for _,i in pairs(s.find_entities_filtered{area={{b[1]-3,b[2]-3},{b[3]+3,b[4]+3}},type='inserter',force='player'}) do
      local k=i.position.x..','..i.position.y
      if not seen[k] then seen[k]=true
        local t=i.drop_target
        local onbelt=t and t.valid and (t.type=='transport-belt' or t.type=='underground-belt' or t.type=='splitter')
        if inside(boxes,i.pickup_position) and (onbelt or not inside(boxes,i.drop_position)) then c=c+1 end
      end
    end
  end
  out[n]=c
end
rcon.print(helpers.table_to_json(out))
"""


def _leaks(d, data: dict, names: list) -> dict:
    """Inserters taking from inside a mall's or workshop's boxes and dropping outside them or onto any belt: its output
    feeding a line (session 33: a workshop parts chest unloaded onto a belt to the science block, inside the block)."""
    if not names:
        return {}
    q = {n: data["areas"][n]["boxes"] for n in names}
    return d.lua(LEAKS_LUA.replace("QUERY", json.dumps(q))) or {}


def _standing(d, data: dict, names: list) -> dict:
    """Machines still standing in each named area's boxes."""
    if not names:
        return {}
    q = {n: data["areas"][n]["boxes"] for n in names}
    return d.lua(STANDING_LUA.replace("QUERY", json.dumps(q))) or {}


# ------------------------------------------------------------------ judging and the assessment
def sessions_without_unattended(a: dict, current_session: float | None = None) -> int:
    """Finished sessions (since the last decision) with repair work in the area and no unattended checkpoint,
    plus the prior count recorded when the area was set up (if no decision since). The session in progress
    doesn't count yet: it can still reach unattended."""
    last_dec = max((x["t"] for x in a.get("decisions") or []), default=0)
    by_session: dict = {}
    for h in a.get("history") or []:
        if h.get("t", 0) < last_dec or not h.get("session") or h.get("session") == current_session:
            continue
        s = by_session.setdefault(h["session"], {"repairs": 0, "unattended": False})
        s["repairs"] = max(s["repairs"], h.get("repairs_this_session") or 0)
        s["unattended"] = s["unattended"] or h.get("status") == "unattended"
    n = sum(1 for s in by_session.values() if s["repairs"] > 0 and not s["unattended"])
    prior = a.get("prior") or {}
    if not last_dec:
        n += int(prior.get("repair_sessions_without_unattended") or 0)
    return n


def regressions(a: dict) -> int:
    hs = a.get("history") or []
    n = sum(1 for prev, h in zip(hs, hs[1:]) if h.get("status") == "regressed" and prev.get("status") != "regressed")
    return n + int((a.get("prior") or {}).get("regressions") or 0)


def _review_repair_on_trial(a: dict) -> bool:
    """The last decision was a repair chosen at a review, and the area hasn't run unattended since. Once it has
    run unattended the repair worked: later breakdowns get the normal REVIEW_AFTER sessions and repair is open
    again (the user: a mostly automated area needing a few repairs shouldn't be locked out)."""
    last = (a.get("decisions") or [None])[-1]
    if not (last and last.get("choice") == "repair" and last.get("at_review") in (True, "True")):
        return False
    return not any(h.get("status") == "unattended" and h.get("t", 0) >= last["t"] for h in a.get("history") or [])


def review_threshold(a: dict) -> int:
    """Sessions of repair without running unattended before a review: REVIEW_AFTER, but a repair chosen AT a
    review gets one session (session 25: the review was answered 'repair' and would otherwise have bought two
    more sessions of patching)."""
    return 1 if _review_repair_on_trial(a) else REVIEW_AFTER


def _unattended_since(a: dict, t: float) -> bool:
    return any(h.get("status") == "unattended" and h.get("t", 0) >= t for h in a.get("history") or [])


def repair_closed(a: dict) -> bool:
    """A repair chosen at a review had its session, never ran unattended, and the review is back: the next
    choice is replace (the user, after session 28: green was answered 'repair' at two reviews in a row and
    still needed hands). A replace chosen while repair was closed keeps it closed until the area runs
    unattended (session 29: otherwise an unbuilt replace reopens repair)."""
    if _review_repair_on_trial(a):
        return True
    last = (a.get("decisions") or [None])[-1]
    return bool(last and last.get("choice") == "replace" and last.get("repair_closed")
                and not _unattended_since(a, last["t"]))


def replacement_missing(a: dict) -> bool:
    """Mode replace with no live area replacing it, and a checkpoint since the decision (session 29: green was
    set to replace at the session's start, nothing was defined, and the old area was hand-fed all session)."""
    last = (a.get("decisions") or [None])[-1]
    if a.get("stage", "active") != "active" or a.get("mode") != "replace" or a.get("replaced_by"):
        return False
    t = last["t"] if last and last.get("choice") == "replace" else 0
    return any(h.get("t", 0) > t for h in a.get("history") or [])


def _replace_stale(a: dict, current_session: float | None) -> bool:
    """replacement_missing for longer than the session the replace was chosen in."""
    if not replacement_missing(a) or current_session is None:
        return False
    last = (a.get("decisions") or [None])[-1]
    if not last or last.get("choice") != "replace":
        return True
    s = last.get("session")
    return (s != current_session) if s else last["t"] < current_session


def commissioning_overdue(a: dict, current_session: float | None = None) -> bool:
    """A replacement that has had COMMISSION_SESSIONS finished sessions (since it was defined, or since a 'keep
    building' decision: then one) without running unattended at a checkpoint."""
    if a.get("stage") != "commissioning":
        return False
    last_dec = max((x["t"] for x in a.get("decisions") or []), default=0)
    sessions, ran = set(), False
    for h in a.get("history") or []:
        if h.get("t", 0) < last_dec:
            continue
        ran = ran or h.get("running") == "unattended"
        if h.get("session") and h.get("session") != current_session:
            sessions.add(h["session"])
    return not ran and len(sessions) >= (1 if last_dec else COMMISSION_SESSIONS)


def review_due(a: dict, current_session: float | None = None) -> bool:
    """Not for an area being replaced (mode replace, a replacement defined): repairs there keep it running
    while the new section is built, however many sessions that takes (the user: a new area takes time to
    build). A replace with nothing defined for a whole session is reviewed again."""
    if a.get("kind") == "workshop":
        return False
    if a.get("stage") == "commissioning":
        return commissioning_overdue(a, current_session)
    if a.get("stage", "active") == "active" and a.get("mode") == "replace":
        return _replace_stale(a, current_session) and (a.get("history") or [{}])[-1].get("status") != "unattended"
    return a.get("stage", "active") == "active" \
        and sessions_without_unattended(a, current_session) >= review_threshold(a) \
        and (a.get("history") or [{}])[-1].get("status") != "unattended"


REVIEW_TEXT = ("REDESIGN REVIEW DUE: the owner chooses repair or replace (fac_area decide, with why) before more "
               "repair work. Repair means naming what will make it run with no hands that the last repairs didn't; "
               "replace = build a parallel section (fac_area define stage commissioning, replaces={name}) and switch "
               "when it runs unattended.")

REPLACE_TEXT = ("REDESIGN REVIEW DUE, REPAIR CLOSED: repair was chosen at the last review and the area still needs "
                "hands. Replace it: fac_area decide replace, then build a parallel, fully automated section beside "
                "it (fac_area define stage commissioning, replaces={name}) and switch when it runs unattended.")


MISSING_TEXT = ("REPLACEMENT NOT DEFINED: replace was chosen but no area replaces {name} yet, so hand jobs here are "
                "just keeping the old area alive. Define it now (fac_area define, stage commissioning, "
                "replaces={name}, boxes beside this one, products) and build that, fully automated.")

STALE_TEXT = ("REDESIGN REVIEW DUE, REPLACE NOT STARTED: replace was chosen a session ago and no area replaces {name}. "
              "Define the replacement now (fac_area define, stage commissioning, replaces={name}){alt}.")


COMMISSION_TEXT = ("COMMISSIONING OVERDUE: {name} replaces {old} and hasn't run unattended at a checkpoint in "
                   "{n} sessions. The owner decides (fac_area decide {name}): repair = keep building it, naming what "
                   "will make it run (one more session), or replace = abandon it (it is retired; {old}'s own review "
                   "comes back). No new replacement for the same product until this one runs or is abandoned.")


def review_text(a: dict) -> str:
    if a.get("stage") == "commissioning":
        return COMMISSION_TEXT.format(name=a["name"], old=a.get("replaces"),
                                      n=1 if a.get("decisions") else COMMISSION_SESSIONS)
    if a.get("mode") == "replace":
        alt = "" if repair_closed(a) else ", or choose repair (fac_area decide) and name what will make it run with no hands"
        return STALE_TEXT.format(name=a["name"], alt=alt)
    return (REPLACE_TEXT if repair_closed(a) else REVIEW_TEXT).format(name=a["name"])


OVERLAP_TEXT = ("OVERLAPS {old}: its boxes cover {old}'s own machines, so it measures the old area and is not a "
                "parallel section; it doesn't count as {old}'s replacement. Build the replacement on clear ground "
                "beside it and move these boxes there (fac_area define {name}, boxes).")


def _flag(a: dict, session: float | None) -> str:
    """The short tail for the right-now line."""
    if review_due(a, session):
        if a.get("stage") == "commissioning":
            return " COMMISSIONING OVERDUE (keep building or abandon)"
        if a.get("mode") == "replace":
            return " REDESIGN REVIEW DUE (replace not started: define the replacement)"
        return " REDESIGN REVIEW DUE" + (" (repair closed: replace)" if repair_closed(a) else "")
    if replacement_missing(a):
        return " REPLACEMENT NOT DEFINED" + (f" ({a['overlapped_by']} overlaps it)" if a.get("overlapped_by") else "")
    if a.get("overlaps_replaced"):
        return f" OVERLAPS {a.get('replaces')} (not a parallel section)"
    return ""


STATUS_WORDS = {"workshop": "workshop (hand-fed)", "making": "making", "idle": "idle",
                "unattended": "working unattended", "assisted": "working with assistance",
                "below_target": "running below target", "stalled": "stalled", "regressed": "REGRESSED",
                "commissioning": "commissioning", "retired": "retired"}


def assess(a: dict, current: dict | None = None, session: float | None = None) -> str:
    """One line a lead or reviewer can act on: status, output against target, hands, repair record, verdict."""
    hs = a.get("history") or []
    last = hs[-1] if hs else None
    title = a.get("title") or a["name"]
    kind = a.get("kind", "production")
    head = (f"{a['name']} ({title}; {kind + ', ' if kind != 'production' else ''}owner {a.get('owner')}, "
            f"mode {a.get('mode', 'repair')}"
            + (f", blocks {' '.join(a['blocks'])}" if a.get("blocks") else "") + ")")
    if a.get("stage") == "retired":
        return f"{head}: retired for {(a.get('retired') or {}).get('for')}; pick up what's left."
    if not last and not (current and current.get("rates") is not None):
        parts = [f"{head}: not measured yet (first reading at the next checkpoint)."]
        if (a.get("prior") or {}).get("note"):
            parts.append(a["prior"]["note"])
        n = sessions_without_unattended(a, session)
        if n:
            parts.append(f"Sessions of repair work without running unattended: {n}.")
        if review_due(a, session):
            parts.append(review_text(a))
        elif replacement_missing(a):
            parts.append(MISSING_TEXT.format(name=a["name"]))
        return " ".join(parts)
    r = current if current and current.get("rates") is not None else last
    rates = r.get("rates") or {}
    out_txt = ", ".join(f"{item} {rates.get(item, 0):g}/min of {t:g}" for item, t in a["products"].items())
    if current and current.get("rates") is not None:
        st = classify(current["rates"], a["products"], current.get("hands_n", 0), hs, a.get("stage", "active"),
                      a.get("kind", "production"))
    else:
        st = {k: last.get(k) for k in ("status", "running")}
    status = STATUS_WORDS.get(st["status"], st["status"])
    if st["status"] in ("commissioning", "workshop"):
        status += f" ({STATUS_WORDS.get(st.get('running'), st.get('running'))})"
    hands = r.get("hands") or {}
    hands_txt = (f"{sum(hands.values())} hand jobs (" + ", ".join(f"{k} {v}" for k, v in sorted(hands.items(), key=lambda kv: -kv[1])) + ")"
                 if hands else "no hand jobs")
    ms = r.get("machines") or {}
    m_txt = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(ms.items(), key=lambda kv: -kv[1]))
    parts = [f"{head}: {status}. {out_txt} over {r.get('window_min', '?')} min; {hands_txt}; machines: {m_txt or 'none found'}."]
    fed = r.get("construction_fed") or {}
    if fed:
        parts.append("CONSTRUCTION ITEMS CARRIED IN: " + ", ".join(f"{k} {v}" for k, v in fed.items())
                     + ". A science area makes its own gears, inserters and belts from plates; the mall and the workshop "
                     "make items for building blocks, not for feeding science.")
    if a.get("leaks"):
        parts.append(f"{a['leaks']} inserters put its output onto a belt or out of the area: a {kind}'s output goes into "
                     "chests for bodies building blocks, never onto a belt.")
    if kind == "workshop":
        parts.append("Hand-fed by design (fac_workshop_load, fac_workshop_collect). Its output is everything it makes, "
                     "including the chests it is collected into: bodies put parts in those chests and take them out only "
                     "to build blocks. Nothing unloads a workshop chest onto a belt or into a machine, and no part goes "
                     "to a science area.")
    if ms and st["status"] not in ("unattended", "assisted") and ms.get("full_output", 0) * 2 >= sum(ms.values()):
        parts.append("Most machines are full: what takes the output is the limit, not this area.")
    unatt = sum(1 for h in hs if h.get("status") == "unattended")
    worked = sum(1 for h in hs if h.get("status") in ("unattended", "assisted"))
    if hs:
        parts.append(f"History: {len(hs)} checkpoints, {worked} working ({unatt} unattended)" +
                     (f", regressed {regressions(a)}x" if regressions(a) else "") + ".")
    prior = a.get("prior") or {}
    if prior.get("note"):
        parts.append(prior["note"])
    n = sessions_without_unattended(a, session)
    if n:
        parts.append(f"Sessions of repair work without running unattended: {n}.")
    if a.get("overlaps_replaced"):
        parts.append(OVERLAP_TEXT.format(old=a.get("replaces"), name=a["name"]))
    elif a.get("stage") == "commissioning" and st.get("running") == "unattended":
        parts.append(f"READY TO SWITCH OVER from {a.get('replaces')}: fac_area switch.")
    elif review_due(a, session):
        parts.append(review_text(a))
    elif replacement_missing(a):
        parts.append(MISSING_TEXT.format(name=a["name"]))
    if a.get("overlapped_by"):
        parts.append(f"{a['overlapped_by']} is drawn over this area's machines, so it doesn't count as its replacement.")
    if a.get("replaced_by"):
        parts.append(f"Being replaced by {a['replaced_by']}.")
    dec = (a.get("decisions") or [])[-1:]
    if dec:
        parts.append(f"Last decision: {dec[0]['choice']} ({dec[0]['by']}"
                     + (", at a review: one session to run unattended" if dec[0].get("at_review") and dec[0]["choice"] == "repair" else "")
                     + f"): {dec[0]['why'][:140]}")
    return " ".join(parts)


def short(a: dict, session: float | None = None) -> str:
    """For the right-now line: status and output in a few words."""
    hs = a.get("history") or []
    if a.get("stage") in ("retired", "archived"):
        return f"{a['name']}: {a['stage']}"
    if not hs:
        return f"{a['name']}: not measured yet" + _flag(a, session)
    h = hs[-1]
    rates = h.get("rates") or {}
    out = ", ".join(f"{rates.get(i, 0):g}/{t:g}" for i, t in a["products"].items())
    s = STATUS_WORDS.get(h.get("status"), h.get("status"))
    if h.get("status") in ("commissioning", "workshop"):
        s += f" ({STATUS_WORDS.get(h.get('running'), h.get('running'))})"
    tail = _flag(a, session)
    if a.get("stage") == "commissioning" and h.get("running") == "unattended" and not a.get("overlaps_replaced"):
        tail = " READY TO SWITCH"
    return f"{a['name']}: {s}, {out}/min, mode {a.get('mode', 'repair')}{tail}"


def assessments(state_dir: Path, current: dict | None = None) -> list:
    data = load(state_dir)
    s = session_start(state_dir)
    return [assess(a, (current or {}).get(n), s) for n, a in data["areas"].items() if a.get("stage") != "archived"]
