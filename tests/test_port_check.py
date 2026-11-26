import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import port_check as PC  # noqa: E402

PORT = {"name": "coal-in", "x": -197.5, "y": -40.5, "flow": "east", "dir": "in", "carries": ["coal"]}


def walk(**kw):
    return {"direction": 4, "tiles": 30, "items": {}, "joins": [], "ends": [], "sources": [], **kw}


def test_fed():
    assert PC.classify(PORT, walk(items={"coal": 40}))["state"] == "fed"


def test_wrong_item_names_the_join_and_either_lane_is_fine():
    r = PC.classify(PORT, walk(items={"coal": 40, "copper-ore": 3}, joins=[
        {"x": -207.5, "y": -40.5, "kind": "transport-belt",
         "from": [{"x": -207.5, "y": -41.5, "items": {"copper-ore": 3}}, {"x": -208.5, "y": -40.5, "items": {"coal": 5}}]}]))
    assert r["state"] == "wrong_item" and r["foreign"] == ["copper-ore"]
    assert "(-207.5,-40.5)" in r["where"][0] and "copper-ore" in r["where"][0]


def test_drill_on_mixed_ore_is_named():
    r = PC.classify(PORT, walk(sources=[{"kind": "mining-drill", "x": 1, "y": 2, "status": "working",
                                         "mines": ["coal", "copper-ore"]}]))
    assert r["state"] == "wrong_item" and "drill at (1,2)" in r["where"][0]


def test_unpaired_exit_says_where_the_entrance_goes():
    r = PC.classify(PORT, walk(tiles=1, ends=[{"x": -197.5, "y": -40.5, "d": 4, "kind": "underground-belt",
                                               "unpaired": True}]))
    assert r["state"] == "unfed" and "entrance=(-202.5,-40.5)" in r["fix"]


def test_wrong_direction_and_missing():
    assert PC.classify(PORT, walk(direction=12))["state"] == "wrong_direction"
    assert PC.classify(PORT, {"missing": True})["state"] == "no_belt"


def test_unpowered_drills_point_at_medium_poles():
    r = PC.classify(PORT, walk(sources=[{"kind": "mining-drill", "x": 1, "y": 2, "status": "no_power", "mines": ["coal"]}]))
    assert r["state"] == "empty" and "medium" in r["fix"]
    assert PC.short({"template": "t", "fed": 0, "of": 1, "ports": [r]})["drills_unpowered"] == 1
