"""The spatial harness: argument validation, placement accounting, the loop's recovery, and the grader's fixtures.

The tests marked `grader` start a headless Factorio (spatial/instance.py) on port 34311 and are skipped when the
binary isn't there.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "spatial"))
import check_tasks  # noqa: E402
import run as R  # noqa: E402
import task as T  # noqa: E402
from instance import BINARY, Instance  # noqa: E402

PORT = 34311


# ---------------------------------------------------------------- without a game: validation only

class NoGame:
    def lua(self, *_a, **_k):
        raise AssertionError("validation should have refused this before reaching the game")


def bare_attempt(task_id="sideload-lane"):
    a = T.Attempt.__new__(T.Attempt)
    a.g, a.t = NoGame(), T.load(task_id)
    a.area, a.mine, a.errors, a.surface = a.t["area"], {}, [], "none"
    return a


@pytest.mark.parametrize("p, says", [
    ({"name": ["inserter"], "position": [1.5, 1.5]}, "name must be a string"),
    ({"name": "inserter", "position": [1.5, 1.5], "direction": ["north"]}, "direction must be"),
    ({"name": "inserter", "position": [1.5, 1.5], "direction": "up"}, "direction must be"),
    ({"name": "inserter", "position": "[1.5, 1.5]"}, "position must be"),
    ({"name": "inserter", "position": None}, "position must be"),
    ({"name": "inserter", "position": [1.5]}, "position must be"),
    ({"name": "inserter", "position": [1.5, 1.5], "type": ["input"]}, "type must be"),
    ({"name": "inserter", "position": [1.5, 1.5], "recipe": ["gear"]}, "recipe must be"),
    ("inserter", "must be an object"),
    (None, "must be an object"),
])
def test_malformed_placement_is_an_error_result_not_an_exception(p, says):
    out = bare_attempt().place([p])
    assert len(out) == 1 and says in out[0]["error"]


@pytest.mark.parametrize("raw", ["[]", "null", "3", '"x"', "{bad json"])
def test_tool_args_that_are_not_an_object(raw):
    assert R.tool_args({"function": {"name": "place", "arguments": raw}}) is None


def test_no_arguments_is_an_empty_object():
    assert R.tool_args({"function": {"name": "look"}}) == {}


def test_tool_args_object():
    assert R.tool_args({"function": {"arguments": '{"placements": []}'}}) == {"placements": []}


# ---------------------------------------------------------------- with a game

@pytest.fixture(scope="module")
def g():
    if not BINARY.exists():
        pytest.skip("no headless Factorio")
    with Instance(port=PORT, rcon_port=PORT - 6982) as inst:
        yield inst


def surfaces(g) -> int:
    return g.lua("rcon.print(#game.surfaces)")


@pytest.mark.grader
def test_a_refused_placement_does_not_use_up_the_allowance(g):
    # sideload-lane allows one inserter. The first lands on the given inserter and is refused; the second is valid.
    a = T.Attempt(g, T.load("sideload-lane"))
    try:
        out = a.place([{"name": "inserter", "position": [8.5, 1.5], "direction": "north"},
                       {"name": "inserter", "position": [12.5, 8.5], "direction": "north"}])
        assert "in the way" in out[0]["error"]
        assert "error" not in out[1], out[1]
        # and the allowance is now used: a third is refused for that reason
        out = a.place([{"name": "inserter", "position": [13.5, 8.5], "direction": "north"}])
        assert "no inserter left" in out[0]["error"]
    finally:
        a.close()


@pytest.mark.grader
def test_a_batch_gives_the_same_result_as_one_by_one(g):
    ps = [{"name": "inserter", "position": [8.5, 1.5], "direction": "north"},       # refused: in the way
          {"name": "transport-belt", "position": [8.5, 2.5], "direction": "south"},
          {"name": "inserter", "position": [12.5, 8.5], "direction": "north"},
          {"name": "inserter", "position": [13.5, 8.5], "direction": "north"},      # refused: none left
          {"name": "transport-belt", "position": [8.5, 2.5], "direction": "east"}]  # replaces, no allowance used
    t = T.load("sideload-lane")
    a, b = T.Attempt(g, t), T.Attempt(g, t)
    try:
        batch = a.place(ps)
        single = [b.place([p])[0] for p in ps]
        strip = lambda rs: [{k: v for k, v in r.items() if k != "i"} for r in rs]  # noqa: E731
        assert strip(batch) == strip(single)
        assert sorted(map(json.dumps, a.placements())) == sorted(map(json.dumps, b.placements()))
    finally:
        a.close(), b.close()


class FakeModel:
    """Replies with the given tool calls, one turn each; raises once the script runs out."""

    def __init__(self, turns):
        self.turns = list(turns)

    def chat(self, messages, tools=None):
        if not self.turns:
            raise ConnectionError("model host gone")
        calls = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(self.turns.pop(0))]
        return {"choices": [{"message": {"content": "", "tool_calls": calls}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


@pytest.mark.grader
def test_malformed_calls_come_back_as_errors_and_the_loop_goes_on(g):
    bare = json.dumps({"name": "inserter", "position": "[12.5, 8.5]", "direction": "north"})
    model = FakeModel([[("place", bare)], [("place", "[]")], [("remove", "null")], [("place", "{oops")],
                       [("place", json.dumps({"placements": [{"name": "inserter", "position": [12.5, 8.5],
                                                              "direction": "north"}]}))],
                       [("submit", "{}")]])
    log, meta = [], {}
    final = R.run_loop(g, model, T.load("sideload-lane"), "grid", "none", 6, log, meta)
    tool = [m["content"] for m in log if m["role"] == "tool"]
    assert "nothing placed" in tool[0] and "nothing placed" in tool[1] and "nothing removed" in tool[2]
    assert "nothing placed" in tool[3]
    assert len(final) == 1 and meta["submitted"] and meta["turns"] == 6


@pytest.mark.grader
def test_a_model_outage_keeps_the_usage_and_closes_the_surface(g):
    before = surfaces(g)
    model = FakeModel([[("place", json.dumps({"placements": [{"name": "transport-belt", "position": [8.5, 2.5],
                                                               "direction": "south"}]}))]])
    meta = {}
    with pytest.raises(ConnectionError):
        R.run_loop(g, model, T.load("sideload-lane"), "grid", "none", 6, [], meta)
    assert meta["in"] == 100 and meta["turns"] == 2
    assert surfaces(g) == before


@pytest.mark.grader
def test_a_recipe_the_machine_cannot_make_is_refused(g):
    a = T.Attempt(g, T.load("red-science"))
    try:
        bad = a.place([{"name": "assembling-machine-1", "position": [7.5, 5.5], "recipe": "no-such-recipe"}])
        assert "cannot set recipe" in bad[0]["error"] and not a.placements()
        ok = a.place([{"name": "assembling-machine-1", "position": [7.5, 5.5], "recipe": "automation-science-pack"}])
        assert ok[0].get("recipe") == "automation-science-pack"
        assert a.placements()[0]["recipe"] == "automation-science-pack"
    finally:
        a.close()


@pytest.mark.grader
def test_every_fixture_fails_for_its_stated_reason():
    # its own grader, on the next port: check_tasks starts one
    assert check_tasks.main([], port=PORT + 2) == 0
