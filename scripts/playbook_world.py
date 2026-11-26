#!/usr/bin/env python3
"""Create (or re-create from scratch) a playbook world in one go: map, bodies, kit, research, steam block.

  .venv/bin/python scripts/playbook_world.py sa-2 --seed 1331634487 --anchor NN23 --kit NN42 --steam NM48 --replace

Steps: 1. with --replace, the world's save goes to data/saves/archive/ and its state to state/archive/
(<world>-<stamp>); 2. scripts/new_world.py (cliffs off, the playbook anchor, bodies and leases); 3.
scripts/stock_kit.py (the kit depot and research); 4. the steam block's block (fac_playbook anchor template=...).
The game server is stopped first and left running; the gateway must not be running (it holds the world's state).
"""

import argparse
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import new_world as NW  # noqa: E402
import playbook as PB  # noqa: E402

PY = str(ROOT / ".venv/bin/python")


def gateway_up(port: int = 27100) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("world")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--anchor", required=True, help="block where the bus's row 0 goes (scripts/scout_world.py)")
    ap.add_argument("--kit", required=True, help="the kit depot block")
    ap.add_argument("--steam", required=True, help="the steam block's block (by water and coal)")
    ap.add_argument("--bodies", type=int, default=5)
    ap.add_argument("--split", default="lead-a:2,lead-b:2")
    ap.add_argument("--replace", action="store_true", help="archive the existing world of this name first")
    a = ap.parse_args()
    if gateway_up():
        sys.exit("stop the gateway first (it holds the world's state)")
    save = ROOT / "data/saves" / f"{a.world}.zip"
    st = ROOT / "state" / a.world
    if save.exists() or st.exists():
        if not a.replace:
            sys.exit(f"{a.world} exists; --replace archives it and starts again")
    if NW.server_active():
        NW.sh("systemctl", "--user", "stop", NW.SERVICE)
        time.sleep(3)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    if save.exists():
        (ROOT / "data/saves/archive").mkdir(exist_ok=True)
        shutil.move(save, ROOT / "data/saves/archive" / f"{a.world}-{stamp}.zip")
    if st.exists():
        (ROOT / "state/archive").mkdir(exist_ok=True)
        shutil.move(st, ROOT / "state/archive" / f"{a.world}-{stamp}")
    subprocess.run([PY, str(ROOT / "scripts/new_world.py"), a.world, "--seed", str(a.seed), "--space-age",
                    "--no-cliffs", "--playbook", a.anchor, "--bodies", str(a.bodies), "--split", a.split], check=True)
    subprocess.run([PY, str(ROOT / "scripts/stock_kit.py"), a.world, a.kit], check=True)
    print(PB.set_block(st, "nilaus-steam-power", a.steam, "operator"))
    print(f"{a.world} ready: start the gateway, then a session")


if __name__ == "__main__":
    main()
