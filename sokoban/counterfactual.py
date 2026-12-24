#!/usr/bin/env python3
"""Dataset C: counterfactual questions about a Sokoban board (sokoban-spatial-reasoning-experiment.md §7).

    from counterfactual import make_examples
    rows = make_examples(train_puzzles, per_puzzle=2, seed=0)

Each row is one question and its answer, in the shape sokoban/export.py writes ({"messages", "tools",
"reasoning_effort", "meta"}): the system message is the rules, the user message a question and the board as
Game.observe() prints it, and the assistant's reasoning_content the worked check, with a one-line answer as content.

Four families (meta.qtype), each with its answers (meta.answer):

  trace    where the player and the boxes are after a legal move sequence            legal
  blocked  whether a sequence runs through, and if not which move stops it and why   wall, pushwall, pushbox, none
  stance   where to stand to push a box one way, and whether the push can be made    yes, stance-wall, stance-box,
                                                                                     target-wall, target-box
  corner   whether a box can still reach a goal after one push                       no, yes-goal, yes-line

Why it is written this way: the first grounded set (B) stated results the model had no way to work out, and the
adapter learned to state made-up ones (brief 13a). Here every tile named is read off the printed row first
("(4,2): row 2 x=4 is '$'"), every step of a walk and every push target is checked in the text, and the only claim
about the future is a local one: a box with walls on two adjacent sides, off a goal, can never move again. The solver
only chooses which cases to ask about; each stated reason is asserted against the engine before a row is returned,
and meta.truth holds the structured answer so a test can recompute it.

Left out on purpose: a stance that is free but can't be walked to (showing that takes a whole flood fill), deadlocks
that need more than one box or a search to see, and "which of two pushes is better".
"""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402
import solver as S  # noqa: E402
from engine import DIRS, OPPOSITE, fmt_list, fmt_pos, step  # noqa: E402

VERSION = "sokoban-counterfactual-1"
NAMES = {"N": "north", "S": "south", "E": "east", "W": "west"}
ORDER = "NESW"

# (qtype, answer): share of all examples. Each family gets a quarter.
CELLS = {
    ("trace", "legal"): 0.25,
    ("blocked", "wall"): 0.065, ("blocked", "pushwall"): 0.05, ("blocked", "pushbox"): 0.05,
    ("blocked", "none"): 0.085,
    ("stance", "yes"): 0.125, ("stance", "stance-wall"): 0.04, ("stance", "stance-box"): 0.025,
    ("stance", "target-wall"): 0.035, ("stance", "target-box"): 0.025,
    ("corner", "no"): 0.125, ("corner", "yes-goal"): 0.0625, ("corner", "yes-line"): 0.0625,
}


def rules() -> str:
    """The rules text of sokoban/run.py (loaded under its own name, as export.py does)."""
    if "sokoban_run" not in sys.modules:
        spec = importlib.util.spec_from_file_location("sokoban_run", HERE / "run.py")
        sys.modules["sokoban_run"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules["sokoban_run"])
    return sys.modules["sokoban_run"].RULES


# ---------------------------------------------------------------- reading the board

class Board:
    """The board as printed in the question. Tiles are read off its rows; a row is quoted the first time it is used."""

    def __init__(self, level: E.Level, state: E.State):
        self.level, self.start = level, state
        self.rows = E.grid(level, state)
        self.quoted: set[int] = set()

    def tile(self, p: E.Pos, boxes: frozenset) -> tuple[str, str]:
        """(what the text says about tile p, kind): kind is wall, box or free. `boxes` is where the boxes are now."""
        x, y = p
        lv = self.level
        if not (0 <= x < lv.width and 0 <= y < lv.height):
            return f"{fmt_pos(p)} is outside the board, so a wall", "wall"
        c = self.rows[y][x]
        pre = ""
        if y not in self.quoted:
            self.quoted.add(y)
            pre = f"Row {y} is `{self.rows[y]}`. "
        txt = f"{pre}{fmt_pos(p)}: row {y} x={x} is '{c}'"
        goal = p in lv.goals
        ground = "a goal" if goal else "floor"
        if c == "#":
            assert not lv.floor(p)
            return txt + ", a wall", "wall"
        assert lv.floor(p)
        if p in boxes:
            if c in "$*":
                return txt + (", a box on a goal" if goal else ", a box"), "box"
            return txt + f", {ground} on the board, but a box has been pushed onto it", "box"
        if c in "$*":
            return txt + f", {ground} now: the box that was there has been pushed away", "free"
        if c in "@+":
            return txt + f", {ground} (where I started)", "free"
        return txt + (", a goal with no box on it" if goal else ", floor"), "free"


