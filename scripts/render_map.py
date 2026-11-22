#!/usr/bin/env python3
"""Render a schematic map of the world from game data (option 4: no game client needed).

    scripts/render_map.py                       # overview of everything charted
    scripts/render_map.py --center -20,-40 --radius 48 --scale 12   # close-up of the base
    scripts/render_map.py --trails runs/2026...-lead.jsonl          # draw agent trails from transcripts

Terrain is sampled per cell over RCON (water / land / trees, dark where not
charted), resources are binned from resource entities, then player
structures, agents and patch labels from world memory are drawn on top.
Writes renders/<stamp>-map.png and prints the path.
"""

import argparse
import json
import math
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from driver import ROOT, Driver
from world import World
import behaviors as B

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

COLORS = {
    "uncharted": (18, 20, 24), "land": (84, 78, 58), "water": (38, 74, 112), "tree": (52, 84, 44),
    "iron-ore": (104, 132, 160), "copper-ore": (204, 110, 60), "coal": (24, 24, 24),
    "stone": (182, 160, 118), "uranium-ore": (110, 210, 60), "crude-oil": (160, 60, 170),
}
AGENT_COLORS = {"agent_1": (235, 70, 70), "agent_2": (70, 210, 90), "agent_3": (80, 130, 255)}
STATUS_COLORS = {"working": (90, 220, 90), "no_fuel": (240, 80, 60), "no_ingredients": (230, 190, 60),
                 "waiting_for_space_in_destination": (240, 150, 40), "normal": (200, 200, 200)}

# One row-strip of terrain: per cell, 'u' uncharted, '~' water, 'T' forested, '.' land.
TERRAIN_LUA = """
local s=game.surfaces[1] local f=game.forces.player
local x0,y0,step,w,rows={x0},{y0},{step},{w},{rows}
local out={{}}
for r=0,rows-1 do local line={{}} local y=y0+r*step+step/2
  for c=0,w-1 do local x=x0+c*step+step/2
    local ch='.'
    if not f.is_chunk_charted(s,{{math.floor(x/32),math.floor(y/32)}}) then ch='u'
    elseif s.get_tile(x,y).collides_with('water_tile') then ch='~' end
    line[#line+1]=ch end
  out[#out+1]=table.concat(line) end
rcon.print(table.concat(out,'\\n'))
"""

# Entities binned per cell in a bbox: resources by name, trees counted.
BINS_LUA = """
local s=game.surfaces[1] local x0,y0,x1,y1,step={x0},{y0},{x1},{y1},{step}
local res,trees={{}},{{}}
for _,e in pairs(s.find_entities_filtered{{type='resource',area={{{{x0,y0}},{{x1,y1}}}}}}) do
  local k=math.floor((e.position.x-x0)/step)..','..math.floor((e.position.y-y0)/step)
  local t=res[k] or {{}} t[e.name]=(t[e.name] or 0)+1 res[k]=t end
for _,e in pairs(s.find_entities_filtered{{type='tree',area={{{{x0,y0}},{{x1,y1}}}}}}) do
  local k=math.floor((e.position.x-x0)/step)..','..math.floor((e.position.y-y0)/step)
  trees[k]=(trees[k] or 0)+1 end
rcon.print(helpers.table_to_json({{res=res,trees=trees}}))
"""


POWER_ENTS_LUA = """
local out={{}} local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
for _,e in pairs(game.surfaces[1].find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},name={{'offshore-pump','boiler','steam-engine','lab','small-electric-pole'}}}}) do
  local b=e.bounding_box local wires={{}}
  if e.name=='small-electric-pole' then
    local ok,conns=pcall(function() return e.get_wire_connector(defines.wire_connector_id.pole_copper,false).connections end)
    if ok and conns then for _,c in pairs(conns) do wires[#wires+1]=c.target.owner.position end end end
  out[#out+1]={{name=e.name,x=e.position.x,y=e.position.y,w=b.right_bottom.x-b.left_top.x,h=b.right_bottom.y-b.left_top.y,
    status=e.status and names[e.status] or nil, wires=wires}} end
rcon.print(helpers.table_to_json(out))
"""

