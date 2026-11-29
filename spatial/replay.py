#!/usr/bin/env python3
"""Replay a recorded attempt: the model's place / remove / look calls, re-run on a grader of its own. The grader is
deterministic, so a replay rebuilds exactly what the model saw (each result and look is checked against the record).

Watch it in Factorio (join with the client, mods off; the grader runs the base game):

    .venv/bin/python spatial/replay.py watch spatial/results/<run>/sideload-lane-1.json [more.json ...]

  An attempt's record is spatial/results/<run>/<task>-<repeat>.json; give the run's folder or its .jsonl to
  replay all of its attempts in order.

  It starts its own grader on port 34299 (all interfaces), waits for you to join, makes you a spectator on the
  attempt's surface, and plays the calls in order: the game holds still between calls (--step seconds) while the
  model's words go to chat, and each look runs its 30 game seconds at normal speed. After the last call it rebuilds
  the final placements on a fresh surface and runs the grade, as run.py does.

Or as a page that steps through it in the browser (no Factorio needed):

    .venv/bin/python spatial/replay.py export spatial/results/<run>/sideload-lane-1.json [-o page.html]
    (default: spatial/replays/<run>--<task>-<repeat>.html)

  Writes a self-contained HTML file: the area drawn after every call (looks animated in 5-second frames), with what
  the model said, what it called, what came back, and the text it was shown.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as R  # noqa: E402
import task as T  # noqa: E402
import views as V  # noqa: E402
from instance import Instance  # noqa: E402
from run import LOOK_TICKS  # noqa: E402

TEMPLATE = HERE / "replay_template.html"


# ---------------------------------------------------------------------------------------------- reading a record
def load_record(path: Path) -> dict:
    d = json.loads(path.read_text())
    row = d["row"]
    return {"path": path, "row": row, "task": T.load(row["task"]), "messages": d.get("messages") or [],
            "placements": d.get("placements") or []}


def attempt_files(paths: list[Path]) -> list[Path]:
    """The attempt records to replay. Each argument is an attempt's .json, a run's folder (all its attempts), or the
    run's .jsonl of rows (its attempts, in the order they ran). Checked before any grader starts."""
    out = []
    for p in paths:
        if p.suffix == ".jsonl":
            rows = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
            out += [p.with_suffix("") / f"{r['task']}-{r['repeat']}.json" for r in rows]
        elif p.is_dir():
            out += sorted(p.glob("*.json"))
        else:
            out.append(p)
    for f in out:
        if not f.is_file():
            raise SystemExit(f"no attempt record {f} (give an attempt's .json, its run folder, or the run's .jsonl)")
        try:
            d = json.loads(f.read_text())
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{f} is not an attempt record ({exc}); an attempt's .json is in the run's folder, "
                             f"spatial/results/<run>/<task>-<repeat>.json")
        if not isinstance(d, dict) or "row" not in d:
            raise SystemExit(f"{f} is not an attempt record (no row); see spatial/results/<run>/<task>-<repeat>.json")
    if not out:
        raise SystemExit("no attempts to replay")
    return out


def turns(rec: dict) -> list[dict]:
    """The model's turns: what it said and thought, and each call with the result it got back."""
    msgs = rec["messages"]
    if rec["row"].get("mode") == "oneshot":
        a = next((m for m in msgs if m.get("role") == "assistant"), {})
        return [{"content": a.get("content") or "", "reasoning": a.get("reasoning") or "",
                 "calls": [{"name": "place", "args": {"placements": rec["placements"]}, "recorded": None}]}]
    results = {m.get("tool_call_id"): m.get("content") for m in msgs if m.get("role") == "tool"}
    out = []
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        calls = []
        for c in m.get("tool_calls") or []:
            args = R.tool_args(c)               # None when the arguments aren't an object, as in run.py
            calls.append({"name": c["function"]["name"], "args": args, "recorded": results.get(c.get("id"))})
        out.append({"content": m.get("content") or "", "reasoning": m.get("reasoning") or "", "calls": calls})
    return out


def title(rec: dict) -> str:
    r = rec["row"]
    return (f"{r['task']} #{r['repeat']}, {r['model']}, {r['view']} view, {r['mode']}"
            f" — {'PASSED' if r['passed'] else 'failed'}")


