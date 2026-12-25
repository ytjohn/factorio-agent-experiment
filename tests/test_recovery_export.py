"""training/recovery.py: the evidence and correction detectors on hand-written records, the example it writes (the
same shape as training/export.py's, with the recovery markers), the held-out rule, and the loss mask for sft.py.
No Factorio and no GPU: records are built here; the last test reads the prototype export if it has been written."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "training"))
import recovery as R  # noqa: E402

START = """Task: t
The area now:
Alerts: none

Belt ends (where a belt line stops, lanes as seen looking along the flow):
  (5.5,1.5) facing east: left lane: empty; right lane: empty (the inserter at (6.5,1.5) picks up from here, so items may not stay)

    0123456789
  1 .XI...>IC.

Legend: . empty

Entities:
(7.5,1.5) wooden-chest [normal] (given, can't be moved)
"""
TASK = {"check": [{"kind": "items_in", "entity": "wooden-chest", "at": [7.5, 1.5], "item": "iron-ore", "at_least": 2}]}


def look(alerts="none", ends=(), chest="", lanes=""):
    extra = "".join(f"\n  {e}" for e in ends)
    return (f"Alerts: {alerts}\n\nBelt ends (where a belt line stops, lanes as seen looking along the flow):\n"
            f"  (5.5,1.5) facing east: left lane: empty; right lane: empty (the inserter at (6.5,1.5) picks up from "
            f"here, so items may not stay){extra}\n\n    0123456789\n  1 .XI>>>>IC.\n\nLegend: . empty\n\nEntities:\n"
            f"(4.5,1.5) transport-belt facing east{lanes}\n"
            f"(7.5,1.5) wooden-chest{chest} [normal] (given, can't be moved)\n(looks left: 3)")


class Log:
    """Builds a record's messages: turn(thinking, (tool, args, result), ...)."""

    def __init__(self):
        self.m, self.n = [], 0

    def turn(self, thought, *calls, content=""):
        ids = []
        for name, args, _ in calls:
            self.n += 1
            ids.append({"id": f"c{self.n}", "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)}})
        self.m.append({"role": "assistant", "content": content, "reasoning": thought,
                       **({"tool_calls": ids} if ids else {})})
        for c, (_, _, result) in zip(ids, calls):
            self.m.append({"role": "tool", "tool_call_id": c["id"], "content": result})
        return len(self.m) - 1 - len(calls)

    def user(self, text):
        self.m.append({"role": "user", "content": text})


OK = json.dumps([{"i": 1, "name": "transport-belt", "position": [3.5, 1.5], "direction": "east"}])
BLOCKED = json.dumps([{"i": 1, "name": "transport-belt", "error": "cannot place there: inserter in the way"}])
PLACE = {"placements": [{"name": "transport-belt", "position": [3.5, 1.5], "direction": "east"}]}


def spatial_log():
    L = Log()
    t0 = L.turn("plan", ("place", PLACE, BLOCKED))                                    # 0, result 1
    t1 = L.turn("it is in the way; one east", ("place", PLACE, OK))                   # 2, result 3
    t2 = L.turn("", ("look", {}, look(ends=["(4.5,1.5) facing east: left lane: empty; right lane: iron-ore 4"])))
    t3 = L.turn("the line stops short", ("place", PLACE, OK), ("reset", {}, "Reset: ..."))
    t4 = L.turn("", ("look", {}, look(chest=", contents: iron-ore 6")))
    t5 = L.turn("works", ("submit", {}, "Submitted."))
    return L.m, (t0, t1, t2, t3, t4, t5)


def test_spatial_place_error_then_look_then_fix():
    log, (t0, t1, t2, t3, t4, t5) = spatial_log()
    eps = R.episodes("spatial", log, START, TASK)
    assert [e["signals"] for e in eps] == [["place_blocked"], ["look_dead_end", "look_undelivered:iron-ore"]]
    a, b = eps
    assert (a["turn"], a["evidence"], a["next_turn"], a["recovery_turns"]) == (t0, [t0 + 1], t1, [t1])
    assert a["corrected"] and a["resolved"] is True
    assert (b["turn"], b["next_turn"], b["recovery_turns"]) == (t2, t3, [t3])
    assert b["corrected"] and b["resolved"] is True           # the next look shows the ore in the chest


def test_spatial_clean_attempt_has_no_episode():
    L = Log()
    L.turn("plan", ("place", PLACE, OK))
    L.turn("", ("look", {}, look(chest=", contents: iron-ore 6")))
    L.turn("done", ("submit", {}, "Submitted."))
    assert R.episodes("spatial", L.m, START, TASK) == []
    assert R.unprompted_revisions("spatial", L.m, []) == []


def test_spatial_evidence_without_correction_and_unresolved():
    L = Log()
    L.turn("plan", ("place", PLACE, OK))
    bad = L.turn("", ("look", {}, look(alerts="\n  items on the ground: 3 iron-ore")))
    L.turn("fine by me", ("submit", {}, "Submitted."))
    (e,) = R.episodes("spatial", L.m, START, TASK)
    assert e["turn"] == bad and e["signals"] == ["look_alert:items on the ground", "look_undelivered:iron-ore"]
    assert not e["corrected"] and e["recovery_turns"] == [] and e["resolved"] is None

    L = Log()
    L.turn("plan", ("place", PLACE, OK))
    L.turn("", ("look", {}, look()))
    fix = L.turn("move it", ("remove", {"positions": [[3.5, 1.5]]}, json.dumps([{"removed": "transport-belt"}])))
    L.turn("", ("look", {}, look()))
    L.turn("give up", ("submit", {}, "Submitted."))
    eps = R.episodes("spatial", L.m, START, TASK)
    assert eps[0]["recovery_turns"] == [fix] and eps[0]["resolved"] is False     # still nothing in the chest
    assert not eps[1]["corrected"]


def test_look_signals_compare_with_the_start_and_the_checks():
    assert R.look_signals(look(chest=", contents: iron-ore 1"), START, TASK) == []
    assert R.look_signals(START, START, TASK) == ["look_undelivered:iron-ore"]
    wrong = {"check": [{"kind": "items_in", "at": [7.5, 1.5], "item": "copper-ore", "at_most": 0}]}
    assert R.look_signals(look(chest=", contents: copper-ore 2, iron-ore 5"), START, wrong) == ["look_wrong_item:copper-ore"]
    lanes = {"check": [{"kind": "lanes_filled", "at": [4.5, 1.5], "item": "iron-ore", "at_least": 2}]}
    assert R.look_signals(look(lanes=", left lane: empty; right lane: iron-ore 4"), START, lanes) == \
        ["look_lane:iron-ore not on both lanes"]
    assert R.look_signals(look(lanes=", left lane: iron-ore 3; right lane: iron-ore 4"), START, lanes) == []
    split = {"check": [{"kind": "lanes_split", "at": [4.5, 1.5], "items": ["iron-ore", "coal"]}]}
    assert R.look_signals(look(lanes=", left lane: coal 2; right lane: iron-ore 4"), START, split) == []
    assert R.look_signals(look(lanes=", left lane: coal 2, iron-ore 1; right lane: iron-ore 4"), START, split)
    # a machine's inventories count together, as the grader's get_item_count does
    view = "Alerts: none\n\nEntities:\n(11,4) stone-furnace, fuel: coal 19, input: iron-ore 2, output: iron-plate 8 [working] (given, can't be moved)\n"
    furnace = {"check": [{"kind": "items_in", "at": [11, 4], "item": "iron-plate", "at_least": 3}]}
    assert R.look_signals(view, "Alerts: none\n", furnace) == []
    # a power-only task: an idle drill's "output full" is not a problem, "no power" is
    power = {"check": [{"kind": "powered", "names": ["electric-mining-drill"]}]}
    v = "Alerts: \n  2 electric-mining-drill: output full at (1,1), (2,2)\n  items on the ground: 2 iron-ore\n\nEntities:\n"
    assert R.look_signals(v, "Alerts: none\n", power) == []
    assert R.look_signals(v.replace("output full", "no power"), "Alerts: none\n", power) == \
        ["look_alert:electric-mining-drill: no power"]


def test_signals_that_are_not_problems():
    L = Log()
    L.turn("plan", ("place", PLACE, OK))
    L.turn("", ("look", {}, "No looks left (you had 6). Submit when ready."))
    L.m.append({"role": "assistant", "content": "I think it is done", "reasoning": ""})
    L.user("Use the tools: place, remove, look, or submit when done.")
    L.turn("", ("submit", {}, "Submitted."))
    assert R.episodes("spatial", L.m, START, TASK) == []
    every = R.episodes("spatial", L.m, START, TASK, problems=R.SPATIAL_PROBLEMS + R.OTHER_SIGNALS)
    assert [e["signals"] for e in every] == [["no_looks_left"], ["nudge"]]


VIEW = """
Game time: {t} s used of 100 s.
Machines:
  gear-asm: assembling-machine-1 at (3.5,3.5), status working, recipe iron-gear-wheel, input iron-plate {n}, output nothing
Chests:
  out-chest: wooden-chest at (9.5,3.5), nothing
Bodies:
  agent_1 at (1,1), carrying nothing, idle"""


def workshop_log():
    L = Log()
    job = {"body": "agent_1", "steps": [{"take": {"from": "gear-asm", "item": "iron-gear-wheel", "count": "all"}}]}
    better = {"body": "agent_1", "steps": [{"walk": "gear-asm"}, *job["steps"]]}
    t0 = L.turn("plan", ("job", job, "refused: step 1 (take gear-asm) is out of reach from where the body starts"))
    t1 = L.turn("", ("job", job, "refused: step 1 (take gear-asm) is out of reach from where the body starts"))
    t2 = L.turn("walk first", ("job", better, "accepted: job 1 started on agent_1: 2 steps, once"))
    L.user("Events: agent_1's job 'job 1' finished after 1 pass at 5.0 s: all its passes are done\n" + VIEW.format(t=5, n=4))
    t3 = L.turn("now deliver", ("walk", {"body": "agent_1", "to": "out-chest"}, "done: arrived at 6 s"),
                ("put", {"body": "agent_1", "into": "out-chest", "item": "iron-plate", "count": "all"},
                 "failed: put: agent_1 carries no iron-plate"))
    L.user("Events: agent_1: put: agent_1 carries no iron-plate\n" + VIEW.format(t=6, n=4))
    t4 = L.turn("gears, not plates", ("put", {"body": "agent_1", "into": "out-chest", "item": "iron-gear-wheel",
                                               "count": "all"}, "done: put 2 iron-gear-wheel into out-chest"))
    L.user("Events: agent_1 has done its orders\n" + VIEW.format(t=7, n=4))
    t5 = L.turn("done", ("submit", {}, "Submitted."))
    return L.m, (t0, t1, t2, t3, t4, t5)


def test_workshop_refused_and_failed_orders():
    log, (t0, t1, t2, t3, t4, t5) = workshop_log()
    a, b, c = R.episodes("workshop", log, VIEW.format(t=0, n=0))
    assert a["signals"] == ["refused:job"] and a["next_turn"] == t1
    assert a["recovery_turns"] == [t2]                  # the same job again is not a correction; the changed one is
    assert b["signals"] == ["refused:job"] and b["recovery_turns"] == [t2] and b["resolved"] is True
    assert c["signals"] == ["event_step_failed", "failed:put"] and c["evidence"] == [t3 + 2, t3 + 3]
    assert c["recovery_turns"] == [t4] and c["resolved"] is True


def test_workshop_check_in_with_no_progress_and_time_up():
    L = Log()
    job = {"body": "agent_1", "steps": [{"wait": 600}]}
    L.turn("plan", ("job", job, "accepted: job 1 started on agent_1: 1 steps, once"))
    L.user("Events: check-in after 60 s, jobs still running: agent_1 on 'job 1'\n" + VIEW.format(t=60, n=0))
    L.turn("", ("pass_time", {"ticks": 600}, "the game runs up to 600 ticks"))
    L.user("Events: time is up\n" + VIEW.format(t=100, n=0))
    L.turn("", ("submit", {}, "Submitted."))
    (e,) = R.episodes("workshop", L.m, VIEW.format(t=0, n=0))
    assert e["signals"] == ["checkin_no_progress"] and not e["corrected"]
    assert R.episodes("workshop", L.m, VIEW.format(t=0, n=4)) == []        # the machine's input changed: progress


def record(kind, log, **row):
    base = {"task": "belt-straight~mx", "base": "belt-straight", "variant": "mx", "model": "axel-qwen4",
            "passed": True, "checks": [{"ok": True}], "memory": "notes", "mode": "loop", "effort": "low", "turns": 6,
            "prompt": "abc", "commit": "1234567", "run": "20261224T000000-axel-qwen4-x", "repeat": 0}
    return {"kind": kind, "row": {**base, **row}, "file": None, "counter": 0}


HEAD = [{"role": "system", "content": "You are playing Factorio."}, {"role": "user", "content": START}]
TOOLS = [{"type": "function", "function": {"name": "place", "parameters": {}}}]


def test_example_has_exports_shape_and_the_markers():
    log, (t0, t1, t2, t3, t4, t5) = spatial_log()
    log = log + [{"role": "user", "content": "trailing"}]                 # an example ends on the model's last turn
    ex = R.example(record("spatial", log), HEAD, TOOLS, log, "recorded", "low", TASK)
    assert set(ex) == {"messages", "tools", "reasoning_effort", "meta"}
    assert ex["reasoning_effort"] == "low" and ex["tools"] == TOOLS
    msgs, meta = ex["messages"], ex["meta"]
    assert msgs[:2] == HEAD and msgs[-1]["role"] == "assistant"
    assert msgs[2:][: len(log) - 2] == R.E.as_sent(log, "notes")[: len(log) - 2]      # export.py's rendering
    assert all("reasoning" not in m for m in msgs) and msgs[2]["reasoning_content"] == "plan"
    assert isinstance(msgs[2]["tool_calls"][0]["function"]["arguments"], str)
    for k in ("harness", "task", "base", "variant", "split", "model", "passed", "memory", "run", "repeat", "head"):
        assert k in meta                                                    # export.meta's fields are all there
    assert meta["recovery_turns"] == [t1 + 2, t3 + 2]                       # shifted by the head's two messages
    assert all(msgs[i]["role"] == "assistant" for i in meta["recovery_turns"])
    assert meta["recovery_turn_ordinals"] == [1, 3] and meta["assistant_turns"] == 6
    assert meta["recovery_turns_thought"] == meta["recovery_turns"]
    assert meta["evidence_turns"] == [t0 + 3, t2 + 3]
    assert all(msgs[i]["role"] == "tool" for i in meta["evidence_turns"])
    assert [e["recovery_turns"] for e in meta["recovery_episodes"]] == [[t1 + 2], [t3 + 2]]
    c = meta["chars"]
    assert 0 < c["recovery"] < c["assistant"] < c["all"]
    json.dumps(ex)


def test_example_for_a_workshop_attempt():
    log, (t0, t1, t2, t3, t4, t5) = workshop_log()
    head = [HEAD[0], {"role": "user", "content": "Goal: gears." + VIEW.format(t=0, n=0)}]
    ex = R.example(record("workshop", log, task="w1-assembler", base=None, variant=None, arm="jobs"), head, TOOLS, log,
                   "recorded")
    assert ex["meta"]["harness"] == "workshop" and ex["meta"]["task"] == "w1-assembler"
    assert ex["meta"]["recovery_turns"] == [t2 + 2, t4 + 2] and ex["meta"]["recovery_turn_ordinals"] == [2, 4]


def test_held_out_variants_and_models():
    assert R.held_out({"variant": "shift"}, {"shift"})
    assert R.held_out({"variant": "mx~shift"}, {"shift"})
    assert not R.held_out({"variant": "mx"}, {"shift"})
    assert not R.held_out({"variant": None}, {"shift"}) and not R.held_out({}, {"shift"})
    assert "flo-qwen4-q8-sft-4k-first" not in R.BASE_MODELS and "flo-qwen4-q8" in R.BASE_MODELS


def test_head_comes_from_the_record_only():
    assert R.head_of({"messages": [{"role": "assistant", "content": ""}]}) is None
    h = R.head_of({"head": {"messages": HEAD, "tools": TOOLS}, "messages": [{"role": "assistant", "content": ""}]})
    assert h[0] == HEAD and h[1] == TOOLS and h[3] == "recorded"
    one = R.head_of({"messages": HEAD + [{"role": "assistant", "content": "x"}]})
    assert one[0] == HEAD and one[1] is None and len(one[2]) == 1


def seg(tag, text, special=False):
    return SimpleNamespace(tag=tag, text=text, allow_special=special, trainable=tag.startswith("asst"))


def test_mask_to_recovery_leaves_only_the_marked_turns_trainable():
    def turn(k):
        return [seg("asst/role", "<|im_start|>assistant\n", True), seg("asst/think", "<think>", True),
                seg("asst/think", f"thought {k}"), seg("asst/think", "</think>", True), seg("asst/text", f"reply {k}"),
                seg("asst/role", "<|im_end|>\n", True)]
    segs = [seg("system", "sys")] + turn(0) + [seg("tool", "result")] + turn(1) + [seg("tool", "result")] + turn(2)
    assert R.mask_to_recovery(segs, [1]) == (3, 1)
    kept = [s.text for s in segs if s.trainable]
    assert kept == ["<|im_start|>assistant\n", "<think>", "thought 1", "</think>", "reply 1", "<|im_end|>\n"]
    segs = turn(0) + turn(1)
    assert R.mask_to_recovery(segs, []) == (2, 0) and not any(s.trainable for s in segs)


def test_the_prototype_export_if_written():
    f = ROOT / "training" / "data" / "recovery-proto" / "sft-train.jsonl"
    if not f.is_file():
        pytest.skip("training/recovery.py has not been run")
    n = marked = 0
    for line in f.read_text().splitlines():
        ex = json.loads(line)
        meta, msgs = ex["meta"], ex["messages"]
        n += 1
        assert set(ex) == {"messages", "tools", "reasoning_effort", "meta"}
        assert meta["passed"] and meta["model"] in R.BASE_MODELS
        assert "shift" not in (meta.get("variant") or "") and "~shift" not in meta["task"]
        assert msgs[0]["role"] == "system" and msgs[-1]["role"] == "assistant"
        asst = [i for i, m in enumerate(msgs) if m["role"] == "assistant"]
        assert all(msgs[i]["role"] == "assistant" for i in meta["recovery_turns"])
        assert [asst[o] for o in meta["recovery_turn_ordinals"]] == meta["recovery_turns"]
        assert all(msgs[i]["role"] in ("tool", "user") for i in meta["evidence_turns"])
        marked += bool(meta["recovery_turns"])
    man = json.loads((f.parent / "manifest.json").read_text())
    assert man["total"]["examples"] == n and man["total"]["with recovery"] == marked
