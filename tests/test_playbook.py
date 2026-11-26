"""The playbook templates (scripts/split_phase.py) and step-to-block mapping (scripts/playbook.py), without the game.
Run: .venv/bin/python tests/test_playbook.py"""
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import blocks as BK  # noqa: E402
import playbook as PB  # noqa: E402
import templates as TP  # noqa: E402

DIR = ROOT / "blueprints" / "playbook"


def test_every_step_is_a_template_inside_its_block():
    for st in PB.steps():
        t = TP.load(st["template"])
        assert t["block"] and max(t["size"]) <= 50
        for e in TP.decode(t["string"])["entities"]:
            assert 0 <= e["position"]["x"] <= 50 and 0 <= e["position"]["y"] <= 50, (st["template"], e)


def test_every_port_says_what_it_carries_and_where_it_goes():
    for f in sorted(DIR.glob("p[12]-*.toml")):
        t = tomllib.loads(f.read_text())
        for p in t.get("ports", []):
            assert p["carries"], (f.name, p)
            assert p.get("to") or p.get("from"), (f.name, p)


def test_neighbour_ports_pair_up_across_the_street():
    """An out port's underground entrance and the next block's in port are one pair: 5 tiles apart, same flow."""
    t = {f.stem: tomllib.loads(f.read_text()) for f in DIR.glob("p1-*.toml")}
    for name, a in t.items():
        ax, ay = a["place"]
        for p in a.get("ports", []):
            other = t.get(p.get("to", ""))
            if p["dir"] != "out" or not other or "underground" not in p.get("note", ""):
                continue
            bx, by = other["place"]
            wx, wy = ax * 50 + p["x"], ay * 50 + p["y"]
            match = [q for q in other["ports"] if q["dir"] == "in" and q["flow"] == p["flow"]
                     and abs(bx * 50 + q["x"] - wx) + abs(by * 50 + q["y"] - wy) == 5]
            assert match, (name, p)


def test_anchor_maps_steps_to_blocks():
    with tempfile.TemporaryDirectory() as d:
        r = PB.set_anchor(Path(d), "NN53", "test")
        ax, ay = BK.parse("NN53")
        for tpl, blk in r["blocks"].items():
            if "place" not in TP.load(tpl):
                assert blk is None                        # chosen per world (the steam block)
                continue
            col, row = TP.load(tpl)["place"]
            assert BK.parse(blk) == (ax + col, ay + row)
        assert r["blocks"]["p1-bus-b"] == "NN53"          # the bus at row 0 is the anchor



def test_steam_block_is_chosen_per_world():
    with tempfile.TemporaryDirectory() as d:
        PB.set_anchor(Path(d), "NN23", "test")
        assert PB.block_of(PB.state(Path(d)), "nilaus-steam-power") is None
        PB.set_block(Path(d), "nilaus-steam-power", "nm48", "test")
        assert PB.block_of(PB.state(Path(d)), "nilaus-steam-power") == "NM48"
        try:
            PB.set_block(Path(d), "p1-bus-b", "NN50", "test")
            assert False, "a laid-out step's block can't be moved"
        except ValueError:
            pass


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
