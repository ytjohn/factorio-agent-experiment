"""Shared helpers for experiment drivers: RCON remote calls + JSONL transcript."""

import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rcon import ROOT, Rcon, load_env  # noqa: E402


class JobCancelled(RuntimeError):
    """Raised inside a gateway job thread whose job was cancelled, at its next game call."""


class Driver:
    def __init__(self, experiment: str):
        env = load_env()
        self.rcon = Rcon(int(env.get("RCON_PORT", "27015")), env["RCON_PASSWORD"])
        runs = ROOT / "runs"
        runs.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        self.path = runs / f"{stamp}-{experiment}.jsonl"
        self.log_file = self.path.open("a")
        self.lock = threading.RLock()  # one RCON connection shared by explorer threads

    def log(self, kind: str, **fields) -> None:
        rec = {"t": round(time.time(), 3), "thread": threading.current_thread().name, "kind": kind, **fields}
        with self.lock:
            self.log_file.write(json.dumps(rec) + "\n")
            self.log_file.flush()

    def lua(self, body: str):
        """Run Lua that must rcon.print exactly one JSON value; return it decoded."""
        if getattr(threading.current_thread(), "fac_cancelled", False):
            raise JobCancelled("job cancelled")
        with self.lock:
            out = self.rcon.command("/sc " + body).strip()
        if out.startswith("Cannot execute command"):
            self.log("lua_error", error=out, body=body[:500])
            raise RuntimeError(out)
        try:
            return json.loads(out) if out else None
        except json.JSONDecodeError:
            return {"_raw": out}

    def call(self, iface: str, method: str, *args, log: bool = True):
        """remote.call(iface, method, ...) with JSON-encoded args; returns decoded result + tick."""
        args_json = json.dumps(list(args))
        body = (
            f"local a=helpers.json_to_table([==[{args_json}]==]) or {{}} "
            f"local ok,r=pcall(remote.call,'{iface}','{method}',table.unpack(a,1,{len(args)})) "
            f"rcon.print(helpers.table_to_json({{tick=game.tick, ok=ok, result=ok and r or tostring(r)}}))"
        )
        res = self.lua(body)
        if log:
            self.log("call", iface=iface, method=method, args=list(args), response=res)
        return res

    def tick(self) -> int:
        return self.lua("rcon.print(game.tick)")

    def close(self) -> None:
        self.log_file.close()
        self.rcon.close()
