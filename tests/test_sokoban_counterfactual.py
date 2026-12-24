"""Dataset C (sokoban/counterfactual.py): every answer recomputed with the engine from meta.truth, every tile the
thinking reads checked against the board, and the families and answers in balance."""

import collections
import json
import re
import sys
from pathlib import Path

import pytest

SOK = Path(__file__).resolve().parent.parent / "sokoban"
sys.path.insert(0, str(SOK))
import counterfactual as C  # noqa: E402
import engine as E  # noqa: E402
import solver as S  # noqa: E402

NAMES = {"N": "north", "S": "south", "E": "east", "W": "west"}
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}


def train_puzzles(n_per_stage: int) -> list[dict]:
    """A spread over the stages, not the first n of one."""
    by = collections.defaultdict(list)
    for f in ("pilot.jsonl", "pilot-s6.jsonl"):
        for line in (SOK / "suites" / f).read_text().splitlines():
            p = json.loads(line)
            if p["split"] == "train":
                by[p["stage"]].append(p)
    return [p for st in sorted(by) for p in by[st][:n_per_stage]]


@pytest.fixture(scope="module")
def rows():
    return C.make_examples(train_puzzles(34), per_puzzle=2, seed=0)     # 204 puzzles


def where(st) -> str:
    return f"Player: {E.fmt_pos(st.player)}. Boxes: {E.fmt_list(st.boxes)}."


def play(level, st, moves):
    """The engine's own run of a sequence: (state where play stops, 1-based index of the blocked move or None)."""
    for i, d in enumerate(moves, 1):
        new, out = E.apply(level, st, d)
        if out == "blocked":
            return st, i
        st = new
    return st, None


def expected(meta: dict) -> str:
    """The answer line, worked out here from the board and the question's parameters alone."""
    t = meta["truth"]
    level, st = E.parse(t["board"])
    q = meta["qtype"]
    if q == "trace":
        end, stop = play(level, st, t["moves"])
        assert stop is None
        return where(end)
    if q == "blocked":
        end, stop = play(level, st, t["moves"])
        if stop is None:
            return f"No move is blocked. {where(end)}"
        d = t["moves"][stop - 1]
        nxt = E.step(end.player, d)
        if not level.floor(nxt):
            why = f"{E.fmt_pos(nxt)} is a wall"
        else:
            assert nxt in end.boxes
            beyond = E.step(nxt, d)
            tail = "a wall" if not level.floor(beyond) else "where another box is"
            assert not level.floor(beyond) or beyond in end.boxes
            why = f"the box at {E.fmt_pos(nxt)} can't be pushed to {E.fmt_pos(beyond)}, {tail}"
        return f"Move {stop} ({d}) is blocked: {why}. {where(end)}"
    box, d = tuple(t["box"]), t["dir"]
    assert box in st.boxes
    stance, target = E.step(box, OPP[d]), E.step(box, d)
    if q == "stance":
        head = f"Stand at {E.fmt_pos(stance)}. "
        if not level.floor(stance):
            return head + "No: that tile is a wall."
        if stance in st.boxes:
            return head + "No: a box is on that tile."
        if not level.floor(target):
            return head + f"No: the box would go to {E.fmt_pos(target)}, a wall."
        if target in st.boxes:
            return head + f"No: the box would go to {E.fmt_pos(target)}, where another box is."
        w = t["walk"]                                   # any walk will do; check this one rather than compare paths
        end, stop = play(level, st, w)
        assert stop is None and end.player == stance and end.boxes == st.boxes
        end2, stop = play(level, end, d)
        assert stop is None and target in end2.boxes
        how = f"walk {w}, then {d} pushes" if w else f"I'm already there, and {d} pushes"
        return head + f"Yes: {how} the box to {E.fmt_pos(target)}."
    assert q == "corner"
    # the push in the question can be made: both tiles free and the stance within reach
    assert level.floor(stance) and stance not in st.boxes and level.floor(target) and target not in st.boxes
    assert stance in S.reachable(level, st.player, st.boxes)
    if target in level.goals:
        return f"Yes: {E.fmt_pos(target)} is a goal."
    walls = [e for e in "NESW" if not level.floor(E.step(target, e))]
    pair = next(((a, c) for a, c in (("N", "E"), ("E", "S"), ("S", "W"), ("W", "N")) if a in walls and c in walls), None)
    if pair:
        # proof by search, not by the corner rule: with every other box gone, the box alone can't be brought to a goal
        for g in level.goals:
            lone = E.Level(level.width, level.height, level.walls, frozenset({g}))
            assert S.solve(lone, E.State(box, frozenset({target}))).status == "proven_unsolvable"
        return (f"No: at {E.fmt_pos(target)} the box has walls to the {NAMES[pair[0]]} and {NAMES[pair[1]]} and is "
                "not on a goal, so it can never be pushed again.")
    after = E.State(box, (st.boxes - {box}) | {target})
    n = t["more_pushes"]
    end, stop = play(level, after, d * n)
    goal = tuple(t["goal"])
    assert stop is None and goal in level.goals and goal in end.boxes and goal not in after.boxes
    how = f"1 more push {NAMES[d]} puts" if n == 1 else f"{n} more pushes {NAMES[d]} put"
    return f"Yes: {how} it on the goal at {E.fmt_pos(goal)}."


