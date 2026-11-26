#!/usr/bin/env python3
"""Import blueprints from a blueprint book (Nilaus's city blocks) as templates (blueprints/<name>.toml).

  .venv/bin/python scripts/import_book.py tmp/nilaus-city-block-20.txt [--out blueprints] [--list]

The book is the string the game exports. Each selected blueprint keeps its original string; placing it
(templates.place_template) leaves out what the force can't make yet, lamps, label combinators and ground tiles.
City-block blueprints keep their coordinates from the block's corner (block = true): the road runs along the
block's edge lines, the interior is 2..48, exactly our 50x50 blocks with 2-tile streets (scripts/blocks.py).

Ports were read off the blueprints (scripts/import_book.py --list prints the belt ends found): which belt ends
cross the edge, and what the inserters along each line feed (an inserter's direction points at its pickup).
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import templates as TP  # noqa: E402

UG_IN = ("an underground-belt EXIT at the block's edge, facing {flow}: feed it from an underground ENTRANCE facing "
         "{flow}, {back} of it with up to 4 tiles between them (on the road, or the block next door)")
UG_OUT = ("an underground-belt ENTRANCE at the block's edge, facing {flow}: items surface at an exit facing {flow}, "
          "{ahead} of it with up to 4 tiles between them (on the road, or the next block's matching input)")
BACK = {"west": "east", "east": "west", "north": "south", "south": "north"}

SELECTION = {
    "Smelting 30/sec": {
        "name": "nilaus-smelting-block",
        "title": "Nilaus smelting block: 96 stone furnaces in one city block, ore from the east, plates out the west",
        "description": """
Nilaus's early smelting city block: 96 stone furnaces fed by inserters from splitter-balanced belts.
Ore (one kind per block: iron OR copper) arrives on two belts from the east, coal on one line from the
north that also passes on to the block south of it; plates leave on two belts to the west, toward the
bus. Full speed is 30 plates/s (1800/min): far more than needed, and it works part-built. Build the
belts, splitters and a few furnace columns first; add furnaces later. Needs power (192 electric
inserters on small poles).""",
        "ports": {(47.5, 24.5): ("ore-in-a", "ore (iron or copper, not both)"),
                  (47.5, 25.5): ("ore-in-b", "ore (the same kind)"),
                  (40.5, 2.5): ("coal-in", "coal"),
                  (40.5, 47.5): ("coal-through", "coal, passed on to the block south"),
                  (2.5, 24.5): ("plates-out-a", "plates"),
                  (2.5, 25.5): ("plates-out-b", "plates")},
    },
    "Red/Green Science 1.5/sec": {
        "name": "nilaus-science-red-green",
        "title": "Nilaus red/green science block: plates and circuits in from the west, packs out the north-east",
        "description": """
Nilaus's starter science city block: red and green science in assembling-machine-2s, with its own gear,
inserter and belt assemblers for green. Copper, electronic circuits and iron come in from the west (the
bus side); both packs leave on one belt at the north-east corner, heading north. Put the lab block
(nilaus-labs) directly north of it and the packs flow straight into the labs, no belt needed.
Full speed 1.5/s of each (90/min, we need ~5): assemblers can be added a few at a time; it works part-built.
Needs power.""",
        "ports": {(2.5, 35.5): ("copper-in", "copper-plate on ONE lane only: inside the block the gear assembler adds gears to "
                                             "the other lane of this same belt (red science takes both). Copper filling both lanes "
                                             "leaves no room for gears. Side-load it onto one lane; if no gears appear, move it to "
                                             "the other lane"),
                  (2.5, 41.5): ("circuits-in", "electronic-circuit"),
                  (2.5, 42.5): ("iron-in", "iron-plate"),
                  (46.5, 2.5): ("packs-out", "automation-science-pack and logistic-science-pack, on one belt")},
    },
    "Steam Power 54 MW": {
        "name": "nilaus-steam-power",
        "title": "Nilaus steam power block: 30 boilers and 60 steam engines (54 MW), coal in from the north, water underground",
        "description": """
Nilaus's steam power city block: three rows of 10 boilers and 20 steam engines, coal on a belt split to the three
rows, water from one offshore pump (1200/s feeds 20 boilers; two pumps for all 30). Water arrives UNDERGROUND at
the north-west: an underground pipe (pipe-to-ground) pair can carry it up to 10 tiles, and pipes block walking,
so bring water from the lake as underground pipe pairs (fac_place_pipe) to the water port. It works part-built:
one row is 18 MW. Its poles power everything around it.""",
        "ports": {(43.5, 2.5): ("coal-in", "coal")},
        "extra_ports": [{"name": "water-in", "x": 6.5, "y": 4.5, "flow": "south", "dir": "in", "carries": ["water"],
                         "note": "a pipe-to-ground whose underground side faces north: water arrives through the "
                                 "ground from a pipe-to-ground up to 10 tiles north of it (on the street or beyond), "
                                 "facing south; fac_place_pipe from the offshore pump ends there"}],
    },
    "Science Lab - 2 Inbound Science": {
        "name": "nilaus-labs",
        "title": "Nilaus lab block: 13 labs fed red and green science from the south-east",
        "description": """
