#!/usr/bin/env python3
"""Sokoban SFT exports for training/sft.py (sokoban-spatial-reasoning-experiment.md §7).

    python3 sokoban/export.py --variant R --out training/data/sokoban-R [--max-think 20000] [--max-push-eff 1.5]
    python3 sokoban/export.py --variant B --out training/data/sokoban-B --suite sokoban/suites/pilot.jsonl \\
        --suite sokoban/suites/pilot-s6.jsonl --stages S3,S4,S5,S6 --modes oneshot,agent --per-stage 120

Writes <out>/sft-train.jsonl and <out>/sft-test.jsonl ({"messages", "tools", "reasoning_effort", "meta"}, the shape
training/export.py makes), plus manifest.json. Only train-split puzzles are used. sft-test (the loss check during
training) is the train-split families whose id falls in the low tenth of the hash space; the dev and test splits are
never exported.

R: the base model's solved attempts (sokoban/results/*sample*), as they were sent: each turn's own thinking attached
as reasoning_content. Attempts with a turn thinking more than --max-think characters, or solved with more than
--max-push-eff times the optimal pushes, are left out.

B: solver solutions with grounded thinking made from the engine (§7, Dataset B): for each group of pushes, the box,
the stance, the walk there, the pushes, and the state afterwards. Every statement is checked by replaying the
solution. In agent mode the tool results are the engine's real responses.

B2: B with the work shown (brief 13a, 2026-12-23: sok-B learned B's sentences and made up their contents). Each
tile the plan relies on is read off its board row: the stance, every step of the walk, the tile each push sends the
box to. The rows quoted are the board as it is at that point of the solution.

R2: R from puzzles the base solves only sometimes. Over every one-shot sample run, a puzzle with at least
--min-attempts attempts and a solve rate of at most --max-solve-rate gives up to --per-puzzle of its solved attempts.

C: counterfactual questions (sokoban/counterfactual.py), --per-puzzle questions a puzzle.
"""

from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402

# sokoban/run.py under its own name: spatial/run.py is also imported as "run" (tests load both)
if "sokoban_run" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("sokoban_run", HERE / "run.py")
    sys.modules["sokoban_run"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["sokoban_run"])
R = sys.modules["sokoban_run"]
from engine import DIRS, OPPOSITE, fmt_list, fmt_pos, step  # noqa: E402

NAMES = {"N": "north", "S": "south", "E": "east", "W": "west"}
EXPORT_VERSION = "sokoban-export-1"


def loss_split(family_id: str) -> str:
    """Train-split families held out for the training loss check (about a tenth)."""
    return "test" if int(hashlib.sha256(family_id.encode()).hexdigest()[:8], 16) % 10 == 0 else "train"


def as_sent(log: list, memory: str) -> list:
    """The model's side of a transcript as it went back to the model (training/export.py's as_sent, for Sokoban)."""
    out = []
    for m in log:
        m = dict(m)
        m.pop("finish_reason", None)
        if m.get("role") == "assistant":
            thought = m.pop("reasoning", None) or m.pop("reasoning_content", None)
            if thought:
                m["reasoning_content"] = thought
            if not m.get("tool_calls"):
                m.pop("tool_calls", None)
            m["content"] = m.get("content") or ""
        out.append(m)
    while out and out[-1]["role"] != "assistant":          # end on the model's last turn
        out.pop()
    return out


def meta(**kw) -> dict:
    return {"harness": "sokoban", **kw}


# ---------------------------------------------------------------- R: the model's own solved attempts

