#!/usr/bin/env python3
"""Scout seeds for a playbook world without touching the running server.

  .venv/bin/python scripts/scout_world.py SEED [SEED ...] [--radius 9] [--out DIR]

For each seed: create the map (enemies off, cliffs off: cliff explosives need Vulcanus) in a scratch data
directory, host it on its own ports, generate the blocks around spawn, and record per 50x50 city block the ore
(by type), water tiles and cliffs. Then search for the anchor (the block where the bus's row 0 goes) that puts
every Phase 1 and Phase 2 template block on clean ground (no ore, water or cliffs) with iron, copper, coal and
stone patches and water close to the blocks that take them. Prints the best layouts as block maps and writes
<out>/<seed>.json.
"""

import argparse
import json
import math
import os
import secrets
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import new_world as NW  # noqa: E402
from rcon import Rcon  # noqa: E402

GAME_PORT, RCON_PORT = 34297, 27115
SCAN_LUA = """
local s=game.surfaces[1] local R={r}
s.request_to_generate_chunks({{0,0}}, math.ceil(R*50/32)+1) s.force_generate_chunk_requests()
local out={{}}
local function key(x,y) return math.floor(x/50)..','..math.floor(y/50) end
local function add(k,f,n) local b=out[k] if not b then b={{}} out[k]=b end b[f]=(b[f] or 0)+n end
local area={{{{-R*50,-R*50}},{{R*50,R*50}}}}
for _,e in pairs(s.find_entities_filtered{{area=area,type='resource'}}) do add(key(e.position.x,e.position.y),e.name,e.amount) end
for _,e in pairs(s.find_entities_filtered{{area=area,type='cliff'}}) do add(key(e.position.x,e.position.y),'cliff',1) end
for _,t in pairs(s.find_tiles_filtered{{area=area,collision_mask='water_tile'}}) do add(key(t.position.x,t.position.y),'water',1) end
rcon.print(helpers.table_to_json(out))
"""
ORES = ("iron-ore", "copper-ore", "coal", "stone")
NEEDS = {"iron-ore": 2, "copper-ore": 1, "coal": 1, "stone": 1}      # patches the Phase 1 smelting wants


def scan(seed: int, radius: int, work: Path) -> dict:
    wd = work / str(seed)
    if wd.exists():
        shutil.rmtree(wd)
    (wd / "data").mkdir(parents=True)
    NW.map_settings(wd, seed)
    gen = json.loads((wd / "map-gen-settings.json").read_text())
    gen["cliff_settings"] = {**gen.get("cliff_settings", {}), "richness": 0}
    (wd / "map-gen-settings.json").write_text(json.dumps(gen, indent=1))
    cfg = wd / "config.ini"
    cfg.write_text(f"[path]\nread-data={NW.FACTORIO_HOME / 'data'}\nwrite-data={wd / 'data'}\n")
    save = wd / "scout.zip"
    base = [str(NW.BINARY), "--config", str(cfg), "--mod-directory", str(ROOT / "data/mods")]
    NW.sh(*base, "--create", str(save), "--map-gen-settings", str(wd / "map-gen-settings.json"),
          "--map-settings", str(wd / "map-settings.json"), "--map-gen-seed", str(seed))
    pw = secrets.token_hex(8)
    ss = wd / "server-settings.json"
    settings = json.loads((ROOT / "server-settings.json").read_text())
    settings.update({"name": "scout", "description": "seed scout", "visibility": {"public": False, "lan": False},
                     "auto_pause": False, "autosave_interval": 0})
    ss.write_text(json.dumps(settings))
    log = (wd / "server.log").open("w")
    p = subprocess.Popen(base + ["--start-server", str(save), "--port", str(GAME_PORT), "--server-settings", str(ss),
                                 "--rcon-bind", f"127.0.0.1:{RCON_PORT}", "--rcon-password", pw],
                         stdout=log, stderr=subprocess.STDOUT)
    try:
        r = None
        for _ in range(90):
            try:
                r = Rcon(RCON_PORT, pw, timeout=600)
                break
            except OSError:
                time.sleep(2)
        if not r:
            raise SystemExit(f"scout server for {seed} did not answer; see {wd / 'server.log'}")
        out = r.command("/sc " + SCAN_LUA.format(r=radius)).strip()
        out = r.command("/sc " + SCAN_LUA.format(r=radius)).strip()   # the first /sc prints the achievements warning
        r.close()
        cells = json.loads(out)
    finally:
        p.terminate()
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            p.kill()
    shutil.rmtree(wd / "data", ignore_errors=True)
    return {tuple(int(v) for v in k.split(",")): v for k, v in cells.items()}


