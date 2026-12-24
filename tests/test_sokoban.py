"""Sokoban engine, solver and generator (sokoban-spatial-reasoning-experiment.md M0)."""

import random
import sys
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sokoban"))
import engine as E  # noqa: E402
import generate as G  # noqa: E402
import solver as S  # noqa: E402

DOC_BOARD = """\
#######
# .   #
# #   #
# $   #
# @   #
#######"""


# ---------------------------------------------------------------- engine

def test_parse_and_render_round_trip():
    lv, st = E.parse(DOC_BOARD)
    assert (lv.width, lv.height) == (7, 6)
    assert st.player == (2, 4) and st.boxes == {(2, 3)} and lv.goals == {(2, 1)}
    assert E.to_text(lv, st) == DOC_BOARD


def test_goal_overlays_survive_player_and_box():
    lv, st = E.parse("#####\n#+*$#\n#   #\n#####")
    assert E.to_text(lv, st).splitlines()[1] == "#+*$#"
    st2, out = E.apply(lv, st, "S")
    assert out == "walk" and E.to_text(lv, st2).splitlines()[1:3] == ["#.*$#", "#@  #"]


def test_walk_push_and_blocked_moves():
    lv, st = E.parse(DOC_BOARD)
    s, out = E.apply(lv, st, "S")                      # into the wall
    assert out == "blocked" and s == st
    s, out = E.apply(lv, st, "N")                      # box into the wall at (2,2)
    assert out == "blocked" and s == st
    s, out = E.apply(lv, st, "W")
    assert out == "walk" and s.player == (1, 4)
    s, _ = E.apply(lv, s, "N")
    s, out = E.apply(lv, s, "E")                       # push east from (1,3)
    assert out == "push" and s.player == (2, 3) and s.boxes == {(3, 3)}


def test_box_cannot_push_box():
    lv, st = E.parse("#######\n#@$$..#\n#######")
    assert E.apply(lv, st, "E") == (st, "blocked")


def test_doc_solution_solves_with_counted_moves_and_pushes():
    lv, st = E.parse(DOC_BOARD)
    final, moves, pushes = E.replay(lv, st, "WNESENNENW")
    assert final.solved(lv) and (moves, pushes) == (10, 4)


def test_observation_has_grid_coordinates_and_counters():
    g = E.Game.from_text(DOC_BOARD)
    obs = g.observe()
    assert obs.splitlines()[0].strip() == "0123456"
    assert "4  # @   #" in obs
    assert "Player: (2,4)" in obs and "Boxes: [(2,3)]" in obs and "Goals: [(2,1)]" in obs
    assert "Solved: no" in obs


def test_wide_board_gets_a_tens_row():
    lv, st = E.parse("#" * 12 + "\n#@$.       #\n" + "#" * 12)
    head = E.render(lv, st).splitlines()
    assert head[0].strip() == "11" and head[1].strip() == "012345678901"


def test_move_batch_stops_at_first_blocked_and_reports_the_rest():
    g = E.Game.from_text(DOC_BOARD)
    r = g.move("WSNE")                                  # W ok, S blocked
    assert r == {"ok": False, "executed": "W", "remaining": "SNE", "failed": "S",
                 "error": "S from (1,4) is blocked"}
    assert g.status() == {"moves": 1, "pushes": 0, "invalid": 1, "solved": False}


def test_move_refuses_bad_letters_and_long_batches_whole():
    g = E.Game.from_text(DOC_BOARD)
    assert not g.move("WUR")["ok"] and g.moves == 0 and g.invalid == 1
    assert not g.move("W" * 9, max_batch=8)["ok"] and g.moves == 0 and g.invalid == 2
    assert g.move("w, n")["executed"] == "WN"


def test_move_stops_when_solved():
    g = E.Game.from_text(DOC_BOARD)
    for chunk in ("WNESENNE", "NWSS"):
        r = g.move(chunk)
    assert g.solved and r["executed"] == "NW" and r["remaining"] == "SS" and r["ok"]


# ---------------------------------------------------------------- solver

def test_solver_finds_the_doc_solution_and_it_is_push_and_move_optimal():
    lv, st = E.parse(DOC_BOARD)
    r = S.solve(lv, st)
    assert (r.status, r.n_pushes, r.optimal) == ("solved", 4, "pushes")
    m = S.solve_moves(lv, st)
    assert (m.status, m.n_moves, m.n_pushes) == ("solved", 10, 4)


def test_doc_counterfactual_is_proven_unsolvable():
    lv, st = E.parse(DOC_BOARD)
    s = E.State((3, 3), st.boxes)
    s, out = E.apply(lv, s, "W")                       # box to (1,3), against the west wall
    assert out == "push" and s.boxes == {(1, 3)}
    assert S.solve(lv, s).status == "proven_unsolvable"
    assert S.solvable(lv, s) is False


def test_corner_is_a_dead_square_and_goal_corner_is_not():
    lv, _ = E.parse(DOC_BOARD)
    d = S.push_distances(lv)
    assert (1, 1) not in d and (5, 4) not in d and d[(2, 1)] == 0


