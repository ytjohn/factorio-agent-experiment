#!/usr/bin/env python3
"""Replay a recorded workshop attempt as a page that steps through it in the browser (docs/workshop-tasks.md).

    .venv/bin/python workshop/replay.py workshop/results/<run>/w3-2-smelt-assemble-1.json [-o page.html]
    (default: workshop/replays/<run>--<task>-<repeat>.html; give a run's folder or .jsonl for all its attempts)

The attempt is re-run, not redrawn from the record: run.py's own loop is driven by a stand-in model that gives back
the recorded replies in order, on a grader of its own. The game is deterministic, so the replay rebuilds the attempt
(each tool result and view is checked against the record). While the bodies work, a frame is kept every game
second: where each body is and what it carries and is doing, and what every machine and chest holds.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "spatial"))
import shop as W  # noqa: E402

_spec = importlib.util.spec_from_file_location("workshop_run", HERE / "run.py")
WR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(WR)

TEMPLATE = HERE / "replay_template.html"
FRAME_TICKS = 60          # a frame every game second while bodies work


class OutOfRecord(Exception):
    """The replay asked for a turn the record doesn't have (the code has changed since it ran)."""


class RecordedModel:
    """Gives back the recorded assistant messages in order, as Model.chat would; `on_turn` sees each one first."""

    def __init__(self, messages: list[dict], on_turn=None):
        self.turns = [m for m in messages if m.get("role") == "assistant"]
        self.n, self.on_turn = 0, on_turn

    def chat(self, messages, tools):
        if self.n >= len(self.turns):
            raise OutOfRecord(f"the record has {len(self.turns)} turns")
        m = self.turns[self.n]
        self.n += 1
        if self.on_turn:
            self.on_turn(self.n, m)
        msg = {"role": "assistant", "content": m.get("content") or "", "reasoning": m.get("reasoning")}
        if m.get("tool_calls"):
            msg["tool_calls"] = m["tool_calls"]
        return {"choices": [{"message": msg, "finish_reason": m.get("finish_reason")}], "usage": {}}