def explain_move(b: Board, st: E.State, d: str, i: int | None = None) -> tuple[str, E.State, str, dict]:
    """One move, worked out: the text, the state after it, the engine's outcome, and for a blocked move why."""
    lv = b.level
    nxt = step(st.player, d)
    head = f"{i}. {d}" if i is not None else d
    t1, k1 = b.tile(nxt, st.boxes)
    new, out = E.apply(lv, st, d)
    if k1 == "wall":
        assert out == "blocked"
        return f"{head} from {fmt_pos(st.player)}. {t1}. Blocked.", st, out, {"kind": "wall", "at": nxt}
    if k1 == "free":
        assert out == "walk" and new.player == nxt
        return f"{head} from {fmt_pos(st.player)}. {t1}. I walk to {fmt_pos(nxt)}.", new, out, {}
    beyond = step(nxt, d)
    t2, k2 = b.tile(beyond, st.boxes)
    txt = f"{head} from {fmt_pos(st.player)}. {t1}. Pushing it {NAMES[d]} sends it to {fmt_pos(beyond)}. {t2}."
    if k2 != "free":
        assert out == "blocked"
        why = "a wall is there" if k2 == "wall" else "another box is there"
        return (txt + f" The box can't go there ({why}), so the move is blocked.", st, out,
                {"kind": "pushwall" if k2 == "wall" else "pushbox", "box": nxt, "at": beyond})
    assert out == "push" and beyond in new.boxes and new.player == nxt
    return (txt + f" Free, so the box moves {fmt_pos(nxt)} -> {fmt_pos(beyond)} and I'm at {fmt_pos(nxt)}. "
            f"Boxes now {fmt_list(new.boxes)}.", new, out, {})


def opener(rng: random.Random, st: E.State) -> str:
    return rng.choice([
        f"I'm at {fmt_pos(st.player)}. Boxes {fmt_list(st.boxes)}.",
        f"Start: player {fmt_pos(st.player)}, boxes {fmt_list(st.boxes)}.",
        f"Player at {fmt_pos(st.player)}, boxes at {fmt_list(st.boxes)}. Check each move against the board.",
    ])


def where(st: E.State) -> str:
    return f"Player: {fmt_pos(st.player)}. Boxes: {fmt_list(st.boxes)}."


# ---------------------------------------------------------------- choosing states and sequences

def path_states(p: dict) -> tuple[E.Level, list[E.State]]:
    """The states along the puzzle's reference solution, the solved one left out."""
    level, st = E.parse(p["board"])
    out = [st]
    for d in p["solution_actions"]:
        st, o = E.apply(level, st, d)
        assert o != "blocked"
        out.append(st)
    return level, out[:-1] or out[:1]


def legal(level: E.Level, st: E.State) -> list[tuple[str, str]]:
    return [(d, o) for d in ORDER for _, o in [E.apply(level, st, d)] if o != "blocked"]


def random_legal(rng: random.Random, level: E.Level, st: E.State, n: int) -> str:
    """Up to n legal moves: pushes preferred, and no stepping straight back unless nothing else is legal."""
    seq = ""
    for _ in range(n):
        opts = legal(level, st)
        if not opts:
            break
        fwd = [o for o in opts if not seq or o[0] != OPPOSITE[seq[-1]]] or opts
        pushes = [o for o in fwd if o[1] == "push"]
        d = rng.choice(pushes if pushes and rng.random() < 0.6 else fwd)[0]
        st, _ = E.apply(level, st, d)
        seq += d
    return seq


