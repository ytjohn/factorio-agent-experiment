#!/usr/bin/env python3
"""Gateway websocket server (docs/gateway.md).

  .venv/bin/python scripts/gateway.py --world dev [--port 27100]

Protocol (JSON text frames):
  → {"type":"hello","controller":"lead-a","token":"…","coalesce_ms":3000}
  ← {"type":"welcome", world_id, tick, bodies, mod_version, tools:[…]}
  → {"type":"call","id":"c1","tool":"goto","args":{…}}
  ← {"type":"reply","id":"c1","ok":true,"result":{…}} | {"ok":false,"error":{"code","message"}}
  ← {"type":"events","events":[{class:"wake"|"ambient", kind, …}, …]}   batched per coalesce window
Tokens: FAC_GATEWAY_TOKEN in <controllers dir>/<controller>.env (scripts/new_controller.py).
"""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from driver import ROOT, Driver
from gateway_core import Gateway, ToolError

CONTROLLERS_DIR = Path(os.environ.get("FAC_CONTROLLERS_DIR", Path.home() / ".config" / "factorio-agents"))
MIN_MOD = (0, 2, 0)
RATE_PER_S = 5.0
BURST = 10


def load_tokens() -> dict[str, str]:
    out = {}
    for f in CONTROLLERS_DIR.glob("*.env"):
        for line in f.read_text().splitlines():
            if line.startswith("FAC_GATEWAY_TOKEN="):
                out[f.stem] = line.split("=", 1)[1].strip().strip('"')
    return out


class Session:
    def __init__(self, server: "Server", ws, controller: str, coalesce_ms: int):
        self.server, self.ws, self.controller = server, ws, controller
        self.coalesce = max(0.2, coalesce_ms / 1000)
        self.queue: asyncio.Queue = asyncio.Queue()
        self.tokens, self.refill = float(BURST), time.monotonic()
        self.loop = asyncio.get_running_loop()

    def listener(self, ev: dict) -> None:            # called from core threads
        self.loop.call_soon_threadsafe(self.queue.put_nowait, ev)

    def allow(self) -> bool:
        now = time.monotonic()
        self.tokens = min(BURST, self.tokens + (now - self.refill) * RATE_PER_S)
        self.refill = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True

    async def sender(self) -> None:
        while True:
            first = await self.queue.get()
            batch = [first]
            await asyncio.sleep(self.coalesce)
            while not self.queue.empty():
                batch.append(self.queue.get_nowait())
            await self.ws.send(json.dumps({"type": "events", "events": batch}, default=str))


