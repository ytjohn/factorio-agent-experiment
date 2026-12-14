"""Reference solver (sokoban-spatial-reasoning-experiment.md §6.2). Evaluator- and generator-side only: never shown
to the model.

solve() finds a minimum-push solution with A* over (boxes, player's reachable region). solve_moves() finds a
minimum-move solution by BFS over (player, boxes), for small boards. Both prune only with sound rules:

- dead squares: a box on a tile from which no goal can be reached by pushes (ignoring other boxes) can never
  reach a goal;
- 2x2 freeze: four tiles in a square that are all walls or boxes, with a box not on a goal among them, can never
  move again.

So an exhausted search is a proof that the state can't be solved ("proven_unsolvable"); running out of budget is
"unknown", never a negative label. Every solution returned has been replayed through the engine.
"""

from __future__ import annotations

import heapq
import itertools
from collections import deque
from dataclasses import dataclass
from functools import lru_cache

from engine import DIRS, Level, Pos, State, apply, replay, step

SOLVER_VERSION = "sokoban-solver-1"
INF = 10**9
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}


@dataclass
class Result:
    status: str                    # solved | proven_unsolvable | unknown
    moves: str | None = None       # primitive N/S/E/W solution, replay-verified
    n_moves: int | None = None
    n_pushes: int | None = None
    optimal: str | None = None     # the objective proved optimal: "pushes" or "moves"
    expanded: int = 0


@lru_cache(maxsize=256)
def push_distances(level: Level) -> dict[Pos, int]:
    """Fewest pushes from each tile to its nearest goal, ignoring other boxes (INF = dead square). A box at q can have
    come from q-d by a push in direction d when q-d is floor and the player could stand at q-2d."""
    dist = {g: 0 for g in level.goals}
    queue = deque(level.goals)
    while queue:
        q = queue.popleft()
        for d in DIRS:
            prev = step(q, OPP[d])
            stance = step(prev, OPP[d])
            if level.floor(prev) and level.floor(stance) and prev not in dist:
                dist[prev] = dist[q] + 1
                queue.append(prev)
    return dist



def frozen_square(level: Level, boxes: frozenset[Pos], b: Pos) -> bool:
    """A 2x2 square containing b made only of walls and boxes, with a box off its goal among them."""
    for ox, oy in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
        cells = [(b[0] + ox + i, b[1] + oy + j) for i in (0, 1) for j in (0, 1)]
        if all(not level.floor(c) or c in boxes for c in cells):
            if any(c in boxes and c not in level.goals for c in cells):
                return True
    return False


def dead(level: Level, boxes: frozenset[Pos]) -> bool:
    """A sound, quick deadlock check for a whole state (used by the evaluator and the generator, never the agent)."""
    dist = push_distances(level)
    return any(b not in dist for b in boxes) or any(frozen_square(level, boxes, b) for b in boxes)


def reachable(level: Level, player: Pos, boxes: frozenset[Pos]) -> dict[Pos, tuple[Pos, str] | None]:
    """Tiles the player can walk to without pushing, each with its BFS parent (for path reconstruction)."""
    seen: dict[Pos, tuple[Pos, str] | None] = {player: None}
    queue = deque([player])
    while queue:
        p = queue.popleft()
        for d in DIRS:
            n = step(p, d)
            if n not in seen and level.floor(n) and n not in boxes:
                seen[n] = (p, d)
                queue.append(n)
    return seen


def walk(level: Level, player: Pos, boxes: frozenset[Pos], target: Pos) -> str | None:
    seen = reachable(level, player, boxes)
    if target not in seen:
        return None
    out = []
    while seen[target] is not None:
        target, d = seen[target]
        out.append(d)
    return "".join(reversed(out))


def _h(dist: dict[Pos, int], boxes) -> int:
    return sum(dist.get(b, INF) for b in boxes)


def solve(level: Level, state: State, max_states: int = 200_000) -> Result:
    """Minimum-push solution. The heuristic (each box's own push distance to its nearest goal) never overestimates
    and changes by at most one per push, so the first solution found is push-optimal."""
    dist = push_distances(level)
    if state.solved(level):
        return Result("solved", "", 0, 0, "pushes")
    if dead(level, state.boxes):
        return Result("proven_unsolvable")
    reach0 = reachable(level, state.player, state.boxes)
    key0 = (state.boxes, min(reach0))
    parent = {key0: None}       # key -> (prev key, stance, direction)
    counter = itertools.count()
    heap = [(_h(dist, state.boxes), 0, next(counter), key0, state.player)]
    expanded = 0
    while heap:
        _, g, _, key, player = heapq.heappop(heap)
        boxes = key[0]
        expanded += 1
        if expanded > max_states:
            return Result("unknown", expanded=expanded)
        reach = reachable(level, player, boxes)
        for b in boxes:
            for d in DIRS:
                stance, to = step(b, OPP[d]), step(b, d)
                if stance not in reach or not level.floor(to) or to in boxes or to not in dist:
                    continue
                nb = (boxes - {b}) | {to}
                if frozen_square(level, nb, to):
                    continue
                nreach = reachable(level, b, nb)
                nkey = (nb, min(nreach))
                if nkey in parent:
                    continue
                parent[nkey] = (key, stance, d)
                if nb == level.goals:
                    return _finish(level, state, parent, nkey, expanded)
                heapq.heappush(heap, (g + 1 + _h(dist, nb), g + 1, next(counter), nkey, b))
    return Result("proven_unsolvable", expanded=expanded)


def _finish(level: Level, start: State, parent: dict, key, expanded: int) -> Result:
    pushes = []
    while parent[key] is not None:
        key, stance, d = parent[key]
        pushes.append((stance, d))
    pushes.reverse()
    st, moves = start, []
    for stance, d in pushes:
        path = walk(level, st.player, st.boxes, stance)
        assert path is not None, "solver reconstruction: stance unreachable"
        st, _, _ = replay(level, st, path + d)
        moves.append(path + d)
    seq = "".join(moves)
    final, n, p = replay(level, start, seq)
    assert final.solved(level)
    return Result("solved", seq, n, p, "pushes", expanded)


def solve_moves(level: Level, state: State, max_states: int = 500_000) -> Result:
    """Minimum-move solution by BFS over primitive moves (small boards only)."""
    dist = push_distances(level)
    if state.solved(level):
        return Result("solved", "", 0, 0, "moves")
    if dead(level, state.boxes):
        return Result("proven_unsolvable")
    parent = {state: None}
    queue = deque([state])
    expanded = 0
    while queue:
        st = queue.popleft()
        expanded += 1
        if expanded > max_states:
            return Result("unknown", expanded=expanded)
        for d in DIRS:
            nst, out = apply(level, st, d)
            if out == "blocked" or nst in parent:
                continue
            if out == "push":
                b = step(nst.player, d)
                if b not in dist or frozen_square(level, nst.boxes, b):
                    continue
            parent[nst] = (st, d)
            if nst.solved(level):
                seq = []
                k = nst
                while parent[k] is not None:
                    k, dd = parent[k]
                    seq.append(dd)
                s = "".join(reversed(seq))
                _, n, p = replay(level, state, s)
                return Result("solved", s, n, p, "moves", expanded)
            queue.append(nst)
    return Result("proven_unsolvable", expanded=expanded)


def solvable(level: Level, state: State, max_states: int = 200_000) -> bool | None:
    """True / False when proved, None when the budget ran out."""
    r = solve(level, state, max_states)
    return {"solved": True, "proven_unsolvable": False}.get(r.status)