def legal_seq(rng: random.Random, level: E.Level, states: list[E.State], p: dict, lo: int, hi: int):
    """A start state on the solution path and a legal sequence from it: a stretch of the solution, or a random one."""
    i = rng.randrange(len(states))
    n = rng.randint(lo, hi)
    if rng.random() < 0.5:
        seq = p["solution_actions"][i:i + n]
    else:
        seq = random_legal(rng, level, states[i], n)
    return states[i], seq


def blocked_moves(level: E.Level, st: E.State) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"wall": [], "pushwall": [], "pushbox": []}
    for d in ORDER:
        nxt = step(st.player, d)
        if not level.floor(nxt):
            out["wall"].append(d)
        elif nxt in st.boxes:
            beyond = step(nxt, d)
            if not level.floor(beyond):
                out["pushwall"].append(d)
            elif beyond in st.boxes:
                out["pushbox"].append(d)
    return out


# ---------------------------------------------------------------- the four families

def q_trace(rng, level, states, p, answer):
    for _ in range(20):
        st0, seq = legal_seq(rng, level, states, p, 3, 10)
        if len(seq) >= 3:
            break
    else:
        return None
    b = Board(level, st0)
    lines, st = [opener(rng, st0)], st0
    for i, d in enumerate(seq, 1):
        t, st, out, _ = explain_move(b, st, d, i)
        assert out != "blocked"
        lines.append(t)
    lines.append(f"After all {len(seq)} moves: player {fmt_pos(st.player)}, boxes {fmt_list(st.boxes)}.")
    q = rng.choice([
        f"Where are the player and the boxes after the moves {seq}?",
        f"The moves {seq} are played from this position. Give the player's position and the boxes' positions afterwards.",
        f"Play {seq} from here. Where does the player end up, and where are the boxes?",
    ])
    truth = {"moves": seq, "player": list(st.player), "boxes": [list(x) for x in E._sorted(st.boxes)]}
    return st0, q, "\n".join(lines), where(st), truth


def q_blocked(rng, level, states, p, answer):
    for _ in range(40):
        st0, seq = legal_seq(rng, level, states, p, 0 if answer != "none" else 3, 5 if answer != "none" else 8)
        st = E.replay(level, st0, seq)[0]
        if answer == "none":
            if len(seq) >= 3:
                break
            continue
        opts = blocked_moves(level, st)[answer]
        if opts:
            seq += rng.choice(opts) + "".join(rng.choice(ORDER) for _ in range(rng.randint(0, 3)))
            break
    else:
        return None
    b = Board(level, st0)
    lines, st, stop, why = [opener(rng, st0)], st0, None, {}
    for i, d in enumerate(seq, 1):
        t, st, out, why = explain_move(b, st, d, i)
        lines.append(t)
        if out == "blocked":
            stop = i
            break
    assert (stop is None) == (answer == "none") and (stop is None or why["kind"] == answer)
    q = rng.choice([
        f"The moves {seq} are played in order, and play stops at the first blocked move. Is any move blocked? "
        "If so, which one and why, and where are the player and the boxes when play stops?",
        f"Would the whole sequence {seq} run from this position? If a move is blocked, say which one and why. "
        "Give the player's and the boxes' positions when play ends.",
        f"Check the moves {seq} one at a time. Which is the first blocked move, if any, and what is the position then?",
    ])
    truth = {"moves": seq, "blocked_index": stop, "blocked_kind": why.get("kind"),
             "player": list(st.player), "boxes": [list(x) for x in E._sorted(st.boxes)]}
    if stop is None:
        lines.append(f"All {len(seq)} moves ran. Player {fmt_pos(st.player)}, boxes {fmt_list(st.boxes)}.")
        return st0, q, "\n".join(lines), f"No move is blocked. {where(st)}", truth
    d = seq[stop - 1]
    reason = {"wall": f"{fmt_pos(why['at'])} is a wall",
              "pushwall": f"the box at {fmt_pos(why.get('box', (0, 0)))} can't be pushed to {fmt_pos(why['at'])}, a wall",
              "pushbox": f"the box at {fmt_pos(why.get('box', (0, 0)))} can't be pushed to {fmt_pos(why['at'])}, "
                         "where another box is"}[answer]
    rest = len(seq) - stop
    lines.append(f"Play stops at move {stop}" + ("; the move after it never runs" if rest == 1 else f"; the {rest} moves after it never run" if rest else "")
                 + f". Player {fmt_pos(st.player)}, boxes {fmt_list(st.boxes)}.")
    return st0, q, "\n".join(lines), f"Move {stop} ({d}) is blocked: {reason}. {where(st)}", truth


