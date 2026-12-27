"""What the model sees: the task area as JSON or as a text grid (docs/spatial-tasks.md "What the model sees")."""

from __future__ import annotations

import json
import math

ARROW = {"north": "^", "east": ">", "south": "v", "west": "<"}
RES = {"iron-ore": "i", "copper-ore": "c", "coal": "k", "stone": "s"}
LETTER = {"underground-belt": "U", "splitter": "S", "inserter": "I", "burner-inserter": "I", "long-handed-inserter": "L",
          "fast-inserter": "I", "burner-mining-drill": "D", "electric-mining-drill": "D", "stone-furnace": "F",
          "wooden-chest": "C", "iron-chest": "C", "steel-chest": "C", "infinity-chest": "X",
          "small-electric-pole": "P", "medium-electric-pole": "M", "big-electric-pole": "B", "substation": "Z",
          "electric-energy-interface": "E", "big-rock": "#", "huge-rock": "#",
          "pipe": "=", "pipe-to-ground": "G", "infinity-pipe": "W", "storage-tank": "T",
          "assembling-machine-1": "A", "assembling-machine-2": "A"}

LEGEND = ("Legend: . empty   i iron ore  c copper ore  k coal  s stone (resources under nothing)   ~ water   # rock\n"
          "        > v < ^ transport belt flowing that way   U underground belt end   S splitter   I inserter   L long-handed inserter\n"
          "        D mining drill   F furnace   C chest   X infinity chest (a source or a sink)\n"
          "        P small pole  M medium pole  B big pole  Z substation   E power source (unlimited)\n"
          "        = pipe   G pipe-to-ground   W infinity pipe (a fluid source)   T storage tank   A assembling machine\n"
          "        Lower-case letters under a building are hidden; buildings over 1x1 fill their footprint.")

CONVENTIONS = ("Coordinates: x grows east (right), y grows south (down). A 1x1 entity sits at a tile centre, x.5 y.5; "
               "a 2x2 entity at a whole number (its centre is a tile corner); a 3x3 at x.5 y.5. Directions are north, east, "
               "south, west. A belt's direction is the way items flow. An underground belt end has a direction (the "
               "flow) and a type: input (where items go under) or output (where they come up). An inserter's direction "
               "is the side it picks up from; it drops on the opposite side. A mining drill's direction is the side "
               "it outputs to. A pipe-to-ground's direction is the side its above-ground connection is on; it connects "
               "underground to the next pipe-to-ground beyond it on the opposite side. An assembling machine is placed "
               "with a recipe (\"recipe\": \"automation-science-pack\"). An inserter feeding an assembling machine takes "
               "from a belt or chest only the items that machine's recipe needs, so a belt carrying several items can "
               "feed it directly (this holds for assembling machines only: an inserter dropping onto a belt or into a "
               "chest moves whatever it can pick up). A splitter is 2 tiles wide and 1 tile deep: it covers "
               "two tiles side by side across the way it faces. Facing east or west it covers two tiles one above the "
               "other and is placed at x.5 and a whole-number y (at [8.5, 5] it covers tiles (8.5,4.5) and (8.5,5.5)); "
               "facing north or south it covers two tiles left and right of each other and is placed at a whole-number "
               "x and y.5. Belts enter it only from the two tiles behind it, each flowing the way the splitter faces, "
               "and it puts items out only onto the two tiles in front of it: the east-facing one at [8.5, 5] takes "
               "belts from (7.5,4.5) and (7.5,5.5) and outputs onto (9.5,4.5) and (9.5,5.5). Nothing goes in or out "
               "through its two short ends (above and below an east-facing one), so a branch must leave from a front "
               "tile and turn after that. A 3x3 machine (assembling machine, electric mining drill) covers the tile "
               "at its position and the eight around it; an inserter serves it when its pick or drop tile is any of "
               "those nine; a drill drops onto the tile just outside the middle of the side it faces. A big pole is "
               "2x2. A splitter's left and right are as seen looking the way "
               "it faces; it can be placed with \"output_priority\" (left or right) and a \"filter\" (an item name, which "
               "needs an output_priority). Items stay where they are when you change the layout: ore left on a belt or in a "
               "chest from an earlier layout is still there in the next look, and the grade runs your final layout "
               "from empty, so use reset before judging a rebuilt layout by its look. Before you submit, read the last look "
               "against the goal: if a chest or lane the goal names is still empty, either the items have not had time "
               "to arrive (look again without changing anything) or the layout is broken (follow the items from the "
               "source to where they stop).")


def _fmt(d: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items())) if d else "empty"


def _p(p) -> str:
    return f"({p['x']:g},{p['y']:g})"


def _tile(p) -> str:
    """The tile a pickup or drop point falls on, as its centre."""
    return f"({math.floor(p['x']) + 0.5:g},{math.floor(p['y']) + 0.5:g})"


