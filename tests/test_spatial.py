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
import views as V  # noqa: E402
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
    ({"name": "splitter", "position": [1, 1.5], "output_priority": "up"}, "output_priority must be"),
    ({"name": "splitter", "position": [1, 1.5], "output_priority": "left", "filter": ["coal"]}, "filter must be"),
    ({"name": "splitter", "position": [1, 1.5], "filter": "coal"}, "a filter needs output_priority"),
    ("inserter", "must be an object"),
    (None, "must be an object"),
])
def test_malformed_placement_is_an_error_result_not_an_exception(p, says):
    out = bare_attempt("splitter-filter" if isinstance(p, dict) and p.get("name") == "splitter" else "sideload-lane").place([p])
    assert len(out) == 1 and says in out[0]["error"]


def test_an_entity_the_task_does_not_allow_is_told_so_before_anything_else():
    out = bare_attempt("green-science").place([{"name": "splitter", "position": [1, 1.5], "filter": "coal"}])
    assert "not allowed here" in out[0]["error"]


@pytest.mark.parametrize("raw", ["[]", "null", "3", '"x"', "{bad json"])
def test_tool_args_that_are_not_an_object(raw):
    assert R.tool_args({"function": {"name": "place", "arguments": raw}}) is None


def test_no_arguments_is_an_empty_object():
    assert R.tool_args({"function": {"name": "look"}}) == {}


def test_tool_args_object():
    assert R.tool_args({"function": {"arguments": '{"placements": []}'}}) == {"placements": []}


# ---------------------------------------------------------------- variants, without a game

def _strip(t):
    return {k: v for k, v in t.items() if k not in ("id", "variant")}


@pytest.mark.parametrize("tid", T.all_tasks())
@pytest.mark.parametrize("op", ["mx", "my"])
def test_a_mirror_twice_is_the_task(tid, op):
    t = T.load(tid)
    back = T.transform(T.transform(t, op), op)
    for sol in t["solutions"]:      # lines get an explicit direction; compare what they place
        sol.pop("variant", None)
    for sol in back["solutions"]:
        sol.pop("variant", None)
    assert [T.expand(s) for s in back["solutions"]] == [T.expand(s) for s in t["solutions"]]
    for s_ in (t, back):
        for sol in s_["solutions"]:
            sol.pop("lines", None)
    assert _strip(back) == _strip(t)


def test_an_ore_map_is_one_rectangle_per_run_and_mirrors_by_tile():
    rects = T._ore_rects({"name": "iron-ore", "origin": [3, 2], "map": ["..##.#", "####.."]})
    assert [r["area"] for r in rects] == [[[5, 2], [7, 3]], [[8, 2], [9, 3]], [[3, 3], [7, 4]]]
    assert all(r["name"] == "iron-ore" and "map" not in r for r in rects)
    t, m = T.load("miners-2"), T.load("miners-2~mx")
    (x0, _), (x1, _) = t["area"]
    tiles = lambda tk: {(x, y) for r in tk["resource"] for x in range(r["area"][0][0], r["area"][1][0])  # noqa: E731
                        for y in range(r["area"][0][1], r["area"][1][1])}
    assert tiles(m) == {(x0 + x1 - 1 - x, y) for x, y in tiles(t)}


def test_mirror_moves_positions_directions_and_the_goal():
    t = T.load("port-underground~mx")
    (x0, _), (x1, _) = t["area"]
    assert "on the left takes coal" in t["goal"] and "flowing west" in t["goal"] and "on the right" in t["goal"]
    assert "({},4.5)".format(T._fmt(x0 + x1 - 12.5)) in t["goal"]
    base = T.load("port-underground")
    for g, b in zip(t["given"], base["given"]):
        assert g["position"][0] == x0 + x1 - T._pos(b["position"])[0]
        assert g.get("direction") == {"east": "west", "west": "east"}.get(b.get("direction"), b.get("direction"))