class Server:
    def __init__(self, core: Gateway):
        self.core = core
        self.sessions: dict[str, Session] = {}

    async def handle(self, ws) -> None:
        try:
            hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        except Exception:
            await ws.close(4000, "expected hello")
            return
        ctrl, token = hello.get("controller"), hello.get("token")
        if hello.get("type") != "hello" or not ctrl or load_tokens().get(ctrl) != token:
            await ws.send(json.dumps({"type": "error", "error": {"code": "auth", "message": "bad controller or token"}}))
            await ws.close(4001, "auth")
            return
        old = self.sessions.get(ctrl)
        if old:
            await old.ws.close(4002, "replaced by a new connection")
        sess = Session(self, ws, ctrl, int(hello.get("coalesce_ms") or 3000))
        self.sessions[ctrl] = sess
        welcome = await asyncio.to_thread(self.core.connect, ctrl, sess.listener)
        await ws.send(json.dumps({"type": "welcome", **welcome, "controller": ctrl, "tools": self.core.tool_list(ctrl)},
                                 default=str))
        sender = asyncio.create_task(sess.sender())
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "call":
                    asyncio.create_task(self.do_call(sess, msg))
                elif msg.get("type") == "ping":
                    self.core.touch(ctrl)
                    await ws.send(json.dumps({"type": "pong", "id": msg.get("id")}))
        except ConnectionClosed:
            pass
        finally:
            sender.cancel()
            if self.sessions.get(ctrl) is sess:
                self.sessions.pop(ctrl)
                self.core.disconnect(ctrl)

    async def do_call(self, sess: Session, msg: dict) -> None:
        cid = msg.get("id")
        # right_now is the plugin's own cached read before each model call, not the model's: it doesn't count
        if msg.get("tool") != "right_now" and not sess.allow():
            reply = {"type": "reply", "id": cid, "ok": False,
                     "error": {"code": "rate_limited", "message": f"over {RATE_PER_S}/s"}}
        else:
            try:
                res = await asyncio.to_thread(self.core.call, sess.controller, msg.get("tool"), msg.get("args") or {})
                reply = {"type": "reply", "id": cid, "ok": True, "result": res}
            except ToolError as exc:
                reply = {"type": "reply", "id": cid, "ok": False, "error": {"code": exc.code, "message": str(exc)}}
            except Exception as exc:
                reply = {"type": "reply", "id": cid, "ok": False,
                         "error": {"code": "internal", "message": f"{type(exc).__name__}: {str(exc)[:300]}"}}
        try:
            await sess.ws.send(json.dumps(reply, default=str))
        except ConnectionClosed:
            pass

    async def follow_chat(self, path: Path) -> None:
        """Follow the server's console log (--console-log) and pass player chat to the core."""
        import re
        line_re = re.compile(r"\[CHAT\] (?P<name>[^:]+): (?P<text>.*)$")
        pos = path.stat().st_size if path.exists() else 0
        while True:
            await asyncio.sleep(1)
            try:
                size = path.stat().st_size
            except FileNotFoundError:
                continue
            if size < pos:                       # rotated or truncated on server restart
                pos = 0
            if size == pos:
                continue
            with path.open("r", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
            for line in chunk.splitlines():
                m = line_re.search(line)
                if m and not m.group("name").startswith("<"):
                    await asyncio.to_thread(self.core.human_chat, m.group("name").strip(), m.group("text").strip())

    async def heartbeat(self) -> None:
        while True:
            hb = {"t": time.time(), "world_id": self.core.world_id, "connected": sorted(self.sessions),
                  "leases": self.core.leases, "running": {b: j.view() for b, j in self.core.running.items()}}
            try:
                self.core._save_json("gateway.json", hb)
            except Exception:
                pass
            await asyncio.sleep(10)


def check_mod(d: Driver) -> None:
    v = d.lua("rcon.print(script.active_mods['fv_embodied_agent'])")
    v = v.get("_raw") if isinstance(v, dict) else str(v)
    if tuple(int(x) for x in str(v).split(".")) < MIN_MOD:
        raise SystemExit(f"fv_embodied_agent {v} is older than {'.'.join(map(str, MIN_MOD))}")


async def amain(world: str, host: str, port: int) -> None:
    d = Driver(f"gateway-{world}")
    check_mod(d)
    core = Gateway(d, world)
    srv = Server(core)
    asyncio.create_task(srv.heartbeat())
    asyncio.create_task(srv.follow_chat(ROOT / "data" / "console.log"))
    async with serve(srv.handle, host, port, max_size=4 * 1024 * 1024):
        print(f"gateway: world {world}, ws://{host}:{port}, bodies {core.bodies}, "
              f"controllers {sorted(load_tokens())}", flush=True)
        await asyncio.Future()


def main() -> None:
    ap = argparse.ArgumentParser()
    cur = ROOT / "data" / "current-save"
    default_world = Path(cur.read_text().strip()).stem if cur.exists() else "dev"
    ap.add_argument("--world", default=os.environ.get("FAC_WORLD", default_world),
                    help="defaults to the save named in data/current-save (scripts/new_world.py)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("FAC_GATEWAY_PORT", "27100")))
    a = ap.parse_args()
    asyncio.run(amain(a.world, a.host, a.port))


if __name__ == "__main__":
    main()
