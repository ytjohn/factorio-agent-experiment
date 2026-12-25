#!/usr/bin/env python3
"""Put Sokoban puzzles to a model and score them (sokoban-spatial-reasoning-experiment.md §4, §10).

    OTARI_BASE_URL=http://localhost:8090/v1 \\
      .venv/bin/python sokoban/run.py --model flo-qwen4-q8 --suite sokoban/suites/pilot-test.jsonl --mode agent \\
      --memory keep --effort low [--stages S1,S2] [--limit 10] [--repeat 1]

Modes. agent (primary): the model gets the board and the tools observe / move / status, and plays until it solves
the puzzle, stops calling tools, or runs out of its move or turn budget. oneshot: the model gets the board and
answers with a whole move sequence, which is played through the same engine.

On flo the model is flo's own llama-server (training/serve.sh switches between the base and an adapter), which
needs no key. Through otari, leave OTARI_BASE_URL unset and run under doppler for OTARI_FLEET_API_KEY.

The model never sees the solver, the solution, or whether a state is dead; the scorer checks deadlock afterwards.
Model clients are spatial/run.py's (otari, pi providers called directly; claude-* through the Anthropic SDK), and
memory has the same meanings as there ("keep" sends each turn's thinking back as reasoning_content).

Results: sokoban/results/<run>.jsonl, one row per attempt; transcripts in sokoban/results/<run>/. An attempt the
model host or harness broke is recorded with solved None (not counted); a context overflow is marked as such.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402
import solver as S  # noqa: E402

_spec = importlib.util.spec_from_file_location("spatial_run", ROOT / "spatial" / "run.py")
SR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SR)

RESULTS = HERE / "results"
PROMPT_VERSION = "sokoban-prompt-1"

RULES = """You are playing Sokoban on a grid.

- Coordinates are (x, y): (0, 0) is the top-left corner, x increases to the east (right), y increases to the south
  (down). The board is printed with x along the top and y down the left side.
- You move one tile at a time: N (y-1), S (y+1), E (x+1), W (x-1).
- Walking into a box pushes it one tile in the same direction, if the tile beyond it is floor with no box on it.
  You can't pull boxes, push two boxes at once, or push a box into a wall.
