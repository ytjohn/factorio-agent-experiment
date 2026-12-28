"""The workshop harness: order checking, the loop with a scripted model, and the fixtures in the game.

The tests marked `grader` start a headless Factorio with the embodied mod on port 34317 (and check_tasks on 34319)
and are skipped when the binary isn't there.
"""

import importlib.util
import json
import re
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
        for sol in t["solutions"]:
            a = bare(tid)
            a.bodies = {f"agent_{i + 1}": {"name": f"agent_{i + 1}", "queue": [], "log": [], "job": None, "jobs": []}
                        for i in range(len(t["bodies"]))}
            a.state = lambda t=t: {"bodies": [{"name": f"agent_{i + 1}", "position": b["start"]}
                                              for i, b in enumerate(t["bodies"])], "made": {}}
            a.used = lambda: 0
            for s in sol["steps"]:
                if "job" in s:
                    a.give_job(s["body"], s["job"])
                else:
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
        """A turn is a list of (tool, arguments); or a str, a reply with no call; or a finish reason in a tuple,
        ("length",), a turn with neither."""
        if not self.turns:
            raise ConnectionError("model host gone")
        self.seen = [dict(m) for m in messages]
        turn, usage = self.turns.pop(0), {"prompt_tokens": 100, "completion_tokens": 10}
        if isinstance(turn, (str, tuple)):
            text, finish = (turn, "stop") if isinstance(turn, str) else ("", turn[0])
            return {"choices": [{"message": {"content": text}, **({"finish_reason": finish} if finish else {})}],
                    "usage": usage}
        calls = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(turn)]
        return {"choices": [{"message": {"content": "", "tool_calls": calls}, "finish_reason": "tool_calls"}],
                "usage": usage}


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
        [("look", "{}")],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w1-assembler"), log, meta)
    try:
        tool = [m["content"] for m in log if m["role"] == "tool"]
        user = [m["content"] for m in log if m["role"] == "user"]
        assert tool[0].startswith("refused: the arguments") and "the bodies are agent_1" in tool[1]
        assert "unknown tool craft" in tool[2]
        # a refused call holds the turn: the put stays queued, no time passes, and it runs after the next turn
        assert tool[3] == "queued: the game did not run this turn"
        assert user[0].startswith(R.HELD + "\n\nYour next reply is turn 2 of 60.\nGame time: 0.0 s used")
        assert "doing put" in user[0] and tool[4].startswith("Your next reply is turn 3 of 60.\nGame time: 0.0 s")
        assert user[1].startswith('Events: agent_1: put: agent_1 carries no iron-plate\n\nOrders queued in an earlier '
                                  'turn: agent_1 put {"into": "gear-asm", "item": "iron-plate", "count": "all"}: failed: '
                                  'put: agent_1 carries no iron-plate\n\nYour next reply is turn 3 of 60.\n')
        assert meta["refused"] == 3 and meta["failed_steps"] == 1 and meta["submitted"] and meta["held_turns"] == 1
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


# ---------------------------------------------------------------- jobs

def bare_jobs(task_id="w3-smelt-assemble", at=(3.5, 5.5)):
    a = bare(task_id)
    a.bodies["agent_1"].update(job=None, jobs=[])
    a.state = lambda: {"bodies": [{"name": "agent_1", "position": list(at)}], "made": {}}
    a.used = lambda: 0
    a.names = {"items": ["iron-ore", "iron-plate", "iron-gear-wheel", "copper-plate", "copper-cable"],
               "recipes": ["iron-gear-wheel", "copper-cable"]}
    return a


SMELT = [{"take": {"from": "iron-ore-chest", "item": "iron-ore", "count": 5}},
         {"put": {"into": "iron-furnace", "item": "iron-ore", "count": "all"}}]


