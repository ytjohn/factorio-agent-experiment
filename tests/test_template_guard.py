"""The template guard (scripts/template_guard.py): inside a built block template only moves toward the plan pass.
Run: .venv/bin/python tests/test_template_guard.py"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plans as PL  # noqa: E402
import template_guard as TG  # noqa: E402

TMP = Path(tempfile.mkdtemp())
PL.PLANS = TMP / "plans.json"
# block NN53 is x 0..49, y 400..449 (scripts/blocks.py); a plan from a playbook template placed there
PLAN = {"id": "template-p1-labs-1", "template": "p1-labs", "top_left": {"x": 3, "y": 403}, "created_tick": 1,
        "items": [{"name": "transport-belt", "pos": {"x": 10.5, "y": 410.5}, "direction": 0},
                  {"name": "inserter", "pos": {"x": 11.5, "y": 410.5}, "direction": 12},
                  {"name": "fast-inserter", "pos": {"x": 12.5, "y": 410.5}, "direction": 4, "filters": ["iron-plate"]},
                  {"name": "assembling-machine-2", "pos": {"x": 20.5, "y": 420.5}, "direction": 0,
                   "recipe": "iron-gear-wheel"}]}
PL.PLANS.write_text(json.dumps({PLAN["id"]: PLAN}))


def chk(tool, **a):
    return TG.check(TMP, "lead-a", tool, a)


def test_placing():
    assert chk("place", entity="transport-belt", position={"x": 10.5, "y": 410.5}, direction="north") is None
    assert chk("place", entity="transport-belt", position={"x": 10.5, "y": 410.5}, direction="east")   # off-plan turn
    assert chk("place", entity="wooden-chest", position={"x": 30.5, "y": 430.5})                    # foreign
    assert chk("place", entity="wooden-chest", position={"x": 60.5, "y": 430.5}) is None             # another block
    assert chk("place", entity="wooden-chest", position={"x": 0.5, "y": 430.5}) is None              # the street
    assert chk("place", entity="medium-electric-pole", position={"x": 30.5, "y": 430.5}) is None     # poles are free
    assert chk("place_belt", waypoints=[{"x": 5.5, "y": 405.5}, {"x": 9.5, "y": 405.5}])             # a belt in it


def test_pickup_rotate_filters():
    assert chk("pickup", entity="inserter", position={"x": 11.5, "y": 410.5})                        # a template part
    assert chk("pickup", entity="wooden-chest", position={"x": 30.5, "y": 430.5}) is None            # foreign: fine
    assert chk("rotate", entity="inserter", position={"x": 11.5, "y": 410.5}, direction="west") is None
    assert chk("rotate", entity="inserter", position={"x": 11.5, "y": 410.5}, direction="north")
    assert chk("rotate", entity="inserter", position={"x": 11.5, "y": 410.5})                        # a blind quarter turn
    assert chk("set_inserter_filter", position={"x": 11.5, "y": 410.5}, items=["coal"])              # template: none
    assert chk("set_inserter_filter", position={"x": 12.5, "y": 410.5}, items=["iron-plate"]) is None
    assert chk("set_recipe", entity="assembling-machine-2", position={"x": 20.5, "y": 420.5}, recipe="iron-gear-wheel") is None
    assert chk("set_recipe", entity="assembling-machine-2", position={"x": 20.5, "y": 420.5}, recipe="pipe")


def test_rebuild_and_operator_are_exempt():
    assert TG.check(TMP, "operator", "pickup", {"entity": "inserter", "position": {"x": 11.5, "y": 410.5}}) is None
    (TMP / "rebuilds.json").write_text(json.dumps([{"id": "r1", "by": "lead-a", "state": "active",
                                                    "area": [{"x": 0, "y": 400}, {"x": 49, "y": 449}]}]))
    try:
        assert chk("pickup", entity="inserter", position={"x": 11.5, "y": 410.5}) is None
        assert TG.check(TMP, "lead-b", "pickup", {"entity": "inserter", "position": {"x": 11.5, "y": 410.5}})
    finally:
        (TMP / "rebuilds.json").unlink()



def test_footprint_is_the_block_placed_in():
    """sa-2: p1-smelting-iron-a in NN34 has top_left (-101,-51), on the street of NN23: the guard and the playbook
    must still see NN34 (the plan's middle, or its recorded block)."""
    plan = {"template": "p1-smelting-iron-a", "top_left": {"x": -101, "y": -51}}
    assert TG.footprint(plan) == [-98, -48, -52, -2]
    assert TG.footprint({**plan, "block": "NN34"}) == [-98, -48, -52, -2]


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