LOGISTICS_LUA = """
local out={{}}
for _,e in pairs(game.surfaces[1].find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},type={{'transport-belt','inserter','entity-ghost'}}}}) do
  out[#out+1]={{kind=(e.type=='transport-belt' and 'belt') or (e.type=='inserter' and 'inserter') or 'ghost', x=e.position.x, y=e.position.y, dir=e.direction}} end
rcon.print(helpers.table_to_json(out))
"""


def charted_bounds(world: World, pad: int = 32) -> tuple[int, int, int, int]:
    xs = [c[0] for c in world.charted]
    ys = [c[1] for c in world.charted]
    return min(xs) * 32 - pad, min(ys) * 32 - pad, (max(xs) + 1) * 32 + pad, (max(ys) + 1) * 32 + pad


JUMP = 100  # tiles; longer hops are teleports or gaps between runs, not walks


def read_trails(paths: list[Path]) -> dict[str, list[list[tuple[float, float]]]]:
    """Per agent, a list of trail segments (time-ordered, split at jumps)."""
    points: dict[str, list] = {}
    for p in paths:
        for line in p.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            agent = r.get("thread") if str(r.get("thread", "")).startswith("agent_") else r.get("agent")
            pos = None
            if r.get("kind") == "poll":
                pos = r.get("pos") or r.get("position")
            elif r.get("kind") == "call" and r.get("method") == "walk_to":
                pos = ((r.get("response") or {}).get("result") or {}).get("result", {}).get("options_used", {}).get("start")
                agent = r.get("iface", agent)
            if agent and pos and "x" in pos:
                points.setdefault(agent, []).append((r.get("t", 0), pos["x"], pos["y"]))
    trails: dict[str, list] = {}
    for agent, pts in points.items():
        segs, cur = [], []
        for _, x, y in sorted(pts):
            if cur and math.hypot(x - cur[-1][0], y - cur[-1][1]) > JUMP:
                segs.append(cur)
                cur = []
            cur.append((x, y))
        segs.append(cur)
        trails[agent] = [s for s in segs if len(s) > 1]
    return trails


