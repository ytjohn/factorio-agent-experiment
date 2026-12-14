#!/usr/bin/env python3
"""Seeded puzzle generation, stage tagging and family splits (sokoban-spatial-reasoning-experiment.md §5, §6).

    python3 sokoban/generate.py --seed 42 --stages S1,S2,S3 --count 100 --out sokoban/suites/pilot.jsonl

Each layout (walls + goals) is a family. Puzzles come from reverse play: boxes start on the goals and the player
pulls them away (each pull is the exact inverse of a legal push) or walks. The reversed, inverted trace is a
forward solution, replayed through the engine before anything else; the reference solver then gives the
push-optimal solution and the measures the stages are chosen by. Random reverse play mostly makes easy puzzles, so
each stage draws many candidates and keeps only those whose measures fit it.

Splits are by family (hash of the layout): about 80% train, 10% dev, 10% test. A family never spans splits.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402
import solver as S  # noqa: E402
from engine import DIRS, OPPOSITE, Level, Pos, State, step  # noqa: E402

GENERATOR_VERSION = "sokoban-gen-1"
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class StageSpec:
    sizes: tuple[tuple[int, int], ...]   # outer (w, h) including the border wall
    boxes: tuple[int, ...]
    walls: tuple[float, float]           # interior wall density range
    pulls: tuple[int, int]               # reverse-play steps range
    pushes: tuple[int, int]              # accepted optimal push range


STAGES = {
    "S1": StageSpec(((5, 5), (6, 5), (7, 5), (6, 6), (7, 6)), (1,), (0.0, 0.0), (2, 8), (1, 3)),
    "S2": StageSpec(((6, 6), (7, 6), (7, 7), (8, 7)), (1,), (0.08, 0.2), (10, 40), (3, 8)),
    "S3": StageSpec(((7, 7), (8, 7), (8, 8)), (1, 2), (0.08, 0.2), (15, 60), (4, 12)),
    "S4": StageSpec(((7, 7), (8, 8), (9, 8)), (2, 3), (0.05, 0.15), (30, 100), (6, 20)),
    "S5": StageSpec(((8, 8), (9, 8), (9, 9), (10, 9)), (2, 3, 4), (0.08, 0.2), (60, 200), (10, 30)),
    "S6": StageSpec(((11, 10), (12, 10), (12, 11), (13, 11)), (3, 4, 5), (0.1, 0.22), (150, 500), (20, 60)),
}


# ---------------------------------------------------------------- layouts

def make_layout(rng: random.Random, w: int, h: int, density: float) -> frozenset[Pos] | None:
    """Border walls plus random interior walls; tiles outside the largest connected floor area become wall."""
    walls = {(x, y) for x in range(w) for y in range(h) if x in (0, w - 1) or y in (0, h - 1)}
    inner = [(x, y) for x in range(1, w - 1) for y in range(1, h - 1)]
    walls |= set(rng.sample(inner, int(len(inner) * density)))
    floor = [p for p in inner if p not in walls]
    best: set[Pos] = set()
    seen: set[Pos] = set()
    for p in floor:
        if p in seen:
            continue
        comp, queue = {p}, deque([p])
        while queue:
            q = queue.popleft()
            for d in DIRS:
                n = step(q, d)
                if n not in walls and n not in comp and 0 < n[0] < w - 1 and 0 < n[1] < h - 1:
                    comp.add(n); queue.append(n)
        seen |= comp
        if len(comp) > len(best):
            best = comp
    if len(best) < max(6, len(inner) // 2):
        return None
    return frozenset((x, y) for x in range(w) for y in range(h) if (x, y) not in best)


# ---------------------------------------------------------------- reverse play

def reverse_play(rng: random.Random, level: Level, steps: int, p_pull: float = 0.6) -> tuple[State, str] | None:
    """Start solved, pull or walk at random. Returns (start state, forward solution) or None."""
    floor = [(x, y) for x in range(level.width) for y in range(level.height) if level.floor((x, y))]
    boxes = set(level.goals)
    free = [p for p in floor if p not in boxes]
    if not free:
        return None
    player = rng.choice(free)
    trace = []
    for _ in range(steps):
        pulls, walks = [], []
        for d in DIRS:
            to = step(player, d)
            if not level.floor(to) or to in boxes:
                continue
            walks.append(d)
            if step(player, OPPOSITE[d]) in boxes:
                pulls.append(d)
        if not walks:
            break
        if pulls and rng.random() < p_pull:
            d = rng.choice(pulls)
            boxes.discard(step(player, OPPOSITE[d]))
            boxes.add(player)
        else:
            d = rng.choice(walks)
        player = step(player, d)
        trace.append(d)
    start = State(player, frozenset(boxes))
    forward = "".join(OPPOSITE[d] for d in reversed(trace))
    final, _, _ = E.replay(level, start, forward)     # raises if the inverse isn't legal
    assert final.boxes == level.goals
    return start, forward


# ---------------------------------------------------------------- measures

def measures(level: Level, start: State, solution: str, budget: int = 20_000) -> dict:
    """Difficulty measures from the push-optimal solution. Heuristics, not exact difficulty.

    manhattan: the smallest total straight-line (Manhattan) distance over box-to-goal assignments; detour (set by the
    caller) is optimal pushes minus that, i.e. pushes forced away from or around the goals.
    lower_bound_pushes: the sum of each box's own fewest pushes to its nearest goal, ignoring the other boxes.
    traps / unknown_pushes: legal pushes, at states along the solution, whose result is proven unsolvable / unproven.
    tempting_traps: traps that move the box closer (Manhattan) to its nearest goal -- the plausible-looking ones.
    interference (set by the caller): optimal pushes minus lower_bound_pushes, pushes caused by boxes in each
    other's way.
    legal_pushes: all legal pushes seen at those states (so traps / legal_pushes is a trap rate).
    switches: times the solution changes which box it pushes. goal_vacated: a box leaves a goal tile on the way.
    """
    dist = S.push_distances(level)
    lower = sum(dist[b] for b in start.boxes)
    goals = sorted(level.goals)
    manhattan = min(sum(abs(b[0] - g[0]) + abs(b[1] - g[1]) for b, g in zip(sorted(start.boxes), perm))
                    for perm in itertools.permutations(goals))
    st = start
    ident = {b: i for i, b in enumerate(sorted(start.boxes))}
    traps = tempting = unknown = legal = switches = 0
    near = lambda p: min(abs(p[0] - g[0]) + abs(p[1] - g[1]) for g in level.goals)
    vacated = False
    last = None
    cache: dict = {}
    for d in solution:
        nxt = step(st.player, d)
        if nxt in st.boxes:
            reach = S.reachable(level, st.player, st.boxes)
            for b in st.boxes:
                for dd in DIRS:
                    stance, to = step(b, OPPOSITE[dd]), step(b, dd)
                    if stance in reach and level.floor(to) and to not in st.boxes:
                        legal += 1
                        nb = (st.boxes - {b}) | {to}
                        key = (nb, b)
                        if key not in cache:
                            cache[key] = S.solvable(level, State(b, nb), budget)
                        traps += cache[key] is False
                        tempting += cache[key] is False and near(to) < near(b)
                        unknown += cache[key] is None
            i = ident.pop(nxt)
            ident[step(nxt, d)] = i
            switches += last is not None and i != last
            last = i
            vacated |= nxt in level.goals
        st, _ = E.apply(level, st, d)
    return {"manhattan": manhattan, "lower_bound_pushes": lower, "detour": None, "traps": traps, "tempting_traps": tempting, "unknown_pushes": unknown,
            "legal_pushes": legal, "switches": switches, "goal_vacated": vacated}


def fits(stage: str, n_boxes: int, interior_walls: int, pushes: int, m: dict) -> bool:
    spec = STAGES[stage]
    if not spec.pushes[0] <= pushes <= spec.pushes[1] or n_boxes not in spec.boxes:
        return False
    if stage == "S1":
        return interior_walls == 0
    if stage == "S2":
        return interior_walls > 0 and m["detour"] > 0               # must move the box away from its goal
    if stage == "S3":
        return m["tempting_traps"] >= 1 and (m["detour"] > 0 or m["tempting_traps"] >= 2)
    if stage == "S4":
        return m["switches"] >= 1
    if stage == "S5":
        return m["switches"] >= 2 and (m["interference"] >= 2 or m["goal_vacated"])
    if stage == "S6":
        return m["switches"] >= 3
    raise KeyError(stage)


# ---------------------------------------------------------------- canonical form, ids, splits

def _transforms(w: int, h: int):
    yield (w, h), lambda p: p
    yield (w, h), lambda p: (w - 1 - p[0], p[1])
    yield (w, h), lambda p: (p[0], h - 1 - p[1])
    yield (w, h), lambda p: (w - 1 - p[0], h - 1 - p[1])
    yield (h, w), lambda p: (p[1], p[0])
    yield (h, w), lambda p: (h - 1 - p[1], p[0])
    yield (h, w), lambda p: (p[1], w - 1 - p[0])
    yield (h, w), lambda p: (h - 1 - p[1], w - 1 - p[0])


def canonical(level: Level, state: State | None) -> str:
    """The smallest board text over the 8 rotations and reflections (state None: the layout alone)."""
    out = []
    for (w, h), f in _transforms(level.width, level.height):
        lv = Level(w, h, frozenset(map(f, level.walls)), frozenset(map(f, level.goals)))
        if state is None:
            st = State((-1, -1), frozenset())
        else:
            st = State(f(state.player), frozenset(map(f, state.boxes)))
        out.append("\n".join(E.grid(lv, st)))
    return min(out)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def split_of(family_id: str) -> str:
    k = int(family_id, 16) % 10
    return "test" if k == 0 else "dev" if k == 1 else "train"


# ---------------------------------------------------------------- driver

def generate(stage: str, count: int, seed: int | str, per_family: int = 3, max_tries: int = 20_000,
             seen: set[str] | None = None) -> list[dict]:
    spec = STAGES[stage]
    rng = random.Random(f"{GENERATOR_VERSION}:{stage}:{seed}")
    seen = set() if seen is None else seen
    out: list[dict] = []
    tries = 0
    while len(out) < count and tries < max_tries:
        tries += 1
        w, h = rng.choice(spec.sizes)
        density = rng.uniform(*spec.walls)
        walls = make_layout(rng, w, h, density)
        if walls is None:
            continue
        floor = [(x, y) for x in range(w) for y in range(h) if (x, y) not in walls]
        n = rng.choice(spec.boxes)
        border = {(x, y) for x in range(w) for y in range(h) if x in (0, w - 1) or y in (0, h - 1)}
        goals = frozenset(rng.sample(floor, n)) if len(floor) > n + 2 else None
        if goals is None:
            continue
        level = Level(w, h, walls, goals)
        family = digest(canonical(level, None))
        made = 0
        for _ in range(per_family * 4):
            if made >= per_family or len(out) >= count:
                break
            r = reverse_play(rng, level, rng.randint(*spec.pulls))
            if r is None:
                continue
            start, trace = r
            if start.solved(level) or S.dead(level, start.boxes):
                continue
            key = canonical(level, start)
            if key in seen:
                continue
            sol = S.solve(level, start, 100_000)
            if sol.status != "solved" or not spec.pushes[0] <= sol.n_pushes <= spec.pushes[1]:
                continue
            # S6 boards are large: a smaller budget per trap check (unproven pushes count as unknown_pushes)
            m = measures(level, start, sol.moves, budget=3_000 if stage == "S6" else 20_000)
            m["detour"] = sol.n_pushes - m["manhattan"]
            m["interference"] = sol.n_pushes - m["lower_bound_pushes"]
            # walls fully enclosed by the floor area's outline count as interior obstacles
            inner_walls = sum(1 for p in walls if p not in border and any(
                step(p, d) in level.goals or level.floor(step(p, d)) for d in DIRS))
            if not fits(stage, n, inner_walls, sol.n_pushes, m):
                continue
            seen.add(key)
            made += 1
            board = E.to_text(level, start)
            out.append({
                "schema_version": SCHEMA_VERSION,
                "puzzle_id": f"{stage}-{digest(key)}",
                "family_id": family,
                "split": split_of(family),
                "stage": stage,
                "generator_version": GENERATOR_VERSION,
                "seed": seed,
                "gen": {"size": [w, h], "wall_density": round(density, 3), "boxes": n},
                "board": board,
                "rules_version": E.RULES_VERSION,
                "solver_version": S.SOLVER_VERSION,
                "solver_status": sol.status,
                "solution_actions": sol.moves,
                "solution_pushes": sol.n_pushes,
                "solution_moves": sol.n_moves,
                "optimality_objective": sol.optimal,
                "reverse_trace_solution": trace,
                "measures": m,
            })
    return out


def _chunk(args):
    stage, n, seed, per_family = args
    return generate(stage, n, seed, per_family)


def generate_many(stages: list[str], count: int, seed: int, per_family: int = 3, chunk: int = 10,
                  workers: int | None = None) -> list[dict]:
    """count puzzles per stage, in chunks of `chunk` with sub-seeds "<seed>.<i>" run in parallel. The result depends
    only on (stages, count, seed, chunk), not on the number of workers. Duplicates across chunks are dropped in order,
    so a stage can come out slightly short."""
    from multiprocessing import Pool
    jobs = [(st, min(chunk, count - i * chunk), f"{seed}.{i}", per_family)
            for st in stages for i in range((count + chunk - 1) // chunk)]
    with Pool(workers) as pool:
        parts = pool.map(_chunk, jobs, chunksize=1)
    seen, rows = set(), []
    for part in parts:
        for r in part:
            k = r["puzzle_id"].split("-", 1)[1]
            if k not in seen:
                seen.add(k); rows.append(r)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--stages", default="S1,S2,S3")
    ap.add_argument("--count", type=int, default=100, help="puzzles per stage")
    ap.add_argument("--per-family", type=int, default=3)
    ap.add_argument("--chunk", type=int, default=10, help="puzzles per parallel job (part of the seed)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = generate_many(a.stages.split(","), a.count, a.seed, a.per_family, a.chunk, a.workers)
    for st in a.stages.split(","):
        got = [r for r in rows if r["stage"] == st]
        print(f"{st}: {len(got)} puzzles, {len({r['family_id'] for r in got})} families, "
              + " ".join(f"{k}={sum(r['split'] == k for r in got)}" for k in ("train", "dev", "test")),
              file=sys.stderr)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("".join(json.dumps(r) + "\n" for r in rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
