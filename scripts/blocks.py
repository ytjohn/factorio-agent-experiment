"""City blocks: the map as a grid of 50x50 squares, each production job built inside one or a few of them.

Why (the user, after session 30): every area problem so far came from boxes the leads drew themselves: a
replacement drawn over the old machines, a box covering 16 of its block's 48 furnaces, two areas on the
same ground. A fixed grid replaces hand-drawn boxes. The size is Nilaus's city block (Base-in-a-Book): a 4-tile
road around a 46x46 interior, repeating every 50 tiles, so a 4x4 roboport fills each intersection and its 50x50
logistic area covers the block. (100x100 first: four times too big, a whole starter base in one and a half.)

  block      50x50 tiles, aligned to the origin: block (bx, by) holds x in [bx*50, bx*50+50).
  street     the outer STREET tiles of each block, so 4-tile roads run between neighbours: belts, undergrounds,
             splitters, poles and pipes only (roboports and rails later). The 46x46 inside is the interior.
  name       Maidenhead style, two letters and two digits: the letters pick a 500x500 field (column, row), the
             digits a block inside it (column, row). Offset so spawn (0,0) sits mid-field NN: the block
             x 0..49, y 0..49 is NN55 (column 5, row 5); NN54 is north of it (y smaller), NN65 east.
             260 blocks a side, 13,000 tiles.
  kinds      starter  where the base was built before the rules (anything goes, nothing new is planned there)
             bus      belts, undergrounds, splitters, poles and pipes only (a main bus between blocks)
             (none)   free, or claimed by a production area (fac_area define blocks=[...], up to MAX_AREA_BLOCKS
                      forming a rectangle)
  enforce    off (before M1: build anywhere), warn (a machine outside your blocks gets a warning), refuse.
             At the first checkpoint with M1 done, every block with a machine in it becomes starter and
             enforce goes to warn; the operator moves it to refuse after a session.

Mining is the exception: drills (and offshore pumps) go where the resource is, in any block.

State: state/<world>/blocks.json.
"""

import json
import math
import re
import string
import time
from pathlib import Path

SIZE = 50
STREET = 2
MAX_AREA_BLOCKS = 4
OFFSET = 135
LETTERS = string.ascii_uppercase
ENFORCE = ("off", "warn", "refuse")
KINDS = ("starter", "bus", "kit")   # kit: the depot of build-material chests (hands there are the point)
NAME_RE = re.compile(r"^([A-Z])([A-Z])([0-9])([0-9])$")

LOGISTIC = ("transport-belt", "underground-belt", "splitter", "electric-pole", "substation", "pipe", "lamp",
            "rail", "signal")
MINING = ("mining-drill", "pumpjack", "offshore-pump")


# ------------------------------------------------------------------ geometry
def index(x: float, y: float) -> tuple:
    return math.floor(x / SIZE), math.floor(y / SIZE)


def name_of(bx: int, by: int) -> str:
    c, r = bx + OFFSET, by + OFFSET
    if not (0 <= c < 260 and 0 <= r < 260):
        raise ValueError(f"block ({bx},{by}) is off the grid")
    return f"{LETTERS[c // 10]}{LETTERS[r // 10]}{c % 10}{r % 10}"


def parse(name: str) -> tuple:
    m = NAME_RE.match((name or "").strip().upper())
    if not m:
        raise ValueError(f"block {name!r}: two letters and two digits, e.g. NN53 (fac_blocks shows the names)")
    c = LETTERS.index(m.group(1)) * 10 + int(m.group(3))
    r = LETTERS.index(m.group(2)) * 10 + int(m.group(4))
    return c - OFFSET, r - OFFSET


def block_at(x: float, y: float) -> str:
    return name_of(*index(x, y))


def bounds(name: str) -> list:
    bx, by = parse(name)
    return [bx * SIZE, by * SIZE, bx * SIZE + SIZE, by * SIZE + SIZE]