- Walls (#) block you and boxes. A move that is blocked does nothing (it still counts against you).
- The puzzle is solved when every box is on a goal.
- Some legal pushes make the puzzle impossible to finish, and you won't be told when that happens. Think ahead."""

AGENT_TAIL = """
Tools:
- move(moves): a string of up to {batch} directions, e.g. "WNE". They run in order and stop at the first blocked move
  (or when solved); you get back what ran and the new board.
- observe(): the current board again.
- status(): moves, pushes, blocked moves, solved.

Budget: {max_moves} moves and {max_turns} tool calls. Keep calling tools until the puzzle is solved."""

ONESHOT_TAIL = """
Plan the whole solution, then give it on the last line of your answer as:
Moves: <directions, e.g. WNESENNENW>
The moves are played in order from the start position; play stops at the first blocked move."""

# The same request with the moves written apart. In 62% of the base's failed one-shot attempts the thinking holds a
# move list that solves the puzzle and the joined answer line differs from it (brief, 13a): this arm tests whether
# the loss is in writing the letters run together. Rows carry prompt "sokoban-prompt-1-spaced".
ONESHOT_TAIL_SPACED = """
Plan the whole solution, then give it on the last line of your answer as:
Moves: <directions separated by spaces, e.g. W N E S E N N E N W>
The moves are played in order from the start position; play stops at the first blocked move."""

TOOLS = [
    {"type": "function", "function": {
        "name": "move", "description": "Make up to the allowed number of moves, in order, e.g. \"WNE\".",
        "parameters": {"type": "object", "properties": {"moves": {"type": "string",
                       "description": "Directions N, S, E, W, in order"}}, "required": ["moves"]}}},
    {"type": "function", "function": {
        "name": "observe", "description": "Show the current board.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "status", "description": "Moves, pushes, blocked moves, and whether it is solved.",
        "parameters": {"type": "object", "properties": {}}}},
]


def budgets(p: dict, max_turns: int) -> tuple[int, int]:
    """Primitive-move budget: three times the reference solution's moves plus 20. Tool-call budget: max_turns."""
    return 3 * p["solution_moves"] + 20, max_turns


def parse_moves(text: str) -> str | None:
    """The last 'Moves: ...' line (letters N/S/E/W, spaces and commas allowed)."""
    found = re.findall(r"^\W*moves\W*:[\s*_`]*([NSEWnsew ,]+?)[\s*_`]*$", text or "", re.M | re.I)
    return re.sub(r"[ ,]", "", found[-1]).upper() if found else None


def end_state(g: E.Game) -> str:
    """solved, or for an unsolved board: dead (proven), alive (provably still solvable), or unknown."""
    if g.solved:
        return "solved"
    v = S.solvable(g.level, g.state, 100_000)
    return {False: "dead", True: "alive", None: "unknown"}[v]


def run_agent(model, p: dict, memory: str, batch: int, max_turns: int, log: list, meta: dict, head: dict) -> E.Game:
    g = E.Game.from_text(p["board"])
    max_moves, max_turns = budgets(p, max_turns)
    system = RULES + AGENT_TAIL.format(batch=batch, max_moves=max_moves, max_turns=max_turns)
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": "Solve this puzzle.\n\n" + g.observe()}]
    head.update(messages=[dict(m) for m in messages], tools=TOOLS)
    meta.update(turns=0, tool_calls=0, nudges=0, end="turn_budget")
    while meta["turns"] < max_turns:
        meta["turns"] += 1
        resp = model.chat(messages, TOOLS)
        SR._usage(resp, meta)
        m = resp["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        thought = m.get("reasoning") or m.get("reasoning_content")
        content = m.get("content") or ""
        log.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                    "reasoning": thought, "finish_reason": resp["choices"][0].get("finish_reason")})
        messages.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                         **({"reasoning_content": thought} if memory == "keep" and thought else {})})
        if not calls:
            if meta["nudges"] >= 1:           # stopped twice in a row: the agent has given up
                meta["end"] = "stopped"
                break
            meta["nudges"] += 1
            messages.append({"role": "user", "content": "The puzzle isn't solved. Use the tools: move, observe, status."})
            log.append(messages[-1])
            continue
        meta["nudges"] = 0
        for c in calls:
            meta["tool_calls"] += 1
            name = (c.get("function") or {}).get("name")
            args = SR.tool_args(c)
            if name == "move":
                seq = (args or {}).get("moves")
                if not isinstance(seq, str):
                    g.invalid += 1
                    out = 'move takes {"moves": "<directions, e.g. WNE>"}'
                else:
                    seq = re.sub(r"[ ,]", "", seq)[: max_moves - g.moves]    # never past the move budget
                    r = g.move(seq, batch)
                    out = json.dumps(r) + "\n\n" + g.observe()
            elif name == "observe":
                out = g.observe()
            elif name == "status":
                out = json.dumps(g.status())
            else:
                out = f"unknown tool {name}"
            messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
            log.append(messages[-1])
            if g.solved or g.moves >= max_moves:
                break
        if g.solved:
            meta["end"] = "solved"
            break
        if g.moves >= max_moves:
            meta["end"] = "move_budget"
            break
    return g


def run_oneshot(model, p: dict, log: list, meta: dict, head: dict, answer: str = "joined") -> E.Game:
    g = E.Game.from_text(p["board"])
    messages = [{"role": "system", "content": RULES + (ONESHOT_TAIL_SPACED if answer == "spaced" else ONESHOT_TAIL)},
                {"role": "user", "content": "Solve this puzzle.\n\n" + g.observe()}]
    head.update(messages=[dict(m) for m in messages])
    meta.update(turns=1)
    resp = model.chat(messages)
    SR._usage(resp, meta)
    m = resp["choices"][0]["message"]
    log.append({"role": "assistant", "content": m.get("content"), "reasoning": m.get("reasoning") or
                m.get("reasoning_content"), "finish_reason": resp["choices"][0].get("finish_reason")})
    seq = parse_moves(m.get("content") or "")
    meta.update(parsed=seq is not None, end="answered" if seq else "unparsed")
    if seq:
        g.move(seq[: budgets(p, 1)[0]], max_batch=None)
    return g


def thinking_stats(log: list) -> dict:
    turns = [m for m in log if m.get("role") == "assistant"]
    lens = [len(m.get("reasoning") or "") for m in turns]
    return {"assistant_turns": len(turns), "turns_without_thinking": sum(1 for n in lens if n == 0),
            "thinking_chars_median": statistics.median(lens) if lens else None,
            "thinking_chars_total": sum(lens)}


