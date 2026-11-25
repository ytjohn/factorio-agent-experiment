#!/usr/bin/env python3
"""Web viewer server (docs/viewer.md): plays the gateway's replay logs to a browser page.

  .venv/bin/python scripts/viewer.py [--world sa-1] [--host 127.0.0.1] [--port 27200]

Serves viewer/index.html and a WebSocket on /ws. The page never touches the game: it asks for
the state at a time T ("seek") and then for records in time ranges ("range"); live is just the
newest file played a little behind. Chat goes to the gateway as the login "web" (web_chat).

Token: FAC_VIEWER_TOKEN in ~/.config/factorio-agents/web.env (created on first start, mode 600,
next to the gateway token for the "web" login). Open http://host:port/#t=<token> once; the page
keeps it.
"""

import argparse
import asyncio
import getpass
import hmac
import json
import os
import secrets
import time
from http import HTTPStatus
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

ROOT = Path(__file__).resolve().parent.parent
CFG_DIR = Path(os.environ.get("FAC_CONTROLLERS_DIR", Path.home() / ".config" / "factorio-agents"))
PAGE = ROOT / "viewer" / "index.html"
FEED_KINDS = {"ev", "call"}
FEED_BACK = 300                 # feed lines sent with a seek
MAX_RANGE_S = 600


def ensure_tokens() -> dict:
    """web.env holds the page token and the gateway token for the 'web' login."""
    f = CFG_DIR / "web.env"
    vals = {}
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"')
    changed = False
    for k in ("FAC_VIEWER_TOKEN", "FAC_GATEWAY_TOKEN"):
        if not vals.get(k):
            vals[k] = secrets.token_urlsafe(24)
            changed = True
    if changed:
        CFG_DIR.mkdir(parents=True, exist_ok=True)
        f.write_text("FAC_CONTROLLER=web\n" + "".join(f"{k}={vals[k]}\n" for k in ("FAC_VIEWER_TOKEN", "FAC_GATEWAY_TOKEN")))
        os.chmod(f, 0o600)
    return vals


class ReplayFile:
    """One replay log, parsed incrementally (it is append-only while the gateway runs)."""

    def __init__(self, path: Path):
        self.path, self.pos, self.recs = path, 0, []

    def refresh(self) -> None:
        size = self.path.stat().st_size
        if size <= self.pos:
            return
        with self.path.open("r") as f:
            f.seek(self.pos)
            data = f.read()
        end = data.rfind("\n")
        if end < 0:
            return
        for line in data[: end + 1].splitlines():
            try:
                self.recs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        self.pos += len(data[: end + 1].encode())

    @property
    def start(self) -> float:
        return self.recs[0]["t"] if self.recs else 0.0

    @property
    def end(self) -> float:
        return self.recs[-1]["t"] if self.recs else 0.0


class Replays:
    def __init__(self, world: str):
        self.dir = ROOT / "state" / world / "replay"
        self.files: dict[str, ReplayFile] = {}

    def refresh(self) -> list[ReplayFile]:
        for p in sorted(self.dir.glob("*.jsonl")):
            if p.name not in self.files:
                self.files[p.name] = ReplayFile(p)
        for rf in self.files.values():
            rf.refresh()
        return [rf for _, rf in sorted(self.files.items()) if rf.recs]

    def index(self) -> list[dict]:
        return [{"name": rf.path.name, "start": rf.start, "end": rf.end} for rf in self.refresh()]

    def file_at(self, t: float) -> ReplayFile | None:
        files = self.refresh()
        best = None
        for rf in files:
            if rf.start <= t:
                best = rf
        return best or (files[0] if files else None)

    def state(self, t: float) -> dict:
        """Everything the page needs to draw time t: terrain, buildings, bodies, recent feed."""
        rf = self.file_at(t)
        if not rf:
            return {"t": t, "terrain": None, "ents": {}, "protos": {}, "bodies": None, "body": {}, "feed": []}
        terrain, ents, protos, bodies, body, feed = None, {}, {}, None, {}, []
        for r in rf.recs:
            if r["t"] > t:
                break
            k = r["k"]
            if k == "terrain":
                terrain = r
            elif k == "ents":
                ents = {str(e[0]): e for e in r["ents"]}
                protos.update(r.get("protos") or {})
            elif k == "ent+":
                for e in r["ents"]:
                    ents[str(e[0])] = e
                protos.update({n: p for n, p in (r.get("protos") or {}).items() if p})
            elif k == "ent-":
                for i in r["ids"]:
                    ents.pop(str(i), None)
            elif k == "ent~":
                for i, st, d, *det in r["ents"]:
                    if str(i) in ents:
                        e = list(ents[str(i)]) + [None] * (7 - len(ents[str(i)]))
                        e[5], e[4] = st, d
                        if det:
                            e[6] = det[0]
                        ents[str(i)] = e
            elif k == "bodies":
                bodies = r
            elif k == "body":
                body[r["body"]] = r
            elif k in FEED_KINDS:
                feed.append(r)
        # feed reaches back into earlier files when this one is young
        if len(feed) < FEED_BACK:
            for other in reversed([f for f in self.refresh() if f.start < rf.start]):
                feed = [r for r in other.recs if r["k"] in FEED_KINDS][-(FEED_BACK - len(feed)):] + feed
                if len(feed) >= FEED_BACK:
                    break
        return {"t": t, "file": rf.path.name, "terrain": terrain, "ents": list(ents.values()), "protos": protos,
                "bodies": bodies, "body": body, "feed": feed[-FEED_BACK:]}

    def range(self, t0: float, t1: float) -> list[dict]:
        t1 = min(t1, t0 + MAX_RANGE_S)
        out = []
        for rf in self.refresh():
            if rf.end <= t0 or rf.start > t1:
                continue
            out.extend(r for r in rf.recs if t0 < r["t"] <= t1)
        out.sort(key=lambda r: r["t"])
        return out