def phase_cells() -> dict:
    """{(col, row): template} for Phase 1 and 2 blocks (bus at col 0), and the ore approach columns."""
    out = {}
    for f in sorted((ROOT / "blueprints/playbook").glob("p[12]-*.toml")):
        t = tomllib.loads(f.read_text())
        if t.get("kind") == "approach":
            continue
        out.setdefault(tuple(t["place"]), t["name"])
    return out


def smelters() -> dict:
    """{(col, row): ore} for Phase 1's smelting blocks."""
    out = {}
    for f in sorted((ROOT / "blueprints/playbook").glob("p1-smelting-*.toml")):
        t = tomllib.loads(f.read_text())
        ore = {"iron": "iron-ore", "copper": "copper-ore", "stone": "stone"}.get(t["name"].split("-")[2], "iron-ore")
        out[tuple(t["place"])] = ore
    return out


def clean(c: dict | None) -> bool:
    return not c or not any(c.get(k) for k in ("water", "cliff", *ORES, "uranium-ore", "crude-oil"))


def patches(cells: dict) -> dict:
    """ore -> [(bx, by, amount)] blocks holding a useful amount."""
    out = {o: [] for o in ORES + ("water", "crude-oil")}
    for (bx, by), c in cells.items():
        for o in ORES:
            if c.get(o, 0) > 50_000:
                out[o].append((bx, by, c[o]))
        if c.get("water", 0) > 100:
            out["water"].append((bx, by, c["water"]))
        if c.get("crude-oil"):
            out["crude-oil"].append((bx, by, c["crude-oil"]))
    return out


def layouts(cells: dict, radius: int, top: int = 3) -> list:
    blocks = phase_cells()
    smelt = smelters()
    pt = patches(cells)
    found = []
    for ax in range(-radius + 2, radius - 2):
        for ay in range(-radius + 5, radius - 4):
            dirty = [n for (c, r), n in blocks.items() if not clean(cells.get((ax + c, ay + r)))]
            if dirty:
                continue
            # each smelting block to its nearest patch of its ore (and coal), in blocks
            dist = 0.0
            for (c, r), ore in smelt.items():
                for o in (ore, "coal"):
                    ps = pt[o]
                    dist += min((math.hypot(px - (ax + c), py - (ay + r)) for px, py, _ in ps), default=99)
            water = min((math.hypot(px - ax, py - ay) for px, py, _ in pt["water"]), default=99)
            spawn = math.hypot(ax, ay)
            found.append({"anchor": (ax, ay), "score": round(dist + water + spawn * 0.3, 1),
                          "ore_distance": round(dist, 1), "water_distance": round(water, 1),
                          "from_spawn": round(spawn, 1)})
    found.sort(key=lambda f: f["score"])
    return found[:top]


def draw(cells: dict, radius: int, anchor: tuple | None) -> str:
    blocks = phase_cells()
    mark = {(anchor[0] + c, anchor[1] + r): n for (c, r), n in blocks.items()} if anchor else {}
    sym = {"iron-ore": "i", "copper-ore": "c", "coal": "k", "stone": "s", "uranium-ore": "u", "crude-oil": "o"}
    rows = []
    for by in range(-radius, radius):
        row = ""
        for bx in range(-radius, radius):
            c = cells.get((bx, by)) or {}
            if (bx, by) in mark:
                n = mark[(bx, by)]
                ch = "=" if "bus" in n else ("#" if "smelting" in n else "B")
            elif c.get("water", 0) > 100:
                ch = "~"
            else:
                ores = [o for o in sym if c.get(o, 0) > 20_000]
                ch = sym[max(ores, key=lambda o: c[o])] if ores else "."
            if (bx, by) == (0, 0) and (bx, by) not in mark:
                ch = "@"
            row += ch + " "
        rows.append(row)
    return "\n".join(rows) + ("\n  = bus, # smelting, B other blocks, i iron, c copper, k coal, s stone, ~ water, "
                              "o oil, u uranium, @ spawn" if anchor else "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("seeds", nargs="+", type=int)
    ap.add_argument("--radius", type=int, default=9, help="blocks each way from spawn")
    ap.add_argument("--out", default=str(ROOT / "worlds" / "scout"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(os.environ.get("SCOUT_WORK", "/tmp/factorio-scout"))
    for seed in a.seeds:
        t0 = time.time()
        cells = scan(seed, a.radius, work)
        best = layouts(cells, a.radius)
        (out / f"{seed}.json").write_text(json.dumps({"seed": seed, "radius": a.radius, "layouts": best,
                                                      "cells": {f"{k[0]},{k[1]}": v for k, v in cells.items()}}))
        print(f"\n=== seed {seed} ({time.time() - t0:.0f}s): {len(best)} layouts" + (f", best {best[0]}" if best else ""))
        print(draw(cells, a.radius, tuple(best[0]["anchor"]) if best else None))


if __name__ == "__main__":
    main()