def test_frozen_square_of_boxes_off_goals():
    lv, st = E.parse("######\n#@   #\n# $$ #\n# $$ #\n#....#\n######")
    assert S.dead(lv, st.boxes)


def test_budget_exhaustion_is_unknown_not_unsolvable():
    lv, st = E.parse(DOC_BOARD)
    assert S.solve(lv, st, max_states=1).status == "unknown"       # needs 4 pushes, budget of 1 state
    assert S.solvable(lv, st, max_states=1) is None
    assert S.solve(lv, st).status == "solved"


def _bfs_min_pushes(lv, st, cap=200_000):
    """Plain BFS over (boxes, player region) with no pruning: the ground truth for minimum pushes."""
    def key(s):
        return s.boxes, min(S.reachable(lv, s.player, s.boxes))
    seen, q = {key(st)}, deque([(st, 0)])
    while q:
        s, n = q.popleft()
        if s.solved(lv):
            return n
        reach = S.reachable(lv, s.player, s.boxes)
        for b in s.boxes:
            for d in E.DIRS:
                stance, to = E.step(b, E.OPPOSITE[d]), E.step(b, d)
                if stance in reach and lv.floor(to) and to not in s.boxes:
                    ns = E.State(b, (s.boxes - {b}) | {to})
                    k = key(ns)
                    if k not in seen:
                        seen.add(k); q.append((ns, n + 1))
        assert len(seen) < cap
    return None


@pytest.mark.parametrize("seed", range(12))
def test_solver_push_count_matches_unpruned_bfs(seed):
    rng = random.Random(seed)
    walls = None
    while walls is None:
        walls = G.make_layout(rng, 7, 6, 0.12)
    floor = [(x, y) for x in range(7) for y in range(6) if (x, y) not in walls]
    lv = E.Level(7, 6, walls, frozenset(rng.sample(floor, 2)))
    st, _ = G.reverse_play(rng, lv, 30)
    r = S.solve(lv, st)
    assert r.status == "solved"
    assert r.n_pushes == _bfs_min_pushes(lv, st)
    assert E.replay(lv, st, r.moves)[0].solved(lv)


# ---------------------------------------------------------------- generator

def test_reverse_play_trace_is_a_forward_solution():
    rng = random.Random(3)
    lv, _ = E.parse(DOC_BOARD)
    for _ in range(20):
        st, fwd = G.reverse_play(rng, lv, 25)
        assert E.replay(lv, st, fwd)[0].solved(lv)


def test_generation_is_reproducible_verified_and_staged():
    a = G.generate("S2", 3, seed=7)
    b = G.generate("S2", 3, seed=7)
    assert [r["puzzle_id"] for r in a] == [r["puzzle_id"] for r in b] and len(a) == 3
    for r in a:
        lv, st = E.parse(r["board"])
        assert E.replay(lv, st, r["solution_actions"])[0].solved(lv)
        assert E.replay(lv, st, r["reverse_trace_solution"])[0].solved(lv)
        assert 3 <= r["solution_pushes"] <= 8 and r["measures"]["detour"] > 0
        assert r["split"] == G.split_of(r["family_id"])


def test_canonical_form_ignores_rotation_and_reflection():
    lv, st = E.parse(DOC_BOARD)
    flipped = "\n".join(row[::-1] for row in DOC_BOARD.splitlines())
    lv2, st2 = E.parse(flipped)
    assert G.canonical(lv, st) == G.canonical(lv2, st2)
    assert G.canonical(lv, None) == G.canonical(lv2, None)


# ---------------------------------------------------------------- harness

import export as X  # noqa: E402

R = X.R          # sokoban/run.py, loaded as "sokoban_run" (spatial/run.py is "run")


