#!/usr/bin/env python3
"""Rebuild the prompt an attempt started from, with the harness code of a given checkout (training/export.py runs it).

    .venv/bin/python training/render_heads.py --root <checkout> hash  < settings.json   -> the prompt hash per setting
    .venv/bin/python training/render_heads.py --root <checkout> heads < jobs.json       -> the head per job

Records written before 2026-12-11 keep only the model's side of the conversation: the system message, the first user
message (the starting view) and the tools were not saved. They are rebuilt by running that checkout's own run_loop
with a stand-in model that keeps what the first call sends and stops. The view comes from the game, so `heads` starts
a grader instance (one per call). Everything goes through inspect, so checkouts with older signatures work too.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import sys
from pathlib import Path


class Stop(Exception):
    pass


class Catch:
    """A model whose first call is the prompt as sent; it stops the loop there."""
    effort = None

    def __init__(self):
        self.got = None

    def chat(self, messages, tools=None):
        self.got = {"messages": [dict(m) for m in messages], "tools": tools}
        raise Stop


def _call(fn, **kw):
    params = inspect.signature(fn).parameters
    return fn(**{k: v for k, v in kw.items() if k in params})


def load(root: Path):
    sys.path[:0] = [str(root / "spatial"), str(root / "workshop")]
    import prompts as P  # noqa: E402
    import run as SR  # noqa: E402   (spatial/run.py: spatial comes first on the path)
    import task as T  # noqa: E402
    WR = W = None
    if (root / "workshop/run.py").exists():
        import shop as W  # noqa: E402
        spec = importlib.util.spec_from_file_location("workshop_run", root / "workshop/run.py")
        WR = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(WR)
    return P, SR, T, W, WR


def hashes(root: Path, settings: list[dict]) -> list:
    P, SR, T, W, WR = load(root)
    out = []
    for s in settings:
        try:
            if s["kind"] == "spatial":
                out.append(_call(P.prompt_hash, mode=s["mode"], rules=s["rules"], memory=s.get("memory") or "none"))
            else:
                out.append(_call(WR.prompt_hash, memory=s["memory"], arm=s["arm"], check_in=s.get("check_in")
                                 if s.get("check_in") is not None else WR.CHECK_IN) if WR else None)
        except Exception as exc:          # noqa: BLE001  (an old checkout may not know a setting)
            out.append(f"error: {type(exc).__name__}: {exc}")
    return out


def heads(root: Path, jobs: list[dict], port: int) -> list:
    P, SR, T, W, WR = load(root)
    out = []
    spatial = [j for j in jobs if j["kind"] == "spatial"]
    workshop = [j for j in jobs if j["kind"] == "workshop"]
    if spatial:
        with SR.Instance(port=port, rcon_port=port - 6982) as g:
            for j in spatial:
                m = Catch()
                try:
                    _call(SR.run_loop, g=g, model=m, t=T.load(j["task"]), view=j["view"], rules=j["rules"],
                          loops=j["loops"], log=[], meta={}, memory=j.get("memory") or "none")
                except Stop:
                    pass
                except Exception as exc:  # noqa: BLE001
                    m.got = {"error": f"{type(exc).__name__}: {exc}"}
                out.append({"id": j["id"], **(m.got or {"error": "the loop never called the model"})})
    if workshop:
        with W.Instance(port=port + 1, rcon_port=port + 1 - 6982, mods=W.MODS) as g:
            for j in workshop:
                if j.get("counter") is not None:
                    W.Attempt.counter = j["counter"]       # the origin the attempt had (workshop/replay.py)
                m = Catch()
                try:
                    _call(WR.run_loop, g=g, model=m, t=W.load(j["task"]), log=[], meta={}, memory=j["memory"],
                          max_turns=WR.MAX_TURNS, arm=j["arm"],
                          check_in=(j["check_in"] if j.get("check_in") is not None else WR.CHECK_IN)
                          if j["arm"] == "jobs" else 0)
                except Stop:
                    pass
                except Exception as exc:  # noqa: BLE001
                    m.got = {"error": f"{type(exc).__name__}: {exc}"}
                out.append({"id": j["id"], **(m.got or {"error": "the loop never called the model"})})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--port", type=int, default=34391)
    ap.add_argument("what", choices=["hash", "heads"])
    a = ap.parse_args()
    data = json.load(sys.stdin)
    res = hashes(a.root, data) if a.what == "hash" else heads(a.root, data, a.port)
    sys.stdout.write("\n@@RESULT@@" + json.dumps(res) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
