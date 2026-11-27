"""Job chains ('then'): validation of the steps a lead queues on one body (live behaviour: sa-2 harness test)."""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gateway_core as GC  # noqa: E402

G = SimpleNamespace(tools={t.name: t for t in GC._TOOLS})


def steps(then, body="agent_1"):
    return GC.Gateway._chain_steps(G, "lead-a", body, then)


def refused(then, word):
    try:
        steps(then)
    except GC.ToolError as exc:
        assert word in str(exc), str(exc)
        return
    assert False, f"accepted {then}"


def test_valid_chain_strips_prefix_and_nested_then():
    out = steps([{"tool": "fac_build_plan", "args": {"plan_id": "p1", "then": [{"tool": "goto"}]}},
                 {"tool": "goto", "args": {"x": 1, "y": 2}}])
    assert out == [{"tool": "build_plan", "args": {"plan_id": "p1"}}, {"tool": "goto", "args": {"x": 1, "y": 2}}]
    assert steps(None) == [] and steps([]) == []


def test_refusals():
    refused([{"tool": "chat", "args": {"text": "hi"}}], "not a job or read tool")
    refused([{"tool": "right_now", "args": {}}], "not a job or read tool")
    refused([{"tool": "trace_belt", "args": {}}], "missing fields")
    refused([{"tool": "goto", "args": {"x": 1}}], "missing fields")
    refused([{"tool": "goto", "args": {"x": 1, "y": 2, "body": "agent_2"}}], "one body")
    refused([{"tool": "goto", "args": {"x": 1, "y": 2}}] * (GC.CHAIN_MAX + 1), "at most")
    refused({"tool": "goto"}, "list")


def test_reads_are_chain_steps():
    out = steps([{"tool": "goto", "args": {"x": 1, "y": 2}}, {"tool": "fac_trace_belt", "args": {"position": {"x": 1, "y": 2}}}])
    assert out[1] == {"tool": "trace_belt", "args": {"position": {"x": 1, "y": 2}}}


class FakeGW:
    """_continue_chain against fakes: reads run inline, the next job starts with them in its summary."""
    def __init__(self):
        self.tools = G.tools
        self.calls, self.started, self.woken = [], [], []

    def call(self, c, tool, args):
        self.calls.append(tool)
        if tool == "check_ports":
            raise GC.ToolError("bad_args", "no such template")
        return {"tiles": 12}

    def require_lease(self, c, b):
        pass

    def start_job(self, c, t, args, chain=None, chain_done=None):
        self.started.append((t.name, chain, chain_done))

    def emit(self, to, cls, kind, **p):
        self.woken.append(p["job"])


def _job(chain):
    return SimpleNamespace(state="done", chain=chain, chain_done=[], controller="lead-b", body="agent_3")


VIEW = {"id": "j1", "tool": "place_underground", "state": "done", "secs": 2, "result": {}}


def test_reads_run_inline_then_the_next_job_starts():
    g = FakeGW()
    ok = GC.Gateway._continue_chain(g, _job([{"tool": "trace_belt", "args": {"position": {}}},
                                             {"tool": "goto", "args": {"x": 1, "y": 2}}]), VIEW)
    assert ok and g.calls == ["trace_belt"] and not g.woken
    name, rest, done = g.started[0]
    assert name == "goto" and rest == [] and [d["tool"] for d in done] == ["place_underground", "trace_belt"]
    assert done[1]["read"] == {"tiles": 12}


def test_chain_ending_on_reads_wakes_once_with_them():
    g = FakeGW()
    ok = GC.Gateway._continue_chain(g, _job([{"tool": "trace_belt", "args": {"position": {}}},
                                             {"tool": "check_ports", "args": {"template": "x"}}]), VIEW)
    assert ok and not g.started and len(g.woken) == 1
    ch = g.woken[0]["chain"]
    assert ch["all_done"] and [d["state"] for d in ch["done"]] == ["done", "done", "failed"]


def test_step_view_is_short():
    v = GC._step_view({"id": "j1", "tool": "build_plan", "state": "done", "secs": 4,
                       "result": {"built_now": 3, "still_missing": {}, "inventory": {"x": 1}, "connections": {}}})
    assert v == {"id": "j1", "tool": "build_plan", "state": "done", "secs": 4, "built_now": 3, "still_missing": {}}


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
