"""Synchronous gateway client for Python controllers (lead.py, tests, experiment scripts).

    gw = GatewayClient("lead-a")            # token from ~/.config/factorio-agents/lead-a.env
    gw.call("lease_take", target="agent_1")
    job = gw.call("goto", body="agent_1", x=10, y=0)
    for ev in gw.wait(kinds={"job"}, timeout=120): ...
"""

import itertools
import json
import os
import queue
import threading
import time
from pathlib import Path

from websockets.sync.client import connect

CONTROLLERS_DIR = Path(os.environ.get("FAC_CONTROLLERS_DIR", Path.home() / ".config" / "factorio-agents"))


class GatewayError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def token_for(controller: str) -> str:
    for line in (CONTROLLERS_DIR / f"{controller}.env").read_text().splitlines():
        if line.startswith("FAC_GATEWAY_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"')
    raise KeyError(controller)


class GatewayClient:
    def __init__(self, controller: str, url: str | None = None, token: str | None = None, coalesce_ms: int = 1000):
        url = url or f"ws://127.0.0.1:{os.environ.get('FAC_GATEWAY_PORT', '27100')}"
        self.controller = controller
        self.ws = connect(url, max_size=4 * 1024 * 1024)
        self.ws.send(json.dumps({"type": "hello", "controller": controller, "token": token or token_for(controller),
                                 "coalesce_ms": coalesce_ms}))
        first = json.loads(self.ws.recv(timeout=15))
        if first.get("type") != "welcome":
            raise GatewayError(first.get("error", {}).get("code", "?"), str(first))
        self.welcome = first
        self.events: queue.Queue = queue.Queue()
        self._pending: dict[str, queue.Queue] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read, name=f"gw-{controller}", daemon=True)
        self._reader.start()

    def _read(self) -> None:
        try:
            for raw in self.ws:
                msg = json.loads(raw)
                if msg.get("type") == "reply":
                    q = self._pending.pop(msg.get("id"), None)
                    if q:
                        q.put(msg)
                elif msg.get("type") == "events":
                    for ev in msg["events"]:
                        self.events.put(ev)
        except Exception:
            pass
        for q in list(self._pending.values()):
            q.put({"ok": False, "error": {"code": "disconnected", "message": "connection closed"}})

    def call(self, tool: str, args: dict | None = None, timeout: float = 600, **kw):
        for attempt in range(6):
            try:
                return self._call(tool, args, timeout, **kw)
            except GatewayError as exc:
                if exc.code != "rate_limited" or attempt == 5:
                    raise
                time.sleep(0.25 * (attempt + 1))

    def _call(self, tool: str, args: dict | None, timeout: float, **kw):
        cid = f"c{next(self._ids)}"
        q: queue.Queue = queue.Queue()
        self._pending[cid] = q
        with self._lock:
            self.ws.send(json.dumps({"type": "call", "id": cid, "tool": tool, "args": {**(args or {}), **kw}}))
        msg = q.get(timeout=timeout)
        if not msg.get("ok"):
            e = msg.get("error") or {}
            raise GatewayError(e.get("code", "?"), e.get("message", ""))
        return msg.get("result")

    def wait(self, kinds: set | None = None, classes: set = frozenset({"wake"}), timeout: float = 300) -> list[dict]:
        """Block for the next matching event, then drain everything already queued (matching or not)."""
        out = []
        while True:
            ev = self.events.get(timeout=timeout)
            out.append(ev)
            if ev.get("class") in classes and (kinds is None or ev.get("kind") in kinds):
                break
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out

    def wait_job(self, job_id: str, timeout: float = 600) -> dict:
        while True:
            for ev in self.wait(kinds={"job"}, timeout=timeout):
                if ev.get("kind") == "job" and ev["job"]["id"] == job_id:
                    return ev["job"]

    def close(self) -> None:
        self.ws.close()
