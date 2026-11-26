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
    refused([{"tool": "playbook", "args": {"action": "next"}}], "not a job tool")
    refused([{"tool": "goto", "args": {"x": 1}}], "missing fields")
    refused([{"tool": "goto", "args": {"x": 1, "y": 2, "body": "agent_2"}}], "one body")
    refused([{"tool": "goto", "args": {"x": 1, "y": 2}}] * (GC.CHAIN_MAX + 1), "at most")
    refused({"tool": "goto"}, "list")


def test_step_view_is_short():
    v = GC._step_view({"id": "j1", "tool": "build_plan", "state": "done", "secs": 4,
                       "result": {"built_now": 3, "still_missing": {}, "inventory": {"x": 1}, "connections": {}}})
    assert v == {"id": "j1", "tool": "build_plan", "state": "done", "secs": 4, "built_now": 3, "still_missing": {}}


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