@pytest.mark.parametrize("job, says", [
    ({"steps": SMELT, "every": 3}, "a job has only"),
    ({"steps": []}, "a list of 1 to"),
    ({"steps": "smelt"}, "a list of 1 to"),
    ({"steps": [{"fly": 1}]}, "step 1: a step is one of"),
    ({"steps": SMELT + [{"take": {"from": "iron-furnace", "item": "iron-plates"}}]}, "step 3: .*did you mean iron-plate"),
    ({"steps": SMELT, "repeat": 0}, "repeat is true"),
    ({"steps": SMELT, "repeat": "often"}, "repeat is true"),
    ({"steps": SMELT, "repeat": True, "stop_when": {"made": "iron-plate"}}, "stop_when is"),
    ({"steps": SMELT, "stop_when": {"in": "attic", "item": "iron-plate", "at_least": 3}}, "stop_when is"),
    ({"steps": SMELT + [{"put": {"into": "gear-asm", "item": "iron-plate"}}]}, "step 3 .*out of reach .*walk to gear-asm"),
    ({"steps": [{"walk": "gear-asm"}, {"put": {"into": "gear-asm", "item": "iron-plate"}}] + SMELT, "repeat": True,
      "stop_when": {"made": "iron-plate", "at_least": 5}}, "step 3 .*out of reach from the walk before it"),
])
def test_a_bad_job_is_refused_with_the_reason(job, says):
    with pytest.raises(W.StepError, match=says):
        bare_jobs().give_job("agent_1", job)


def test_a_job_is_accepted_and_the_body_takes_no_orders_while_on_it():
    a = bare_jobs()
    said = a.give_job("agent_1", {"name": "smelter", "steps": SMELT + [{"wait_until": {"machine": "iron-furnace",
                      "output": "iron-plate", "at_least": 5}}], "repeat": True,
                      "stop_when": {"in": "out-chest", "item": "iron-plate", "at_least": 20}})
    assert said == "smelter started on agent_1: 3 steps, repeating until 20 iron-plate in out-chest"
    assert a.bodies["agent_1"]["job"]["steps"][2] == {"wait": {"machine": "iron-furnace", "output": "iron-plate",
                                                               "at_least": 5}}
    with pytest.raises(W.StepError, match="is on job 'smelter': cancel it first"):
        a.order("agent_1", {"wait": 60})
    with pytest.raises(W.StepError, match="already on job"):
        a.give_job("agent_1", {"steps": SMELT})


def test_a_jobs_wait_is_not_reach_checked_as_a_wait_by_hand_is_not():
    far = {"wait": {"machine": "gear-asm", "output": "iron-gear-wheel", "at_least": 5}}     # 14 tiles or more away
    assert "started on agent_1" in bare_jobs().give_job("agent_1", {"steps": SMELT + [far], "repeat": True})
    bare_jobs().order("agent_1", far)


def test_a_wait_on_a_chest_is_refused_by_hand_and_in_a_job():
    on_chest = {"wait": {"machine": "out-chest", "output": "iron-plate", "at_least": 2}}
    with pytest.raises(W.StepError, match="wait: out-chest is a chest .* would never end: wait on the machine"):
        bare_jobs().order("agent_1", on_chest)
    with pytest.raises(W.StepError, match="step 3: wait: out-chest is a chest"):
        bare_jobs().give_job("agent_1", {"steps": SMELT + [on_chest]})


def test_a_job_after_orders_is_checked_from_where_the_orders_leave_the_body():
    a = bare_jobs()
    a.order("agent_1", {"walk": "gear-asm"})
    a.give_job("agent_1", {"steps": [{"put": {"into": "gear-asm", "item": "iron-plate"}}]})
    with pytest.raises(W.StepError, match="out of reach from where the body starts"):
        bare_jobs().give_job("agent_1", {"steps": [{"put": {"into": "gear-asm", "item": "iron-plate"}}]})


def test_the_jobs_arm_has_the_job_tools_and_the_hand_arm_is_as_it_was():
    sys_h, tools_h = R.arm_prompt("hand", "notes")
    sys_j, tools_j = R.arm_prompt("jobs", "notes")
    names = lambda ts: [t["function"]["name"] for t in ts]  # noqa: E731
    assert names(tools_h) == ["look", "walk", "take", "put", "set_recipe", "wait", "cancel", "submit"]
    assert names(tools_j) == names(tools_h)[:-1] + ["job", "pass_time", "submit"]
    assert "job" in sys_j and "job" not in sys_h and "job" not in json.dumps(tools_h)
    assert "uses one of your turns" in sys_h and "a pass_time call uses a turn" in sys_j
    assert "refused, the game does not run" in " ".join(sys_h.split())
    # 1bfbb3d67c49 until the hand arm got cancel, the turn count and the held turn (and the hash, what is told between turns)
    assert R.prompt_hash("notes") == "57c9d5f3b05c"
    assert "every 15 s of game time" in sys_j and "every" not in R.arm_prompt("jobs", "notes", 0)[0].split("job")[-1]
    assert R.prompt_hash("notes", "jobs") != R.prompt_hash("notes", "jobs", 0)
    assert R.prompt_hash("notes", "jobs") == "4187650cf3cd"      # 707eceaf6576 until a refused call held the turn (2026-12-27)