def interior(name: str) -> list:
    x0, y0, x1, y1 = bounds(name)
    return [x0 + STREET, y0 + STREET, x1 - STREET, y1 - STREET]


def on_street(x: float, y: float) -> bool:
    fx, fy = x - math.floor(x / SIZE) * SIZE, y - math.floor(y / SIZE) * SIZE
    return fx < STREET or fx >= SIZE - STREET or fy < STREET or fy >= SIZE - STREET


def normalize(names: list) -> list:
    return [name_of(*parse(n)) for n in names]


def area_boxes(names: list) -> list:
    """The box an area of up to MAX_AREA_BLOCKS blocks forming a rectangle covers: the interiors and the streets
    between them (a smelting column may run across one), not the outer streets."""
    names = normalize(names)
    if not 1 <= len(names) <= MAX_AREA_BLOCKS or len(set(names)) != len(names):
        raise ValueError(f"blocks: 1 to {MAX_AREA_BLOCKS} blocks forming a rectangle, e.g. [\"NN73\"] or "
                         "[\"NN73\", \"NN83\"] or [\"NN73\", \"NN83\", \"NN74\", \"NN84\"]")
    ix = [parse(n) for n in names]
    xs, ys = sorted({x for x, _ in ix}), sorted({y for _, y in ix})
    if len(xs) * len(ys) != len(ix) or xs != list(range(xs[0], xs[-1] + 1)) or ys != list(range(ys[0], ys[-1] + 1)):
        raise ValueError(f"blocks {', '.join(names)} don't form a filled rectangle of neighbours")
    rs = [interior(n) for n in names]
    return [[min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)]]


def entity_kind(name: str) -> str:
    n = name or ""
    if any(k in n for k in MINING):
        return "mining"
    if any(k in n for k in LOGISTIC) and "loader" not in n:
        return "logistic"
    return "machine"


# ------------------------------------------------------------------ state
def _file(state_dir: Path) -> Path:
    return Path(state_dir) / "blocks.json"


def load(state_dir: Path) -> dict:
    try:
        s = json.loads(_file(state_dir).read_text())
    except (OSError, json.JSONDecodeError):
        s = {}
    s.setdefault("enforce", "off")
    s.setdefault("kinds", {})
    return s


def save(state_dir: Path, s: dict) -> None:
    p = _file(state_dir)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1))
    tmp.replace(p)


def claims(areas_data: dict) -> dict:
    """block name -> (area name, owner) for live areas (active, commissioning) defined by blocks."""
    out = {}
    for n, a in (areas_data.get("areas") or {}).items():
        if a.get("stage", "active") in ("active", "commissioning"):
            for b in a.get("blocks") or []:
                out[b] = (n, a.get("owner"))
    return out


def set_kind(state_dir: Path, names: list, kind: str | None, by: str, areas_data: dict | None = None) -> dict:
    if kind not in KINDS + (None, "free"):
        raise ValueError("kind: starter, bus, kit or free")
    s = load(state_dir)
    names = normalize(names)
    cl = claims(areas_data or {})
    for n in names:
        if kind == "bus" and n in cl:
            raise ValueError(f"{n} belongs to area {cl[n][0]}: a bus block holds no area")
        if kind in (None, "free"):
            s["kinds"].pop(n, None)
        else:
            s["kinds"][n] = kind
    s.setdefault("log", []).append({"t": round(time.time()), "by": by, "blocks": names, "kind": kind or "free"})
    s["log"] = s["log"][-50:]
    save(state_dir, s)
    return {"blocks": names, "kind": kind or "free"}


