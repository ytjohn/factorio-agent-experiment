"""Sokoban rules, transitions and text observations (sokoban-spatial-reasoning-experiment.md §3).

Coordinates are (x, y) with (0, 0) at the upper left, x increasing east and y increasing south, as in Factorio.
Moves are N, S, E, W. A move walks one tile, or pushes one box one tile if the tile beyond it is free floor.
Anything else is invalid and leaves the board unchanged. Legal moves may leave the puzzle unsolvable: the engine
never refuses a move because it is a bad idea, and never says so.

A Level is the fixed part (size, walls, goals); a State is the moving part (player, boxes). Both are immutable,
so states can be hashed by the solver and generator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
RULES_VERSION = "sokoban-rules-1"

Pos = tuple[int, int]

LEGEND = """# wall       (space) floor
@ player     $ box
. goal       * box on goal
+ player on goal"""


def step(p: Pos, d: str) -> Pos:
    dx, dy = DIRS[d]
    return p[0] + dx, p[1] + dy


@dataclass(frozen=True)
class Level:
    width: int
    height: int
    walls: frozenset[Pos]
    goals: frozenset[Pos]

    def floor(self, p: Pos) -> bool:
        """Inside the grid and not a wall. Tiles outside the grid count as walls."""
        return 0 <= p[0] < self.width and 0 <= p[1] < self.height and p not in self.walls


@dataclass(frozen=True)
class State:
    player: Pos
    boxes: frozenset[Pos]

    def solved(self, level: Level) -> bool:
        return self.boxes == level.goals


def parse(text: str) -> tuple[Level, State]:
    """An ASCII board (legend above; '-' and '_' are also floor) into a Level and a State. Rows may be ragged;
    short rows are padded with wall. Boxes and goals must be equal in number and there must be one player."""
    rows = [r.rstrip("\n") for r in text.strip("\n").split("\n")]
    width, height = max(len(r) for r in rows), len(rows)
    walls, goals, boxes, players = set(), set(), set(), []
    for y, row in enumerate(rows):
        for x in range(width):
            c = row[x] if x < len(row) else "#"
            if c == "#":
                walls.add((x, y))
            elif c in " -_":
                pass
            elif c == ".":
                goals.add((x, y))
            elif c == "$":
                boxes.add((x, y))
            elif c == "*":
                boxes.add((x, y)); goals.add((x, y))
            elif c == "@":
                players.append((x, y))
            elif c == "+":
                players.append((x, y)); goals.add((x, y))
            else:
                raise ValueError(f"unknown tile {c!r} at ({x},{y})")
    if len(players) != 1:
        raise ValueError(f"need exactly one player, found {len(players)}")
    if len(boxes) != len(goals) or not boxes:
        raise ValueError(f"need equal, nonzero boxes and goals, found {len(boxes)} and {len(goals)}")
    return Level(width, height, frozenset(walls), frozenset(goals)), State(players[0], frozenset(boxes))


def apply(level: Level, state: State, d: str) -> tuple[State, str]:
    """One primitive move. Returns (new state, outcome) with outcome 'walk', 'push', or 'blocked' (state unchanged)."""
    if d not in DIRS:
        raise ValueError(f"unknown direction {d!r}")
    nxt = step(state.player, d)
    if not level.floor(nxt):
        return state, "blocked"
    if nxt in state.boxes:
        beyond = step(nxt, d)
        if not level.floor(beyond) or beyond in state.boxes:
            return state, "blocked"
        return State(nxt, (state.boxes - {nxt}) | {beyond}), "push"
    return State(nxt, state.boxes), "walk"


def replay(level: Level, state: State, moves: str) -> tuple[State, int, int]:
    """Run a whole move string; raises on the first blocked move. Returns (final state, moves, pushes)."""
    pushes = 0
    for i, d in enumerate(moves):
        state, out = apply(level, state, d)
        if out == "blocked":
            raise ValueError(f"move {i} ({d}) is blocked")
        pushes += out == "push"
    return state, len(moves), pushes


def _sorted(ps) -> list[Pos]:
    return sorted(ps, key=lambda p: (p[1], p[0]))


def fmt_pos(p: Pos) -> str:
    return f"({p[0]},{p[1]})"


def fmt_list(ps) -> str:
    return "[" + ", ".join(fmt_pos(p) for p in _sorted(ps)) + "]"


def grid(level: Level, state: State) -> list[str]:
    """The board rows without coordinates."""
    out = []
    for y in range(level.height):
        row = []
        for x in range(level.width):
            p = (x, y)
            g = p in level.goals
            if p in level.walls:
                c = "#"
            elif p == state.player:
                c = "+" if g else "@"
            elif p in state.boxes:
                c = "*" if g else "$"
            else:
                c = "." if g else " "
            row.append(c)
        out.append("".join(row))
    return out


def render(level: Level, state: State) -> str:
    """The board with x along the top and y down the side (a tens row above when the board is wider than 10)."""
    w, h = level.width, level.height
    pad = len(str(h - 1)) + 2
    head = []
    if w > 10:
        head.append(" " * pad + "".join(str(x // 10) if x >= 10 else " " for x in range(w)))
    head.append(" " * pad + "".join(str(x % 10) for x in range(w)))
    rows = [f"{y:<{pad}}{r}" for y, r in enumerate(grid(level, state))]
    return "\n".join(head + rows)


def to_text(level: Level, state: State) -> str:
    """Plain ASCII board, parseable by parse()."""
    return "\n".join(grid(level, state))


@dataclass
class Game:
    """One episode: a level, the current state, and the counters the agent and the grader see."""
    level: Level
    state: State
    moves: int = 0
    pushes: int = 0
    invalid: int = 0
    history: list = field(default_factory=list)   # (direction, outcome) for every primitive attempted

    @classmethod
    def from_text(cls, text: str) -> "Game":
        return cls(*parse(text))

    @property
    def solved(self) -> bool:
        return self.state.solved(self.level)

    def observe(self) -> str:
        lv, st = self.level, self.state
        return "\n".join([
            render(lv, st), "", LEGEND, "",
            f"Player: {fmt_pos(st.player)}",
            f"Boxes: {fmt_list(st.boxes)}",
            f"Goals: {fmt_list(lv.goals)}",
            f"Moves: {self.moves}",
            f"Pushes: {self.pushes}",
            f"Solved: {'yes' if self.solved else 'no'}",
        ])

    def status(self) -> dict:
        return {"moves": self.moves, "pushes": self.pushes, "invalid": self.invalid, "solved": self.solved}

    def move(self, seq: str, max_batch: int | None = 8) -> dict:
        """Run a batch of moves in order. Stops at the first blocked move or when solved. Letters other than N/S/E/W
        (ignoring spaces and commas) make the whole call invalid with nothing run. A batch longer than max_batch is
        refused whole. Every refusal or blocked move counts once in `invalid`."""
        cleaned = "".join(c for c in seq.upper() if c not in " ,")
        bad = sorted({c for c in cleaned if c not in DIRS})
        if not cleaned or bad:
            self.invalid += 1
            return {"ok": False, "error": f"directions must be N, S, E, W; got {seq!r}", "executed": "",
                    "remaining": cleaned}
        if max_batch and len(cleaned) > max_batch:
            self.invalid += 1
            return {"ok": False, "error": f"at most {max_batch} moves per call; got {len(cleaned)}", "executed": "",
                    "remaining": cleaned}
        done, failed = [], None
        for d in cleaned:
            if self.solved:
                break
            new, out = apply(self.level, self.state, d)
            self.history.append((d, out))
            if out == "blocked":
                self.invalid += 1
                failed = d
                break
            self.state = new
            self.moves += 1
            self.pushes += out == "push"
            done.append(d)
        executed = "".join(done)
        res = {"ok": failed is None, "executed": executed, "remaining": cleaned[len(executed):]}
        if failed:
            res["failed"] = failed
            res["error"] = f"{failed} from {fmt_pos(self.state.player)} is blocked"
        return res
