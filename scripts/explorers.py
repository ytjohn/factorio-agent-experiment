#!/usr/bin/env python3
"""Run several explore_leg behaviors at once from one process (E9).

    scripts/explorers.py agent_1:90 agent_2:270 agent_3:0 [--max 400] [--step 64] [--stop-on any]

Each AGENT:HEADING runs in its own thread. All share one RCON connection and
one world memory. Newly charted chunks can come from any agent's walk, so
each discovery is credited to the nearest still-exploring agent; that agent
stops (subject to --stop-on), the others carry on. Prints each agent's report
as it finishes and a JSON summary as the last line.
"""

import argparse
import json
import math
import threading
import time

from driver import Driver
from explore_leg import explore_leg
from world import World


class SharedWorld:
    """Thread-safe world memory with nearest-agent attribution of discoveries."""

    def __init__(self, d: Driver, agents: list[str]):
        self.d, self.world = d, World.load()
        self.lock = threading.Lock()
        self.pos: dict[str, dict] = {}
        self.active = set(agents)
        self.inbox: dict[str, list] = {a: [] for a in agents}
        self.enemy_inbox: dict[str, list] = {a: [] for a in agents}
        self.credits: list[dict] = []

    def _nearest(self, center: dict) -> str | None:
        cands = [a for a in self.active if a in self.pos]
        if not cands:
            return None
        return min(cands, key=lambda a: math.hypot(self.pos[a]["x"] - center["x"], self.pos[a]["y"] - center["y"]))

    def update(self, agent: str, pos: dict) -> dict:
        with self.lock:
            self.pos[agent] = pos
            upd = self.world.update(self.d)
            self.world.save()
            for p in upd["discoveries"]:
                owner = self._nearest(p["center"]) or agent
                self.inbox.setdefault(owner, []).append(p)
                self.credits.append({"patch": p["id"], "name": p["name"], "credited_to": owner, "scanned_by": agent})
            for e in upd["enemies"]:
                owner = self._nearest(e) or agent
                self.enemy_inbox.setdefault(owner, []).append(e)
            mine, self.inbox[agent] = self.inbox.get(agent, []), []
            enemies, self.enemy_inbox[agent] = self.enemy_inbox.get(agent, []), []
            return {"new_chunks": upd["new_chunks"], "ignored_small_patches": upd["ignored_small_patches"],
                    "discoveries": mine, "enemies": enemies}

    def finish(self, agent: str) -> None:
        with self.lock:
            self.active.discard(agent)
            # Anything still waiting for a stopped agent goes to the nearest active one.
            for p in self.inbox.pop(agent, []):
                owner = self._nearest(p["center"])
                if owner:
                    self.inbox[owner].append(p)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("assignments", nargs="+", help="AGENT:HEADING_DEG (0=east, 90=south)")
    ap.add_argument("--max", type=float, default=400)
    ap.add_argument("--step", type=float, default=64)
    ap.add_argument("--stop-on", default="any")
    a = ap.parse_args()
    stop_on = None if a.stop_on == "any" else set(a.stop_on.split(","))
    jobs = [(s.split(":")[0], float(s.split(":")[1])) for s in a.assignments]

    d = Driver("explorers")
    print("transcript:", d.path, flush=True)
    world = SharedWorld(d, [agent for agent, _ in jobs])
    reports: dict[str, dict] = {}
    t0 = time.time()

    def run(agent: str, heading: float) -> None:
        try:
            r = explore_leg(d, agent, heading, a.max, a.step, stop_on, world=world)
        except Exception as exc:  # report, don't take the other explorers down
            r = {"behavior": "explore_leg", "agent": agent, "stop_reason": "error", "errors": [repr(exc)]}
            world.finish(agent)
        r["wall_s"] = round(time.time() - t0, 1)
        reports[agent] = r
        found = ", ".join(f"{p['name']} {p['tiles']} @({p['center']['x']:.0f},{p['center']['y']:.0f})"
                          for p in r.get("discoveries", [])) or "-"
        print(f"[{r['wall_s']:6.1f}s] {agent}: {r['stop_reason']} after {r.get('distance', 0)} tiles; found: {found}",
              flush=True)

    threads = [threading.Thread(target=run, args=job, name=job[0]) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    summary = {"behavior": "explorers", "wall_s": round(time.time() - t0, 1), "credits": world.credits,
               "patches_known": len(world.world.patches()), "charted_chunks": len(world.world.charted),
               "agents": {k: {kk: v.get(kk) for kk in ("stop_reason", "start", "end", "distance", "ticks",
                                                       "chunks_scanned", "discoveries", "errors")}
                          for k, v in reports.items()}}
    d.log("summary", **summary)
    d.close()
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