STARTER_LUA = r"""
local skip={['transport-belt']=1,['underground-belt']=1,splitter=1,['electric-pole']=1,pipe=1,['pipe-to-ground']=1,
  lamp=1,character=1,['entity-ghost']=1,['tile-ghost']=1,['item-request-proxy']=1,['mining-drill']=1,
  ['offshore-pump']=1,['straight-rail']=1,['curved-rail-a']=1,['curved-rail-b']=1,['half-diagonal-rail']=1,
  ['rail-signal']=1,['rail-chain-signal']=1,corpse=1}
local seen={} local out={}
for _,e in pairs(game.surfaces[1].find_entities_filtered{force='player'}) do
  if not skip[e.type] then
    local k=math.floor(e.position.x/SIZE)..','..math.floor(e.position.y/SIZE)
    if not seen[k] then seen[k]=0 end
    seen[k]=seen[k]+1
  end
end
for k,v in pairs(seen) do out[#out+1]={k=k,n=v} end
rcon.print(helpers.table_to_json(out))
"""


def built_blocks(d, min_machines: int = 1) -> dict:
    """Blocks with at least min_machines machines in them (not belts, poles, drills): {name: count}."""
    rows = d.lua(STARTER_LUA.replace("SIZE", str(SIZE))) or []
    out = {}
    for r in rows:
        bx, by = (int(v) for v in r["k"].split(","))
        if r["n"] >= min_machines:
            out[name_of(bx, by)] = r["n"]
    return out


def turn_on(d, state_dir: Path, by: str, enforce: str = "warn") -> dict:
    """Mark every block with machines as starter and start enforcing (at M1, or by the operator)."""
    if enforce not in ENFORCE:
        raise ValueError(f"enforce: {', '.join(ENFORCE)}")
    s = load(state_dir)
    built = built_blocks(d)
    for n in built:
        s["kinds"].setdefault(n, "starter")
    s["enforce"] = enforce
    s["since"] = round(time.time())
    s.setdefault("log", []).append({"t": s["since"], "by": by, "enforce": enforce, "starter": sorted(built)})
    save(state_dir, s)
    return {"enforce": enforce, "starter": sorted(n for n, k in s["kinds"].items() if k == "starter")}


# ------------------------------------------------------------------ the placement rule
STREET_WORDS = "belts, undergrounds, splitters, poles and pipes"


def problems(s: dict, areas_data: dict, controller: str, items: list) -> list:
    """What breaks the block rules among items [(entity name, x, y)], one line per block (at most 4)."""
    if s.get("enforce", "off") == "off":
        return []
    cl = claims(areas_data)
    out, said = [], set()
    for name, x, y in items:
        kind = entity_kind(name)
        if kind != "machine":
            continue
        b = block_at(x, y)
        if s["kinds"].get(b) == "starter":
            continue                     # the first base, streets included (session 31: 18 warnings for repairs there)
        if on_street(x, y):
            key, msg = ("street", b), (f"{name} at ({x:g},{y:g}) is on the street around {b}: streets carry only "
                                       f"{STREET_WORDS}; machines go inside a block (2+ tiles in from its edge)")
        elif s["kinds"].get(b) == "kit":
            key, msg = ("kit", b), (f"{b} is the kit depot: its chests hold the build materials; take from them, "
                                    "build nothing there")
        elif s["kinds"].get(b) == "bus":
            key, msg = ("bus", b), (f"{b} is the bus: only {STREET_WORDS}. What takes from the bus stands in the "
                                    "production block beside it")
        elif b in cl:
            area, owner = cl[b]
            if owner == controller:
                continue
            key, msg = ("other", b), f"{b} belongs to area {area} ({owner})"
        else:
            key, msg = ("free", b), (f"{b} is not one of your areas' blocks: claim it first (fac_area define with "
                                     f"blocks=[\"{b}\"], or add it to your area) or build in your own blocks "
                                     "(fac_blocks shows them)")
        if key not in said:
            said.add(key)
            out.append(msg)
    return out[:4]


def describe(s: dict, areas_data: dict, name: str) -> str:
    k = s["kinds"].get(name)
    if k:
        return k
    c = claims(areas_data).get(name)
    return f"area {c[0]} ({c[1]})" if c else "free"