# ---------------------------------------------------------------------------------------------- running the calls
class Replay:
    """Re-runs a record's calls on an Attempt. Hooks: before(turn), call(call, result, matched), look_frame(view)."""

    def __init__(self, g: Instance, rec: dict, loops: int | None = None):
        self.g, self.rec = g, rec
        self.view_kind = rec["row"].get("view", "grid")
        self.loops = loops if loops is not None else (rec["row"].get("loops") or 6)
        self.mismatches = 0
        self.on_reset = None          # called with the new Attempt after a reset (the surface changes)
        self.attempt = None

    def run(self, a: T.Attempt, on_turn=None, on_call=None, look_frames: int = 1, on_frame=None) -> None:
        looks = 0
        self.attempt = a
        for i, turn in enumerate(turns(self.rec)):
            if on_turn:
                on_turn(i, turn)
            for c in turn["calls"]:
                name, args = c["name"], c["args"]
                # The same answers as run.py's loop, so a replay of a record matches it call for call. Records made
                # before 2026-11-28 got "[]" for a call without its list; those calls now show as mismatches.
                if name == "place":
                    ps = (args or {}).get("placements")
                    out = (json.dumps(a.place(ps)) if isinstance(ps, list) and ps
                           else json.dumps([{"error": R.BAD_PLACE}]))
                elif name == "remove":
                    ps = (args or {}).get("positions")
                    out = (json.dumps(a.remove(ps)) if isinstance(ps, list) and ps
                           else json.dumps([{"error": R.BAD_REMOVE}]))
                elif name == "look":
                    if looks >= self.loops:
                        out = f"No looks left (you had {self.loops}). Submit when ready."
                    else:
                        looks += 1
                        step = LOOK_TICKS // look_frames
                        for k in range(look_frames):
                            a.g.run_ticks(step if k < look_frames - 1 else LOOK_TICKS - step * (look_frames - 1),
                                          timeout=LOOK_TICKS / 30 + 60)
                            if on_frame and k < look_frames - 1:
                                on_frame(a.view(), (k + 1) * step)
                        out = V.render(a.view(), a.area, self.view_kind) + f"\n(looks left: {self.loops - looks})"
                elif name == "reset":
                    a = self.attempt = a.reset()
                    if self.on_reset:
                        self.on_reset(a)
                    out = "Reset: the area is back to its start with your placements; no items anywhere."
                elif name == "submit":
                    out = "Submitted."
                else:
                    out = f"unknown tool {name}"
                matched = None if c["recorded"] is None else _same(out, c["recorded"])
                if matched is False:
                    self.mismatches += 1
                if on_call:
                    on_call(c, out, matched)
                if name == "submit":
                    return


def _same(a: str, b: str) -> bool:
    try:
        return json.loads(a) == json.loads(b)
    except (json.JSONDecodeError, TypeError):
        return a.strip() == (b or "").strip()


def summary(name: str, args: dict, out: str) -> str:
    """One line for a call and its result."""
    if name == "place":
        ps = (args or {}).get("placements") or []
        try:
            res = json.loads(out)
        except json.JSONDecodeError:
            res = []
        bad = [r for r in res if isinstance(r, dict) and r.get("error")]
        kinds: dict = {}
        for p in ps:
            if isinstance(p, dict):
                kinds[p.get("name")] = kinds.get(p.get("name"), 0) + 1
        s = "place " + ", ".join(f"{n} x{k}" for n, k in kinds.items())
        if bad:
            s += f" — {len(bad)} refused: " + "; ".join(sorted({r['error'] for r in bad}))[:200]
        return s
    if name == "remove":
        return f"remove {len((args or {}).get('positions') or [])} position(s)"
    return name


# ---------------------------------------------------------------------------------------------- watch in Factorio
def _chat(g: Instance, text: str, color: str = "1,1,1") -> None:
    text = " ".join(text.replace("]==]", "] ==]").split())      # a Lua long string: no escapes to get wrong
    g.lua(f"game.print([==[{text}]==],{{color={{{color}}}}}) rcon.print(1)")