def render(d: Driver, x0: int, y0: int, x1: int, y1: int, step: int, scale: int, trails: dict, title: str) -> Image.Image:
    w, h = math.ceil((x1 - x0) / step), math.ceil((y1 - y0) / step)
    # Terrain in strips so no single Lua call samples too many tiles.
    rows_per = max(1, 40000 // max(w, 1))
    grid: list[str] = []
    for r0 in range(0, h, rows_per):
        n = min(rows_per, h - r0)
        grid += d.rcon.command("/sc " + TERRAIN_LUA.format(x0=x0, y0=y0 + r0 * step, step=step, w=w, rows=n)).rstrip("\n").split("\n")
    bins = d.lua(BINS_LUA.format(x0=x0, y0=y0, x1=x1, y1=y1, step=step))
    cell_px = max(1, scale * step)
    img = Image.new("RGB", (w * cell_px, h * cell_px), COLORS["uncharted"])
    px = img.load()
    tree_cap = step * step * 0.25

    def fill(cx, cy, col):
        for yy in range(cy * cell_px, (cy + 1) * cell_px):
            for xx in range(cx * cell_px, (cx + 1) * cell_px):
                px[xx, yy] = col

    for cy, line in enumerate(grid[:h]):
        for cx, ch in enumerate(line[:w]):
            if ch == "u":
                continue
            col = COLORS["water"] if ch == "~" else COLORS["land"]
            if ch == "." and (t := bins["trees"].get(f"{cx},{cy}")):
                k = min(1.0, t / tree_cap)
                col = tuple(int(a + (b - a) * k) for a, b in zip(COLORS["land"], COLORS["tree"]))
            fill(cx, cy, col)
    for key, names in bins["res"].items():
        cx, cy = map(int, key.split(","))
        if 0 <= cy < len(grid) and 0 <= cx < len(grid[cy]) and grid[cy][cx] == "u":
            continue
        name = max(names, key=names.get)
        fill(cx, cy, COLORS.get(name, (255, 0, 255)))

    draw = ImageDraw.Draw(img, "RGBA")
    big = max(cell_px, 1) >= 8
    font = ImageFont.truetype(FONT, 11 if not big else 14)
    bold = ImageFont.truetype(FONT_BOLD, 12 if not big else 16)

    def to_px(x, y):
        return ((x - x0) / step * cell_px, (y - y0) / step * cell_px)

    # Trails
    for agent, segs in trails.items():
        col = AGENT_COLORS.get(agent, (255, 255, 255))
        for seg in segs:
            draw.line([to_px(x, y) for x, y in seg], fill=col + (170,), width=2 if not big else 3)

    # Patch labels from world memory
    world = World.load()
    for p in world.patches():
        if p["tiles"] < 20 and p["name"] != "crude-oil":
            continue
        x, y = to_px(p["center"]["x"], p["center"]["y"])
        if 0 <= x < img.width and 0 <= y < img.height:
            label = f"#{p['id']} {p['name'].replace('-ore', '')}"
            draw.text((x + 1, y + 1), label, font=font, fill=(0, 0, 0, 200), anchor="mm")
            draw.text((x, y), label, font=font, fill=(255, 255, 255, 230), anchor="mm")

    # Structures
    for s in B.structures(d):
        x, y = to_px(s["position"]["x"], s["position"]["y"])
        half = max(3, (1 if "chest" in s["name"] else 2) * scale / 2)
        col = STATUS_COLORS.get(s.get("status"), (200, 200, 200))
        shape = {"burner-mining-drill": "rect", "stone-furnace": "ellipse"}.get(s["name"], "chest")
        box = [x - half, y - half, x + half, y + half]
        if shape == "rect":
            draw.rectangle(box, fill=col, outline=(0, 0, 0))
        elif shape == "ellipse":
            draw.ellipse(box, fill=(240, 120, 40), outline=col, width=2)
        else:
            draw.rectangle(box, fill=(150, 110, 60), outline=(0, 0, 0))

    # Belts and inserters (only worth drawing in close-ups)
    if cell_px >= 6:
        small = d.lua(LOGISTICS_LUA.format(x0=x0, y0=y0, x1=x1, y1=y1)) or []
        for e in small:
            x, y = to_px(e["x"], e["y"])
            h = cell_px / step / 2
            dx, dy = {0: (0, -1), 4: (1, 0), 8: (0, 1), 12: (-1, 0)}.get(e["dir"], (0, 0))
            if e["kind"] == "belt":
                draw.rectangle([x - h, y - h, x + h, y + h], fill=(90, 90, 90), outline=(40, 40, 40))
                draw.line([x - dx * h * 0.6, y - dy * h * 0.6, x + dx * h * 0.6, y + dy * h * 0.6], fill=(240, 200, 60), width=2)
            elif e["kind"] == "ghost":
                draw.rectangle([x - h, y - h, x + h, y + h], outline=(120, 200, 255), width=1)
            else:  # inserter: arm points from pickup side to drop side
                draw.ellipse([x - h * 0.45, y - h * 0.45, x + h * 0.45, y + h * 0.45], fill=(230, 180, 40))
                draw.line([x + dx * h, y + dy * h, x - dx * h, y - dy * h], fill=(255, 230, 120), width=2)

    # Power entities: pump, boiler, engine, labs (boxes), poles (dots + copper wires)
    if cell_px >= 3:
        pw = d.lua(POWER_ENTS_LUA.format(x0=x0, y0=y0, x1=x1, y1=y1)) or []
        for e in pw:
            if e["name"] != "small-electric-pole":
                continue
            x, y = to_px(e["x"], e["y"])
            for w in e["wires"]:
                wx, wy = to_px(w["x"], w["y"])
                draw.line([x, y, wx, wy], fill=(200, 120, 60, 200), width=1)
        col = {"offshore-pump": (70, 150, 230), "boiler": (150, 150, 150), "steam-engine": (120, 120, 130), "lab": (90, 200, 230)}
        for e in pw:
            x, y = to_px(e["x"], e["y"])
            if e["name"] == "small-electric-pole":
                r = max(2, cell_px / step * 0.25)
                draw.ellipse([x - r, y - r, x + r, y + r], fill=(160, 100, 50), outline=(0, 0, 0))
                continue
            hw, hh = e["w"] / 2 / step * cell_px, e["h"] / 2 / step * cell_px
            outline = STATUS_COLORS.get(e.get("status"), (230, 230, 230))
            draw.rectangle([x - hw, y - hh, x + hw, y + hh], fill=col[e["name"]], outline=outline, width=2)

    # Agents
    for a in d.call("agent", "list_agents", log=False)["result"]:
        x, y = to_px(a["position"]["x"], a["position"]["y"])
        col = AGENT_COLORS.get(a["interface_name"], (255, 255, 255))
        r = 5 if not big else 8
        draw.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(255, 255, 255), width=2)
        draw.text((x + r + 3, y), a["agent_tag"], font=bold, fill=(255, 255, 255), anchor="lm",
                  stroke_width=2, stroke_fill=(0, 0, 0))

    # Title, scale bar, legend
    tick = d.tick()
    draw.rectangle([0, 0, img.width, 22], fill=(0, 0, 0, 160))
    scale_txt = f"{cell_px / step:g} px per tile" if cell_px >= step else f"1 px = {step / cell_px:g} tiles"
    draw.text((6, 4), f"{title}   tick {tick}   x {x0}..{x1}, y {y0}..{y1}   {scale_txt}",
              font=font, fill=(255, 255, 255))
    bar_tiles = next(t for t in (10, 25, 50, 100, 200, 500) if t / step * cell_px >= 60)
    bx, by = 10, img.height - 14
    draw.rectangle([bx - 4, by - 14, bx + bar_tiles / step * cell_px + 60, by + 8], fill=(0, 0, 0, 150))
    draw.line([bx, by, bx + bar_tiles / step * cell_px, by], fill=(255, 255, 255), width=3)
    draw.text((bx + bar_tiles / step * cell_px + 6, by), f"{bar_tiles} tiles", font=font, fill=(255, 255, 255), anchor="lm")
    lx = img.width - 130
    items = [(n.replace("-ore", ""), COLORS[n]) for n in ("iron-ore", "copper-ore", "coal", "stone", "uranium-ore", "crude-oil")]
    items += [("water", COLORS["water"]), ("trees", COLORS["tree"]), ("uncharted", COLORS["uncharted"])]
    draw.rectangle([lx - 6, 28, img.width - 4, 34 + 15 * len(items)], fill=(0, 0, 0, 150))
    for i, (n, c) in enumerate(items):
        y = 32 + 15 * i
        draw.rectangle([lx, y, lx + 10, y + 10], fill=c, outline=(120, 120, 120))
        draw.text((lx + 16, y + 5), n, font=font, fill=(255, 255, 255), anchor="lm")
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--center", help="x,y (default: the charted area)")
    ap.add_argument("--radius", type=int, default=64)
    ap.add_argument("--step", type=int, help="tiles per cell (default: auto)")
    ap.add_argument("--scale", type=int, default=1, help="pixels per tile at step 1")
    ap.add_argument("--trails", nargs="*", default=[], help="transcript .jsonl files to draw agent trails from")
    ap.add_argument("--title", default="Factorio agents")
    ap.add_argument("--out")
    a = ap.parse_args()

    d = Driver("render")
    if a.center:
        cx, cy = (float(v) for v in a.center.split(","))
        x0, y0, x1, y1 = int(cx - a.radius), int(cy - a.radius), int(cx + a.radius), int(cy + a.radius)
    else:
        x0, y0, x1, y1 = charted_bounds(World.load())
    span = max(x1 - x0, y1 - y0)
    step = a.step or max(1, math.ceil(span / 1200))
    scale = a.scale if a.center else 1
    trails = read_trails([Path(p) for p in a.trails])
    img = render(d, x0, y0, x1, y1, step, scale, trails, a.title)
    out = Path(a.out) if a.out else ROOT / "renders" / f"{datetime.now():%Y%m%dT%H%M%S}-map.png"
    out.parent.mkdir(exist_ok=True)
    img.save(out)
    d.close()
    print(out, img.size)


if __name__ == "__main__":
    main()