MAP_LUA = r"""
local s=game.surfaces[1] local out={}
local WATER={'water','deepwater','water-green','deepwater-green','water-shallow','water-mud'}
for _,b in pairs(helpers.json_to_table([==[BLOCKS]==])) do
  local a={{b.x0,b.y0},{b.x1,b.y1}}
  local gen=s.is_chunk_generated({math.floor((b.x0+HALF)/32),math.floor((b.y0+HALF)/32)})
  local r={n=b.n, gen=gen}
  if gen then
    local ore={} for _,e in pairs(s.find_entities_filtered{area=a,type='resource'}) do ore[e.name]=(ore[e.name] or 0)+1 end
    r.ore=ore
    r.trees=s.count_entities_filtered{area=a,type='tree'}
    r.rocks=s.count_entities_filtered{area=a,type='simple-entity'}
    r.cliffs=s.count_entities_filtered{area=a,type='cliff'}
    r.water=s.count_tiles_filtered{area=a,name=WATER}
    r.built=s.count_entities_filtered{area=a,force='player'}
  end
  out[#out+1]=r
end
rcon.print(helpers.table_to_json(out))
"""


def survey(d, names: list) -> dict:
    q = []
    for n in names:
        x0, y0, x1, y1 = bounds(n)
        q.append({"n": n, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    rows = d.lua(MAP_LUA.replace("BLOCKS", json.dumps(q)).replace("HALF", str(SIZE // 2))) or []
    return {r["n"]: r for r in rows}


ORE_CODE = {"iron-ore": "iron", "copper-ore": "copper", "coal": "coal", "stone": "stone", "crude-oil": "oil",
            "uranium-ore": "uranium"}


def block_map(d, s: dict, areas_data: dict, center: str, radius: int = 3) -> dict:
    cx, cy = parse(center)
    radius = max(1, min(6, int(radius)))
    names = [name_of(bx, by) for by in range(cy - radius, cy + radius + 1) for bx in range(cx - radius, cx + radius + 1)]
    sv = survey(d, names)
    rows = []
    for by in range(cy - radius, cy + radius + 1):
        row = []
        for bx in range(cx - radius, cx + radius + 1):
            n = name_of(bx, by)
            r = sv.get(n) or {}
            if not r.get("gen"):
                row.append(f"{n} unexplored")
                continue
            ore = ", ".join(f"{ORE_CODE.get(k, k)} {v}" for k, v in sorted((r.get("ore") or {}).items(), key=lambda kv: -kv[1]) if v >= 20)
            bits = [describe(s, areas_data, n)]
            if ore:
                bits.append("ore: " + ore)
            for k, label in (("water", "water tiles"), ("cliffs", "cliffs"), ("trees", "trees"), ("rocks", "rocks"),
                             ("built", "built")):
                if r.get(k):
                    bits.append(f"{r[k]} {label}")
            row.append(f"{n} " + "; ".join(bits))
        rows.append(row)
    x0, y0, _, _ = bounds(names[0])
    _, _, x1, y1 = bounds(names[-1])
    return {"enforce": s.get("enforce", "off"), "center": center, "covers": [x0, y0, x1, y1],
            "rows": rows,
            "how": ("Rows run north to south, west to east. A block is 50x50 tiles. Its outer 2 tiles are street, so "
                    "4-tile roads run between blocks (" + STREET_WORDS + " only); the 46x46 inside is for building. Good production "
                    "blocks: free, no water, no cliffs (cliffs need cliff explosives, water needs landfill: much later); "
                    "trees and rocks a body can clear (fac_clear_block). An area claims one block, or up to 4 forming a "
                    "rectangle (fac_area define blocks=[...]). Drills go wherever the ore is."),
            "legend": "starter = the first base, kept running until replaced; bus = belts only; area X = claimed; free = unclaimed"}


def tag(x: float, y: float) -> str:
    """' [NN53]' or ' [NN53 street]' to append after a position."""
    try:
        return f" [{block_at(x, y)}{' street' if on_street(x, y) else ''}]"
    except ValueError:
        return ""