Nilaus's lab city block for two sciences: 13 labs on a belt loop, fed by long inserters. Science comes in
at the south-east corner heading north: put it directly north of nilaus-science-red-green and its
packs-out surfaces right in this block's science-in. Its roboports are left out until robotics is
researched. Needs power (medium poles).""",
        "ports": {(46.5, 47.5): ("science-in", "automation-science-pack and logistic-science-pack")},
    },
}

V = {0: (0, -1), 4: (1, 0), 8: (0, 1), 12: (-1, 0)}
DN = {0: "north", 4: "east", 8: "south", 12: "west"}


def walk(node: dict):
    if "blueprint_book" in node:
        for it in node["blueprint_book"].get("blueprints", []):
            yield from walk(it)
    elif "blueprint" in node:
        yield node["blueprint"]


def edge_belts(bp: dict) -> list:
    """Belt ends that cross the edge of what the blueprint covers: (x, y, 'in'|'out', flow, entity)."""
    ents = [e for e in bp["entities"] if e["name"] not in TP.SKIP_ALWAYS and e["name"] != "roboport"]
    occ = {(e["position"]["x"], e["position"]["y"]): e for e in ents}
    xs, ys = [e["position"]["x"] for e in ents], [e["position"]["y"] for e in ents]
    X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
    out = []
    for e in ents:
        n = e["name"]
        if "belt" not in n or "splitter" in n:
            continue
        dx, dy = V[e.get("direction", 0)]
        x, y = e["position"]["x"], e["position"]["y"]
        flow = DN[e.get("direction", 0)]
        if "underground" in n:
            partner = lambda s: any((occ.get((x + s * dx * k, y + s * dy * k)) or {}).get("name", "").endswith("underground-belt")
                                    for k in range(1, 6))
            if e.get("type") == "input" and not partner(1):
                out.append((x, y, "out", flow, n))
            if e.get("type") == "output" and not partner(-1):
                out.append((x, y, "in", flow, n))
            continue
        ahead, behind = (x + dx, y + dy), (x - dx, y - dy)
        inside = lambda p: X0 <= p[0] <= X1 and Y0 <= p[1] <= Y1
        if ahead not in occ and not inside(ahead):
            out.append((x, y, "out", flow, n))
        if behind not in occ and not inside(behind):
            out.append((x, y, "in", flow, n))
    return out


def power_point(bp: dict):
    poles = [e for e in bp["entities"] if "electric-pole" in e["name"]]
    if not poles:
        return None
    p = min(poles, key=lambda e: e["position"]["x"] + e["position"]["y"])
    return {"x": p["position"]["x"], "y": p["position"]["y"],
            "note": f"the {p['name']} nearest the block's north-west corner: a pole within reach of it powers the block"}


def toml_str(s: str) -> str:
    return json.dumps(s)


def write(bp: dict, sel: dict, out_dir: Path) -> Path:
    ports = []
    found = {(x, y): (kind, flow, n) for x, y, kind, flow, n in edge_belts(bp)}
    for (x, y), (pname, carries) in sel["ports"].items():
        if (x, y) not in found:
            raise SystemExit(f"{sel['name']}: no belt end at ({x},{y}); found {sorted(found)}")
        kind, flow, n = found[(x, y)]
        note = (UG_IN if kind == "in" else UG_OUT).format(flow=flow, back=BACK[flow], ahead=flow) if "underground" in n \
            else f"a belt {'arriving' if kind == 'in' else 'leaving'} here flowing {flow}"
        ports.append({"name": pname, "x": x, "y": y, "flow": flow, "dir": kind, "carries": [carries], "note": note})
    ports += sel.get("extra_ports", [])
    lines = [f"# From Nilaus's City Blocks book (Factorio Space Age Master Class): {bp.get('label')!r}.",
             f"name = {toml_str(sel['name'])}", f"title = {toml_str(sel['title'])}", "size = [46, 46]",
             "block = true   # coordinates from the city block's corner (scripts/blocks.py): place with block=",
             'author = "Nilaus"', "verified = false",
             f'description = """{sel["description"]}"""',
             f"string = {toml_str(TP.encode(bp))}", ""]
    for p in ports:
        lines += ["[[ports]]"] + [f"{k} = {json.dumps(v)}" for k, v in p.items()] + [""]
    pw = power_point(bp)
    if pw:
        lines += ["[power]"] + [f"{k} = {json.dumps(v)}" for k, v in pw.items()] + [""]
    f = out_dir / f"{sel['name']}.toml"
    f.write_text("\n".join(lines))
    return f


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "blueprints"))
    ap.add_argument("--list", action="store_true", help="list the blueprints and their edge belts, write nothing")
    a = ap.parse_args()
    book = TP.decode_any(Path(a.book).read_text())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for bp in walk(book):
        if a.list:
            print(bp.get("label"), len(bp.get("entities", [])), "entities", bp.get("snap-to-grid"))
            for p in edge_belts(bp) if bp.get("entities") else []:
                print("   ", p)
            continue
        sel = SELECTION.get(bp.get("label"))
        if sel:
            f = write(bp, sel, out)
            TP.tomllib.loads(f.read_text())          # it parses
            print("wrote", f)


if __name__ == "__main__":
    main()