class Scripted:
    """A fake model that replies with the given tool calls (or text), one per turn."""
    effort = None

    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, tools=None):
        self.seen.append([dict(m) for m in messages])
        r = self.replies.pop(0)
        msg = {"content": r} if isinstance(r, str) else {
            "content": "", "reasoning_content": "thinking", "tool_calls": [
                {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                for i, (n, a) in enumerate(r)]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}


import json  # noqa: E402

PUZZLE = {"board": DOC_BOARD, "solution_moves": 10, "solution_pushes": 4}


def test_agent_solves_with_batched_moves_and_keeps_thinking():
    m = Scripted([[("move", {"moves": "WNESENNE"})], [("observe", {}), ("move", {"moves": "NW"})]])
    meta, log = {}, []
    g = R.run_agent(m, PUZZLE, "keep", 8, 40, log, meta, {})
    assert g.solved and meta["end"] == "solved" and meta["turns"] == 2 and g.moves == 10
    assert m.seen[1][2]["reasoning_content"] == "thinking"          # keep: thinking goes back with the turn
    assert "Player: (4,2)" in m.seen[1][3]["content"]


def test_agent_stops_after_two_replies_without_tools_and_scores_dead_end():
    m = Scripted([[("move", {"moves": "ENW"})], "I think I'm done.", "Really done."])
    meta = {}
    g = R.run_agent(m, PUZZLE, "none", 8, 40, [], meta, {})
    assert meta["end"] == "stopped" and meta["nudges"] == 1 and not g.solved
    assert g.state.boxes == {(1, 3)} and R.end_state(g) == "dead"
    assert "reasoning_content" not in m.seen[1][2]                   # memory none drops the thinking


def test_agent_move_budget_caps_moves():
    m = Scripted([[("move", {"moves": "EWEWEWEW"})]] * 10)
    meta = {}
    g = R.run_agent(m, {"board": DOC_BOARD, "solution_moves": 0, "solution_pushes": 4}, "keep", 8, 40, [], meta, {})
    assert g.moves == 20 and meta["end"] == "move_budget"


def test_oneshot_answer_parsing():
    assert R.parse_moves("plan...\nMoves: W N E S, E N N E N W") == "WNESENNENW"
    assert R.parse_moves("**Moves:** WNE\n") == "WNE"
    assert R.parse_moves("`Moves: N S`") == "NS"
    assert R.parse_moves("no answer") is None
    g = R.run_oneshot(Scripted(["Moves: WNESENNENW"]), PUZZLE, [], {}, {})
    assert g.solved


# ---------------------------------------------------------------- export

def test_b_examples_are_grounded_and_replay():
    p = {"board": DOC_BOARD, "solution_actions": "WNESENNENW", "solution_moves": 10, "solution_pushes": 4}
    one = X.b_oneshot(p)
    think = one["messages"][-1]["reasoning_content"]
    assert "Push the box at (2,3) east to (3,3): I need to stand at (1,3)" in think
    assert "From (2,4) the path there is W,N." in think
    assert "Push the box at (3,3) north to (3,1)" in think and "every box is on a goal" in think
    assert R.parse_moves(one["messages"][-1]["content"]) == "WNESENNENW"
    ag = X.b_agent(p)
    calls = [json.loads(m["tool_calls"][0]["function"]["arguments"])["moves"] for m in ag["messages"]
             if m.get("tool_calls")]
    assert "".join(calls) == "WNESENNENW" and all(len(c) <= 8 for c in calls)
    assert ag["messages"][-1]["role"] == "assistant" and "Solved: yes" in ag["messages"][-2]["content"]


def test_pilot_b_exports_replay_for_every_stage():
    suite = Path(__file__).resolve().parent.parent / "sokoban" / "suites" / "pilot.jsonl"
    seen = set()
    for line in suite.read_text().splitlines():
        p = json.loads(line)
        if p["stage"] not in seen:
            seen.add(p["stage"])
            X.b_oneshot(p); X.b_agent(p)          # both assert every claim against the engine
    assert seen == {"S1", "S2", "S3", "S4", "S5"}


def _rows_along(p: dict) -> set:
    """(y, row text) for every state the solution passes through."""
    level, st = E.parse(p["board"])
    seen = {(y, r) for y, r in enumerate(E.grid(level, st))}
    for d in p["solution_actions"]:
        st, _ = E.apply(level, st, d)
        seen |= {(y, r) for y, r in enumerate(E.grid(level, st))}
    return seen


def test_b2_shows_its_work_and_every_quoted_row_is_a_real_board_row():
    import collections, re
    p = {"board": DOC_BOARD, "solution_actions": "WNESENNENW", "solution_moves": 10, "solution_pushes": 4}
    one = X.b_oneshot(p, "B2")
    think = one["messages"][-1]["reasoning_content"]
    assert "Box (2,3) goes east one tile to (3,3). To push east I stand on its west side, (1,3)." in think
    assert "W to (1,4): " in think and "N to (1,3): row 3 is `" in think
    assert "Push E: box (2,3) to (3,3): " in think and "every box is on a goal" in think
    assert think.splitlines()[-1].replace("All groups in order: ", "").replace(" ", "") == "WNESENNENW"
    assert R.parse_moves(one["messages"][-1]["content"]) == "WNESENNENW"
    suite = Path(__file__).resolve().parent.parent / "sokoban" / "suites" / "pilot.jsonl"
    done = collections.Counter()
    for line in suite.read_text().splitlines():
        p = json.loads(line)
        if done[p["stage"]] >= 5:
            continue
        done[p["stage"]] += 1
        rows = _rows_along(p)
        ag = X.b_agent(p, variant="B2")
        calls = [json.loads(m["tool_calls"][0]["function"]["arguments"])["moves"] for m in ag["messages"]
                 if m.get("tool_calls")]
        assert "".join(calls) == p["solution_actions"]
        for ex in (X.b_oneshot(p, "B2"), ag):
            text = "\n".join(m.get("reasoning_content") or "" for m in ex["messages"])
            quoted = re.findall(r"row (\d+) is `([^`]*)`", text)
            assert quoted and all((int(y), r) in rows for y, r in quoted)
    assert set(done) == {"S1", "S2", "S3", "S4", "S5"}