def export_r(a, puzzles: dict) -> list[dict]:
    out, skipped = [], collections.Counter()
    files = sorted(glob.glob(str(HERE / "results" / "*sample*.jsonl")))
    for f in files:
        run_dir = Path(f[:-len(".jsonl")])
        for line in Path(f).read_text().splitlines():
            row = json.loads(line)
            if not row.get("solved"):
                skipped["not solved"] += 1
                continue
            p = puzzles.get(row["puzzle_id"])
            if p is None or p["split"] != "train":
                skipped["not a train puzzle"] += 1
                continue
            if row.get("push_eff") and row["push_eff"] > a.max_push_eff:
                skipped["too many pushes"] += 1
                continue
            rec = json.loads((run_dir / f"{row['puzzle_id']}-{row['repeat']}.json").read_text())
            log = rec["messages"]
            if any(len(m.get("reasoning") or "") > a.max_think for m in log if m.get("role") == "assistant"):
                skipped["thinking too long"] += 1
                continue
            msgs = [dict(m) for m in rec["head"]["messages"]] + as_sent(log, row.get("memory") or "none")
            out.append({"messages": msgs, "tools": rec["head"].get("tools"), "reasoning_effort": row.get("effort") or "low",
                        "meta": meta(variant="R", mode=row["mode"], memory=row.get("memory"), stage=p["stage"],
                                     task=row["puzzle_id"], family=p["family_id"], split=loss_split(p["family_id"]),
                                     model=row["model"], passed=True, run=row["run"], repeat=row["repeat"],
                                     pushes=row["pushes"], opt_pushes=p["solution_pushes"], turns=row.get("turns"))})
    print(f"R: {len(out)} examples from {len(files)} runs; left out: {dict(skipped)}", file=sys.stderr)
    return out


def export_r2(a, puzzles: dict) -> list[dict]:
    """R from the puzzles the base solves only sometimes (one-shot): the attempts that carry something it doesn't
    already do every time."""
    by = collections.defaultdict(list)
    files = sorted(glob.glob(str(HERE / "results" / "*oneshot*sample*.jsonl")))
    for f in files:
        for line in Path(f).read_text().splitlines():
            row = json.loads(line)
            p = puzzles.get(row["puzzle_id"])
            if p is None or p["split"] != "train" or row.get("solved") is None:
                continue
            by[row["puzzle_id"]].append((row, Path(f[:-len(".jsonl")])))
    out, skipped, rates = [], collections.Counter(), collections.Counter()
    for pid in sorted(by):
        rows = by[pid]
        rate = sum(bool(r["solved"]) for r, _ in rows) / len(rows)
        if len(rows) < a.min_attempts:
            skipped["too few attempts"] += 1
            continue
        rates["never" if rate == 0 else "always" if rate == 1 else "sometimes"] += 1
        if rate == 0 or rate > a.max_solve_rate:
            continue
        p, kept = puzzles[pid], 0
        for row, run_dir in sorted(rows, key=lambda x: (x[0].get("pushes") or 0, x[0]["thinking_chars_total"])):
            if not row["solved"] or kept >= a.per_puzzle:
                continue
            if row.get("push_eff") and row["push_eff"] > a.max_push_eff:
                skipped["too many pushes"] += 1
                continue
            rec = json.loads((run_dir / f"{pid}-{row['repeat']}.json").read_text())
            log = rec["messages"]
            if any(len(m.get("reasoning") or "") > a.max_think for m in log if m.get("role") == "assistant"):
                skipped["thinking too long"] += 1
                continue
            kept += 1
            msgs = [dict(m) for m in rec["head"]["messages"]] + as_sent(log, "none")
            out.append({"messages": msgs, "tools": rec["head"].get("tools"), "reasoning_effort": row.get("effort") or "low",
                        "meta": meta(variant="R2", mode="oneshot", memory=None, stage=p["stage"], task=pid,
                                     family=p["family_id"], split=loss_split(p["family_id"]), model=row["model"],
                                     passed=True, run=row["run"], repeat=row["repeat"], pushes=row["pushes"],
                                     opt_pushes=p["solution_pushes"], turns=1, solve_rate=round(rate, 3),
                                     attempts=len(rows))})
    print(f"R2: {len(out)} examples from {len(files)} runs; puzzles {dict(rates)}; left out: {dict(skipped)}",
          file=sys.stderr)
    return out