def stance_case(level: E.Level, st: E.State, box: E.Pos, d: str) -> tuple[str, str | None]:
    """(answer, walk): the first check that fails, in the order the text makes them. None for cases left out."""
    stance, target = step(box, OPPOSITE[d]), step(box, d)
    if not level.floor(stance):
        return "stance-wall", None
    if stance in st.boxes:
        return "stance-box", None
    if not level.floor(target):
        return "target-wall", None
    if target in st.boxes:
        return "target-box", None
    w = S.walk(level, st.player, st.boxes, stance)
    return ("yes", w) if w is not None and len(w) <= 8 else ("skip", None)


def q_stance(rng, level, states, p, answer):
    cands = [(st, box, d, w) for st in states for box in E._sorted(st.boxes) for d in ORDER
             for a, w in [stance_case(level, st, box, d)] if a == answer]
    if not cands:
        return None
    st0, box, d, w = rng.choice(cands)
    stance, target = step(box, OPPOSITE[d]), step(box, d)
    b = Board(level, st0)
    lines = [opener(rng, st0),
             f"To push the box at {fmt_pos(box)} {NAMES[d]} I stand on its {NAMES[OPPOSITE[d]]} side, at {fmt_pos(stance)}, "
             f"and the box goes to {fmt_pos(target)}."]
    truth = {"box": list(box), "dir": d, "stance": list(stance), "target": list(target), "possible": answer == "yes",
             "walk": w}
    q = rng.choice([
        f"To push the box at {fmt_pos(box)} {NAMES[d]}, where must the player stand, and can that push be made from this position?",
        f"I want to push the box at {fmt_pos(box)} one tile {NAMES[d]}. Where do I have to stand? Is the push possible now?",
        f"Which tile does the player push from to move the box at {fmt_pos(box)} {NAMES[d]}? Can the player get there and make the push?",
    ])
    ts, ks = b.tile(stance, st0.boxes)
    if stance == st0.player:
        ts, ks = f"{fmt_pos(stance)} is where I am", "free"
    lines.append(f"The stance: {ts}.")
    head = f"Stand at {fmt_pos(stance)}. "
    if answer in ("stance-wall", "stance-box"):
        assert ks == ("wall" if answer == "stance-wall" else "box")
        what = "a wall" if ks == "wall" else "a box is on it"
        lines.append(f"I can't stand there ({what}), so the box can't be pushed {NAMES[d]} now.")
        return st0, q, "\n".join(lines), head + ("No: that tile is a wall." if ks == "wall" else
                                                    "No: a box is on that tile."), truth
    assert ks == "free"
    tt, kt = b.tile(target, st0.boxes)
    lines.append(f"The target: {tt}.")
    if answer in ("target-wall", "target-box"):
        assert kt == ("wall" if answer == "target-wall" else "box")
        lines.append("The box has nowhere to go, so the push is blocked whether or not I can reach the stance.")
        return st0, q, "\n".join(lines), head + (f"No: the box would go to {fmt_pos(target)}, " + (
            "a wall." if kt == "wall" else "where another box is.")), truth
    assert kt == "free"
    st = st0
    if w:
        lines.append(f"Both are free. Getting to {fmt_pos(stance)} from {fmt_pos(st0.player)} without moving a box, "
                     f"trying {','.join(w)}:")
        for i, m in enumerate(w, 1):
            t, st, out, _ = explain_move(b, st, m, i)
            assert out == "walk"
            lines.append(t)
        assert st.player == stance and st.boxes == st0.boxes
        lines.append(f"That reaches {fmt_pos(stance)} with every step on free floor.")
    else:
        lines.append("Both are free, and I'm already standing there.")
    new, out = E.apply(level, st, d)
    assert out == "push" and target in new.boxes
    lines.append(f"Then {d} pushes the box {fmt_pos(box)} -> {fmt_pos(target)}.")
    how = f"walk {w}, then {d} pushes" if w else f"I'm already there, and {d} pushes"
    return st0, q, "\n".join(lines), head + f"Yes: {how} the box to {fmt_pos(target)}.", truth


