"""City blocks (scripts/blocks.py) and areas defined by them, without the game.
Run: .venv/bin/python tests/test_blocks.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import areas as AR  # noqa: E402
import blocks as BK  # noqa: E402

T = {"iron-plate": 30.0}


def test_names():
    assert BK.block_at(0, 0) == "NN55" and BK.block_at(-0.5, -0.5) == "NN44"
    assert BK.block_at(60, -80) == "NN63" and BK.block_at(120, -170) == "NN71"
    for bx in (-135, -1, 0, 7, 124):
        for by in (-135, -3, 0, 124):
            assert BK.parse(BK.name_of(bx, by)) == (bx, by)
    assert BK.parse("nn53") == (0, -2)
    assert BK.block_at(250, 0) == "ON05" and BK.block_at(500, 0) == "ON55"   # the next field east
    for bad in ("N53", "NN5", "N153", "1N53"):
        try:
            BK.parse(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_streets_and_boxes():
    assert BK.on_street(0.5, 25) and BK.on_street(48.5, 25) and BK.on_street(50, -49.5)
    assert not BK.on_street(2.5, 25) and not BK.on_street(47.5, 47.5)
    assert BK.interior("NN53") == [2, -98, 48, -52]
    assert BK.area_boxes(["NN73"]) == [[102, -98, 148, -52]]
    assert BK.area_boxes(["NN73", "NN74"]) == [[102, -98, 148, -2]]     # the road between is the area's
    assert BK.area_boxes(["NN84", "NN73", "NN83", "NN74"]) == [[102, -98, 198, -2]]   # 2x2, any order
    for bad in (["NN73", "NN75"], ["NN73", "NN84"], [], ["NN73", "NN83", "NN74"], ["NN73", "NN73"],
                ["NN71", "NN72", "NN73", "NN74", "NN75"]):
        try:
            BK.area_boxes(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_entity_kinds():
    assert BK.entity_kind("transport-belt") == BK.entity_kind("fast-underground-belt") == "logistic"
    assert BK.entity_kind("medium-electric-pole") == BK.entity_kind("pipe-to-ground") == "logistic"
    assert BK.entity_kind("burner-mining-drill") == BK.entity_kind("electric-mining-drill") == "mining"
    for m in ("stone-furnace", "assembling-machine-1", "burner-inserter", "wooden-chest", "loader", "lab"):
        assert BK.entity_kind(m) == "machine", m


def _world(d, enforce="warn"):
    s = BK.load(d)
    s["enforce"] = enforce
    s["kinds"] = {"NN53": "starter", "NN61": "bus", "NN62": "bus"}
    BK.save(d, s)


def test_placement_rule():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _world(d)
        AR.define(d, "lead-a", "smelt", "Smelting", T, None, "lead-a", [], [], "active", None, blocks=["NN73"])
        data = AR.load(d)
        s = BK.load(d)
        P = lambda c, items: BK.problems(s, data, c, items)
        assert P("lead-a", [("stone-furnace", 120.5, -75.5)]) == []                   # own block
        assert P("lead-a", [("stone-furnace", 20.5, -75.5)]) == []                    # starter
        assert P("lead-a", [("stone-furnace", 1, -75.5)]) == []                       # starter, streets included
        assert P("lead-a", [("transport-belt", 60.5, -160.5), ("small-electric-pole", 50.5, -75.5)]) == []
        assert P("lead-a", [("electric-mining-drill", 60.5, -175.5)]) == []           # drills go where the ore is
        assert "bus" in P("lead-a", [("assembling-machine-1", 60.5, -175.5)])[0]
        assert "street" in P("lead-a", [("stone-furnace", 101, -75.5)])[0]
        assert "belongs to area smelt (lead-a)" in P("lead-b", [("stone-furnace", 120.5, -75.5)])[0]
        assert "not one of your areas' blocks" in P("lead-a", [("stone-furnace", 170.5, -75.5)])[0]
        # one line per block, not per entity
        many = [("stone-furnace", 170.5 + i, -75.5) for i in range(20)]
        assert len(P("lead-a", many)) == 1
        s["enforce"] = "off"
        assert P("lead-a", many) == []


def test_define_by_blocks():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _world(d)
        for blocks, word in ((["NN61"], "bus"), (["NN53"], "starter"), (["NN73", "NN75"], "rectangle")):
            try:
                AR.define(d, "lead-a", "x", "X", T, None, "lead-a", [], [], "active", None, blocks=blocks)
                raise AssertionError(blocks)
            except ValueError as e:
                assert word in str(e), (blocks, e)
        r = AR.define(d, "lead-a", "smelt", "Smelting", T, None, "lead-a", [], [], "active", None, blocks=["nn73"])
        assert r["blocks"] == ["NN73"] and r["boxes"] == [[102.0, -98.0, 148.0, -52.0]]
        try:
            AR.define(d, "lead-b", "gears", "Gears", T, None, "lead-b", [], [], "active", None, blocks=["NN73"])
            raise AssertionError("a claimed block")
        except ValueError as e:
            assert "belongs to area smelt" in str(e)
        # boxes: only inside the starter district once the rules are on
        try:
            AR.define(d, "lead-b", "gears", "Gears", T, [[150, -75, 160, -65]], "lead-b", [], [], "active", None)
            raise AssertionError("boxes outside the starter")
        except ValueError as e:
            assert "blocks" in str(e)
        AR.define(d, "lead-b", "patch", "Patch", T, [[10, -75, 20, -65]], "lead-b", [], [], "active", None)
        # a new area with neither asks for blocks
        try:
            AR.define(d, "lead-b", "nothing", "N", T, None, "lead-b", [], [], "active", None)
            raise AssertionError("no blocks")
        except ValueError as e:
            assert "blocks" in str(e)
        # a replacement in another block is beside it, not over it
        AR.define(d, "lead-a", "smelt-2", "S2", T, None, "lead-a", [], [], None, "smelt", blocks=["NN74"])
        assert AR.load(d)["areas"]["smelt"]["replaced_by"] == "smelt-2"


def test_retire_only_by_switch():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _world(d)
        AR.define(d, "lead-a", "smelt", "Smelting", T, None, "lead-a", [], [], "active", None, blocks=["NN73"])
        try:
            AR.define(d, "lead-a", "smelt", None, None, None, None, None, None, "retired", None)
            raise AssertionError("a lead retiring an area directly")
        except ValueError as e:
            assert "switch" in str(e)
        AR.define(d, "operator", "smelt", None, None, None, None, None, None, "retired", None)
        assert AR.load(d)["areas"]["smelt"]["stage"] == "retired"
        assert "NN73" not in BK.claims(AR.load(d))                  # retired: its blocks are free again


def test_archive_when_empty():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _world(d)
        AR.define(d, "op", "old", "Old", T, [[10, -75, 20, -65]], "lead-a", [], [], "active", None)
        AR.define(d, "operator", "old", None, None, None, None, None, None, "retired", None)
        real_measure, real_standing = AR.measure, AR._standing
        try:
            AR.measure = lambda d_, sd, **k: {}
            AR._standing = lambda d_, data, names: {n: 3 for n in names}
            AR.record(None, d)
            assert AR.load(d)["areas"]["old"]["stage"] == "retired"
            AR._standing = lambda d_, data, names: {n: 0 for n in names}
            AR.record(None, d)
        finally:
            AR.measure, AR._standing = real_measure, real_standing
        data = AR.load(d)
        assert data["areas"]["old"]["stage"] == "archived"
        assert not AR.in_retired(data, 15, -70)                     # the ground is no longer exempt
        assert AR.assessments(d) == []
        try:
            AR.define(d, "lead-a", "old", None, None, [[0, 0, 1, 1]], None, None, None, None, None)
            raise AssertionError("an archived name")
        except ValueError as e:
            assert "archived" in str(e)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