def export_c(a, puzzles: dict) -> list[dict]:
    import counterfactual as C
    stages = [s for s in a.stages.split(",") if s]
    ps = [p for p in sorted(puzzles.values(), key=lambda p: p["puzzle_id"])
          if p["split"] == "train" and (not stages or p["stage"] in stages)]
    by = collections.defaultdict(list)
    for p in ps:
        by[p["stage"]].append(p)
    ps = [p for st in sorted(by) for p in by[st][: a.per_stage]]
    out = C.make_examples(ps, per_puzzle=a.per_puzzle, seed=0)
    for ex in out:
        ex["meta"]["split"] = loss_split(ex["meta"]["family"])
        ex["meta"].setdefault("mode", "question")
    print(f"C: {len(out)} examples from {len(ps)} puzzles", file=sys.stderr)
    return out


# ---------------------------------------------------------------- B: solver solutions with grounded thinking

def segments(level: E.Level, state: E.State, moves: str) -> list[dict]:
    """Split a solution into groups: a walk, then one or more pushes of one box in one direction."""
    segs, cur, st = [], {"walk": "", "pushes": ""}, state
    for d in moves:
        nxt = step(st.player, d)
        is_push = nxt in st.boxes
        if is_push:
            if cur["pushes"] and cur["pushes"][-1] != d:   # a new direction: a new group (no walk between)
                segs.append(cur); cur = {"walk": "", "pushes": ""}
            if not cur["pushes"]:
                cur.update(box=nxt, stance=st.player)
            cur["pushes"] += d
        else:
            if cur["pushes"]:
                segs.append(cur); cur = {"walk": "", "pushes": ""}
            cur["walk"] += d
        st, _ = E.apply(level, st, d)
    if cur["pushes"]:
        segs.append(cur)
    return segs


def describe(level: E.Level, state: E.State, seg: dict) -> tuple[str, E.State]:
    """The grounded statements for one group, and the state after it (replayed, so every claim is checked)."""
    d, n = seg["pushes"][0], len(seg["pushes"])
    box, stance = seg["box"], seg["stance"]
    to = box
    for _ in range(n):
        to = step(to, d)
    lines = [f"Push the box at {fmt_pos(box)} {NAMES[d]} to {fmt_pos(to)}: I need to stand at {fmt_pos(stance)}, "
             f"on its {NAMES[OPPOSITE[d]]} side."]
    if seg["walk"]:
        lines.append(f"From {fmt_pos(state.player)} the path there is {','.join(seg['walk'])}.")
    else:
        lines.append(f"I'm already at {fmt_pos(stance)}.")
    lines.append(f"Pushing {NAMES[d]} {'once' if n == 1 else f'{n} times'} moves it to {fmt_pos(to)}"
                 + (" (a goal)." if to in level.goals else "."))
    new, _, _ = E.replay(level, state, seg["walk"] + seg["pushes"])
    assert new.player == step(to, OPPOSITE[d]) and to in new.boxes
    left = sorted(new.boxes - level.goals)
    lines.append(f"Then I'm at {fmt_pos(new.player)}; boxes {fmt_list(new.boxes)}"
                 + (f"; still off a goal: {fmt_list(left)}." if left else "; every box is on a goal."))
    return " ".join(lines), new


def _tile(level: E.Level, state: E.State, p, prev_row: int | None) -> tuple[str, int]:
    """What the board shows at p, read off its row (quoted unless it is the row just quoted)."""
    row = E.grid(level, state)[p[1]]
    c = row[p[0]]
    what = {" ": "floor", ".": "a goal", "#": "wall", "$": "a box", "*": "a box", "@": "me", "+": "me"}[c]
    lead = "" if prev_row == p[1] else f"row {p[1]} is `{row}`, "
    return f"{lead}x={p[0]} is '{c}', {what}", p[1]


