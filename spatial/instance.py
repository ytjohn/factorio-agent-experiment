"""A grader instance: a headless Factorio of its own (base game only, no mods), driven over RCON.

It never touches the play server: its own write-data directory (spatial/.runtime/<port>/), its own game and RCON
ports, a scenario with an empty control script. Started once, reused for many attempts.

    with Instance() as g:
        print(g.lua("rcon.print(game.tick)"))
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from rcon import Rcon  # noqa: E402

FACTORIO_HOME = Path(os.environ.get("FACTORIO_HOME", Path.home() / "Downloads/factorio/factorio-headless"))
BINARY = FACTORIO_HOME / "bin/x64/factorio"
RUNTIME = Path(__file__).resolve().parent / ".runtime"

# Kept quiet on purpose: game.tick_paused holds the world still between steps; game.ticks_to_run advances it.
CONTROL_LUA = """-- spatial grader scenario: the grader drives everything over RCON
script.on_init(function()
  game.tick_paused = true
end)
"""


def mod_zip(name: str) -> Path:
    """The newest built zip of one of this repo's mods (mod-source/*/dist/<name>_<version>.zip)."""
    def version(p: Path):
        return tuple(int(x) for x in p.stem.rsplit("_", 1)[1].split("."))
    zips = sorted(Path(__file__).resolve().parent.parent.glob(f"mod-source/*/dist/{name}_*.zip"), key=version)
    if not zips:
        raise FileNotFoundError(f"no built zip for mod {name} under mod-source/*/dist")
    return zips[-1]


class Instance:
    def __init__(self, port: int = 34297, rcon_port: int = 27315, speed: float = 60.0, host: str = "127.0.0.1",
                 max_players: int = 1, mods: tuple[str, ...] = ()):
        """`mods`: extra mods to load from mod-source/*/dist (the newest zip of each), e.g. ("fv_embodied_agent",)
        for the workshop's bodies. None by default: the spatial tasks run on the base game alone."""
        self.port, self.rcon_port, self.speed, self.host, self.max_players = port, rcon_port, speed, host, max_players
        self.mods = tuple(mods)
        self.dir = RUNTIME / str(port)
        self.password = secrets.token_hex(12)
        self.proc: subprocess.Popen | None = None
        self.rcon: Rcon | None = None

    # ------------------------------------------------------------------ lifecycle
    def _write_runtime(self) -> list[str]:
        d = self.dir
        (d / "mods").mkdir(parents=True, exist_ok=True)
        for old in (d / "mods").glob("*.zip"):
            old.unlink()
        for m in self.mods:
            shutil.copy(mod_zip(m), d / "mods")
        (d / "mods/mod-list.json").write_text(json.dumps({"mods": [
            {"name": n, "enabled": n == "base"}
            for n in ("base", "elevated-rails", "quality", "recycler", "space-age")]
            + [{"name": m, "enabled": True} for m in self.mods]}))
        sc = d / "scenarios/spatial"
        sc.mkdir(parents=True, exist_ok=True)
        (sc / "control.lua").write_text(CONTROL_LUA)
        cfg = d / "config.ini"
        cfg.write_text(f"[path]\nread-data={FACTORIO_HOME / 'data'}\nwrite-data={d}\n")
        st = json.loads((FACTORIO_HOME / "data/server-settings.example.json").read_text())
        st.update({"name": "spatial grader", "visibility": {"public": False, "lan": False},
                   "require_user_verification": False, "auto_pause": False, "autosave_interval": 0,
                   "max_players": self.max_players})
        (d / "server-settings.json").write_text(json.dumps(st))
        return [str(BINARY), "--config", str(cfg), "--mod-directory", str(d / "mods"),
                "--start-server-load-scenario", "spatial", "--server-settings", str(d / "server-settings.json"),
                "--bind", f"{self.host}:{self.port}", "--rcon-bind", f"127.0.0.1:{self.rcon_port}",
                "--rcon-password", self.password]

    def start(self, timeout: float = 90) -> "Instance":
        cmd = self._write_runtime()
        self.log = open(self.dir / "server.log", "w")
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(f"grader Factorio exited ({self.proc.returncode}); see {self.dir / 'server.log'}")
            try:
                self.rcon = Rcon(self.rcon_port, self.password)
                self.lua("rcon.print(game.tick)")
                self.lua(f"game.speed={self.speed} game.tick_paused=true rcon.print(1)")
                return self
            except (OSError, ConnectionError):
                time.sleep(0.5)
        self.stop()
        raise RuntimeError("grader Factorio did not answer RCON")

    def stop(self) -> None:
        if self.rcon:
            try:
                self.rcon.close()
            except OSError:
                pass
            self.rcon = None
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def __enter__(self) -> "Instance":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    # ------------------------------------------------------------------ calls
    def lua(self, code: str):
        """Run Lua (silent command); returns the decoded JSON printed with rcon.print, or the raw text."""
        out = self.rcon.command("/sc " + code.replace("\n", " ")).strip()
        if not out:
            return None
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            if "error" in out.lower() or "attempt to" in out or "stack traceback" in out:
                raise RuntimeError(f"Lua error: {out[:800]}")
            return out

    def run_ticks(self, ticks: int, timeout: float = 120) -> int:
        """Advance the paused game by `ticks` and wait until it is paused again. Returns the tick reached."""
        start = int(self.lua("rcon.print(game.tick)"))
        self.lua(f"game.ticks_to_run={int(ticks)} rcon.print(1)")
        t0 = time.time()
        while time.time() - t0 < timeout:
            now = int(self.lua("rcon.print(game.tick)"))
            if now >= start + ticks:
                return now
            time.sleep(0.05)
        raise TimeoutError(f"ran {ticks} ticks from {start}, still not done after {timeout}s")