def corner_case(level: E.Level, st: E.State, box: E.Pos, d: str):
    """For a push that can be made now: ('no', the two walled sides), ('yes-goal', None), ('yes-line', pushes to
    the goal straight ahead), or None when there is no local reason to give."""
    if stance_case(level, st, box, d)[0] != "yes":
        return None
    t = step(box, d)
    if t in level.goals:
        return "yes-goal", None
    walls = [e for e in ORDER if not level.floor(step(t, e))]
    for a, c in (("N", "E"), ("E", "S"), ("S", "W"), ("W", "N")):
        if a in walls and c in walls:
            assert t not in S.push_distances(level)           # the solver agrees it is a dead square
            for e in ORDER:                                   # and no push of it is possible, whatever else moves
                assert not level.floor(step(t, e)) or not level.floor(step(t, OPPOSITE[e]))
            return "no", (a, c)
    boxes = (st.boxes - {box}) | {t}
    q, n = t, 0
    while True:
        q, n = step(q, d), n + 1
        if not level.floor(q) or q in boxes or n > 6:
            return None
        if q in level.goals:
            return "yes-line", n


def q_corner(rng, level, states, p, answer):
    cands = [(st, box, d, c[1]) for st in states for box in E._sorted(st.boxes) for d in ORDER
             for c in [corner_case(level, st, box, d)] if c and c[0] == answer]
    if not cands:
        return None
    st0, box, d, extra = rng.choice(cands)
    t = step(box, d)
    b = Board(level, st0)
    q = rng.choice([
        f"After pushing the box at {fmt_pos(box)} one tile {NAMES[d]}, can that box still reach a goal?",
        f"Suppose the box at {fmt_pos(box)} is pushed {NAMES[d]} once. Could it still be brought to a goal afterwards?",
        f"If I push the box at {fmt_pos(box)} {NAMES[d]} by one tile, is that box still able to get to a goal?",
    ])
    tt, kt = b.tile(t, st0.boxes)
    assert kt == "free"
    lines = [f"Boxes {fmt_list(st0.boxes)}, goals {fmt_list(level.goals)}.",
             f"Pushed {NAMES[d]}, the box goes from {fmt_pos(box)} to {fmt_pos(t)}. {tt}."]
    truth = {"box": list(box), "dir": d, "lands": list(t), "can_reach": answer != "no"}
    if answer == "yes-goal":
        lines.append(f"{fmt_pos(t)} is in the goal list, so the box is on a goal as soon as it is pushed.")
        return st0, q, "\n".join(lines), f"Yes: {fmt_pos(t)} is a goal.", truth
    after = E.State(box, (st0.boxes - {box}) | {t})
    if answer == "yes-line":
        n = extra
        lines.append(f"{fmt_pos(t)} is not a goal. After the push I'm at {fmt_pos(box)}, right behind the box, so I can "
                     f"keep pushing {NAMES[d]} while the tiles ahead are free:")
        st, cur = after, t
        for _ in range(n):
            cur = step(cur, d)
            tx, k = b.tile(cur, after.boxes)
            assert k == "free"
            lines.append(tx + ".")
            st, out = E.apply(level, st, d)
            assert out == "push"
        assert cur in level.goals and cur in st.boxes
        times = f"1 more push {NAMES[d]} puts" if n == 1 else f"{n} more pushes {NAMES[d]} put"
        lines.append(f"{fmt_pos(cur)} is a goal, so {times} the box on it.")
        truth.update(more_pushes=n, goal=list(cur))
        return st0, q, "\n".join(lines), f"Yes: {times} it on the goal at {fmt_pos(cur)}.", truth
    a, c = extra
    lines.append(f"{fmt_pos(t)} is not in the goal list. The tiles around it:")
    for e in (a, c):
        tx, k = b.tile(step(t, e), after.boxes)
        assert k == "wall"
        lines.append(f"To the {NAMES[e]}: {tx}.")
    for e in (a, c):
        lines.append(f"With a wall to the {NAMES[e]} the box can't be pushed {NAMES[e]}, and I can't stand there to push "
                     f"it {NAMES[OPPOSITE[e]]}.")
    lines.append("All four directions are ruled out, so the box can never move again, and it isn't on a goal.")
    truth.update(walls=[a, c])
    return (st0, q, "\n".join(lines),
            f"No: at {fmt_pos(t)} the box has walls to the {NAMES[a]} and {NAMES[c]} and is not on a goal, "
            "so it can never be pushed again.", truth)