def test_shift_moves_everything_and_keeps_directions():
    t, base = T.load("sideload-lane~shift"), T.load("sideload-lane")
    dx, dy = T.SHIFT
    assert t["area"] == [[base["area"][0][0] + dx, base["area"][0][1] + dy], [base["area"][1][0] + dx, base["area"][1][1] + dy]]
    assert f"y={T._fmt(5.5 + dy)}" in t["goal"] and f"({T._fmt(15.5 + dx)},{T._fmt(5.5 + dy)})" in t["goal"]
    assert [g.get("direction") for g in t["given"]] == [g.get("direction") for g in base["given"]]
    assert t["check"][0]["at"] == [15.5 + dx, 5.5 + dy]


def test_a_one_tile_line_keeps_its_way_when_mirrored():
    t = {"area": [[0, 0], [10, 10]], "goal": "", "given": [], "resource": [], "obstacle": [], "check": [],
         "solutions": [{"lines": [{"name": "transport-belt", "from": [2.5, 2.5], "to": [2.5, 2.5]}]}]}
    assert T.expand(T.transform(t, "mx")["solutions"][0]) == [
        {"name": "transport-belt", "position": [7.5, 2.5], "direction": "west"}]


def test_a_fixture_states_its_result_in_a_variant():
    sol = next(s for s in T.load("splitter-merge~mx")["solutions"] if s["name"] == "side-loaded-not-split")
    assert sol["fails_on"] == ["items_in#1", "placed"] and "variant" not in sol
    sol = next(s for s in T.load("splitter-merge~shift")["solutions"] if s["name"] == "side-loaded-not-split")
    assert sol["fails_on"] == ["placed"]


def test_variant_ids():
    assert T.with_variants(["a", "b"], ["mx"]) == ["a", "a~mx", "b", "b~mx"]
    with pytest.raises(ValueError, match="unknown variant"):
        T.load("belt-straight~rot")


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


def test_a_mirror_swaps_a_splitters_priority_side():
    for op in ("mx", "my"):
        ref = next(x for x in T.load(f"splitter-filter~{op}")["solutions"] if x["name"] == "reference")
        assert ref["placements"][0]["output_priority"] == "right"
    ref = next(x for x in T.load("splitter-filter~shift")["solutions"] if x["name"] == "reference")
    assert ref["placements"][0]["output_priority"] == "left"


@pytest.mark.grader
def test_a_splitter_filter_is_set_shown_and_kept_on_reset(g):
    a = T.Attempt(g, T.load("splitter-filter"))
    try:
        bad = a.place([{"name": "splitter", "position": [8.5, 5], "direction": "east", "output_priority": "left",
                        "filter": "no-such-item"}])
        assert "cannot set filter" in bad[0]["error"] and not a.placements()
        ok = a.place([{"name": "splitter", "position": [8.5, 5], "direction": "east", "output_priority": "left",
                       "filter": "iron-ore"}])
        assert ok[0].get("filter") == "iron-ore" and ok[0].get("output_priority") == "left"
        a = a.reset()
        assert a.placements()[0]["filter"] == "iron-ore" and a.placements()[0]["output_priority"] == "left"
        sp = next(e for e in a.view()["entities"] if e["type"] == "splitter")
        assert sp["filter"] == "iron-ore" and sp["out_pri"] == "left"
    finally:
        a.close()


@pytest.mark.grader
def test_every_fixture_fails_for_its_stated_reason():
    # its own grader, on the next port: check_tasks starts one
    assert check_tasks.main([], port=PORT + 2) == 0


def test_a_pi_provider_is_called_at_its_own_endpoint(tmp_path):
    f = tmp_path / "models.json"
    f.write_text(json.dumps({"providers": {
        "axel-qwen4": {"api": "openai-completions", "apiKey": "vllm", "baseUrl": "http://axel:8000/v1/",
                       "models": [{"id": "Qwen4-35B-A3B", "thinkingLevelMap": {"medium": "low"}}]},
        "other": {"api": "anthropic-messages", "baseUrl": "http://x", "models": [{"id": "m"}]}}}))
    assert R.pi_provider("axel-qwen4", f) == ("http://axel:8000/v1", "Qwen4-35B-A3B", "vllm", {"medium": "low"})
    assert R.pi_provider("other", f) is None
    assert R.pi_provider("m5cave:flashnext-oq6e", f) is None
    assert R.pi_provider("x", tmp_path / "missing.json") is None