def _short(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _bring_players(g: Instance, surface: str, area: list) -> None:
    (x0, y0), (x1, y1) = area
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    zoom = max(0.3, min(2.0, 30 / max(x1 - x0, y1 - y0)))
    g.lua(f"""for _,p in pairs(game.connected_players) do
      if p.controller_type~=defines.controllers.spectator then p.set_controller{{type=defines.controllers.spectator}} end
      p.teleport({{{cx},{cy}}},{json.dumps(surface)}) p.zoom={zoom} end rcon.print(1)""")


def _send_home(g: Instance) -> None:
    g.lua("for _,p in pairs(game.connected_players) do p.teleport({0,0},'nauvis') end rcon.print(1)")


def _hold(g: Instance, secs: float, live: bool) -> None:
    if live:
        g.lua("game.tick_paused=false rcon.print(1)")
    time.sleep(secs)
    if live:
        g.lua("game.tick_paused=true rcon.print(1)")


def watch(paths: list[Path], port: int, rcon_port: int, step: float, speed: float, wait: bool, hold: float,
          live: bool = False) -> int:
    g = Instance(port=port, rcon_port=rcon_port, speed=speed, host="0.0.0.0", max_players=4).start()
    try:
        print(f"replay grader up: join at <this machine>:{port} (Multiplayer > Connect to address), base game, no mods")
        if wait:
            print("waiting for a player to join…", flush=True)
            while int(g.lua("rcon.print(#game.connected_players)") or 0) == 0:
                time.sleep(2)
            time.sleep(3)
        for path in paths:
            rec = load_record(path)
            t = rec["task"]
            print(f"\n== {title(rec)}")
            a = T.Attempt(g, t)
            _bring_players(g, a.surface, a.area)
            _chat(g, f"[replay] {title(rec)}", "1,0.8,0.2")
            _chat(g, f"Task: {t['title']}. {t['goal']}", "0.8,0.8,0.8")
            _hold(g, step * 2, live)
            rp = Replay(g, rec)

            def on_turn(i, turn):
                said = turn["content"] or turn["reasoning"]
                if said:
                    _chat(g, f"[turn {i + 1}] {_short(said, 420)}", "0.6,0.85,1")
                    print(f"[turn {i + 1}] {_short(said, 160)}")

            def on_call(c, out, matched):
                s = summary(c["name"], c["args"], out)
                mark = "" if matched is not False else "  (differs from the record)"
                if c["name"] == "look":
                    alerts = V.alerts(rp.attempt.view())
                    s += ": " + ("; ".join(alerts) if alerts else "no alerts")
                _chat(g, f"  > {_short(s, 300)}{mark}", "1,1,1" if matched is not False else "1,0.4,0.4")
                print(f"  > {_short(s, 200)}{mark}", flush=True)
                _hold(g, step, live)

            orig_run = a.g.run_ticks

            def run_ticks(ticks, timeout=120):            # announce looks before they run at normal speed
                if ticks >= 60:
                    _chat(g, f"  > look: running {ticks / 60:g} game seconds", "1,1,0.6")
                return orig_run(ticks, timeout=max(timeout, ticks / 60 / speed + 60))

            a.g.run_ticks = run_ticks
            rp.on_reset = lambda n: (_bring_players(g, n.surface, n.area), _chat(g, "  > reset: a fresh surface, same placements", "1,1,0.6"))
            try:
                rp.run(a, on_turn=on_turn, on_call=on_call)
            finally:
                a.g.run_ticks = orig_run
            if rp.mismatches:
                print(f"  note: {rp.mismatches} result(s) differ from the record (the code changed since it ran?)")
            # the grade, as run.py does it: the final placements on a fresh surface
            _chat(g, "[replay] final placements on a fresh surface, run for the grade…", "1,0.8,0.2")
            b = T.Attempt(g, t)
            _bring_players(g, b.surface, b.area)
            rp.attempt.close()
            b.place(rec["placements"])
            g.run_ticks(t.get("ticks", 1800), timeout=t.get("ticks", 1800) / 60 / speed + 60)
            res = b.grade()
            fails = [f"{c['kind']}" for c in res["checks"] if not c.get("ok")]
            verdict = "PASSED" if res["passed"] else "failed: " + ", ".join(fails)
            _chat(g, f"[replay] grade: {verdict}", "0.4,1,0.4" if res["passed"] else "1,0.4,0.4")
            print(f"  grade: {verdict} (recorded: {'PASSED' if rec['row']['passed'] else 'failed'})")
            _hold(g, hold, live)
            _send_home(g)
            b.close()
        if sys.stdin.isatty():
            input("done; Enter stops the replay grader ")
    finally:
        g.stop()
    return 0


# ---------------------------------------------------------------------------------------------- export a page
def _slim(view: dict) -> dict:
    keep = ("name", "type", "position", "direction", "box", "status", "left", "right", "ug", "paired", "pickup", "drop",
            "held", "contents", "fuel", "input", "output", "locked")
    lst = lambda v: v if isinstance(v, list) else []          # an empty Lua table comes back as {}
    return {"entities": [{k: e[k] for k in keep if e.get(k) not in (None, {}, [])} for e in lst(view.get("entities"))],
            "resources": lst(view.get("resources")), "water": lst(view.get("water")), "ground": lst(view.get("ground"))}


def export(path: Path, out: Path, port: int, rcon_port: int, frames: int) -> Path:
    rec = load_record(path)
    t = rec["task"]
    steps: list[dict] = []
    with Instance(port=port, rcon_port=rcon_port) as g:
        a = T.Attempt(g, t)
        steps.append({"kind": "start", "label": "the area as given", "view": _slim(a.view()), "alerts": V.alerts(a.view()),
                      "shown": V.render(a.view(), a.area, rec["row"].get("view", "grid"))})
        rp = Replay(g, rec)
        cur: dict = {"turn": 0}

        def on_turn(i, turn):
            cur["turn"] = i + 1
            cur["said"] = turn["content"]
            cur["thought"] = turn["reasoning"]
            cur["first"] = True

        def on_frame(view, ticks):
            steps.append({"kind": "look-frame", "turn": cur["turn"], "label": f"look: {ticks / 60:g} s",
                          "view": _slim(view), "alerts": V.alerts(view)})

        def on_call(c, res, matched):
            v = rp.attempt.view()
            s = {"kind": c["name"], "turn": cur["turn"], "label": summary(c["name"], c["args"], res),
                 "view": _slim(v), "alerts": V.alerts(v), "result": res, "matched": matched,
                 "args": c["args"] if c["name"] in ("place", "remove") else None}
            if cur.pop("first", False):
                s["said"], s["thought"] = cur["said"], cur["thought"]
            if c["name"] == "look":
                s["label"] = f"look: {LOOK_TICKS / 60:g} s"
                s["shown"] = res
            steps.append(s)

        rp.run(a, on_turn=on_turn, on_call=on_call, look_frames=frames, on_frame=on_frame)
        rp.attempt.close()
        b = T.Attempt(g, t)
        b.place(rec["placements"])
        b.run()
        res = b.grade()
        steps.append({"kind": "grade", "label": "graded: " + ("PASSED" if res["passed"] else "failed"),
                      "view": _slim(b.view()), "alerts": V.alerts(b.view()), "grade": res})
        b.close()
    data = {"title": title(rec), "task": {k: t[k] for k in ("id", "title", "goal", "area", "allowed")},
            "row": {k: rec["row"].get(k) for k in ("model", "view", "mode", "rules", "loops", "passed", "turns", "looks",
                                                   "secs", "in", "out", "run", "repeat", "prompt", "commit")},
            "checks": t["check"], "steps": steps, "mismatches": rp.mismatches}
    page = TEMPLATE.read_text().replace("__TITLE__", html.escape(title(rec))).replace(
        "/*__DATA__*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/"))
    out.write_text(page)
    print(f"{len(steps)} frames, {rp.mismatches} result(s) differ from the record -> {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch", help="replay in Factorio while you watch")
    w.add_argument("records", nargs="+", type=Path)
    w.add_argument("--port", type=int, default=34299)
    w.add_argument("--rcon-port", type=int, default=27317)
    w.add_argument("--step", type=float, default=2.0, help="seconds to hold after each call")
    w.add_argument("--speed", type=float, default=1.0, help="game speed during looks and the grade run")
    w.add_argument("--no-wait", action="store_true", help="don't wait for a player to join")
    w.add_argument("--hold", type=float, default=15.0, help="seconds to stay on the graded surface")
    w.add_argument("--live", action="store_true",
                   help="let the game run during the holds too (belts keep moving; results can drift from the record)")
    e = sub.add_parser("export", help="write a page that steps through the attempt")
    e.add_argument("records", nargs="+", type=Path)
    e.add_argument("-o", "--out", type=Path, help="the page, when there is one attempt")
    e.add_argument("--port", type=int, default=34299)
    e.add_argument("--rcon-port", type=int, default=27317)
    e.add_argument("--frames", type=int, default=6, help="frames per look")
    a = ap.parse_args()
    records = attempt_files(a.records)
    if a.cmd == "watch":
        return watch(records, a.port, a.rcon_port, a.step, a.speed, not a.no_wait, a.hold, a.live)
    if a.out and len(records) > 1:
        raise SystemExit("-o takes one attempt; without it each page goes to spatial/replays/")
    for rec in records:
        out = a.out or HERE / "replays" / f"{rec.parent.name}--{rec.stem}.html"
        out.parent.mkdir(exist_ok=True)
        export(rec, out, a.port, a.rcon_port, a.frames)
    return 0


if __name__ == "__main__":
    sys.exit(main())
