"""The workshop harness: order checking, the loop with a scripted model, and the fixtures in the game.

The tests marked `grader` start a headless Factorio with the embodied mod on port 34317 (and check_tasks on 34319)
and are skipped when the binary isn't there.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

WS = Path(__file__).resolve().parent.parent / "workshop"
sys.path.insert(0, str(WS))
import shop as W  # noqa: E402

_spec = importlib.util.spec_from_file_location("workshop_run", WS / "run.py")
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)
_spec = importlib.util.spec_from_file_location("workshop_check", WS / "check_tasks.py")
CT = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CT)

PORT = 34317


def bare(task_id="w1-assembler"):
    a = W.Attempt.__new__(W.Attempt)
    a.t = W.load(task_id)
    a.ids = {g["id"]: g for g in a.t["given"] if "id" in g}
    a.bodies = {"agent_1": {"name": "agent_1", "queue": [], "log": []}}
    return a


@pytest.mark.parametrize("step, says", [
    ({"fly": 1}, "a step is one of"),
    ({"walk": "nowhere"}, "walk to a given id"),
    ({"walk": [1, "2"]}, "walk to a given id"),
    ({"take": "plate-chest"}, "take takes"),
    ({"take": {"from": "attic", "item": "iron-plate"}}, "no 'attic' here"),
    ({"put": {"into": "gear-asm", "item": "iron-plate", "count": 0}}, "count must be"),
    ({"put": {"into": "gear-asm", "item": "iron-plate", "count": "most"}}, "count must be"),
    ({"take": {"from": "plate-chest", "item": "iron-plate", "count": "half"}}, "count must be"),
    ({"set_recipe": {"machine": "gear-asm"}}, "set_recipe takes"),
    ({"wait": "soon"}, "wait takes"),
    ({"wait": {"machine": "gear-asm", "output": "iron-gear-wheel"}}, "wait takes"),
    ({"walk": "gear-asm", "wait": 5}, "a step is one of"),
])
def test_a_bad_step_is_refused_with_the_reason(step, says):
    with pytest.raises(W.StepError, match=says):
        bare().order("agent_1", step)


def test_an_unknown_body_is_refused():
    with pytest.raises(W.StepError, match="the bodies are agent_1"):
        bare().order("agent_7", {"wait": 5})


def test_tool_calls_become_steps():
    assert R.to_step("walk", {"body": "agent_1", "to": [3, 4]}) == {"walk": [3, 4]}
    assert R.to_step("take", {"from": "c", "item": "x"}) == {"take": {"from": "c", "item": "x", "count": "all"}}
    assert R.to_step("wait", {"ticks": 60}) == {"wait": 60}
    assert R.to_step("wait", {"machine": "m", "output": "g", "at_least": 3}) == {
        "wait": {"machine": "m", "output": "g", "at_least": 3}}
    with pytest.raises(W.StepError):
        R.to_step("craft", {})


def test_every_task_loads_and_its_solutions_are_valid_steps():
    for tid in W.all_tasks():
        t = W.load(tid)
        a = bare(tid)
        a.bodies = {f"agent_{i + 1}": {"name": f"agent_{i + 1}", "queue": [], "log": []} for i in range(len(t["bodies"]))}
        for sol in t["solutions"]:
            for s in sol["steps"]:
                a.order(s["body"], {k: v for k, v in s.items() if k != "body"})


# ---------------------------------------------------------------- with a game

@pytest.fixture(scope="module")
def g():
    if not W.Instance.__module__ or not __import__("instance").BINARY.exists():
        pytest.skip("no headless Factorio")
    with W.Instance(port=PORT, rcon_port=PORT - 6982, mods=W.MODS) as inst:
        yield inst


class FakeModel:
    def __init__(self, turns):
        self.turns = list(turns)

    def chat(self, messages, tools=None):
        if not self.turns:
            raise ConnectionError("model host gone")
        calls = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(self.turns.pop(0))]
        return {"choices": [{"message": {"content": "", "tool_calls": calls}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def J(**k):
    return json.dumps(k)


@pytest.mark.grader
def test_a_scripted_model_operates_the_assembler(g):
    model = FakeModel([
        [("set_recipe", J(body="agent_1", machine="gear-asm", recipe="iron-gear-wheel")),
         ("take", J(body="agent_1", **{"from": "plate-chest"}, item="iron-plate", count=20)),
         ("put", J(body="agent_1", into="gear-asm", item="iron-plate")),
         ("wait", J(body="agent_1", machine="gear-asm", output="iron-gear-wheel", at_least=10))],
        [("take", J(body="agent_1", **{"from": "gear-asm"}, item="iron-gear-wheel")),
         ("put", J(body="agent_1", into="out-chest", item="iron-gear-wheel"))],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w1-assembler"), log, meta)
    try:
        r = a.grade()
        assert r["passed"], r
        assert meta["turns"] == 3 and meta["orders"] == 6 and meta["refused"] == 0 and meta["failed_steps"] == 0
        tool = [m["content"] for m in log if m["role"] == "tool"]
        assert tool[0].startswith("done: gear-asm now makes iron-gear-wheel")
        assert any("iron-gear-wheel 10" in m["content"] for m in log if m["role"] == "user")
    finally:
        a.close()


@pytest.mark.grader
def test_bad_calls_come_back_refused_and_the_loop_goes_on(g):
    model = FakeModel([
        [("take", "[]"), ("walk", J(body="agent_9", to="gear-asm")), ("craft", J(body="agent_1")),
         ("put", J(body="agent_1", into="gear-asm", item="iron-plate"))],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w1-assembler"), log, meta)
    try:
        tool = [m["content"] for m in log if m["role"] == "tool"]
        assert tool[0].startswith("refused: the arguments") and "the bodies are agent_1" in tool[1]
        assert "unknown tool craft" in tool[2]
        assert tool[3].startswith("failed: put: agent_1 carries no iron-plate")
        assert meta["refused"] == 3 and meta["failed_steps"] == 1 and meta["submitted"]
    finally:
        a.close()


@pytest.mark.grader
def test_an_attempt_leaves_nothing_behind(g):
    a = W.Attempt(g, W.load("w0-furnace"))
    box = [[a.ox - 8, a.oy - 8], [a.ox + a.w + 8, a.oy + a.h + 8]]
    a.close()
    n = g.lua(f"rcon.print(#game.surfaces[1].find_entities_filtered{{area={{{{{box[0][0]},{box[0][1]}}},"
              f"{{{box[1][0]},{box[1][1]}}}}}}})")
    assert n == 0


@pytest.mark.grader
def test_every_fixture_fails_for_its_stated_reason():
    if not __import__("instance").BINARY.exists():
        pytest.skip("no headless Factorio")
    assert CT.main([], port=PORT + 2) == 0


def test_a_number_sent_as_a_string_is_the_number():
    a = bare()
    a.order("agent_1", {"take": {"from": "plate-chest", "item": "iron-plate", "count": "2"}})
    a.order("agent_1", {"wait": "60"})
    assert a.bodies["agent_1"]["queue"][0]["step"]["take"]["count"] == 2
    assert a.bodies["agent_1"]["queue"][1]["step"]["wait"] == 60


@pytest.mark.parametrize("step, says", [
    ({"wait": {"machine": "gear-asm", "output": "iron-plates", "at_least": 20}}, "did you mean iron-plate"),
    ({"take": {"from": "plate-chest", "item": "iron-plates"}}, "did you mean iron-plate"),
    ({"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel=2,iron-plate"}}, "did you mean iron-gear-wheel"),
    ({"set_recipe": {"machine": "gear-asm", "recipe": "gears please"}}, "named for what it makes"),
])
def test_an_unknown_name_is_refused_with_the_likely_one(step, says):
    a = bare()
    a.names = {"items": ["iron-plate", "iron-gear-wheel"], "recipes": ["iron-gear-wheel"]}
    with pytest.raises(W.StepError, match=says):
        a.order("agent_1", step)