def describe2(level: E.Level, state: E.State, seg: dict) -> tuple[str, E.State]:
    """One group with its work shown: every tile relied on is read off the board row as it is then."""
    d, n = seg["pushes"][0], len(seg["pushes"])
    box, stance = seg["box"], seg["stance"]
    to = box
    for _ in range(n):
        to = step(to, d)
    lines = [f"Box {fmt_pos(box)} goes {NAMES[d]} {'one tile' if n == 1 else f'{n} tiles'} to {fmt_pos(to)}"
             + (", a goal." if to in level.goals else ".")
             + f" To push {NAMES[d]} I stand on its {NAMES[OPPOSITE[d]]} side, {fmt_pos(stance)}."]
    st, row = state, None
    if seg["walk"]:
        assert level.floor(stance) and stance not in state.boxes
        t, row = _tile(level, st, stance, row)
        lines.append(f"Stance: {t}, free.")
        steps = []
        for w in seg["walk"]:
            nxt = step(st.player, w)
            t, row = _tile(level, st, nxt, row)
            st, out = E.apply(level, st, w)
            assert out == "walk" and st.player == nxt
            steps.append(f"{w} to {fmt_pos(nxt)}: {t}")
        lines.append(f"Walk from {fmt_pos(state.player)}: " + "; ".join(steps) + f". I'm at {fmt_pos(st.player)}.")
    else:
        lines.append(f"I'm already at {fmt_pos(stance)}.")
    assert st.player == stance
    for _ in range(n):
        b = step(st.player, d)
        beyond = step(b, d)
        t, row = _tile(level, st, beyond, row)
        st, out = E.apply(level, st, d)
        assert out == "push" and beyond in st.boxes
        lines.append(f"Push {d}: box {fmt_pos(b)} to {fmt_pos(beyond)}: {t}, free. I'm at {fmt_pos(st.player)}.")
    left = sorted(st.boxes - level.goals)
    lines.append(f"Group moves: {seg['walk'] + seg['pushes']}. Boxes now {fmt_list(st.boxes)}"
                 + (f"; off a goal: {fmt_list(left)}." if left else "; every box is on a goal."))
    return "\n".join(lines), st


DESCRIBE = {"B": describe, "B2": describe2}


def plan_intro(level: E.Level, state: E.State) -> str:
    return (f"I'm at {fmt_pos(state.player)}. Boxes {fmt_list(state.boxes)}, goals {fmt_list(level.goals)}. "
            "Plan each push from where I must stand, and check the state after each group.")


def b_oneshot(p: dict, variant: str = "B") -> dict:
    level, state = E.parse(p["board"])
    g = E.Game(level, state)
    msgs = [{"role": "system", "content": R.RULES + R.ONESHOT_TAIL},
            {"role": "user", "content": "Solve this puzzle.\n\n" + g.observe()}]
    parts, st = [plan_intro(level, state)], state
    groups = []
    for seg in segments(level, state, p["solution_actions"]):
        text, st = DESCRIBE[variant](level, st, seg)
        parts.append(text)
        groups.append(seg["walk"] + seg["pushes"])
    assert st.solved(level)
    moves = p["solution_actions"]
    if variant == "B2":
        assert "".join(groups) == moves
        parts.append("All groups in order: " + " ".join(groups))
    msgs.append({"role": "assistant", "reasoning_content": "\n".join(parts),
                 "content": f"Moves: {moves}"})
    return {"messages": msgs, "tools": None}


def b_agent(p: dict, batch: int = 8, variant: str = "B") -> dict:
    level, state = E.parse(p["board"])
    g = E.Game(level, state)
    max_moves, max_turns = R.budgets(p, 40)
    system = R.RULES + R.AGENT_TAIL.format(batch=batch, max_moves=max_moves, max_turns=max_turns)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": "Solve this puzzle.\n\n" + g.observe()}]
    n = 0
    first = True
    for seg in segments(level, state, p["solution_actions"]):
        text, _ = DESCRIBE[variant](level, g.state, seg)
        if first:
            text = plan_intro(level, g.state) + "\n" + text
            first = False
        seq = seg["walk"] + seg["pushes"]
        chunks = [seq[i:i + batch] for i in range(0, len(seq), batch)]
        for j, ch in enumerate(chunks):
            n += 1
            think = text if j == 0 else (f"Continuing: {ch}." if variant == "B" else
                                         f"The rest of that group: {ch}. The board shows what I planned so far.")
            res = g.move(ch, batch)
            assert res["ok"], res
            cid = f"call_{n}"
            msgs.append({"role": "assistant", "content": "", "reasoning_content": think, "tool_calls": [
                {"id": cid, "type": "function", "function": {"name": "move", "arguments": json.dumps({"moves": ch})}}]})
            msgs.append({"role": "tool", "tool_call_id": cid, "content": json.dumps(res) + "\n\n" + g.observe()})
    assert g.solved
    msgs.append({"role": "assistant", "reasoning_content": "Every box is on a goal.", "content": "Solved."})
    return {"messages": msgs, "tools": R.TOOLS}


