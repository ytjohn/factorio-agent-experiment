#!/usr/bin/env python3
"""Replay recorder for the web viewer (docs/viewer.md).

Runs inside the gateway (Gateway starts one; it shares the gateway's RCON connection) and writes
state/<world>/replay/<start>.jsonl: terrain, building keyframes and diffs, body positions, every
gateway event and every tool call. The viewer only ever plays this log.

Standalone, for testing or recording without a gateway:
  .venv/bin/python scripts/recorder.py --world sa-1 --seconds 60
"""

import argparse
import json
import threading
import time
from pathlib import Path

VERSION = 1
BODY_S = 0.5            # body positions
BODY_KEEP_S = 5.0       # write positions at least this often, even if nobody moved
ENTS_S = 10.0           # building diffs
KEYFRAME_S = 300.0      # full building list
TERRAIN_S = 600.0       # terrain (charted area grows, ore is mined)
CELL = 4                # terrain grid cell, tiles
MAX_HALF = 640          # never scan beyond ±this many tiles from the origin
MAX_RESULT = 1500

BODIES_LUA = """local o={} for _,m in pairs(remote.call('agent','list_agent_meta')) do
if m.position then o[#o+1]={m.agent_id, math.floor(m.position.x*100+0.5)/100, math.floor(m.position.y*100+0.5)/100, m.label} end end
rcon.print(helpers.table_to_json(o))"""

ENTS_LUA = """local es=game.surfaces[1].find_entities_filtered{force='player'} local o={} local st={} local pr={}
for k,v in pairs(defines.entity_status) do st[v]=k end
for _,e in pairs(es) do if e.type~='character' then
  local id=e.unit_number or (e.name..'@'..e.position.x..','..e.position.y)
  local d=nil
  pcall(function() local rc=e.get_recipe() if rc then d={r=rc.name} end end)
  if not d and e.type=='furnace' then pcall(function() local p=e.previous_recipe if p then d={r=(p.name and (p.name.name or p.name)) or nil} end end) end
  if e.type=='inserter' and e.filter_slot_count>0 and e.use_filters then
    local f={} for i=1,e.filter_slot_count do local x=e.get_filter(i) if x then f[#f+1]=x.name or x end end
    if #f>0 then d=d or {} d.f=f d.m=e.inserter_filter_mode end
  end
  o[#o+1]={id,e.name,e.position.x,e.position.y,e.direction,e.status and st[e.status] or '',d}
  if not pr[e.name] then pr[e.name]={e.tile_width,e.tile_height,e.type} end
end end
rcon.print(helpers.table_to_json({e=o,p=pr}))"""

TERRAIN_LUA = """local s=game.surfaces[1] local f=game.forces.player local H=%(half)d local C=%(cell)d
local x0,y0,x1,y1=nil,nil,nil,nil
for c in s.get_chunks() do if f.is_chunk_charted(s,{c.x,c.y}) then
  local a,b=c.x*32,c.y*32
  if a>=-H and b>=-H and a<H and b<H then
    x0=math.min(x0 or a,a) y0=math.min(y0 or b,b) x1=math.max(x1 or a+32,a+32) y1=math.max(y1 or b+32,b+32)
  end end end
if not x0 then x0,y0,x1,y1=-64,-64,64,64 end
local area={{x0,y0},{x1,y1}}
local names,idx={},{} local key='0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
local rows={}
for y=y0,y1-1,C do local r={} for x=x0,x1-1,C do
  local n=s.get_tile(x+C/2,y+C/2).name local i=idx[n]
  if not i then names[#names+1]=n i=#names idx[n]=i end
  r[#r+1]=key:sub(i,i) end rows[#rows+1]=table.concat(r) end
local rn,ri,res={},{},{}
for _,e in pairs(s.find_entities_filtered{area=area,type='resource'}) do
  local i=ri[e.name] if not i then rn[#rn+1]=e.name i=#rn ri[e.name]=i end
  res[#res+1]=i res[#res+1]=e.position.x res[#res+1]=e.position.y res[#res+1]=e.amount end
local water={}
for _,t in pairs(s.find_tiles_filtered{area=area,collision_mask='water_tile'}) do
  water[#water+1]=t.position.x water[#water+1]=t.position.y end
local tc={}
for _,e in pairs(s.find_entities_filtered{area=area,type='tree'}) do
  local k=math.floor((e.position.x-x0)/C)..','..math.floor((e.position.y-y0)/C) tc[k]=(tc[k] or 0)+1 end
local trees={} for k,n in pairs(tc) do local a,b=k:match('(-?%%d+),(-?%%d+)') trees[#trees+1]=tonumber(a) trees[#trees+1]=tonumber(b) trees[#trees+1]=n end
local rocks={}
for _,e in pairs(s.find_entities_filtered{area=area,type='simple-entity'}) do
  rocks[#rocks+1]=math.floor(e.position.x) rocks[#rocks+1]=math.floor(e.position.y) end
rcon.print(helpers.table_to_json({bbox={x0,y0,x1,y1},cell=C,ground={names=names,rows=rows},
  resources={names=rn,flat=res},water=water,trees=trees,rocks=rocks}))"""


def _short(v, n=MAX_RESULT):
    s = json.dumps(v, default=str)
    return v if len(s) <= n else s[: n - 1] + "…"


def _target(args: dict):
    """Where a job is headed, from its args (x/y, or the first position-like arg)."""
    if isinstance(args.get("x"), (int, float)) and isinstance(args.get("y"), (int, float)):
        return {"x": args["x"], "y": args["y"]}
    for k in ("position", "target", "at", "pos", "center", "to", "end", "from", "start", "site"):
        v = args.get(k)
        if isinstance(v, dict) and isinstance(v.get("x"), (int, float)) and isinstance(v.get("y"), (int, float)):
            return {"x": v["x"], "y": v["y"]}
    for v in args.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and isinstance(v[0].get("x"), (int, float)):
            return {"x": v[0]["x"], "y": v[0]["y"]}
    return None