def test_the_training_export_sends_history_as_the_model_saw_it_and_checks_starts():
    import importlib.util
    spec = importlib.util.spec_from_file_location("export", Path(__file__).resolve().parent.parent / "training/export.py")
    E = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(E)
    log = [{"role": "assistant", "content": None, "reasoning": "think",
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "look", "arguments": {}}}]},
           {"role": "tool", "tool_call_id": "c1", "content": "ok"},
           {"role": "assistant", "content": "done", "reasoning": None}]
    out = E.as_sent(log, "none")
    assert out[0] == {"role": "assistant", "content": "", "reasoning_content": "think",
                      "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "look", "arguments": "{}"}}]}
    assert out[2] == {"role": "assistant", "content": "done"}
    assert E.as_sent(log, "thinking")[0]["content"] == "(My reasoning on this turn:)\nthink"
    assert E.effort_for({"effort": "medium"}, "row") == "low"         # Qwen4 has no medium; axel's map sends low
    assert E.effort_for({"effort": "high"}, "row") == "high"
    assert E.effort_for({"effort": "high"}, "low") == "low"
    start = "(3.5,5.5) inserter facing south [no_power] (given, can't be moved)\n(4.5,5.5) transport-belt facing east"
    later = "(3.5,5.5) inserter facing south [working] (given, can't be moved)"
    assert E.fits("spatial", start, [{"role": "tool", "content": "placed"}, {"role": "tool", "content": later}])
    assert E.fits("spatial", start, [{"role": "tool", "content": later.replace("3.5,5.5", "2.5,5.5")}]) is False
    assert E.fits("spatial", start, [{"role": "tool", "content": "Submitted."}]) is None
    w = "Machines:\n  furnace: stone-furnace at (8,4), status no_fuel\nChests:\n  out: wooden-chest at (11.5,4.5), nothing"
    assert E.fits("workshop", w, [{"role": "user", "content": w.replace("no_fuel", "working")}])
    assert E.fits("workshop", w, [{"role": "user", "content": w.replace("furnace:", "gear-asm:")}]) is False


def test_sft_leaves_the_models_turns_without_thinking_out_of_the_loss():
    import importlib.util
    from dataclasses import dataclass
    spec = importlib.util.spec_from_file_location("sft", Path(__file__).resolve().parent.parent / "training/sft.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)

    @dataclass
    class Seg:                      # the shape of encoding_qwen4.EncodeSegment
        text: str
        allow_special: bool
        trainable: bool
        tag: str

    def turn(thought):
        return ([Seg("<|im_start|>assistant\n", True, False, "asst/role"), Seg("<think>", True, False, "asst/think")]
                + ([Seg(thought, False, True, "asst/think")] if thought else [])
                + [Seg("</think>", True, True, "asst/think"), Seg("<tool_call>...", False, True, "asst/tool"),
                   Seg("<|im_end|>", True, True, "asst/role"), Seg("\n", True, False, "asst/role")])

    def segs():
        return ([Seg("<|im_start|>user\nview<|im_end|>\n", True, False, "user")] + turn("plan the belt") + turn("")
                + [Seg("<|im_start|>tool\nok<|im_end|>\n", True, False, "tool")])

    s = segs()
    assert S.mask_empty_thinking(s, "skip-turn") == (2, 1)
    thought, empty = s[1:8], s[8:14]
    assert [x.trainable for x in thought] == [False, False, True, True, True, True, False]
    assert not any(x.trainable for x in empty)
    s = segs()
    S.mask_empty_thinking(s, "untrain-close")
    assert [x.trainable for x in s[8:14]] == [False, False, False, True, True, False]
    assert s[3].trainable          # a turn that thought keeps its closing tag


@pytest.mark.grader
def test_keep_memory_sends_each_turns_thinking_back_with_it(g):
    class Thinker(FakeModel):
        sent = []

        def chat(self, messages, tools=None):
            self.sent.append([dict(m) for m in messages])
            r = super().chat(messages, tools)
            r["choices"][0]["message"]["reasoning"] = f"thought {len(self.sent)}"
            return r

    for memory, kept in (("keep", True), ("notes", False), ("none", False)):
        model = Thinker([[("look", "{}")], [("submit", "{}")]])
        model.sent = []
        R.run_loop(g, model, T.load("belt-straight"), "grid", "none", 6, [], {}, memory)
        earlier = [m for m in model.sent[-1] if m["role"] == "assistant"]
        assert [m.get("reasoning_content") for m in earlier] == (["thought 1"] if kept else [None]), memory


def test_a_splitter_line_names_the_tiles_it_covers_takes_from_and_outputs_onto():
    """The reference of splitter-split: east-facing at (8.5,5), fed from (7.5,5.5). Left is north when facing east."""
    t = V.splitter_tiles({"x": 8.5, "y": 5}, "east")
    assert t == {"covers": ["(8.5,4.5)", "(8.5,5.5)"], "inputs": ["(7.5,4.5)", "(7.5,5.5)"],
                 "outputs": ["(9.5,4.5)", "(9.5,5.5)"]}
    assert V.splitter_tiles({"x": 5, "y": 8.5}, "south")["outputs"] == ["(5.5,9.5)", "(4.5,9.5)"]   # left is east
    line = V.details({"entities": [{"name": "splitter", "type": "splitter", "position": {"x": 8.5, "y": 5},
                                    "direction": "east"}]})[0]
    assert "takes belts in from tiles (7.5,4.5) (left) and (7.5,5.5) (right)" in line
    assert "the east-facing one at [8.5, 5] takes belts from (7.5,4.5) and (7.5,5.5)" in V.CONVENTIONS


def test_an_empty_chest_says_so_and_the_prompt_gives_the_grades_length():
    line = V.details({"entities": [{"name": "wooden-chest", "type": "container", "position": {"x": 1.5, "y": 1.5}}]})[0]
    assert line.endswith("contents: empty")
    full = V.details({"entities": [{"name": "wooden-chest", "type": "container", "position": {"x": 1.5, "y": 1.5},
                                    "contents": {"iron-plate": 3}}]})[0]
    assert "contents: iron-plate 3" in full and "empty" not in full
    msg = R.P.user_message(T.load("splitter-split"), "VIEW", "loop", "none", 6, 30, "keep")
    assert "runs them from empty for 90 seconds" in msg and "takes only" not in msg
    assert "only the items that machine's recipe needs" in V.CONVENTIONS


def test_the_green_science_goal_names_the_unpowered_rows_in_every_layout():
    assert "between y=0 and y=3" in T.load("green-science")["goal"]
    assert "between y=20 and y=17" in T.load("green-science~my")["goal"]
    assert "between x=1 and x=0" in T.load("green-science~mx")["goal"]


def test_a_full_context_ends_the_attempt_with_what_is_placed(g):
    """The server refusing the next request (context full) used to make an ERROR row with no placements."""
    class Full:
        effort, n = None, 0

        def chat(self, messages, tools=None):
            self.n += 1
            if self.n == 2:
                raise RuntimeError("HTTP 400: b'request (131097 tokens) exceeds the available context size'")
            call = {"id": "c1", "type": "function", "function": {"name": "place", "arguments": json.dumps(
                {"placements": [{"name": "transport-belt", "position": [8.5, 8.5], "direction": "east"}]})}}
            return {"choices": [{"message": {"content": "", "tool_calls": [call]}, "finish_reason": "tool_calls"}]}

    meta: dict = {}
    placed = R.run_loop(g, Full(), T.load("splitter-split"), "grid", "none", 6, [], meta, "keep")
    assert meta["ended"] == "context_full" and meta["turns"] == 1 and len(placed) == 1


def test_drop_old_thinking_keeps_it_on_the_last_turns_only():
    def msgs():
        return [{"role": "system", "content": "s"}] + [
            x for i in range(4) for x in ({"role": "assistant", "content": f"a{i}", "reasoning_content": f"t{i}"},
                                          {"role": "tool", "content": "r"})]
    m = msgs()
    R.drop_old_thinking(m, 0)
    assert m == msgs()
    R.drop_old_thinking(m, 2)
    mine = [x for x in m if x["role"] == "assistant"]
    assert [x.get("reasoning_content") for x in mine] == [None, None, "t2", "t3"]
    assert [x["content"] for x in mine] == ["a0", "a1", "a2", "a3"] and len(m) == 9