@pytest.mark.grader
def test_a_scripted_model_runs_a_job_in_the_jobs_arm(g):
    steps = [{"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}},
             {"take": {"from": "plate-chest", "item": "iron-plate", "count": 20}},
             {"put": {"into": "gear-asm", "item": "iron-plate"}},
             {"wait_until": {"machine": "gear-asm", "output": "iron-gear-wheel", "at_least": 10}},
             {"take": {"from": "gear-asm", "item": "iron-gear-wheel"}},
             {"put": {"into": "out-chest", "item": "iron-gear-wheel"}}]
    model = FakeModel([
        [("job", J(body="agent_1", name="gears", steps=steps))],
        [("pass_time", J(ticks=60))],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w1-assembler"), log, meta, arm="jobs")
    try:
        assert a.grade()["passed"]
        tool = [m["content"] for m in log if m["role"] == "tool"]
        assert tool[0] == "accepted: gears started on agent_1: 6 steps, once"
        events = [m["content"] for m in log if m["role"] == "user" and m["content"].startswith("Events")]
        assert "agent_1's job 'gears' finished after 1 pass" in events[0]
        assert meta["jobs"] == 1 and meta["jobs_stuck"] == 0 and meta["turns"] == 3
    finally:
        a.close()


@pytest.mark.grader
def test_a_stuck_job_is_reported_and_cancel_stops_a_job(g):
    a = W.Attempt(g, W.load("w0-furnace"))
    try:
        a.give_job("agent_1", {"name": "wrong", "repeat": True, "steps": [
            {"take": {"from": "ore-chest", "item": "iron-plate"}}, {"put": {"into": "out-chest", "item": "iron-plate"}}]})
        ev = a.advance()
        assert len(ev) == 1 and "job 'wrong' stuck after 0 passes" in ev[0] and "failed 3 times in a row" in ev[0]
        assert a.used() == 2 * W.JOB_RETRY_TICKS
        a.give_job("agent_1", {"name": "slow", "steps": [{"wait": 6000}]})
        assert a.advance(120) == ["120 ticks passed"]
        assert a.cancel("agent_1") == "agent_1 stopped its job"
        assert a.bodies["agent_1"]["job"] is None and a.advance() == []
    finally:
        a.close()


@pytest.mark.grader
def test_a_check_in_hands_the_turn_back_while_only_jobs_run(g):
    a = W.Attempt(g, W.load("w0-furnace"))
    try:
        a.give_job("agent_1", {"name": "slow", "steps": [{"wait": 6000}]})
        ev = a.advance(check_in=120)
        assert ev == ["check-in after 2 s, jobs still running: agent_1 on 'slow'"] and a.used() == 120
        assert a.advance(60, check_in=120) == ["60 ticks passed"]          # pass_time is the model's own wake
    finally:
        a.close()


@pytest.mark.grader
def test_after_a_check_in_a_turn_that_changes_nothing_lets_the_jobs_run_on(g):
    model = FakeModel([
        [("job", J(body="agent_1", name="slow", steps=[{"wait": 1200}]))],
        [("look", "{}")],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w0-furnace"), log, meta, arm="jobs")
    try:
        events = [m["content"].split("\n")[0] for m in log if m["role"] == "user" and m["content"].startswith("Events")]
        assert events[0].startswith("Events: check-in after 15 s") and "job 'slow' finished" in events[1]
        assert a.used() == 1200 and meta["wakes"] == {"check-in": 1, "job ended": 1} and meta["check_in"] == 900
    finally:
        a.close()


@pytest.mark.grader
def test_a_walk_starts_even_if_the_character_is_still_moving(g):
    a = W.Attempt(g, W.load("w3-smelt-assemble"))
    try:
        b = a.bodies["agent_1"]
        gp = a._gpos([20, 3])
        assert a._call(b["iface"], "walk_to", {"x": gp["x"], "y": gp["y"]})["ok"]   # moving, as after a cancel
        g.run_ticks(10)
        a.order("agent_1", {"walk": "iron-ore-chest"})
        a.advance()
        assert b["log"][-1]["status"] == "done", b["log"][-1].get("result")
    finally:
        a.close()


def _w1_loaded(g):
    a = W.Attempt(g, W.load("w1-assembler"))
    a.order("agent_1", {"take": {"from": "plate-chest", "item": "iron-plate", "count": 40}})
    a.order("agent_1", {"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}})
    a.order("agent_1", {"put": {"into": "gear-asm", "item": "iron-plate", "count": "all"}})
    return a


@pytest.mark.grader
def test_a_body_takes_back_what_it_put_in_and_a_loaded_machine_keeps_its_recipe(g):
    a = _w1_loaded(g)
    try:
        a.order("agent_1", {"set_recipe": {"machine": "gear-asm", "recipe": "copper-cable"}})
        a.advance()
        e = a.bodies["agent_1"]["log"][-1]
        assert e["status"] == "failed" and "take them out first" in e["result"], e
        a.order("agent_1", {"take": {"from": "gear-asm", "item": "iron-plate", "count": "all"}})
        a.advance()
        assert a.bodies["agent_1"]["log"][-1]["status"] == "done", a.bodies["agent_1"]["log"][-1]
        assert a._carried(a.bodies["agent_1"]).get("iron-plate", 0) > 0
    finally:
        a.close()


@pytest.mark.grader
def test_an_assembler_out_of_an_ingredient_is_shown_short_of_it(g):
    a = W.Attempt(g, W.load("w1-assembler"))
    try:
        for o in ({"take": {"from": "plate-chest", "item": "iron-plate", "count": 4}},
                  {"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}},
                  {"put": {"into": "gear-asm", "item": "iron-plate", "count": "all"}}, {"wait": 300}):
            a.order("agent_1", o)
        a.advance()
        line = next(l for l in a.view().splitlines() if "gear-asm:" in l)
        assert "status short of iron-plate" in line, line
    finally:
        a.close()


@pytest.mark.grader
def test_a_task_caps_the_turns_and_sets_the_check_in(g):
    t = W.load("w1-assembler")
    t.update(turns=2, check_in=60)
    model = FakeModel([[("look", "{}")]] * 5)
    log, meta = [], {}
    a = R.run_loop(g, model, t, log, meta, arm="jobs")
    try:
        assert meta["turns"] == 2 and meta["check_in"] == 3600
    finally:
        a.close()


_spec = importlib.util.spec_from_file_location("workshop_replay", WS / "replay.py")
RP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RP)


def test_a_recorded_model_gives_back_its_turns_in_order_then_stops():
    seen = []
    m = RP.RecordedModel([{"role": "user", "content": "goal"},
                          {"role": "assistant", "content": "a", "tool_calls": [{"id": "c0"}]},
                          {"role": "tool", "content": "done"},
                          {"role": "assistant", "content": "b", "reasoning": "hmm"}],
                         on_turn=lambda n, msg: seen.append(n))
    first, second = (m.chat([], None)["choices"][0]["message"] for _ in range(2))
    assert first["content"] == "a" and first["tool_calls"] == [{"id": "c0"}]
    assert second["content"] == "b" and second["reasoning"] == "hmm" and "tool_calls" not in second
    assert seen == [1, 2]
    with pytest.raises(RP.OutOfRecord):
        m.chat([], None)


@pytest.mark.grader
def test_a_replay_rebuilds_the_attempt_exactly(g, tmp_path):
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
        passed = a.grade()["passed"]
    finally:
        a.close()
    rec = tmp_path / "run" / "w1-assembler-0.json"
    rec.parent.mkdir()
    rec.write_text(json.dumps({"row": {"task": "w1-assembler", "repeat": 0, "model": "scripted", "arm": "hand",
                                       "memory": "notes", "passed": passed}, "messages": log}))
    page = RP.export(rec, tmp_path / "page.html", PORT + 8)
    text = page.read_text()
    data = json.loads(text.split("const D = ", 1)[1].split(";\nconst $", 1)[0])
    assert data["mismatches"] == 0 and data["error"] is None
    kinds = [s["kind"] for s in data["steps"]]
    assert kinds[0] == "start" and kinds.count("turn") == 3 and "frame" in kinds and kinds[-1] == "grade"
    assert data["steps"][-1]["grade"]["passed"] is True


@pytest.mark.parametrize("given,read", [("True", True), (" true ", True), ("false", False), ("4", 4), (4.0, 4),
                                        (True, True), (3, 3), ("often", "often"), ("-2", "-2")])
def test_a_jobs_repeat_given_as_text_is_read_as_its_value(given, read):
    assert W._repeat(given) == read


@pytest.mark.grader
def test_a_put_or_take_from_too_far_says_out_of_reach_and_only_a_full_machine_has_no_room(g):
    a = W.Attempt(g, W.load("w6-3-green-science"))
    try:
        a.order("agent_3", {"set_recipe": {"machine": "belt-asm", "recipe": "transport-belt"}})
        a.advance()             # belt-asm takes iron plates now, and is empty
        a.order("agent_2", {"take": {"from": "plate-chest", "item": "iron-plate", "count": 4}})
        for o in ({"put": {"into": "belt-asm", "item": "iron-plate"}}, {"put": {"into": "fe-a", "item": "iron-plate"}},
                  {"take": {"from": "iron-ore-chest", "item": "iron-ore"}}):       # each 14 tiles or more from agent_2
            a.order("agent_2", o)
            a.advance()
            e = a.bodies["agent_2"]["log"][-1]
            where = o[next(iter(o))].get("into") or o[next(iter(o))]["from"]
            assert e["status"] == "failed" and f"{where} is out of reach: agent_2 is 1" in e["result"], e
            assert "a body reaches about 10; walk to" in e["result"] and "no room" not in e["result"], e
        b, belt = a.bodies["agent_2"], a.ids["belt-asm"]
        full = "Agent: Cannot insert item into entity inventory (insufficient space)"      # the mod's words for it
        assert a._why(b, belt, "put", "iron-plate", full) == "belt-asm has no room for more iron-plate"
        assert a._why(b, belt, "put", "iron-plate", "Agent: Entity inventory is invalid") == "Entity inventory is invalid"
    finally:
        a.close()


@pytest.mark.grader
def test_a_job_retries_the_step_that_failed_without_redoing_the_ones_before_it(g):
    a = W.Attempt(g, W.load("w1-assembler"))
    try:
        b = a.bodies["agent_1"]
        a.give_job("agent_1", {"name": "gears", "steps": [
            {"take": {"from": "plate-chest", "item": "iron-plate", "count": 4}},
            {"put": {"into": "gear-asm", "item": "iron-plate"}},            # no recipe yet: fails
            {"wait": 150}]})        # (a wait on gear-asm's output is refused while it has no recipe, 2026-12-27)
        assert a.advance(60) == ["60 ticks passed"]
        assert b["job"]["fails"] == 1 and "step 2 failed" in b["job"]["trace"][0], b["job"]
        assert "(pass 1, step 2)" in a.view()
        a._instant(b, "set_recipe", {"machine": "gear-asm", "recipe": "iron-gear-wheel"})
        ev = a.advance()
        assert len(ev) == 1 and "job 'gears' finished after 1 pass" in ev[0], ev
        assert a._contents(a.ids["plate-chest"], "chest")["iron-plate"] == 36      # a restart would have taken 4 more
        assert a._carried(b) == {} and a.made().get("iron-gear-wheel") == 2 and b["jobs"][0]["fails"] == 0
        assert W.JOB_RETRY_TICKS <= a.used() < W.JOB_RETRY_TICKS + 180
    finally:
        a.close()


@pytest.mark.grader
@pytest.mark.parametrize("task_id", ["w6-3-green-science", "w6-3-green-science-x200"])
def test_the_w6_3_goal_says_what_a_furnaces_coal_smelts(g, task_id):
    t = W.load(task_id)
    coal, plates = map(int, re.search(r"\((\d+) coal each, enough for (\d+) plates a furnace; there is no more coal\)",
                                      t["goal"]).groups())
    ore = next(gv for gv in t["given"] if gv.get("id") == "iron-ore-chest")["items"]["iron-ore"]
    assert all(gv["fuel"] == {"coal": coal} for gv in t["given"] if "furnace" in gv["name"])
    assert not any("coal" in gv.get("items", {}) for gv in t["given"]) and plates < ore
    a = W.Attempt(g, t)
    try:
        a.order("agent_1", {"take": {"from": "iron-ore-chest", "item": "iron-ore"}})
        a.order("agent_1", {"put": {"into": "fe-a", "item": "iron-ore"}})
        a.advance()
        g.run_ticks(192 * ore + 120)            # 3.2 s a plate: time for all the ore, were there coal for it
        fe = next(e for e in a.state()["entities"] if e["id"] == "fe-a")
        assert fe["output"] == {"iron-plate": plates} and fe["fuel"] == {} and fe["status"] == "no_fuel", fe
    finally:
        a.close()


def test_keep_sends_the_thinking_back_and_notes_does_not():
    m = {"content": "ok", "reasoning_content": "the chest is 3 tiles east", "tool_calls": [{"id": "c1"}]}
    assert R.sent_back(m, "keep") == {"role": "assistant", "content": "ok", "tool_calls": [{"id": "c1"}],
                                      "reasoning_content": "the chest is 3 tiles east"}
    assert R.sent_back(m, "notes") == {"role": "assistant", "content": "ok", "tool_calls": [{"id": "c1"}]}
    assert R.sent_back({"content": None}, "keep") == {"role": "assistant", "content": ""}
    assert R.prompt_hash("keep") == R.prompt_hash("none") != R.prompt_hash("notes")    # keep asks for no Notes line


# ---------------------------------------------------------------- after the second failure read (2026-12-27)

@pytest.mark.grader
def test_a_wait_that_cannot_end_is_refused_when_ordered_and_one_that_may_is_not(g):
    a = W.Attempt(g, W.load("w3-smelt-assemble"))
    try:
        gears = {"wait": {"machine": "gear-asm", "output": "iron-gear-wheel", "at_least": 5}}
        if next(e for e in a.state()["entities"] if e["id"] == "gear-asm").get("recipe"):
            pytest.skip("the fixture sets gear-asm's recipe")
        a.order("agent_1", json.loads(json.dumps(gears)))     # no recipe yet: left alone, another body may set it
        a.cancel("agent_1")
        with pytest.raises(W.StepError, match="iron-furnace is a stone-furnace, which cannot make iron-ore"):
            a.order("agent_1", {"wait": {"machine": "iron-furnace", "output": "iron-ore", "at_least": 1}})
        a.order("agent_1", {"wait": {"machine": "iron-furnace", "output": "iron-plate", "at_least": 99}})   # more than
        a.cancel("agent_1")                                         # there is ore for, but a furnace can be fed: left alone
        a.give_job("agent_1", {"steps": [{"walk": "gear-asm"},      # a set_recipe before the wait, in the same job
                                         {"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}}, gears]})
        a.cancel("agent_1")
        a.order("agent_1", {"walk": "gear-asm"})
        a.order("agent_1", {"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}})
        a.order("agent_1", json.loads(json.dumps(gears)))           # the set_recipe is queued: accepted
        a.cancel("agent_1")
        a.order("agent_1", {"walk": "gear-asm"})
        a.order("agent_1", {"set_recipe": {"machine": "gear-asm", "recipe": "iron-gear-wheel"}})
        a.order("agent_1", {"wait": 30})
        a.advance()
        assert a.bodies["agent_1"]["log"][-1]["status"] == "done", a.bodies["agent_1"]["log"]
        with pytest.raises(W.StepError, match="gear-asm makes iron-gear-wheel, not iron-plate: its output will never"):
            a.order("agent_1", {"wait": {"machine": "gear-asm", "output": "iron-plate", "at_least": 2}})   # its input
        a.order("agent_1", json.loads(json.dumps(gears)))           # nothing in it yet: another body may feed it
    finally:
        a.close()


@pytest.mark.grader
def test_by_hand_cancel_stops_a_wait_and_the_view_says_what_a_body_waits_for_and_the_turn(g):
    t = W.load("w3-2-smelt-assemble")
    t.update(turns=12)
    model = FakeModel([
        [("wait", J(body="agent_1", ticks=3000)), ("walk", J(body="agent_1", to="iron-a")),
         ("wait", J(body="agent_2", ticks=60))],
        [("cancel", J(body="agent_1")), ("wait", J(body="agent_1", ticks=30))],
        [("wait", J(body="agent_1", machine="iron-a", output="iron-plate", at_least=3)),
         ("wait", J(body="agent_2", ticks=60))],
        [("look", "{}"), ("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, t, log, meta)
    try:
        tool = [m["content"] for m in log if m["role"] == "tool"]
        user = [m["content"] for m in log if m["role"] == "user"]
        assert "up to 12 turns.\n\nYour next reply is turn 1 of 12.\nGame time: 0.0 s used" in model.seen[1]["content"]
        assert user[0].startswith("Events: agent_2 has done its orders\n\nYour next reply is turn 2 of 12.\nGame time: 1.0 s")
        assert "carrying nothing, waiting 3000 ticks (50 s), 1.0 s so far, 1 more queued" in user[0]
        assert tool[3] == "done: agent_1 stopped 2 orders" and tool[4].startswith("done: waited at 1.5 s")
        assert tool[0] == "running" and a.used() == 150
        assert "waiting for 3 iron-plate in iron-a's output (it has 0), 1.0 s so far" in user[2]
        assert tool[-2].startswith("Your next reply is turn 5 of 12.\nGame time: 2.5 s")
    finally:
        a.close()


@pytest.mark.grader
def test_a_refused_call_holds_the_turn_in_the_jobs_arm_and_what_was_accepted_runs_after_the_next(g):
    slow = [{"wait": 120}]
    far = [{"put": {"into": "gear-asm", "item": "iron-plate"}}]            # agent_1 starts out of gear-asm's reach
    model = FakeModel([
        [("job", J(body="agent_2", name="slow", steps=slow)), ("job", J(body="agent_1", name="far", steps=far)),
         ("pass_time", J(ticks=600))],
        [("job", J(body="agent_1", name="near", steps=[{"wait": 60}]))],
        [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w3-2-smelt-assemble"), log, meta, arm="jobs")
    try:
        tool = [m["content"] for m in log if m["role"] == "tool"]
        user = [m["content"] for m in log if m["role"] == "user"]
        assert tool[0].startswith("accepted: slow started on agent_2") and "out of reach" in tool[1]
        assert tool[2] == "not run: the game did not run this turn"
        assert user[0].startswith(R.HELD) and "Game time: 0.0 s used" in user[0] and "agent_2 at" in user[0]
        assert "on job 'slow'" in user[0] and "agent_1's job 'near' finished after 1 pass at 1.0 s" in user[1]
        assert meta["held_turns"] == 1 and meta["refused"] == 1 and meta["jobs"] == 2 and a.used() == 60
    finally:
        a.close()


@pytest.mark.grader
def test_a_turn_cut_at_the_output_cap_is_told_so_and_counted(g):
    model = FakeModel([("length",), "I think the furnace needs ore.", ("stop",), (None,), [("submit", "{}")]])
    log, meta = [], {}
    a = R.run_loop(g, model, W.load("w0-furnace"), log, meta)
    try:
        user = [m["content"] for m in log if m["role"] == "user"]
        assert user == [R.CUT, "Use the tools: give orders, look, or submit when done.", R.EMPTY, R.CUT]
        assert R.CUT.startswith("Your last turn ended with no reply and no order: your thinking ran to the output limit.")
        assert [m.get("finish_reason") for m in log if m["role"] == "assistant"] == [
            "length", "stop", "stop", None, "tool_calls"]
        assert meta["cut_turns"] == 2 and meta["turns"] == 5 and meta["submitted"]
    finally:
        a.close()


def test_the_pace_hint_is_its_own_prompt_and_off_by_default():
    assert "Pacing:" not in R.arm_prompt("hand", "keep")[0] and "Pacing:" in R.arm_prompt("hand", "keep", hint="pace")[0]
    assert R.prompt_hash("keep", hint="pace") != R.prompt_hash("keep") == R.prompt_hash("keep", hint="")


@pytest.mark.grader
def test_a_full_context_ends_the_attempt_and_it_is_graded(g):
    class Full:
        effort = None

        def chat(self, messages, tools=None):
            raise RuntimeError("HTTP 400: b'request (131097 tokens) exceeds the available context size'")

    meta: dict = {}
    a = R.run_loop(g, Full(), W.load("w0-furnace"), [], meta)
    try:
        assert meta["ended"] == "context_full" and meta["turns"] == 0 and a.grade()["passed"] is False
    finally:
        R._close(a)
