"""Driver-side world memory: charted chunks and resource patches.

Stored in state/world.json (gitignored). Resource entities are aggregated
into CELL×CELL tile cells; cells of the same resource within MERGE_GAP cells
of each other form one patch. A patch whose cells were all unknown before an
update is a discovery.
"""

import json
from pathlib import Path

from driver import Driver

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "world.json"
CELL = 8
MERGE_GAP = 2  # cells (16 tiles) of gap still counts as the same patch
MIN_DISCOVERY_TILES = 20  # solid ores; fluids (wells) count from 1
FLUID_RESOURCES = {"crude-oil"}

CHARTED_LUA = (
    "local s=game.surfaces[1] local f=game.forces.player local out={} "
    "for c in s.get_chunks() do if f.is_chunk_charted(s,c) then out[#out+1]=c.x out[#out+1]=c.y end end "
    "rcon.print(helpers.table_to_json(out))"
)

SCAN_LUA = """
local s=game.surfaces[1] local ch=helpers.json_to_table([==[{chunks}]==]) local cells={{}} local enemies={{}}
for i=1,#ch,2 do local x,y=ch[i]*32,ch[i+1]*32 local area={{{{x,y}},{{x+32,y+32}}}}
  for _,e in pairs(s.find_entities_filtered{{type='resource',area=area}}) do
    local k=e.name..'|'..math.floor(e.position.x/{cell})..'|'..math.floor(e.position.y/{cell})
    local c=cells[k] if not c then c={{0,0}} cells[k]=c end c[1]=c[1]+1 c[2]=c[2]+e.amount end
  for _,e in pairs(s.find_entities_filtered{{force='enemy',area=area}}) do
    enemies[#enemies+1]={{name=e.name,type=e.type,x=e.position.x,y=e.position.y}} end
end
local out={{}} for k,v in pairs(cells) do out[#out+1]={{k,v[1],v[2]}} end
rcon.print(helpers.table_to_json({{cells=out,enemies=enemies}}))
"""


def charted_chunks(d: Driver) -> set[tuple[int, int]]:
    flat = d.lua(CHARTED_LUA) or []
    return {(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)}


def scan(d: Driver, chunks) -> tuple[dict, list]:
    """Return ({(name,cx,cy): [tiles, amount]}, enemies) for the given chunks."""
    chunks = sorted(chunks)
    cells, enemies = {}, []
    for i in range(0, len(chunks), 40):
        flat = [v for c in chunks[i:i + 40] for v in c]
        res = d.lua(SCAN_LUA.format(chunks=json.dumps(flat), cell=CELL))
        for key, tiles, amount in res.get("cells") or []:
            name, cx, cy = key.split("|")
            cells[(name, int(cx), int(cy))] = [tiles, amount]
        enemies.extend(res.get("enemies") or [])
    return cells, enemies


class World:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.charted = {tuple(c) for c in data.get("charted", [])}
        self.cells = {(c[0], c[1], c[2]): [c[3], c[4]] for c in data.get("cells", [])}
        self.patch_of = {(c[0], c[1], c[2]): c[5] for c in data.get("cells", [])}
        self.next_patch = data.get("next_patch", 1)

    @classmethod
    def load(cls) -> "World":
        return cls(json.loads(STATE.read_text())) if STATE.exists() else cls()

    def save(self) -> None:
        STATE.parent.mkdir(exist_ok=True)
        cells = [[n, x, y, t, a, self.patch_of.get((n, x, y))] for (n, x, y), (t, a) in sorted(self.cells.items())]
        STATE.write_text(json.dumps({"charted": sorted(self.charted), "cells": cells,
                                     "next_patch": self.next_patch, "patches": self.patches()}, indent=1))

    def update(self, d: Driver) -> dict:
        """Scan chunks charted since the last update; return discoveries and extensions."""
        now = charted_chunks(d)
        new = now - self.charted
        cells, enemies = scan(d, new)
        self.charted |= new
        known_before = set(self.cells)
        self.cells.update(cells)
        before_ids = {self.patch_of[k] for k in known_before if k in self.patch_of}
        self._regroup()
        patches = self.patches()
        new_patches = [p for p in patches if p["id"] not in before_ids]
        discoveries = [p for p in new_patches
                       if p["tiles"] >= (1 if p["name"] in FLUID_RESOURCES else MIN_DISCOVERY_TILES)]
        extended = sorted({self.patch_of[k] for k in cells if self.patch_of[k] in before_ids})
        return {"new_chunks": len(new), "discoveries": discoveries,
                "ignored_small_patches": len(new_patches) - len(discoveries), "extended_patches": extended, "enemies": enemies}

    def _regroup(self) -> None:
        """Union cells of a resource within MERGE_GAP; keep the lowest existing patch id."""
        by_name: dict[str, list] = {}
        for k in self.cells:
            by_name.setdefault(k[0], []).append(k)
        for name, keys in by_name.items():
            parent = {k: k for k in keys}

            def find(k):
                while parent[k] != k:
                    parent[k] = parent[parent[k]]
                    k = parent[k]
                return k

            index = {(k[1], k[2]): k for k in keys}
            for k in keys:
                for dx in range(-MERGE_GAP, MERGE_GAP + 1):
                    for dy in range(-MERGE_GAP, MERGE_GAP + 1):
                        o = index.get((k[1] + dx, k[2] + dy))
                        if o:
                            parent[find(o)] = find(k)
            groups: dict = {}
            for k in keys:
                groups.setdefault(find(k), []).append(k)
            for members in groups.values():
                ids = sorted({self.patch_of[m] for m in members if self.patch_of.get(m) is not None})
                pid = ids[0] if ids else self._new_id()
                for m in members:
                    self.patch_of[m] = pid

    def _new_id(self) -> int:
        self.next_patch += 1
        return self.next_patch - 1

    def patches(self) -> list[dict]:
        agg: dict = {}
        for (name, cx, cy), (tiles, amount) in self.cells.items():
            pid = self.patch_of.get((name, cx, cy))
            p = agg.setdefault(pid, {"id": pid, "name": name, "tiles": 0, "amount": 0, "sx": 0.0, "sy": 0.0,
                                     "min": [cx, cy], "max": [cx, cy]})
            p["tiles"] += tiles
            p["amount"] += amount
            p["sx"] += (cx + 0.5) * CELL * tiles
            p["sy"] += (cy + 0.5) * CELL * tiles
            p["min"] = [min(p["min"][0], cx), min(p["min"][1], cy)]
            p["max"] = [max(p["max"][0], cx), max(p["max"][1], cy)]
        out = []
        for p in agg.values():
            out.append({"id": p["id"], "name": p["name"], "tiles": p["tiles"], "amount": p["amount"],
                        "center": {"x": round(p["sx"] / p["tiles"], 1), "y": round(p["sy"] / p["tiles"], 1)},
                        "bbox": [[p["min"][0] * CELL, p["min"][1] * CELL], [(p["max"][0] + 1) * CELL, (p["max"][1] + 1) * CELL]]})
        return sorted(out, key=lambda p: p["id"])


if __name__ == "__main__":
    # Initialise or refresh memory from everything charted now (no discoveries reported).
    d = Driver("world-init")
    w = World.load()
    r = w.update(d)
    w.save()
    d.close()
    print(f"charted chunks: {len(w.charted)} (+{r['new_chunks']}), patches: {len(w.patches())}, enemies seen: {len(r['enemies'])}")
    for p in w.patches():
        print(f"  #{p['id']:<3} {p['name']:12} tiles={p['tiles']:<5} amount={p['amount']:<9} center=({p['center']['x']}, {p['center']['y']})")
