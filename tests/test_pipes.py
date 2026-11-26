"""Pipe runs (scripts/building.py pipe_route): underground pairs within reach, pipe at the ends and corners.
Live check (2026-11-26, sa-1, agent_8): a 20-tile run with a corner laid as 9 pieces, one fluid segment, and the
tiles over the underground stretch empty. Run: .venv/bin/python tests/test_pipes.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import building as BL  # noqa: E402


def _pairs_ok(route, reach=BL.PIPE_REACH):
    """Every pipe-to-ground entrance (pipe side facing back) has an exit within reach on the same line, facing on."""
    ptg = [(p, d) for e, p, d in route if e == "pipe-to-ground"]
    i = 0
    while i + 1 < len(ptg):
        (a, da), (b, db) = ptg[i], ptg[i + 1]
        assert da == BL.OPPOSITE[db], (a, b)
        assert abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]) <= reach, (a, b)
        i += 2


def test_straight_run_uses_underground_pairs():
    r = BL.pipe_route([{"x": 0.5, "y": 0.5}, {"x": 30.5, "y": 0.5}])
    assert r[0][0] == "pipe" and r[-1][0] == "pipe"
    assert sum(1 for e, _, _ in r if e == "pipe") <= 3              # ends (+ a leftover tile at most)
    _pairs_ok(r)


def test_corner_is_a_pipe():
    r = BL.pipe_route([{"x": 0.5, "y": 0.5}, {"x": 0.5, "y": 25.5}, {"x": 5.5, "y": 25.5}])
    corner = [e for e, p, _ in r if p == {"x": 0.5, "y": 25.5}]
    assert corner == ["pipe"]
    _pairs_ok([x for x in r if x[1]["y"] < 25.5])


def test_into_underground_ends_with_an_entrance_within_reach():
    r = BL.pipe_route([{"x": 0.5, "y": 0.5}, {"x": 0.5, "y": 20.5}], into_underground=True)
    e, p, d = r[-1]
    assert e == "pipe-to-ground" and d == 0 and 0 < 20.5 - p["y"] <= BL.PIPE_REACH   # pipe side faces back (north)
    assert all(q["y"] < 20.5 for _, q, _ in r)                       # nothing on the port's tile


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
