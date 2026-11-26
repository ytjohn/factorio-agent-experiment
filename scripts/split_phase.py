#!/usr/bin/env python3
"""Cut one of Nilaus's whole-base blueprints (the book's "Nauvis Base - Phase N") into city-block templates.

  .venv/bin/python scripts/split_phase.py tmp/nilaus-city-block-20.txt "Nauvis Base - Phase 1" [--write] [--out blueprints/playbook]

The phase bases snap to a 50x50 grid at multiples of 50, the same grid as our city blocks (scripts/blocks.py),
so each 50x50 cell is one block: positions shifted by the cell's corner give a block template (block = true,
coordinates from the block's corner). The cell's place in the phase base is kept (col, row: col 0 is the bus),
with its neighbours, so the playbook can lay the base out block by block.

Ports are where a belt crosses a cell's edge: a belt whose next tile is in another cell (out), one fed from a
belt in another cell (in), and an underground pair whose two ends are in different cells (out at the entrance,
in at the exit). Cells with only poles (the street corners) are left out; cells outside the main columns hold
the ore belts arriving from the mines and are written as approach stubs.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_book as IB  # noqa: E402
import templates as TP  # noqa: E402

V = {0: (0, -1), 4: (1, 0), 8: (0, 1), 12: (-1, 0)}
DN = {0: "north", 4: "east", 8: "south", 12: "west"}
BELTS = ("transport-belt", "fast-transport-belt", "express-transport-belt")
UGS = ("underground-belt", "fast-underground-belt", "express-underground-belt")
SPLITTERS = ("splitter", "fast-splitter", "express-splitter")
MACHINES = {"storage-chest", "assembling-machine-1", "assembling-machine-2", "assembling-machine-3", "stone-furnace", "steel-furnace",
            "electric-furnace", "lab", "oil-refinery", "chemical-plant", "rocket-silo", "centrifuge"}
POLES = {"small-electric-pole", "medium-electric-pole", "big-electric-pole", "substation"}


def cell_of(x: float, y: float) -> tuple:
    return (int(x // 50), int(y // 50))


def belt_tiles(ents: list) -> dict:
    """(x, y) -> (entity, flow vector) for every tile a belt-like entity covers (a splitter covers two)."""
    out = {}
    for e in ents:
        n, d = e["name"], e.get("direction", 0)
        x, y = e["position"]["x"], e["position"]["y"]
        if n in BELTS or n in UGS:
            out[(x, y)] = (e, V[d])
        elif n in SPLITTERS:
            px, py = (0.5, 0) if d in (0, 8) else (0, 0.5)
            out[(x - px, y - py)] = (e, V[d])
            out[(x + px, y + py)] = (e, V[d])
    return out


def ug_pairs(ents: list) -> list:
    """(entrance, exit) underground pairs: an input matched with the nearest output ahead of it facing the same way."""
    ugs = [e for e in ents if e["name"] in UGS]
    at = {(e["position"]["x"], e["position"]["y"]): e for e in ugs}
    pairs = []
    reach = {"underground-belt": 5, "fast-underground-belt": 7, "express-underground-belt": 9}
    for e in ugs:
        if e.get("type") != "input":
            continue
        dx, dy = V[e.get("direction", 0)]
        x, y = e["position"]["x"], e["position"]["y"]
        for k in range(1, reach[e["name"]] + 2):
            o = at.get((x + dx * k, y + dy * k))
            if o and o["name"] == e["name"] and o.get("direction", 0) == e.get("direction", 0):
                if o.get("type") == "output":
                    pairs.append((e, o))
                break
    return pairs


def ports_of(ents: list) -> dict:
    """cell -> [port] for every belt crossing a cell edge."""
    tiles = belt_tiles(ents)
    ports = defaultdict(list)

    def add(c, x, y, kind, flow, other, entity):
        ports[c].append({"x": x, "y": y, "dir": kind, "flow": flow, "to" if kind == "out" else "from": list(other),
                         "entity": entity})

    for (x, y), (e, (dx, dy)) in tiles.items():
        c = cell_of(x, y)
        flow = DN[e.get("direction", 0)]
        if e["name"] in UGS:
            continue                                     # pairs below
        ahead = (x + dx, y + dy)
        if ahead in tiles and cell_of(*ahead) != c:
            add(c, x, y, "out", flow, cell_of(*ahead), e["name"])
        # fed from behind, or side-loaded from a neighbour cell
        for sx, sy in ((x - dx, y - dy), (x + dy, y + dx), (x - dy, y - dx)):
            f = tiles.get((sx, sy))
            if f and cell_of(sx, sy) != c and f[0]["name"] not in UGS:
                fdx, fdy = f[1]
                if (sx + fdx, sy + fdy) == (x, y):
                    add(c, x, y, "in", flow, cell_of(sx, sy), e["name"])
    for a, b in ug_pairs(ents):
        ca, cb = cell_of(a["position"]["x"], a["position"]["y"]), cell_of(b["position"]["x"], b["position"]["y"])
        if ca != cb:
            flow = DN[a.get("direction", 0)]
            add(ca, a["position"]["x"], a["position"]["y"], "out", flow, cb, a["name"] + " entrance")
            add(cb, b["position"]["x"], b["position"]["y"], "in", flow, ca, b["name"] + " exit")
    return ports


SIZES = {"assembling-machine-1": 3, "assembling-machine-2": 3, "assembling-machine-3": 3, "lab": 3, "chemical-plant": 3,
         "stone-furnace": 2, "steel-furnace": 2, "electric-furnace": 3, "oil-refinery": 5, "rocket-silo": 9,
         "centrifuge": 3, "steel-chest": 1, "iron-chest": 1, "wooden-chest": 1, "storage-chest": 1,
         "passive-provider-chest": 1, "requester-chest": 1, "buffer-chest": 1, "active-provider-chest": 1}
RECIPES = json.loads((Path(__file__).resolve().parent.parent / "blueprints" / "playbook" / "recipes.json").read_text())
SCIENCE = ["automation-science-pack", "logistic-science-pack", "military-science-pack", "chemical-science-pack",
           "production-science-pack", "utility-science-pack", "space-science-pack"]


class Flow:
    """What each belt tile in the whole base carries: items put on it upstream and taken off it downstream."""

    def __init__(self, ents: list):
        self.tiles = belt_tiles(ents)
        self.nxt = defaultdict(set)
        pair = {(a["position"]["x"], a["position"]["y"]): (b["position"]["x"], b["position"]["y"]) for a, b in ug_pairs(ents)}
        for (x, y), (e, (dx, dy)) in self.tiles.items():
            if e["name"] in UGS and e.get("type") == "input":
                if (x, y) in pair:
                    self.nxt[(x, y)].add(pair[(x, y)])
                continue
            a = (x + dx, y + dy)
            if a in self.tiles:
                ae = self.tiles[a][0]
                if ae["name"] in UGS and ae.get("type") == "output" and ae.get("direction", 0) == e.get("direction", 0):
                    continue                              # can't enter an exit from behind
                self.nxt[(x, y)].add(a)
        # splitter: either input tile reaches both output tiles
        for e in ents:
            if e["name"] in SPLITTERS:
                d = e.get("direction", 0)
                dx, dy = V[d]
                x, y = e["position"]["x"], e["position"]["y"]
                px, py = (0.5, 0) if d in (0, 8) else (0, 0.5)
                halves = [(x - px, y - py), (x + px, y + py)]
                outs = [(h[0] + dx, h[1] + dy) for h in halves if (h[0] + dx, h[1] + dy) in self.tiles]
                for h in halves:
                    self.nxt[h] |= set(outs) | (set(halves) - {h})     # what enters either half leaves both
        self.prv = defaultdict(set)
        for a, bs in self.nxt.items():
            for b in bs:
                self.prv[b].add(a)
        self.mach = {}
        for e in ents:
            n = SIZES.get(e["name"])
            if not n:
                continue
            x, y = e["position"]["x"], e["position"]["y"]
            for i in range(n):
                for j in range(n):
                    self.mach[(x - n / 2 + 0.5 + i, y - n / 2 + 0.5 + j)] = e
        self.puts, self.takes = defaultdict(set), defaultdict(set)
        for e in ents:
            if "inserter" not in e["name"]:
                continue
            r = 2 if "long" in e["name"] else 1
            dx, dy = V[e.get("direction", 0)]
            x, y = e["position"]["x"], e["position"]["y"]
            pick, drop = (x + dx * r, y + dy * r), (x - dx * r, y - dy * r)
            if pick in self.tiles and drop in self.mach:
                self.takes[pick] |= self._needs(self.mach[drop], e)
            if drop in self.tiles and pick in self.mach:
                self.puts[drop] |= self._makes(self.mach[pick])

    @staticmethod
    def _needs(m: dict, ins: dict) -> set:
        if ins.get("filters"):
            return {f.get("name") for f in ins["filters"] if f.get("name")}
        if m["name"] == "lab":
            return {"science packs"}
        if "furnace" in m["name"]:
            return {"ore (or plates for steel)"}
        if "chest" in m["name"]:
            return {"(into a chest)"}
        r = RECIPES.get(m.get("recipe") or "")
        return set(r["i"]) if r else set()

    @staticmethod
    def _makes(m: dict) -> set:
        if "furnace" in m["name"]:
            return {"plates (what its ore smelts to)"}
        if "chest" in m["name"]:
            return {"(from a chest)"}
        r = RECIPES.get(m.get("recipe") or "")
        return set(r["p"]) if r else set()

    SMELT = {"iron-ore": "iron-plate", "copper-ore": "copper-plate", "stone": "stone-brick", "iron-plate": "steel-plate"}

    def label(self, ents: list) -> dict:
        """tile -> items on it: seeded from Nilaus's constant-combinator labels next to the input belts and from
        assembler products, carried downstream; a furnace puts out what the ore it picks up smelts to."""
        items = defaultdict(set)
        for e in ents:
            if e["name"] != "constant-combinator":
                continue
            sig = [f.get("name") for sec in e.get("control_behavior", {}).get("sections", {}).get("sections", [])
                   for f in sec.get("filters", [])]
            if len(sig) != 1:
                continue                                  # the mall's stock list, not a lane label
            x, y = e["position"]["x"], e["position"]["y"]
            for t in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if t in self.tiles:
                    items[t].add(sig[0])
        ins = []
        for e in ents:
            if "inserter" in e["name"]:
                r = 2 if "long" in e["name"] else 1
                dx, dy = V[e.get("direction", 0)]
                x, y = e["position"]["x"], e["position"]["y"]
                ins.append(((x + dx * r, y + dy * r), (x - dx * r, y - dy * r)))
        feeds = defaultdict(list)                          # furnace id -> belt tiles it picks from
        for pick, drop in ins:
            m = self.mach.get(drop)
            if m and "furnace" in m["name"] and pick in self.tiles:
                feeds[id(m)].append(pick)
        for t, prods in self.puts.items():
            items[t] |= {p for p in prods if not p.startswith("plates") and not p.startswith("(")}
        out_of = defaultdict(list)                         # pickup belt tile -> furnace output tiles it feeds
        for pick, drop in ins:
            m = self.mach.get(pick)
            if m and "furnace" in m["name"] and drop in self.tiles:
                for t in feeds[id(m)]:
                    out_of[t].append(drop)
        self.furnace_out = out_of
        todo = list(items)
        while todo:                                        # to a fixed point
            t = todo.pop()
            have = items[t]
            for n in self.nxt[t]:
                if not have <= items[n]:
                    items[n] |= have
                    todo.append(n)
            smelted = {self.SMELT[i] for i in have if i in self.SMELT}
            for d in out_of[t]:
                if not smelted <= items[d]:
                    items[d] |= smelted
                    todo.append(d)
        return items

    def _walk(self, start, edges) -> set:
        seen, todo = {start}, [start]
        while todo:
            t = todo.pop()
            for n in edges[t]:
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    def carries(self, tile) -> dict:
        down, up = self._walk(tile, self.nxt), self._walk(tile, self.prv)
        return {"put_on_upstream": sorted(set().union(*(self.puts[t] for t in up))),
                "taken_downstream": sorted(set().union(*(self.takes[t] for t in down)))}


def describe(ents: list) -> dict:
    rec = Counter(e.get("recipe") for e in ents if e.get("recipe"))
    mach = Counter(e["name"] for e in ents if e["name"] in MACHINES or e["name"] == "steel-chest")
    return {"entities": len(ents), "machines": dict(mach), "recipes": dict(rec)}


def kind_of(ents: list, col: int, cols: tuple) -> str:
    names = Counter(e["name"] for e in ents)
    if all(n in POLES or n == "roboport" for n in names):
        return "street"
    if col < cols[0] or col > cols[1]:
        return "approach"
    if not any(n in MACHINES for n in names) and not names.get("steel-chest"):
        return "bus"
    return "production"


def split(bp: dict) -> dict:
    ents = [e for e in bp["entities"]]
    cells = defaultdict(list)
    for e in ents:
        cells[cell_of(e["position"]["x"], e["position"]["y"])].append(e)
    # the main columns: those holding machines
    mcols = sorted({c[0] for c, es in cells.items() if any(e["name"] in MACHINES for e in es)})
    cols = (mcols[0], mcols[-1])
    ports = ports_of(ents)
    flow = Flow(ents)
    items = flow.label(ents)
    # belts that start at a block's edge with nothing feeding them: inputs from outside the blueprint (ore, coal)
    for t, (e, _) in flow.tiles.items():
        if flow.prv.get(t):
            continue
        if e["name"] in UGS and e.get("type") == "input" and any(n in flow.tiles for n in flow.nxt[t]) is False:
            continue                                       # an entrance with no exit: not a feed
        c = cell_of(*t)
        rx, ry = t[0] - c[0] * 50, t[1] - c[1] * 50
        if min(rx, ry, 50 - rx, 50 - ry) > 4:
            continue
        dx, dy = V[e.get("direction", 0)]
        bx, by = rx - dx, ry - dy                          # the tile behind it: a feed comes from the street
        if 2 <= bx <= 48 and 2 <= by <= 48 and e["name"] not in UGS:
            continue                                       # starts inside the block (an output line), not an input

        p = {"x": t[0], "y": t[1], "dir": "in", "flow": DN[e.get("direction", 0)], "from": ["outside"], "note_extra": "fed from outside the base (mines)",
             "entity": e["name"]}
        if not items.get(t):                               # name it by what the furnaces it feeds put out
            down, made = flow._walk(t, flow.nxt), set()
            for d in down:
                for o in flow.furnace_out.get(d, []):
                    made |= items.get(o, set())
            ores = {k for k, v in Flow.SMELT.items() if v in made and k != "iron-plate"}
            if ores:
                p["carries_guess"] = sorted(ores) + ["or coal (a furnace's fuel lane looks the same)"]
        ports[c].append(p)
    for ps in ports.values():
        for p in ps:
            got = items.get((p["x"], p["y"]))
            seen, frontier = set(), [(p["x"], p["y"])]
            while not got and frontier:                  # an ore approach belt: labelled further down the line
                t = frontier.pop(0)
                seen.add(t)
                for n in flow.nxt[t]:
                    if items.get(n):
                        got = items[n]
                        break
                    if n not in seen:
                        frontier.append(n)
            p["carries"] = sorted(got or []) or p.get("carries_guess", [])
            p.update(flow.carries((p["x"], p["y"])))
    raw = {"iron-ore", "copper-ore", "stone", "coal", "uranium-ore", "crude-oil", "water"}
    for c in list(ports):                                  # an outside feed brings raw resources, nothing else
        ports[c] = [p for p in ports[c] if p.get("from") != ["outside"]
                    or any(i in raw or i.startswith("or coal") for i in p["carries"])]
    out = {}
    for c, es in cells.items():
        k = kind_of(es, c[0], cols)
        if k == "street":
            continue
        out[c] = {"cell": c, "kind": k, **describe(es), "ports": ports.get(c, []), "ents": es}
    return out


def block_bp(label: str, c: tuple, es: list) -> dict:
    ox, oy = c[0] * 50, c[1] * 50
    shifted = []
    for i, e in enumerate(es, 1):
        e2 = json.loads(json.dumps(e))
        e2["entity_number"] = i
        e2["position"] = {"x": e["position"]["x"] - ox, "y": e["position"]["y"] - oy}
        e2.pop("neighbours", None)        # wire connections refer to entity numbers in the whole base
        shifted.append(e2)
    return {"item": "blueprint", "label": f"{label} {c}", "entities": shifted, "version": 562949954076673}


def role(c: dict) -> str:
    m, rec = c["machines"], c["recipes"]
    if c["kind"] in ("bus", "approach"):
        return c["kind"]
    if m.get("lab"):
        return "labs"
    if m.get("rocket-silo"):
        return "rocket-silo"
    if m.get("steel-chest", 0) >= 20 or c["recipes"].get("train-stop"):
        return "mall"
    if rec.get("copper-cable") and rec.get("electronic-circuit"):
        return "green-circuits"
    if any(r.endswith("science-pack") for r in rec):
        return "science"
    if any("furnace" in k for k in m):
        ores = sorted({i for p in c["ports"] if p["dir"] == "in" for i in p["carries"]
                       if i in ("iron-ore", "copper-ore", "stone")}) or sorted(
            {i.split("-")[0] for p in c["ports"] if p["dir"] == "out" for i in p["carries"] if i.endswith("-plate")})
        return "smelting-" + "-".join(o.replace("-ore", "") for o in ores) if ores else "smelting"
    top = max(rec, key=rec.get) if rec else "block"
    return top


def names(cells: list, phase: int) -> dict:
    """cell -> template name: p<phase>-<role>, with -a/-b... where a role repeats (north to south, west to east)."""
    by = defaultdict(list)
    for c in sorted(cells, key=lambda c: (c["cell"][1], c["cell"][0])):
        by[role(c)].append(c["cell"])
    out = {}
    for r, cs in by.items():
        for i, cell in enumerate(cs):
            out[cell] = f"p{phase}-{r}" + (f"-{chr(97 + i)}" if len(cs) > 1 else "")
    return out


def write(label: str, phase: int, cells: dict, out_dir: Path, bus_col: int) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    nm = names(list(cells.values()), phase)
    files = []
    for cell, c in sorted(cells.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        ox, oy = cell[0] * 50, cell[1] * 50
        bp = block_bp(label, cell, c["ents"])
        ports, seen = [], Counter()
        for p in c["ports"]:
            other = tuple(p.get("to") or p.get("from"))
            what = "+".join(p["carries"]) or "unknown"
            base = f"{what}-{p['dir']}"
            seen[base] += 1
            ports.append({"name": base + (f"-{seen[base]}" if seen[base] > 1 else ""),
                          "x": p["x"] - ox, "y": p["y"] - oy, "flow": p["flow"], "dir": p["dir"],
                          "carries": p["carries"], ("to" if p["dir"] == "out" else "from"): nm.get(other, f"cell {list(other)}"),
                          "note": (f"{p['entity']}: " if "underground" in p["entity"] else "") +
                                  ("leaves" if p["dir"] == "out" else "arrives") + f" flowing {p['flow']}"})
        nb = {d: nm.get((cell[0] + dx, cell[1] + dy)) for d, (dx, dy) in
              (("north", (0, -1)), ("east", (1, 0)), ("south", (0, 1)), ("west", (-1, 0)))}
        title = (f"Nilaus {label}, block {nm[cell]}: {c['kind']}"
                 + (f", {', '.join(f'{v} {k}' for k, v in c['machines'].items())}" if c["machines"] else ""))
        lines = [f"# Cut from Nilaus's City Blocks book, {label!r}, cell {list(cell)} (scripts/split_phase.py).",
                 f"name = {json.dumps(nm[cell])}", f"title = {json.dumps(title)}", "size = [50, 50]",
                 "block = true   # coordinates from the city block's corner (scripts/blocks.py): place with block=",
                 'author = "Nilaus"', "verified = false", f"phase = {phase}", f"kind = {json.dumps(c['kind'])}",
                 f"place = [{cell[0] - bus_col}, {cell[1]}]   # [column from the bus, row] in the phase base",
                 f"neighbours = {{ {', '.join(f'{k} = {json.dumps(v)}' for k, v in nb.items() if v)} }}",
                 "recipes = { " + ", ".join(f"{json.dumps(k)} = {v}" for k, v in c["recipes"].items()) + " }",
                 f'description = """{describe_text(c, nm[cell])}"""',
                 f"string = {json.dumps(TP.encode(bp))}", ""]
        for p in ports:
            lines += ["[[ports]]"] + [f"{k} = {json.dumps(v)}" for k, v in p.items()] + [""]
        pw = IB.power_point(bp)
        if pw:
            lines += ["[power]"] + [f"{k} = {json.dumps(v)}" for k, v in pw.items()] + [""]
        f = out_dir / f"{nm[cell]}.toml"
        f.write_text("\n".join(lines))
        TP.tomllib.loads(f.read_text())
        files.append(f)
    return files


def describe_text(c: dict, name: str) -> str:
    ins = sorted({i for p in c["ports"] if p["dir"] == "in" for i in p["carries"]})
    outs = sorted({i for p in c["ports"] if p["dir"] == "out" for i in p["carries"]})
    k = {"bus": "A section of the main bus: plates and intermediates pass through north, with underground "
                "taps east and west into the blocks beside it.",
         "approach": "Ore belts from the mines arriving at the smelting blocks (outside the base's columns): "
                     "their route depends on where the ore is; build them to reach the smelting block's ports.",
         "production": "A production block."}[c["kind"]]
    return (f"\n{k} In: {', '.join(ins) or 'nothing by belt'}. Out: {', '.join(outs) or 'nothing by belt'}.\n"
            f"Every belt crossing the block's edge goes under the street as an underground pair; the ports are its two "
            f"ends. Needs power (poles inside; the [power] point).")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("label")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "blueprints" / "playbook"))
    ap.add_argument("--json", action="store_true", help="print the cells as JSON (no entities)")
    a = ap.parse_args()
    book = TP.decode_any(Path(a.book).read_text())
    bp = next((b for b in IB.walk(book) if b.get("label") == a.label), None)
    if not bp:
        raise SystemExit(f"no blueprint {a.label!r}")
    cells = split(bp)
    rows = sorted(cells.values(), key=lambda c: (c["cell"][1], c["cell"][0]))
    if a.write:
        phase = int("".join(ch for ch in a.label if ch.isdigit()) or 0)
        bus = [c["cell"][0] for c in rows if c["kind"] == "bus"]
        for f in write(a.label, phase, cells, Path(a.out), Counter(bus).most_common(1)[0][0] if bus else 0):
            print("wrote", f)
        return
    if a.json:
        print(json.dumps([{k: v for k, v in c.items() if k != "ents"} for c in rows], indent=1))
        return
    for c in rows:
        print(c["cell"], c["kind"], c["entities"], c["machines"], {k: v for k, v in list(c["recipes"].items())[:6]})
        for p in c["ports"]:
            print("    ", p["dir"], p["flow"], (p["x"] - c["cell"][0] * 50, p["y"] - c["cell"][1] * 50),
                  "to" if p["dir"] == "out" else "from", p.get("to") or p.get("from"),
                  "|", ",".join(p["carries"]) or "?")


if __name__ == "__main__":
    main()