class GatewayChat:
    """The viewer's 'web' login on the gateway: web_chat, and reads for inspecting a building."""

    def __init__(self, url: str, token: str):
        self.url, self.token, self.ws, self.n = url, token, None, 0
        self.lock = asyncio.Lock()

    async def _connect(self):
        from websockets.asyncio.client import connect
        ws = await connect(self.url, max_size=8 * 1024 * 1024)
        await ws.send(json.dumps({"type": "hello", "controller": "web", "token": self.token, "coalesce_ms": 60000}))
        while True:
            m = json.loads(await ws.recv())
            if m.get("type") == "welcome":
                self.tools = {t["name"] for t in m.get("tools") or []}
                return ws
            if m.get("type") == "error":
                raise RuntimeError(m["error"]["message"])

    async def _call(self, tool: str, args: dict) -> dict:
        self.n += 1
        cid = f"w{self.n}"
        await self.ws.send(json.dumps({"type": "call", "id": cid, "tool": tool, "args": args}))
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), 15))
            if m.get("type") == "reply" and m.get("id") == cid:
                return m

    async def call(self, tool: str, args: dict) -> dict:
        """A read on the gateway (the web login may only read and chat)."""
        async with self.lock:
            for attempt in (1, 2):
                try:
                    if self.ws is None:
                        self.ws = await self._connect()
                    return await self._call(tool, args)
                except Exception as exc:
                    self.ws = None
                    if attempt == 2:
                        return {"ok": False, "error": {"code": "gateway", "message": str(exc)[:200]}}
        return {"ok": False}

    async def chat(self, player: str, text: str) -> dict:
        async with self.lock:
            for attempt in (1, 2):
                try:
                    if self.ws is None:
                        self.ws = await self._connect()
                    m = await self._call("web_chat", {"player": player, "text": text})
                    if not m.get("ok") and (m.get("error") or {}).get("code") == "unknown_tool":
                        # a gateway started before web_chat existed: a message to all is the nearest thing
                        m = await self._call("message", {"to": "all", "text":
                                             f"{player} (a human watching on the web viewer) says: {text}"})
                    return m
                except Exception as exc:
                    self.ws = None
                    if attempt == 2:
                        return {"ok": False, "error": {"code": "gateway", "message": str(exc)[:200]}}
        return {"ok": False}