def attempt_files(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        if p.suffix == ".jsonl":
            rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
            out += [p.with_suffix("") / f"{r['task']}-{r['repeat']}.json" for r in rows]
        elif p.is_dir():
            out += sorted(p.glob("*.json"))
        else:
            out.append(p)
    for f in out:
        if not f.is_file():
            raise SystemExit(f"no attempt record {f} (give an attempt's .json, its run folder, or the run's .jsonl)")
    if not out:
        raise SystemExit("no attempts to replay")
    return out


def _doing(a: W.Attempt, name: str) -> str:
    b = a.bodies[name]
    q, jb = b["queue"], b.get("job")
    if jb:
        what = f"job {jb['name']!r} pass {jb['passes'] + 1}"
        return what + (f": {W._say(q[0]['step'])}" if q else ", between passes")
    return W._say(q[0]["step"]) if q else "idle"


def snapshot(a: W.Attempt) -> dict:
    s = a.state()
    return {"t": round(a.used() / 60, 1),
            "entities": {e["id"]: {k: e[k] for k in ("status", "recipe", "input", "output", "fuel", "contents")
                                   if e.get(k) not in (None, {})} for e in s["entities"]},
            "bodies": [{"name": b["name"], "position": b.get("position"), "carrying": b["inventory"],
                        "doing": _doing(a, b["name"])} for b in s["bodies"]]}


def _boxes(g, names: set) -> dict:
    out = g.lua("local o={} for _,n in pairs(helpers.json_to_table([==[" + json.dumps(sorted(names)) + "]==])) do "
                "local p=prototypes.entity[n] if p then local b=p.selection_box "
                "o[n]={b.left_top.x,b.left_top.y,b.right_bottom.x,b.right_bottom.y} end end "
                "rcon.print(helpers.table_to_json(o))")
    return out if isinstance(out, dict) else {}


def _same(a, b) -> bool:
    a, b = str(a or "").strip(), str(b or "").strip()
    return a == b


def export(path: Path, out: Path, port: int) -> Path:
    rec = json.loads(path.read_text())
    row, recorded = rec["row"], rec.get("messages") or []
    t = W.load(row["task"])
    timeline: list[dict] = []          # turn starts and frames, in the order they happen
    holder: dict = {}

    orig_init, orig_advance = W.Attempt.__init__, W.Attempt.advance

    def init(self, g, task):
        orig_init(self, g, task)
        holder["a"] = self
        timeline.append({"kind": "start", **snapshot(self)})

    def advance(self, max_ticks=None, check_in=None):
        g, real = self.g, self.g.run_ticks
        last = {"t": self.used()}

        def run_ticks(n, timeout=120):
            r = real(n, timeout)
            if self.used() - last["t"] >= FRAME_TICKS:
                last["t"] = self.used()
                timeline.append({"kind": "frame", "turn": model.n, **snapshot(self)})
            return r

        g.run_ticks = run_ticks
        try:
            return orig_advance(self, max_ticks, check_in)
        finally:
            del g.run_ticks                    # back to the class's method

    def on_turn(n, m):
        a = holder.get("a")
        timeline.append({"kind": "turn", "turn": n, **(snapshot(a) if a else {})})

    model = RecordedModel(recorded, on_turn)
    log: list = []
    meta: dict = {}
    # Build it where the original ran: an attempt's origin moves along x with each attempt the grader made before it
    # (Attempt.counter), and walking paths can round differently at another spot.
    rows_file = path.parent.with_suffix(".jsonl")
    if rows_file.is_file():
        order = [(r["task"], r["repeat"]) for r in map(json.loads, filter(str.strip, rows_file.read_text().splitlines()))]
        if (row["task"], row["repeat"]) in order:
            W.Attempt.counter = order.index((row["task"], row["repeat"]))
    W.Attempt.__init__, W.Attempt.advance = init, advance
    error = None
    try:
        with W.Instance(port=port, rcon_port=port - 6982, mods=W.MODS) as g:
            try:
                a = WR.run_loop(g, model, t, log, meta, row.get("memory", "notes"), WR.MAX_TURNS, row.get("arm", "hand"),
                                row.get("check_in", WR.CHECK_IN) if row.get("arm") == "jobs" else 0)
                res = a.grade()
                final = snapshot(a)
                a.close()
            except OutOfRecord as exc:
                error, res, final = str(exc), None, None
            boxes = _boxes(g, {gv["name"] for gv in t["given"]})
    finally:
        W.Attempt.__init__, W.Attempt.advance = orig_init, orig_advance

    # what came back to each call, and the views and events, checked against the record
    rec_rest = [m for m in recorded if m.get("role") != "assistant"]
    new_rest = [m for m in log if m.get("role") != "assistant"]
    diffs = [{"recorded": y.get("content"), "replayed": x.get("content")}
             for x, y in zip(new_rest, rec_rest) if not _same(x.get("content"), y.get("content"))]
    mismatches = len(diffs) + abs(len(new_rest) - len(rec_rest))

    # the turns: what the model said and called, and what each call got back
    turns, cur = [], None
    for m in log:
        if m.get("role") == "assistant":
            cur = {"said": m.get("content") or "", "thought": m.get("reasoning") or "", "calls": [], "after": None}
            for c in m.get("tool_calls") or []:
                f = c.get("function") or {}
                cur["calls"].append({"id": c.get("id"), "name": f.get("name"), "args": f.get("arguments")})
            turns.append(cur)
        elif m.get("role") == "tool" and cur:
            for c in cur["calls"]:
                if c["id"] == m.get("tool_call_id"):
                    c["reply"] = m.get("content")
        elif m.get("role") == "user" and cur:
            cur["after"] = m.get("content")

    steps = []
    for ev in timeline:
        if ev["kind"] == "start":
            steps.append({**ev, "label": "the workshop at the start", "shown": next(
                (m["content"] for m in recorded if m.get("role") == "user"), "")})
        elif ev["kind"] == "turn":
            tr = turns[ev["turn"] - 1] if ev["turn"] <= len(turns) else {"calls": []}
            steps.append({**ev, "label": f"turn {ev['turn']}: " + (", ".join(c["name"] or "?" for c in tr["calls"]) or "no calls"),
                          "said": tr.get("said"), "thought": tr.get("thought"), "calls": tr["calls"],
                          "shown": tr.get("after")})
        else:
            steps.append({**ev, "label": "the game runs"})
    if final:
        steps.append({"kind": "grade", **final, "label": "graded: " + ("PASSED" if res["passed"] else "failed"),
                      "grade": res})
    data = {"title": f"{row['task']} #{row['repeat']}, {row['model']}, {row['arm']} arm — "
                     + ("PASSED" if row["passed"] else "failed"),
            "task": {k: t[k] for k in ("id", "title", "goal", "area", "ticks")},
            "given": [{"id": gv.get("id"), "name": gv["name"], "position": gv["position"],
                       "box": boxes.get(gv["name"])} for gv in t["given"]],
            "checks": t["check"], "row": {k: row.get(k) for k in ("model", "arm", "memory", "passed", "turns", "secs",
                                                                  "in", "out", "run", "repeat", "refused", "failed_steps",
                                                                  "jobs", "prompt", "commit")},
            "steps": steps, "mismatches": mismatches, "diffs": diffs, "error": error}
    title = html.escape(data["title"])
    page = TEMPLATE.read_text().replace("__TITLE__", title).replace(
        "/*__DATA__*/null", json.dumps(data, separators=(",", ":"), default=str).replace("</", "<\\/"))
    out.write_text(page)
    for d in diffs[:3]:
        a, b = str(d["recorded"]), str(d["replayed"])
        k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
        print(f"  differs at char {k}: recorded {a[max(0, k - 60):k + 80]!r}\n{' ' * 20}replayed {b[max(0, k - 60):k + 80]!r}")
    print(f"{len(steps)} frames, {mismatches} result(s) differ from the record"
          + (f", stopped: {error}" if error else "") + f" -> {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", nargs="+", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="the page, when there is one attempt")
    ap.add_argument("--port", type=int, default=34305)
    a = ap.parse_args()
    records = attempt_files(a.records)
    if a.out and len(records) > 1:
        raise SystemExit("-o takes one attempt; without it each page goes to workshop/replays/")
    for r in records:
        out = a.out or HERE / "replays" / f"{r.parent.name}--{r.stem}.html"
        out.parent.mkdir(exist_ok=True)
        export(r, out, a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