def splitter_tiles(pos: dict, direction: str) -> dict:
    """The two tiles a splitter covers, the two behind it and the two in front, each pair as (left, right) seen
    looking the way it faces."""
    fx, fy = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}[direction]
    lx, ly = fy, -fx                                      # left of the facing direction (y grows south)
    def pair(k):
        return [_tile({"x": pos["x"] + k * fx + s * 0.5 * lx, "y": pos["y"] + k * fy + s * 0.5 * ly}) for s in (1, -1)]
    return {"covers": pair(0), "inputs": pair(-1), "outputs": pair(1)}


def details(view: dict) -> list[str]:
    out = []
    for e in sorted(view["entities"], key=lambda e: (e["position"]["y"], e["position"]["x"])):
        s = f"{_p(e['position'])} {e['name']}"
        if e["type"] in ("transport-belt", "splitter", "inserter", "mining-drill", "underground-belt", "pipe-to-ground"):
            s += f" facing {e['direction']}"
        if e.get("ug"):
            s += f", {e['ug']}" + ("" if e.get("paired") else " (NOT paired)")
        if e["type"] == "inserter":
            s += f", picks from tile {_tile(e['pickup'])}, drops onto tile {_tile(e['drop'])}"
        if e["type"] == "mining-drill":
            s += f", outputs onto tile {_tile(e['drop'])}"
        if e["type"] == "splitter":
            t = splitter_tiles(e["position"], e["direction"])
            s += (f", covers tiles {t['covers'][0]} and {t['covers'][1]}, takes belts in from tiles {t['inputs'][0]} "
                  f"(left) and {t['inputs'][1]} (right), outputs onto tiles {t['outputs'][0]} (left) and "
                  f"{t['outputs'][1]} (right)")
        if "left" in e and (e["left"] or e["right"]):
            s += f", left lane: {_fmt(e['left'])}; right lane: {_fmt(e['right'])}"
        if e["type"] == "splitter" and e.get("out_pri") not in (None, "none"):
            s += (f", filter {e['filter']} to its {e['out_pri']} output, everything else to the other" if e.get("filter")
                  else f", output priority {e['out_pri']}")
        if e["type"] == "assembling-machine":
            s += f", recipe: {e.get('recipe') or 'none'}"
        if e.get("fluid") is not None and "fluid" in e:
            s += f", fluid: {_fmt(e['fluid'])}"
        if e["type"] in ("container", "infinity-container") and not e.get("contents"):
            s += ", contents: empty"      # said outright: a chest with no contents line was read as "not shown"
        for k in ("contents", "fuel", "input", "output"):
            if e.get(k):
                s += f", {k}: {_fmt(e[k])}"
        if e.get("status") and e["type"] not in ("transport-belt", "underground-belt", "splitter", "electric-pole",
                                                  "pipe", "pipe-to-ground", "infinity-pipe", "storage-tank"):
            s += f" [{e['status']}]"
        if e.get("locked"):
            s += " (given, can't be moved)"
        out.append(s)
    for g in view.get("ground", []):
        out.append(f"({g['x']:.1f},{g['y']:.1f}) on the ground: {g['count']} {g['item']}")
    return out


# The statuses the game marks with an icon over the entity (alt mode). Idle or waiting states are not alerts.
ALERT_STATUS = {"no_power": "no power", "low_power": "low power", "no_fuel": "no fuel",
                "waiting_for_space_in_destination": "output full", "no_minable_resources": "nothing to mine",
                "item_ingredient_shortage": "missing ingredients", "no_recipe": "no recipe", "full_output": "output full"}


def alerts(view: dict) -> list[str]:
    """What a player sees flagged at a glance: status icons, items on the ground, underground ends with no partner.
    Never the grade."""
    groups: dict[str, list[str]] = {}
    for e in sorted(view["entities"], key=lambda e: (e["position"]["y"], e["position"]["x"])):
        st = e.get("status")
        if st in ALERT_STATUS and not (e["type"] == "inserter" and st not in ("no_power", "low_power", "no_fuel")):
            groups.setdefault(f"{e['name']}: {ALERT_STATUS[e['status']]}", []).append(_p(e["position"]))
        if e.get("ug") and not e.get("paired"):
            groups.setdefault(f"underground-belt {e['ug']}: not paired", []).append(_p(e["position"]))
    out = [f"{len(ps)} {k} at {', '.join(ps)}" for k, ps in groups.items()]
    out += mixed_lanes(view)
    ground = view.get("ground", [])
    if ground:
        items: dict[str, int] = {}
        for g in ground:
            items[g["item"]] = items.get(g["item"], 0) + g["count"]
        out.append("items on the ground: " + ", ".join(f"{n} {i}" for i, n in sorted(items.items())))
    return out