class Recorder:
    def __init__(self, d, world_id: str, out_dir: Path, gateway=None):
        self.d, self.world_id, self.g = d, world_id, gateway
        out_dir.mkdir(parents=True, exist_ok=True)
        self.path = out_dir / (time.strftime("%Y%m%dT%H%M%S") + ".jsonl")
        self.f = self.path.open("a")
        self.wlock = threading.Lock()
        self._stop = threading.Event()
        self._ents: dict = {}
        self._bodies: list = []
        self._body_meta: dict = {}
        self._t_bodies = self._t_key = self._t_terrain = 0.0

    # ------------------------------------------------------------------ writing
    def write(self, k: str, **rec) -> None:
        line = {"t": round(time.time(), 3), "tick": rec.pop("tick", None), "k": k, **rec}
        s = json.dumps(line, default=str, separators=(",", ":"))
        with self.wlock:
            self.f.write(s + "\n")
            self.f.flush()

    def event(self, ev: dict, targets: list) -> None:
        try:
            e = {k: v for k, v in ev.items() if k not in ("type", "t", "tick")}
            self.write("ev", tick=ev.get("tick"), to=list(targets), **{"ev": e})
        except Exception:
            pass

    def call(self, controller: str, tool: str, args: dict, ok: bool, result=None, error=None) -> None:
        try:
            self.write("call", c=controller, tool=tool, args=_short(args, 600), ok=ok,
                       **({"result": _short(result)} if ok else {"error": error}))
        except Exception:
            pass

    # ------------------------------------------------------------------ polling
    def start(self) -> "Recorder":
        seed = None
        try:
            seed = self.d.lua("rcon.print(game.surfaces[1].map_gen_settings.seed)")
        except Exception:
            pass
        self.write("header", tick=self._tick(), version=VERSION, world_id=self.world_id, seed=seed,
                   cadence={"bodies_s": BODY_S, "ents_s": ENTS_S, "keyframe_s": KEYFRAME_S,
                            "terrain_s": TERRAIN_S})
        threading.Thread(target=self._loop, name="recorder", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _tick(self):
        try:
            return self.d.tick()
        except Exception:
            return None

    def _loop(self) -> None:
        t_ents = 0.0
        while not self._stop.is_set():
            now = time.time()
            try:
                if now - self._t_terrain >= TERRAIN_S:
                    self._t_terrain = now
                    self.terrain()
                if now - t_ents >= ENTS_S:
                    t_ents = now
                    self.entities(keyframe=now - self._t_key >= KEYFRAME_S)
                self.bodies()
            except Exception as exc:
                try:
                    self.write("error", error=repr(exc)[:300])
                except Exception:
                    pass
                self._stop.wait(2.0)
            self._stop.wait(BODY_S)

    def terrain(self) -> None:
        t0 = time.time()
        tick = self._tick()
        r = self.d.lua(TERRAIN_LUA % {"half": MAX_HALF, "cell": CELL})
        self.write("terrain", tick=tick, ms=round((time.time() - t0) * 1000), **r)

    def entities(self, keyframe: bool) -> None:
        tick = self._tick()
        r = self.d.lua(ENTS_LUA)
        cur = {str(e[0]): e for e in r.get("e") or []}
        if keyframe or not self._ents:
            self._t_key = time.time()
            self.write("ents", tick=tick, ents=list(cur.values()), protos=r.get("p") or {})
        else:
            added = [e for i, e in cur.items() if i not in self._ents]
            removed = [self._ents[i][0] for i in self._ents if i not in cur]
            changed = [[e[0], e[5], e[4], e[6] if len(e) > 6 else None] for i, e in cur.items()
                       if i in self._ents and (self._ents[i][4:] != e[4:])]
            if added:
                protos = {e[1]: (r.get("p") or {}).get(e[1]) for e in added}
                self.write("ent+", tick=tick, ents=added, protos=protos)
            if removed:
                self.write("ent-", tick=tick, ids=removed)
            if changed:
                self.write("ent~", tick=tick, ents=changed)
        self._ents = cur

    def bodies(self) -> None:
        now = time.time()
        b = self.d.lua(BODIES_LUA) or []
        moved = len(b) != len(self._bodies) or any(
            abs(x[1] - y[1]) > 0.05 or abs(x[2] - y[2]) > 0.05 or x[3:] != y[3:] for x, y in zip(b, self._bodies))
        if moved or now - self._t_bodies >= BODY_KEEP_S:
            self._t_bodies = now
            self._bodies = b
            self.write("bodies", b=b)
        if self.g is not None:
            self._body_info()

    def _body_info(self) -> None:
        g = self.g
        for body in list(g.bodies):
            job = g.running.get(body)
            jv = None
            if job:
                a = job.args or {}
                tgt = _target(a)
                jv = {"id": job.id, "tool": job.tool, "target": tgt}
            info = {"holder": g.leases.get(body), "job": jv}
            if self._body_meta.get(body) != info:
                self._body_meta[body] = info
                self.write("body", body=body, **info)


def main() -> None:
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from driver import ROOT, Driver
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", required=True)
    ap.add_argument("--seconds", type=float, default=60)
    a = ap.parse_args()
    rec = Recorder(Driver(f"recorder-{a.world}"), a.world, ROOT / "state" / a.world / "replay").start()
    time.sleep(a.seconds)
    rec.stop()
    print(rec.path)


if __name__ == "__main__":
    main()