def city_blocks(world: str) -> dict:
    """The city blocks as they stand now (state/<world>/blocks.json and areas.json): kinds, rules, and each live
    area with its owner, blocks or boxes and last status. Not replayed: the same whatever time is on screen."""
    st = ROOT / "state" / world
    try:
        b = json.loads((st / "blocks.json").read_text())
    except (OSError, json.JSONDecodeError):
        b = {}
    try:
        areas = json.loads((st / "areas.json").read_text()).get("areas") or {}
    except (OSError, json.JSONDecodeError):
        areas = {}
    out = []
    for n, a in areas.items():
        if a.get("stage", "active") in ("archived",):
            continue
        last = (a.get("history") or [{}])[-1]
        out.append({"name": n, "owner": a.get("owner"), "stage": a.get("stage", "active"), "blocks": a.get("blocks") or [],
                    "boxes": a.get("boxes") or [], "status": last.get("running") if last.get("status") == "commissioning"
                    else last.get("status")})
    # what was laid in each block from a template (plans record the template; the block holding its parts' centre)
    built: dict = {}
    try:
        plans = json.loads((st / "plans.json").read_text())
    except (OSError, json.JSONDecodeError):
        plans = {}
    for pl in plans.values():
        items = pl.get("items") or []
        if not pl.get("template") or not items:
            continue
        cx = sum(i["pos"]["x"] for i in items) / len(items)
        cy = sum(i["pos"]["y"] for i in items) / len(items)
        bx, by = int(cx // 50), int(cy // 50)
        c, r = bx + 135, by + 135
        if 0 <= c < 260 and 0 <= r < 260:
            L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            name = f"{L[c // 10]}{L[r // 10]}{c % 10}{r % 10}"
            built.setdefault(name, []).append(pl["template"])
    return {"rules": b.get("enforce", "off"), "kinds": b.get("kinds") or {}, "areas": out, "templates": built}


def main() -> None:
    ap = argparse.ArgumentParser()
    cur = ROOT / "data" / "current-save"
    ap.add_argument("--world", default=Path(cur.read_text().strip()).stem if cur.exists() else "dev")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=27200)
    ap.add_argument("--gateway", default=f"ws://127.0.0.1:{os.environ.get('FAC_GATEWAY_PORT', '27100')}")
    ap.add_argument("--name", default=os.environ.get("FAC_VIEWER_NAME", getpass.getuser()),
                    help="your name in game chat (shown as '[web] <name>')")
    ap.add_argument("--delay", type=float, default=45, help="seconds the live view runs behind")
    a = ap.parse_args()
    toks = ensure_tokens()
    replays = Replays(a.world)
    gw = GatewayChat(a.gateway, toks["FAC_GATEWAY_TOKEN"])

    def page(connection, request):
        if request.path.split("?")[0] in ("/", "/index.html"):
            body = PAGE.read_bytes()
            return Response(HTTPStatus.OK.value, "OK", Headers([
                ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                ("Cache-Control", "no-cache")]), body)
        if request.path.startswith("/ws"):
            return None
        return connection.respond(HTTPStatus.NOT_FOUND, "not found\n")

    async def handle(ws):
        try:
            hello = json.loads(await asyncio.wait_for(ws.recv(), 10))
        except Exception:
            return
        if not hmac.compare_digest(str(hello.get("token") or ""), toks["FAC_VIEWER_TOKEN"]):
            await ws.send(json.dumps({"type": "error", "message": "bad token"}))
            await ws.close(4001, "auth")
            return
        await ws.send(json.dumps({"type": "welcome", "now": time.time(), "world": a.world, "name": a.name,
                                  "delay": a.delay, "index": replays.index()}))
        try:
            async for raw in ws:
                try:
                    m = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                typ, rid = m.get("type"), m.get("id")
                if typ == "seek":
                    t = float(m.get("t") or time.time() - a.delay)
                    st = await asyncio.to_thread(replays.state, t)
                    reply = {"type": "state", **st}
                elif typ == "range":
                    t0, t1 = float(m["from"]), float(m["to"])
                    recs = await asyncio.to_thread(replays.range, t0, t1)
                    upto = min(t1, t0 + MAX_RANGE_S, time.time())
                    reply = {"type": "records", "from": t0, "upto": upto, "records": recs}
                elif typ == "blocks":
                    reply = {"type": "blocks", **await asyncio.to_thread(city_blocks, a.world)}
                elif typ == "index":
                    reply = {"type": "index", "index": await asyncio.to_thread(replays.index)}
                elif typ == "inspect":
                    res = await gw.call("entities", {"near": {"x": float(m["x"]), "y": float(m["y"])},
                                                     "radius": 0.7, "limit": 1, "contents": True})
                    reply = {"type": "inspect_result", **res}
                elif typ == "chat":
                    text = str(m.get("text") or "").strip()[:500]
                    res = await gw.chat(a.name, text) if text else {"ok": False}
                    reply = {"type": "chat_result", **res}
                else:
                    continue
                reply["id"] = rid
                reply["now"] = time.time()
                await ws.send(json.dumps(reply, default=str, separators=(",", ":")))
        except ConnectionClosed:
            pass

    async def run():
        async with serve(handle, a.host, a.port, process_request=page, max_size=1 << 20):
            print(f"viewer: world {a.world}, http://{a.host}:{a.port}/  (open once with "
                  f"#t=<FAC_VIEWER_TOKEN from {CFG_DIR / 'web.env'}>)", flush=True)
            await asyncio.Future()

    asyncio.run(run())


if __name__ == "__main__":
    main()