BELTS = ("transport-belt", "underground-belt", "splitter")


def _key(p) -> tuple:
    return (round(p["x"], 1), round(p["y"], 1))


def mixed_lanes(view: dict) -> list[str]:
    """Lanes carrying more than one item, reported where the mixing starts along the flow (a mixed belt none of whose
    input belts is mixed), with how many belts are mixed in all."""
    belts = {_key(e["position"]): e for e in view["entities"] if e["type"] in BELTS}

    def mixed(e) -> bool:
        return any(len(e.get(l) or {}) > 1 for l in ("left", "right"))

    bad = [e for e in belts.values() if mixed(e)]
    if not bad:
        return []
    starts = [e for e in bad if not any(mixed(belts[_key(p)]) for p in e.get("ins") or [] if _key(p) in belts)]
    out = []
    for e in sorted(starts, key=lambda e: (e["position"]["y"], e["position"]["x"])):
        lanes = "; ".join(f"{l} lane: {_fmt(e[l])}" for l in ("left", "right") if len(e.get(l) or {}) > 1)
        out.append(f"mixed lane starts at {_p(e['position'])} ({lanes})")
    out.append(f"{len(bad)} belt(s) in all carry a mixed lane")
    return out


def belt_ends(view: dict) -> list[str]:
    """Where each belt line ends (nothing continues in front): what arrives there, lane by lane."""
    picks = {_tile(e["pickup"]): _p(e["position"]) for e in view["entities"] if e["type"] == "inserter" and e.get("pickup")}
    out = []
    for e in sorted(view["entities"], key=lambda e: (e["position"]["y"], e["position"]["x"])):
        if e["type"] == "transport-belt" or (e["type"] == "underground-belt" and e.get("ug") == "output"):
            if e.get("outs") == 0:
                s = (f"{_p(e['position'])} facing {e['direction']}: left lane: {_fmt(e.get('left'))}; "
                     f"right lane: {_fmt(e.get('right'))}")
                if _tile(e["position"]) in picks:
                    s += f" (the inserter at {picks[_tile(e['position'])]} picks up from here, so items may not stay)"
                out.append(s)
    return out


def alert_text(view: dict) -> str:
    a = alerts(view)
    return "Alerts: " + ("none" if not a else "\n  " + "\n  ".join(a))


def grid(view: dict, area: list) -> str:
    (x0, y0), (x1, y1) = area
    w, h = int(x1 - x0), int(y1 - y0)
    cells = [["." for _ in range(w)] for _ in range(h)]

    def put(x: float, y: float, ch: str) -> None:
        cx, cy = math.floor(x) - x0, math.floor(y) - y0
        if 0 <= cx < w and 0 <= cy < h:
            cells[cy][cx] = ch

    for name, x, y in view["resources"]:
        put(x, y, RES.get(name, "r"))
    for x, y in view.get("water", []):
        put(x, y, "~")
    for e in view["entities"]:
        if e["type"] == "transport-belt":
            put(e["position"]["x"], e["position"]["y"], ARROW.get(e["direction"], "?"))
            continue
        ch = LETTER.get(e["name"], "?")
        l, t, r, b = e["box"]
        for tx in range(math.floor(l + 0.01), math.ceil(r - 0.01)):
            for ty in range(math.floor(t + 0.01), math.ceil(b - 0.01)):
                put(tx + 0.5, ty + 0.5, ch)
    head1 = "    " + "".join(str(abs(x) // 10 % 10) if x % 10 == 0 or x == x0 else " " for x in range(x0, x1))
    head2 = "    " + "".join(str(abs(x) % 10) for x in range(x0, x1))
    rows = [f"{y:>3} " + "".join(cells[y - y0]) for y in range(y0, y1)]
    return "\n".join([head1, head2, *rows])


def render(view: dict, area: list, kind: str = "grid") -> str:
    if kind == "json":
        ents = [{k: v for k, v in e.items() if k not in ("box", "ins", "outs") and v not in (None, {}, [])}
                for e in view["entities"]]
        res: dict = {}
        for name, x, y in view["resources"]:
            res.setdefault(name, []).append([x, y])
        return json.dumps({"alerts": alerts(view), "belt_ends": belt_ends(view), "area": area, "entities": ents, "resource_tiles": res, "water_tiles": view.get("water", []),
                           "on_ground": view.get("ground", [])}, separators=(",", ":"))
    ends = belt_ends(view)
    return "\n".join([alert_text(view), *(["", "Belt ends (where a belt line stops, lanes as seen looking along the flow):",
                                          *["  " + x for x in ends]] if ends else []),
                      "", grid(view, area), "", LEGEND, "", "Entities:", *details(view)])