MAKERS = {"trace": q_trace, "blocked": q_blocked, "stance": q_stance, "corner": q_corner}


# ---------------------------------------------------------------- the export

def make_examples(puzzles: list[dict], per_puzzle: int = 2, seed: int = 0) -> list[dict]:
    """per_puzzle questions for each puzzle, the families and answers kept near the shares in CELLS. A puzzle that
    has no case for the cell most behind gets the next one. The same puzzles in the same order with the same seed
    give the same rows."""
    system = rules()
    counts = {c: 0 for c in CELLS}
    out = []
    for p in puzzles:
        level, states = path_states(p)
        used: set[str] = set()
        for slot in range(per_puzzle):
            order = sorted(CELLS, key=lambda c: (c[0] in used, counts[c] / CELLS[c], list(CELLS).index(c)))
            for qtype, answer in order:
                rng = random.Random(f"{seed}:{p['puzzle_id']}:{slot}:{qtype}:{answer}")
                made = MAKERS[qtype](rng, level, states, p, answer)
                if made:
                    break
            else:
                continue
            st0, q, think, content, truth = made
            counts[(qtype, answer)] += 1
            used.add(qtype)
            g = E.Game(level, st0)
            truth["board"] = E.to_text(level, st0)
            out.append({
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": q + "\n\n" + g.observe()},
                             {"role": "assistant", "reasoning_content": think, "content": content}],
                "tools": None, "reasoning_effort": "low",
                "meta": {"harness": "sokoban", "variant": "C", "mode": "question", "memory": None, "qtype": qtype,
                         "answer": answer, "stage": p["stage"], "task": p["puzzle_id"], "family": p["family_id"],
                         "split": None, "model": "engine", "passed": True, "version": VERSION, "truth": truth}})
    return out


if __name__ == "__main__":
    import collections
    import json
    ps = [json.loads(l) for f in ("pilot.jsonl", "pilot-s6.jsonl") for l in (HERE / "suites" / f).read_text().splitlines()]
    rows = make_examples([p for p in ps if p["split"] == "train"][: int(sys.argv[1]) if len(sys.argv) > 1 else 200])
    for k, v in sorted(collections.Counter((r["meta"]["qtype"], r["meta"]["answer"]) for r in rows).items()):
        print(f"{k[0]:8} {k[1]:12} {v}")