def test_every_answer_is_what_the_engine_says(rows):
    assert len(rows) > 350
    for r in rows:
        assert r["messages"][2]["content"] == expected(r["meta"]), r["meta"]


def test_truth_fields_match_a_replay(rows):
    for r in rows:
        t = r["meta"]["truth"]
        if "moves" not in t:
            continue
        level, st = E.parse(t["board"])
        end, stop = play(level, st, t["moves"])
        assert list(end.player) == t["player"] and sorted(map(list, end.boxes)) == sorted(t["boxes"])
        assert stop == t.get("blocked_index")


def test_every_tile_read_in_the_thinking_is_on_the_board(rows):
    """Each "Row y is `...`" is that row of the question's board, and each "(x,y): row y x=x is 'c'" is its character."""
    n = 0
    for r in rows:
        level, st = E.parse(r["meta"]["truth"]["board"])
        grid = E.grid(level, st)
        think = r["messages"][2]["reasoning_content"]
        assert think.strip()
        for y, row in re.findall(r"Row (\d+) is `([^`]*)`", think):
            assert grid[int(y)] == row
        for x, y, y2, x2, c in re.findall(r"\((\d+),(\d+)\): row (\d+) x=(\d+) is '(.)'", think):
            assert (x, y) == (x2, y2) and grid[int(y)][int(x)] == c
            n += 1
        # nothing in the thinking names a tile's contents without reading it
        assert "is '" in think or "outside the board" in think or "is where I am" in think
    assert n > 1500


def test_the_question_shows_the_board_it_is_about(rows):
    for r in rows:
        level, st = E.parse(r["meta"]["truth"]["board"])
        user = r["messages"][1]["content"]
        assert E.Game(level, st).observe() in user
        assert r["messages"][0]["content"] == C.rules() and r["tools"] is None
        assert set(r["messages"][2]) == {"role", "reasoning_content", "content"}


def test_same_seed_same_rows_and_another_seed_differs():
    ps = train_puzzles(5)
    a, b = C.make_examples(ps, 2, seed=3), C.make_examples(ps, 2, seed=3)
    assert json.dumps(a) == json.dumps(b)
    assert json.dumps(a) != json.dumps(C.make_examples(ps, 2, seed=4))


def test_families_and_answers_are_balanced(rows):
    fam = collections.Counter(r["meta"]["qtype"] for r in rows)
    assert set(fam) == {"trace", "blocked", "stance", "corner"}
    for f, n in fam.items():
        assert 0.15 * len(rows) <= n <= 0.35 * len(rows), fam
    ans = collections.Counter((r["meta"]["qtype"], r["meta"]["answer"]) for r in rows)
    assert set(ans) == set(C.CELLS), ans
    assert 0.5 <= ans["blocked", "none"] / (fam["blocked"] - ans["blocked", "none"]) * 2 <= 2.5   # about a third run through
    assert 0.3 <= ans["stance", "yes"] / fam["stance"] <= 0.7
    assert 0.3 <= ans["corner", "no"] / fam["corner"] <= 0.7
    # no puzzle gets the same family twice
    per = collections.Counter((r["meta"]["task"], r["meta"]["qtype"]) for r in rows)
    assert max(per.values()) == 1


def test_wording_varies(rows):
    for f in ("trace", "blocked", "stance", "corner"):
        shapes = {re.sub(r"\(\d+,\d+\)|\b[NSEW]+\b|north|south|east|west", "_", r["messages"][1]["content"].split("\n")[0])
                  for r in rows if r["meta"]["qtype"] == f}
        assert len(shapes) >= 3, (f, shapes)
