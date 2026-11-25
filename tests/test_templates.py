"""Templates from blueprint books (scripts/templates.py, scripts/import_book.py), without the game.
Run: .venv/bin/python tests/test_templates.py"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import templates as TP  # noqa: E402
import import_book as IB  # noqa: E402

SIZES = {"stone-furnace": [2, 2], "inserter": [1, 1], "transport-belt": [1, 1], "roboport": [4, 4],
         "small-lamp": [1, 1], "small-electric-pole": [1, 1], "constant-combinator": [1, 1]}


class FakeDriver:
    """Answers the two Lua queries templates make: entity sizes and which entities the force can make."""
    def __init__(self, locked=("roboport",)):
        self.locked = set(locked)

    def lua(self, code):
        names = json.loads(code.split("[==[")[1].split("]==]")[0])
        if "tile_width" in code:
            return {n: SIZES.get(n, [1, 1]) for n in names}
        return {n: n not in self.locked for n in names}


BP = {"label": "test", "snap-to-grid": {"x": 50, "y": 50}, "absolute-snapping": True,
      "position-relative-to-grid": {"x": 25, "y": 25}, "tiles": [{"name": "stone-path", "position": {"x": 0, "y": 0}}],
      "entities": [
          {"entity_number": 1, "name": "stone-furnace", "position": {"x": 11, "y": 11}},
          {"entity_number": 2, "name": "inserter", "position": {"x": 9.5, "y": 10.5}, "direction": 4},
          {"entity_number": 3, "name": "small-electric-pole", "position": {"x": 3.5, "y": 3.5}},
          {"entity_number": 4, "name": "small-electric-pole", "position": {"x": 8.5, "y": 3.5}},
          {"entity_number": 5, "name": "roboport", "position": {"x": 0, "y": 0}},
          {"entity_number": 6, "name": "small-lamp", "position": {"x": 5.5, "y": 5.5}},
          {"entity_number": 7, "name": "constant-combinator", "position": {"x": 1.5, "y": 20.5}}],
      "wires": [[3, 5, 4, 5], [3, 5, 5, 5]]}


def test_encode_roundtrip():
    s = TP.encode(BP)
    assert TP.decode(s) == BP and TP.decode_any(s) == {"blueprint": BP}


def test_buildable_leaves_out_locked_decoration_tiles_and_snapping():
    bp, skipped = TP.buildable(FakeDriver(), BP)
    assert sorted(e["name"] for e in bp["entities"]) == ["inserter", "small-electric-pole", "small-electric-pole", "stone-furnace"]
    assert skipped == {"roboport (not researched yet)": 1, "small-lamp (decoration/label)": 1,
                       "constant-combinator (decoration/label)": 1}
    assert "tiles" not in bp and "snap-to-grid" not in bp and "absolute-snapping" not in bp
    assert bp["wires"] == [[3, 5, 4, 5]]                    # the wire to the left-out roboport is gone
    bp2, _ = TP.buildable(FakeDriver(locked=()), BP)        # once researched, the roboport is laid too
    assert "roboport" in {e["name"] for e in bp2["entities"]}


def test_block_template_lands_on_the_block_corner():
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d)
        (lib / "blk.toml").write_text(f'name = "blk"\ntitle = "t"\nsize = [46, 46]\nblock = true\nstring = {json.dumps(TP.encode(BP))}\n')
        old = TP.LIB, TP.AGENT_LIB
        TP.LIB, TP.AGENT_LIB = lib, lib / "agents"
        try:
            pw = TP.plan_world(FakeDriver(), "blk", block="NN83")        # NN83: x 150..199, y -100..-51
            spots = {e["name"]: (e["x"], e["y"]) for e in pw["world"]}
            assert spots["stone-furnace"] == (161, -89) and spots["inserter"] == (159.5, -89.5)
            assert pw["corner"] == [150, -100]
            for bad in ({}, {"at": {"x": 0, "y": 0}}):
                try:
                    TP.plan_world(FakeDriver(), "blk", **bad)
                    raise AssertionError(bad)
                except TP.A.ActionError as e:
                    assert "block" in str(e)
        finally:
            TP.LIB, TP.AGENT_LIB = old


def test_import_finds_the_ports():
    book = TP.decode_any((ROOT / "tmp" / "nilaus-city-block-20.txt").read_text())
    by = {bp.get("label"): bp for bp in IB.walk(book)}
    for label, sel in IB.SELECTION.items():
        found = {(x, y) for x, y, *_ in IB.edge_belts(by[label])}
        assert set(sel["ports"]) <= found, (label, set(sel["ports"]) - found)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            if name == "test_import_finds_the_ports" and not (ROOT / "tmp" / "nilaus-city-block-20.txt").exists():
                print("skip", name, "(no book in tmp/)")
                continue
            fn()
            print("ok", name)
