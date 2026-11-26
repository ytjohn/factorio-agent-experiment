#!/usr/bin/env python3
"""Create a fresh play world (docs/gateway.md "Worlds").

  python3 scripts/new_world.py <world_id> [--seed N] [--bodies 3] [--space-age] [--split lead-a:1,lead-b:1]
                               [--no-cliffs] [--playbook ANCHOR_BLOCK]

--no-cliffs: no cliffs (cliff explosives need Vulcanus). --playbook NP53: a playbook world (docs/playbook.md):
the playbook mission ladder and the anchor block where the phase base's bus row 0 goes (scripts/scout_world.py
finds one). The kit is stocked separately (scripts/stock_kit.py).

Steps (the server must be stopped; this script starts it at the end):
  1. worlds/<world_id>/: map-gen-settings.json (enemies off), map-settings.json (no expansion),
     world.json (seed, mods, bodies, initial leases). Tracked in git, so a world can be regenerated.
  2. data/mods/mod-list.json: Space Age mods on or off; the newest fv_embodied_agent zip from
     mod-source/factorio-embodied/dist is installed (older ones removed).
  3. Factorio --create data/saves/<world_id>.zip with those settings; data/current-save points at it.
  4. Start the server, spawn the bodies (labelled body-1…), write state/<world_id>/ for the gateway.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTORIO_HOME = Path(os.environ.get("FACTORIO_HOME", Path.home() / "Downloads/factorio/factorio-headless"))
BINARY = FACTORIO_HOME / "bin/x64/factorio"
SERVICE = "factorio-agent-headless.service"
SA_MODS = ("elevated-rails", "quality", "recycler", "space-age")


def sh(*cmd, check=True) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"{' '.join(map(str, cmd))} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def server_active() -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", SERVICE]).returncode == 0


def map_settings(world_dir: Path, seed: int | None, cliffs: bool = True) -> None:
    gen = json.loads((FACTORIO_HOME / "data/map-gen-settings.example.json").read_text())
    gen = {k: v for k, v in gen.items() if not k.startswith("_")}
    gen["peaceful_mode"] = True
    gen["no_enemies_mode"] = True
    gen["autoplace_controls"]["enemy-base"] = {"frequency": 0, "size": 0, "richness": 0}
    if seed is not None:
        gen["seed"] = seed
    if not cliffs:
        gen["cliff_settings"] = {**gen.get("cliff_settings", {}), "richness": 0}
    (world_dir / "map-gen-settings.json").write_text(json.dumps(gen, indent=1) + "\n")
    ms = json.loads((FACTORIO_HOME / "data/map-settings.example.json").read_text())
    ms = {k: v for k, v in ms.items() if not k.startswith("_")}
    ms["enemy_expansion"]["enabled"] = False
    ms["enemy_evolution"]["enabled"] = False
    (world_dir / "map-settings.json").write_text(json.dumps(ms, indent=1) + "\n")


def mod_list(space_age: bool) -> None:
    p = ROOT / "data/mods/mod-list.json"
    ml = json.loads(p.read_text())
    for m in ml["mods"]:
        if m["name"] in SA_MODS:
            m["enabled"] = space_age
    p.write_text(json.dumps(ml, indent=2) + "\n")
    dist = sorted((ROOT / "mod-source/factorio-embodied/dist").glob("fv_embodied_agent_*.zip"),
                  key=lambda f: tuple(int(x) for x in f.stem.split("_")[-1].split(".")))
    newest = dist[-1]
    for old in (ROOT / "data/mods").glob("fv_embodied_agent_*.zip"):
        if old.name != newest.name:
            old.unlink()
    shutil.copy2(newest, ROOT / "data/mods" / newest.name)
    print(f"mods: space-age={'on' if space_age else 'off'}, {newest.name}")


def wait_rcon(timeout: float = 120):
    sys.path.insert(0, str(ROOT / "scripts"))
    from driver import Driver
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            d = Driver("new-world")
            d.tick()
            return d
        except Exception:
            time.sleep(2)
    sys.exit("server did not answer RCON")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("world_id")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--bodies", type=int, default=3)
    ap.add_argument("--space-age", action="store_true")
    ap.add_argument("--split", default="", help="initial leases, e.g. lead-a:1,lead-b:1 (rest in the pool)")
    ap.add_argument("--no-cliffs", action="store_true")
    ap.add_argument("--playbook", metavar="ANCHOR_BLOCK", help="a playbook world anchored at this block")
    a = ap.parse_args()
    if server_active():
        sys.exit(f"stop the server first: systemctl --user stop {SERVICE}")
    save = ROOT / "data/saves" / f"{a.world_id}.zip"
    if save.exists():
        sys.exit(f"{save} exists; pick another world id")

    wd = ROOT / "worlds" / a.world_id
    wd.mkdir(parents=True, exist_ok=True)
    map_settings(wd, a.seed, cliffs=not a.no_cliffs)
    mod_list(a.space_age)

    cfg = ROOT / "data/config.ini"
    cfg.write_text(f"[path]\nread-data={FACTORIO_HOME / 'data'}\nwrite-data={ROOT / 'data'}\n")
    cmd = [str(BINARY), "--config", str(cfg), "--mod-directory", str(ROOT / "data/mods"),
           "--create", str(save), "--map-gen-settings", str(wd / "map-gen-settings.json"),
           "--map-settings", str(wd / "map-settings.json")]
    if a.seed is not None:
        cmd += ["--map-gen-seed", str(a.seed)]
    out = sh(*cmd)
    if not save.exists():
        sys.exit("save was not created:\n" + out[-2000:])
    (ROOT / "data/current-save").write_text(str(save) + "\n")
    print(f"created {save}")

    sh("systemctl", "--user", "start", SERVICE)
    d = wait_rcon()
    seed = d.lua("rcon.print(game.surfaces[1].map_gen_settings.seed)")
    enemies = d.lua("rcon.print(game.surfaces[1].count_entities_filtered{force='enemy'})")
    # no freeplay intro cutscene or crash site for humans joining to watch (sa-2: the first one had to skip it)
    d.lua("remote.call('freeplay','set_skip_intro',true) remote.call('freeplay','set_disable_crashsite',true) "
          "rcon.print('1')")
    bodies = []
    for i in range(1, a.bodies + 1):
        pos = {"x": (i - (a.bodies + 1) / 2) * 3, "y": 2}
        r = d.call("agent", "spawn_agent", {"position": pos, "label": f"body-{i}"})
        if not r.get("ok"):
            sys.exit(f"spawn failed: {r}")
        bodies.append(r["result"]["interface_name"])
    leases, it = {}, iter(bodies)
    for part in filter(None, a.split.split(",")):
        ctrl, n = part.split(":")
        leases[ctrl] = [next(it) for _ in range(int(n))]
    world = {"world_id": a.world_id, "seed": seed, "space_age": a.space_age, "bodies": leases,
             "all_bodies": bodies, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "mod": next((ROOT / "data/mods").glob("fv_embodied_agent_*.zip")).name}
    (wd / "world.json").write_text(json.dumps(world, indent=1) + "\n")
    st = ROOT / "state" / a.world_id
    st.mkdir(parents=True, exist_ok=True)
    (st / "world.json.meta").write_text(json.dumps({**world, "created": time.time()}, indent=1))
    if a.playbook:
        import playbook as PB
        (st / "world-config.json").write_text(json.dumps({"missions": "docs/missions-playbook.toml"}, indent=1))
        world["playbook"] = PB.set_anchor(st, a.playbook, "operator")["anchor"]
        (wd / "world.json").write_text(json.dumps(world, indent=1) + "\n")
    print(json.dumps({"seed": seed, "enemies_on_map": enemies, "bodies": bodies, "leases": leases}))
    d.close()


if __name__ == "__main__":
    main()