def load_suite(path: Path, split: str | None, stages: list[str], limit: int | None) -> list[dict]:
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    if split:
        rows = [r for r in rows if r["split"] == split]
    if stages:
        rows = [r for r in rows if r["stage"] in stages]
    if limit:
        by: dict[str, list] = {}
        for r in rows:
            by.setdefault(r["stage"], []).append(r)
        rows = [r for st in sorted(by) for r in by[st][:limit]]
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True)
    ap.add_argument("--suite", required=True, type=Path)
    ap.add_argument("--split", default="", help="only puzzles of this split (train/dev/test)")
    ap.add_argument("--stages", default="")
    ap.add_argument("--limit", type=int, default=0, help="puzzles per stage")
    ap.add_argument("--mode", choices=["agent", "oneshot"], default="agent")
    ap.add_argument("--memory", choices=["none", "keep"], default="keep")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--batch", type=int, default=8, help="moves per move call")
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--tag", default="", help="appended to the run name")
    ap.add_argument("--answer", choices=["joined", "spaced"], default="joined",
                    help="oneshot: how the Moves line is asked for (spaced: letters apart, a separate prompt version)")
    a = ap.parse_args()
    if a.model.startswith("claude-"):
        sys.path.insert(0, str(ROOT / "spatial"))
        from claude_model import ClaudeModel
        model = ClaudeModel(a.model, a.effort or None, a.max_tokens)
    else:
        model = SR.Model(a.model, a.effort or None, a.max_tokens)
    puzzles = load_suite(a.suite, a.split or None, [s for s in a.stages.split(",") if s], a.limit or None)
    if not puzzles:
        sys.exit("no puzzles selected")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            cwd=ROOT).stdout.strip()
    run_id = (time.strftime("%Y%m%dT%H%M%S") + f"-{re.sub(r'[:/]', '_', a.model)}-{a.mode}"
              + (f"-mem-{a.memory}" if a.mode == "agent" else "") + (f"-{a.tag}" if a.tag else ""))
    (RESULTS / run_id).mkdir(parents=True)
    out = RESULTS / f"{run_id}.jsonl"
    solved = errors = 0
    for p in puzzles:
        for rep in range(a.repeat):
            log: list = []
            meta: dict = {}
            head: dict = {}
            t0 = time.time()
            err = None
            g = E.Game.from_text(p["board"])
            try:
                if a.mode == "agent":
                    g = run_agent(model, p, a.memory, a.batch, a.max_turns, log, meta, head)
                else:
                    g = run_oneshot(model, p, log, meta, head, a.answer)
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            ctx = bool(err and ("context" in err.lower() or "exceed" in err.lower()))
            st = end_state(g) if not err else None
            ok = None if err else g.solved
            row = {"run": run_id, "model": a.model, "mode": a.mode, "memory": a.memory if a.mode == "agent" else None,
                   "effort": model.effort or None, "batch": a.batch if a.mode == "agent" else None,
                   "puzzle_id": p["puzzle_id"], "family_id": p["family_id"], "stage": p["stage"], "split": p["split"],
                   "repeat": rep, "solved": ok, "end_state": st, **g.status(),
                   "opt_pushes": p["solution_pushes"], "ref_moves": p["solution_moves"],
                   "push_eff": round(g.pushes / p["solution_pushes"], 3) if g.solved and p["solution_pushes"] else None,
                   "move_eff": round(g.moves / p["solution_moves"], 3) if g.solved and p["solution_moves"] else None,
                   **meta, **thinking_stats(log), "secs": round(time.time() - t0, 1),
                   "prompt": PROMPT_VERSION + ("-spaced" if a.mode == "oneshot" and a.answer == "spaced" else ""),
                   "commit": commit,
                   **({"error": err, "context_overflow": ctx} if err else {})}
            with out.open("a") as f:
                f.write(json.dumps(row) + "\n")
            (RESULTS / run_id / f"{p['puzzle_id']}-{rep}.json").write_text(json.dumps(
                {"row": row, "head": head, "messages": log}, indent=1, default=str))
            solved += bool(ok)
            errors += err is not None
            print(f"{'ERROR' if err else 'SOLVED' if ok else 'fail'} {p['puzzle_id']}#{rep} {p['stage']}  "
                  f"{row['secs']}s  turns {meta.get('turns')}  moves {g.moves} pushes {g.pushes}/{p['solution_pushes']}"
                  f"  invalid {g.invalid}  end {meta.get('end')}/{st}"
                  + (f"  ERROR {err[:120]}" if err else ""), flush=True)
    total = len(puzzles) * a.repeat
    print(f"{solved}/{total - errors} solved" + (f", {errors} not counted (errors)" if errors else "")
          + f" -> {out.relative_to(ROOT)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
