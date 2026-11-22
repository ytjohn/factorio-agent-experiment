#!/usr/bin/env python3
"""Replay known terrain snags with raw walking (no unstick logic) and report stalls.

    scripts/snag_repro.py [agent]
"""

import json
import sys

import actions as A
from driver import Driver
from explore_leg import _walk_once

CASES = [
    ("E9 water corner", {"x": 415.6796875, "y": 354.515625}, {"x": 479.6796875, "y": 354.515625}),
    ("lead run lake notch", {"x": -154.51953125, "y": -595.5703125}, {"x": -128.43359375, "y": -528.62890625}),
    ("E10 lake corner", {"x": -309.0546875, "y": 313.0546875}, {"x": -289.61328125, "y": 366.01171875}),
]


def main() -> None:
    agent = sys.argv[1] if len(sys.argv) > 1 else "agent_3"
    d = Driver("snag-repro")
    home = A.position(d, agent)
    out = []
    for name, start, goal in CASES:
        d.call(agent, "teleport", start)
        r = _walk_once(d, agent, goal, 60)
        rec = {"case": name, "status": r["status"], "ticks": r["ticks"], "end_gap": round(A.dist(r["pos"], goal), 2)}
        out.append(rec)
        print(json.dumps(rec), flush=True)
    d.call(agent, "teleport", home)
    d.log("snag_repro", results=out)
    d.close()


if __name__ == "__main__":
    main()
