#!/usr/bin/env python3
"""Recorded Sokoban attempts as a page that steps through them in the browser.

    .venv/bin/python sokoban/replay.py sokoban/results/<run>/<puzzle>-<repeat>.json [more.json ...] [-o page.html]
        [--title "..."] [--note <record.json>="a line shown under that attempt's heading"]

Writes one self-contained HTML file (default sokoban/replays/<first record's run>--<puzzle>-<repeat>.html) with a
card for each attempt: the board, drawn move by move as the engine played it; the model's moves, with the blocked
one marked and the ones never played greyed; what the model thought and said on that turn; and the board as text,
as the model was shown it. Several records make one page, for a write-up that sets a pass next to a fail.

The moves are replayed through the engine here, as run.py played them, and the end is checked against the record.
"""

from __future__ import annotations

import argparse
import re
import html
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402

if "sokoban_run" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("sokoban_run", HERE / "run.py")
    sys.modules["sokoban_run"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["sokoban_run"])
R = sys.modules["sokoban_run"]


def load_board(puzzle_id: str) -> str:
    for suite in sorted((HERE / "suites").glob("*.jsonl")):
        for line in suite.read_text().splitlines():
            if puzzle_id in line:
                p = json.loads(line)
                if p["puzzle_id"] == puzzle_id:
                    return p["board"]
    raise SystemExit(f"puzzle {puzzle_id} is in no suite under sokoban/suites/")


_P = r"\((\d+),\s*(\d+)\)"
_CLAIM = re.compile(
    rf"box at (?P<box>{_P})(?: must go)? (?P<dir>north|south|east|west) to {_P}"
    rf".*?(?P<stance>stand at {_P})"
    rf".*?(?:(?P<walk>the path there is (?P<steps>[NSEW,]+))|already at {_P})"
    rf".*?(?P<push>Pushing \w+ (?P<n>once|\d+ times)[^.]*\.)", re.S)
_DIR = {"north": "N", "south": "S", "east": "E", "west": "W"}


def false_claim(level: E.Level, state: E.State, think: str) -> dict | None:
    """The first statement in template-form thinking ("the box at .. east to ..: stand at .. the path there is ..
    Pushing east once ..", as the sok-B data has it) that the board contradicts, as {start, end, why}. The claims
    are followed in order from `state`; None when there are none or all hold. Free-form thinking isn't checked."""
    pos = lambda m, name: tuple(int(v) for v in re.findall(r"\d+", m.group(name))[-2:])
    for m in _CLAIM.finditer(think or ""):
        box, d, stance = pos(m, "box"), _DIR[m.group("dir")], pos(m, "stance")
        n = 1 if m.group("n") == "once" else int(m.group("n").split()[0])
        bad = lambda name, why: {"start": m.start(name), "end": m.end(name), "why": why}
        if box not in state.boxes:
            return bad("box", f"there is no box at {E.fmt_pos(box)}")
        if stance != E.step(box, E.OPPOSITE[d]):
            return bad("stance", f"to push {m.group('dir')} it must stand at {E.fmt_pos(E.step(box, E.OPPOSITE[d]))}")
        if not level.floor(stance):
            return bad("stance", f"{E.fmt_pos(stance)} is a wall")
        if stance in state.boxes:
            return bad("stance", f"{E.fmt_pos(stance)} has a box on it")
        cur = state
        for k, c in enumerate((m.group("steps") or "").replace(",", "")):
            nxt, out = E.apply(level, cur, c)
            if out == "blocked":
                hit = E.step(cur.player, c)
                return bad("walk", f"step {k + 1} ({c} from {E.fmt_pos(cur.player)}) runs into "
                                   + ("a box that can't move" if hit in cur.boxes else "a wall"))
            if out == "push":
                return bad("walk", f"step {k + 1} ({c} from {E.fmt_pos(cur.player)}) pushes the box at "
                                   f"{E.fmt_pos(E.step(cur.player, c))} on the way")
            cur = nxt
        if cur.player != stance:
            return bad("walk", f"that path ends at {E.fmt_pos(cur.player)}, not {E.fmt_pos(stance)}")
        for _ in range(n):
            nxt, out = E.apply(level, cur, d)
            if out != "push":
                b = E.step(E.step(cur.player, d), d)
                return bad("push", f"the push is blocked: {E.fmt_pos(b)} is " + ("a box" if b in cur.boxes else "a wall"))
            cur = nxt
        state = cur
    return None