def export_b(a, puzzles: dict) -> list[dict]:
    stages = [s for s in a.stages.split(",") if s]
    modes = [m for m in a.modes.split(",") if m]
    by = collections.defaultdict(list)
    for p in puzzles.values():
        if p["split"] == "train" and (not stages or p["stage"] in stages):
            by[p["stage"]].append(p)
    out = []
    for stage in sorted(by):
        ps = sorted(by[stage], key=lambda p: p["puzzle_id"])[: a.per_stage]
        for i, p in enumerate(ps):
            mode = modes[i % len(modes)]           # alternate modes across puzzles, so each puzzle appears once
            ex = b_oneshot(p, a.variant) if mode == "oneshot" else b_agent(p, variant=a.variant)
            ex.update(reasoning_effort="low", meta=meta(
                variant=a.variant, mode=mode, memory="keep" if mode == "agent" else None, stage=stage, task=p["puzzle_id"],
                family=p["family_id"], split=loss_split(p["family_id"]), model="solver", passed=True,
                pushes=p["solution_pushes"], opt_pushes=p["solution_pushes"]))
            out.append(ex)
    print(f"{a.variant}: {len(out)} examples, " + ", ".join(f"{s} {min(len(by[s]), a.per_stage)}" for s in sorted(by)),
          file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", choices=["R", "R2", "B", "B2", "C"], required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--suite", action="append", default=[], help="puzzle suites (default: pilot and pilot-s6)")
    ap.add_argument("--stages", default="S3,S4,S5,S6")
    ap.add_argument("--modes", default="oneshot,agent")
    ap.add_argument("--per-stage", type=int, default=120)
    ap.add_argument("--max-think", type=int, default=20000, help="R: leave out attempts with a longer turn of thinking")
    ap.add_argument("--max-push-eff", type=float, default=1.5, help="R: leave out attempts above this push ratio")
    ap.add_argument("--per-puzzle", type=int, default=2, help="R2: solved attempts kept a puzzle; C: questions a puzzle")
    ap.add_argument("--min-attempts", type=int, default=3, help="R2: attempts a puzzle needs for its solve rate to count")
    ap.add_argument("--max-solve-rate", type=float, default=0.8, help="R2: leave out puzzles solved more often than this")
    a = ap.parse_args()
    suites = a.suite or [str(HERE / "suites" / "pilot.jsonl"), str(HERE / "suites" / "pilot-s6.jsonl")]
    puzzles = {}
    for s in suites:
        for line in Path(s).read_text().splitlines():
            p = json.loads(line)
            puzzles[p["puzzle_id"]] = p
    rows = {"R": export_r, "R2": export_r2, "C": export_c}.get(a.variant, export_b)(a, puzzles)
    a.out.mkdir(parents=True, exist_ok=True)
    counts = collections.Counter()
    with (a.out / "sft-train.jsonl").open("w") as tr, (a.out / "sft-test.jsonl").open("w") as te:
        for ex in rows:
            (te if ex["meta"]["split"] == "test" else tr).write(json.dumps(ex) + "\n")
            counts[(ex["meta"]["split"], ex["meta"]["stage"], ex["meta"]["mode"])] += 1
    (a.out / "manifest.json").write_text(json.dumps({
        "export_version": EXPORT_VERSION, "variant": a.variant, "suites": suites, "args": {k: str(v) for k, v in vars(a).items()},
        "counts": {"/".join(k): v for k, v in sorted(counts.items())}}, indent=1) + "\n")
    for k, v in sorted(counts.items()):
        print(f"  {'/'.join(k)}: {v}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