def frames_of(rec: dict) -> dict:
    """The attempt as frames: the state after every move tried, and which turn of the model's it belongs to."""
    row = rec["row"]
    g = E.Game.from_text(load_board(row["puzzle_id"]))
    max_moves = R.budgets({"solution_moves": row["ref_moves"]}, 40)[0]
    turns, frames = [], []

    def snap(turn, d=None, out="start"):
        frames.append({"p": list(g.state.player), "b": sorted(map(list, g.state.boxes)), "t": turn, "d": d, "o": out})

    snap(0)
    assistant = [m for m in rec["messages"] if m.get("role") == "assistant"]
    for i, m in enumerate(assistant):
        think = m.get("reasoning") or m.get("reasoning_content") or ""
        said = m.get("content") or ""
        false = false_claim(g.level, g.state, think)      # against the board as it is when this turn starts
        if row["mode"] == "oneshot":
            seq = R.parse_moves(said)
            seqs = [seq[:max_moves]] if seq else []
            batch = None
        else:
            seqs = []
            for c in m.get("tool_calls") or []:
                if (c.get("function") or {}).get("name") == "move":
                    a = c["function"].get("arguments")
                    a = json.loads(a) if isinstance(a, str) else (a or {})
                    if isinstance(a.get("moves"), str):
                        seqs.append("".join(ch for ch in a["moves"].upper() if ch not in " ,"))
            batch = row.get("batch") or 8
        strip = []
        for seq in seqs:
            seq = seq[: max(0, max_moves - g.moves)]
            before = len(g.history)
            res = g.move(seq, batch) if seq else {"executed": "", "remaining": ""}
            played = g.history[before:]
            if not played and seq:                      # refused whole (bad letters, too long)
                strip += [[ch, "refused"] for ch in seq]
                continue
            cur = E.State(tuple(frames[-1]["p"]), frozenset(map(tuple, frames[-1]["b"])))
            for d, out in played:
                if out != "blocked":
                    cur, _ = E.apply(g.level, cur, d)
                frames.append({"p": list(cur.player), "b": sorted(map(list, cur.boxes)), "t": i, "d": d, "o": out,
                               "k": len(strip)})
                strip.append([d, out])
            strip += [[ch, "unplayed"] for ch in seq[len(played):]]
            assert cur == g.state
        turns.append({"think": think, "said": said, "strip": strip, "false": false})
    if row.get("solved") is not None:
        assert g.solved == bool(row["solved"]), (row["puzzle_id"], g.solved, row["solved"])
    level = g.level
    return {
        "id": row["puzzle_id"], "stage": row["stage"], "model": row["model"], "mode": row["mode"], "run": row["run"],
        "solved": bool(row["solved"]), "end": row.get("end"), "end_state": row.get("end_state"),
        "moves": g.moves, "pushes": g.pushes, "invalid": g.invalid, "opt_pushes": row.get("opt_pushes"),
        "w": level.width, "h": level.height, "walls": sorted(map(list, level.walls)),
        "goals": sorted(map(list, level.goals)),
        "shown": E.Game.from_text(load_board(row["puzzle_id"])).observe(), "frames": frames, "turns": turns,
    }


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { --bg:#f6f5f1; --card:#fff; --ink:#22262b; --dim:#6b7280; --line:#dcd9d0; --wall:#4a505a; --floor:#ece8dc;
  --goal:#c2410c; --box:#b7791f; --boxok:#2f855a; --me:#2b6cb0; --bad:#c53030; --mono:ui-monospace,Menlo,Consolas,monospace; }
@media (prefers-color-scheme: dark) { :root { --bg:#15171a; --card:#1d2024; --ink:#e6e3dc; --dim:#9aa1ab; --line:#32363c;
  --wall:#0c0d0f; --floor:#2b2f35; --goal:#f6ad55; --box:#d69e2e; --boxok:#48bb78; --me:#63b3ed; --bad:#fc8181; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.5 system-ui,sans-serif; }
main { max-width:1040px; margin:0 auto; padding:24px 16px 64px; }
h1 { font-size:1.5rem; margin:0 0 20px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:18px; margin:0 0 24px; }
.card h2 { font-size:1.1rem; margin:0 0 4px; display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
.badge { font-size:.78rem; font-weight:600; padding:2px 9px; border-radius:99px; color:#fff; background:var(--bad); }
.badge.ok { background:var(--boxok); }
.sub { color:var(--dim); font-size:.9rem; margin:0 0 4px; }
.note { margin:6px 0 0; }
.cols { display:grid; grid-template-columns:minmax(0,auto) minmax(0,1fr); gap:20px; margin-top:14px; align-items:start; }
@media (max-width:760px) { .cols { grid-template-columns:1fr; } }
.board { display:grid; gap:1px; background:var(--line); border:1px solid var(--line); width:max-content; max-width:100%; }
.t { width:var(--s); height:var(--s); background:var(--floor); position:relative; }
.t.wall { background:var(--wall); }
.t.goal::after { content:""; position:absolute; inset:36%; border-radius:50%; background:var(--goal); }
.t.box::before { content:""; position:absolute; inset:12%; border-radius:4px; background:var(--box); z-index:1; }
.t.box.goal::before { background:var(--boxok); }
.t.me::before { content:""; position:absolute; inset:18%; border-radius:50%; background:var(--me); z-index:1; }
.t.bump { outline:3px solid var(--bad); outline-offset:-3px; }
.ctl { display:flex; gap:8px; align-items:center; margin-top:10px; flex-wrap:wrap; }
.ctl button { font:inherit; padding:4px 12px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--ink); cursor:pointer; }
.ctl input { flex:1; min-width:120px; }
.count { color:var(--dim); font-size:.85rem; font-variant-numeric:tabular-nums; min-width:11ch; }
.status { font-size:.9rem; min-height:1.5em; margin-top:6px; }
.status.bad { color:var(--bad); font-weight:600; }
.legend { color:var(--dim); font-size:.8rem; margin-top:8px; display:flex; gap:12px; flex-wrap:wrap; }
.legend i { display:inline-block; width:.8em; height:.8em; margin-right:4px; vertical-align:-1px; }
.lab { font-size:.78rem; text-transform:uppercase; letter-spacing:.05em; color:var(--dim); margin:0 0 4px; }
.strip { font-family:var(--mono); font-size:.95rem; overflow-wrap:anywhere; margin:0 0 12px; }
.strip span { padding:1px 2px; border-radius:3px; }
.strip .done { color:var(--ink); } .strip .todo { color:var(--dim); }
.strip .cur { background:var(--me); color:#fff; }
.strip .blocked { background:var(--bad); color:#fff; }
.strip .unplayed, .strip .refused { color:var(--dim); text-decoration:line-through; }
.text { font-family:var(--mono); font-size:.8rem; white-space:pre-wrap; overflow-wrap:anywhere; background:var(--bg);
  border:1px solid var(--line); border-radius:6px; padding:10px; max-height:260px; overflow:auto; margin:0 0 12px; }
mark { background:color-mix(in srgb, var(--bad) 30%, transparent); color:inherit; border-bottom:2px solid var(--bad); }
.false { color:var(--bad); font-size:.88rem; margin:-6px 0 12px; }
details summary { cursor:pointer; color:var(--dim); font-size:.85rem; }
footer { color:var(--dim); font-size:.8rem; }
</style></head><body><main>
<h1>__TITLE__</h1>
<div id="cards"></div>
<footer>Replayed through the same engine that scored the attempt. Blue is the player, amber a box, green a box on a goal, the small dot a goal.</footer>
</main>
<script>
const DATA = __DATA__;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const DIRW = {N:"north", S:"south", E:"east", W:"west"}, DXY = {N:[0,-1], S:[0,1], E:[1,0], W:[-1,0]};
for (const a of DATA) {
  const card = el("section", "card");
  const h = el("h2", null, `${a.stage} · ${a.mode === "oneshot" ? "one-shot plan" : "agent, move by move"}`);
  h.append(el("span", "badge" + (a.solved ? " ok" : ""), a.solved ? "solved" : "not solved"));
  card.append(h, el("p", "sub", `${a.model} · puzzle ${a.id} · ${a.moves} moves, ${a.pushes} pushes (best ${a.opt_pushes}), ${a.invalid} blocked`));
  if (a.note) card.append(el("p", "note", a.note));
  const cols = el("div", "cols"), left = el("div"), right = el("div");
  const size = Math.max(10, Math.min(38, Math.floor(Math.min(420, document.documentElement.clientWidth - 72) / a.w) - 1));
  const board = el("div", "board"); board.style.setProperty("--s", size + "px");
  board.style.gridTemplateColumns = `repeat(${a.w}, ${size}px)`;
  const walls = new Set(a.walls.map(String)), goals = new Set(a.goals.map(String)), tiles = {};
  for (let y = 0; y < a.h; y++) for (let x = 0; x < a.w; x++) {
    const t = el("div", "t" + (walls.has(`${x},${y}`) ? " wall" : "") + (goals.has(`${x},${y}`) ? " goal" : ""));
    t.title = `(${x},${y})`; tiles[`${x},${y}`] = t; board.append(t);
  }
  const ctl = el("div", "ctl"), prev = el("button", null, "‹"), play = el("button", null, "Play"), next = el("button", null, "›");
  const slider = el("input"); slider.type = "range"; slider.min = 0; slider.max = a.frames.length - 1; slider.value = 0;
  prev.setAttribute("aria-label", "Previous move"); next.setAttribute("aria-label", "Next move"); slider.setAttribute("aria-label", "Move");
  const count = el("span", "count"); ctl.append(prev, play, next, slider, count);
  const status = el("div", "status");
  const legend = el("div", "legend");
  for (const [c, n] of [["--me","player"],["--box","box"],["--boxok","box on goal"],["--goal","goal"],["--bad","blocked move"]]) {
    const s = el("span"), i = el("i"); i.style.background = `var(${c})`; s.append(i, n); legend.append(s);
  }
  left.append(board, ctl, status, legend);
  const stripLab = el("p", "lab"), strip = el("p", "strip"), thinkLab = el("p", "lab", "What it was thinking"), think = el("div", "text");
  const falseNote = el("p", "false");
  const saidLab = el("p", "lab", "What it answered"), said = el("div", "text");
  const shown = el("details"); shown.append(el("summary", null, "The board as the model was shown it"), el("div", "text", a.shown));
  right.append(stripLab, strip, thinkLab, think, falseNote, saidLab, said, shown);
  cols.append(left, right); card.append(cols); document.getElementById("cards").append(card);
  let i = 0, timer = null, shownTurn = -1;
  const draw = () => {
    const f = a.frames[i], boxes = new Set(f.b.map(String));
    for (const k in tiles) tiles[k].classList.remove("box", "me", "bump");
    for (const k of boxes) tiles[k].classList.add("box");
    tiles[String(f.p)].classList.add("me");
    status.className = "status";
    if (f.o === "blocked") {
      const [dx, dy] = DXY[f.d], hit = `${f.p[0] + dx},${f.p[1] + dy}`;
      if (tiles[hit]) tiles[hit].classList.add("bump");
      status.className = "status bad";
      status.textContent = `${f.d} from (${f.p}) is blocked: ` + (boxes.has(hit) ? "the box there can't move" : "that is a wall");
    } else if (f.o === "push") status.textContent = `${f.d}: pushed a box ${DIRW[f.d]}`;
    else if (f.o === "walk") status.textContent = `${f.d}: walked ${DIRW[f.d]}`;
    else status.textContent = "Start";
    if (i === a.frames.length - 1 && i > 0) status.textContent += a.solved ? " · every box is on a goal" :
      (a.end_state === "dead" ? " · stopped here; the puzzle can no longer be solved" : " · stopped here, unsolved");
    count.textContent = `move ${i} of ${a.frames.length - 1}`;
    slider.value = i;
    const turn = a.turns[f.t] || {think: "", said: "", strip: []};
    stripLab.textContent = a.turns.length > 1 ? `Its moves, turn ${f.t + 1} of ${a.turns.length}` : "Its moves";
    strip.replaceChildren();
    const at = f.d == null ? -1 : f.k;
    turn.strip.forEach(([d, o], k) => {
      let c = o === "unplayed" || o === "refused" ? o : k < at ? "done" : k === at ? (o === "blocked" ? "blocked" : "cur") : "todo";
      if (o === "blocked" && k < at) c = "blocked";
      strip.append(el("span", c, d));
    });
    if (!turn.strip.length) strip.append(el("span", "todo", "(no moves)"));
    if (shownTurn !== f.t) {
      const t = turn.think || "(none)", fc = turn.false;
      if (fc) { const mk = el("mark", null, t.slice(fc.start, fc.end)); mk.title = fc.why; think.replaceChildren(t.slice(0, fc.start), mk, t.slice(fc.end)); }
      else think.textContent = t;
      falseNote.textContent = fc ? `Marked: the first statement the board contradicts. ${fc.why[0].toUpperCase()}${fc.why.slice(1)}.` : "";
      falseNote.hidden = !fc; said.textContent = turn.said || "(a tool call, no text)"; think.scrollTop = 0; shownTurn = f.t;
      if (fc) { const mk = think.querySelector("mark"); think.scrollTop = Math.max(0, mk.offsetTop - think.offsetTop - 40); }
    }
  };
  const stop = () => { clearInterval(timer); timer = null; play.textContent = "Play"; };
  const go = n => { i = Math.max(0, Math.min(a.frames.length - 1, n)); draw(); };
  prev.onclick = () => { stop(); go(i - 1); }; next.onclick = () => { stop(); go(i + 1); };
  slider.oninput = () => { stop(); go(+slider.value); };
  play.onclick = () => {
    if (timer) return stop();
    if (i === a.frames.length - 1) go(0);
    play.textContent = "Pause";
    timer = setInterval(() => { if (i >= a.frames.length - 1) return stop(); go(i + 1); }, 450);
  };
  draw();
}
</script></body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", nargs="+", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--title", default="Sokoban attempts")
    ap.add_argument("--note", action="append", default=[], help="<record path>=<text>")
    a = ap.parse_args()
    notes = dict(n.split("=", 1) for n in a.note)
    data = []
    for path in a.records:
        rec = json.loads(path.read_text())
        d = frames_of(rec)
        d["note"] = notes.get(str(path), "")
        data.append(d)
    out = a.out or HERE / "replays" / f"{data[0]['run']}--{a.records[0].stem}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    page = (PAGE.replace("__TITLE__", html.escape(a.title))
            .replace("__DATA__", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    out.write_text(page)
    print(f"{len(data)} attempt(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
