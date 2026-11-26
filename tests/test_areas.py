"""Production-area judgement (scripts/areas.py), without the game. Run: .venv/bin/python tests/test_areas.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import areas as AR  # noqa: E402

T = {"logistic-science-pack": 5.0}


def test_classify():
    clean = [{"status": "assisted", "hands": {}}]
    assert AR.classify({"logistic-science-pack": 4.5}, T, 0, clean)["status"] == "unattended"
    # no hands now, but bodies stocked it in the window before (or no window before): not yet sustained
    assert AR.classify({"logistic-science-pack": 4.5}, T, 0, [{"status": "assisted", "hands": {"deposit": 3}}])["status"] == "assisted"
    assert AR.classify({"logistic-science-pack": 4.5}, T, 0, [])["status"] == "assisted"
    assert AR.classify({"logistic-science-pack": 4.5}, T, 3, [])["status"] == "assisted"
    assert AR.classify({"logistic-science-pack": 2.0}, T, 0, [])["status"] == "below_target"
    assert AR.classify({"logistic-science-pack": 0.5}, T, 0, [])["status"] == "stalled"
    # worked before, not now: regressed (and stays until it works again)
    hist = [{"status": "assisted"}, {"status": "regressed"}]
    assert AR.classify({"logistic-science-pack": 1.0}, T, 0, hist)["status"] == "regressed"
    assert AR.classify({"logistic-science-pack": 5.0}, T, 0, hist + [{"status": "assisted", "hands": {}}])["status"] == "unattended"
    # every product must reach its share
    two = {"iron-plate": 10.0, "copper-plate": 10.0}
    assert AR.classify({"iron-plate": 12, "copper-plate": 3}, two, 0, [])["status"] == "below_target"
    c = AR.classify({"logistic-science-pack": 5.0}, T, 0, clean, stage="commissioning")
    assert c["status"] == "commissioning" and c["running"] == "unattended"


def test_review_and_decisions():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        data = AR.load(d)
        a = data["areas"]["g"]
        # two sessions with repairs, never unattended -> review due
        a["history"] = [{"t": 100, "session": 1, "status": "assisted", "repairs_this_session": 4},
                        {"t": 200, "session": 2, "status": "stalled", "repairs_this_session": 2}]
        AR.save(d, data)
        a = AR.load(d)["areas"]["g"]
        assert AR.sessions_without_unattended(a) == 2 and AR.review_due(a)
        assert "REDESIGN REVIEW DUE" in AR.assess(a)
        # a decision restarts the count
        AR.decide(d, "lead-b", "g", "repair", "the feed chest was the only fault; belting it now")
        a = AR.load(d)["areas"]["g"]
        assert AR.sessions_without_unattended(a) == 0 and not AR.review_due(a)
        # the repair was chosen at the review: one session to reach unattended
        assert a["decisions"][-1]["at_review"] and AR.review_threshold(a) == 1
        a["history"].append({"t": 10 ** 12, "session": 3, "status": "assisted", "repairs_this_session": 5})
        assert not AR.review_due(a, current_session=3)       # session 3 in progress: not judged yet
        assert AR.review_due(a, current_session=4)           # session 3 finished without unattended: due again
        # a session with an unattended checkpoint doesn't count
        a["history"].append({"t": 10 ** 12 + 1, "session": 3, "status": "unattended", "repairs_this_session": 5})
        assert AR.sessions_without_unattended(a, 4) == 0 and not AR.review_due(a, 4)


def test_repair_outside_a_review_gets_two_sessions():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        AR.decide(d, "lead-b", "g", "repair", "nothing was due; one inserter missing at the feed")
        a = AR.load(d)["areas"]["g"]
        assert not a["decisions"][-1]["at_review"] and AR.review_threshold(a) == AR.REVIEW_AFTER


def test_prior_counts_until_a_decision():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        data = AR.load(d)
        data["areas"]["g"]["prior"] = {"repair_sessions_without_unattended": 5, "note": "prior note"}
        AR.save(d, data)
        a = AR.load(d)["areas"]["g"]
        assert AR.review_due(a)
        text = AR.assess(a)
        assert "not measured yet" in text and "prior note" in text and "REDESIGN REVIEW DUE" in text
        assert AR.short(a).endswith("REDESIGN REVIEW DUE")


def test_replace_and_switch():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "old", "Old", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        AR.define(d, "lead-b", "new", "New", T, [[20, 0, 30, 10]], "lead-b", [], [], None, "old")
        data = AR.load(d)
        assert data["areas"]["new"]["stage"] == "commissioning"
        try:
            AR.switch(d, "lead-b", "new")
            raise AssertionError("switch before unattended must fail")
        except ValueError:
            pass
        data["areas"]["new"]["history"] = [{"t": 1, "status": "commissioning", "running": "unattended"}]
        AR.save(d, data)
        # commissioning records its running state as status 'commissioning': switch reads `running`
        try:
            AR.switch(d, "lead-b", "new")
        except ValueError as exc:
            raise AssertionError(f"switch should accept an unattended commissioning area: {exc}")
        data = AR.load(d)
        # the name moves to the new area; the old one is kept as old-old-<date>, retired
        assert "new" not in data["areas"] and data["areas"]["old"]["stage"] == "active"
        assert data["areas"]["old"]["boxes"] == [[20.0, 0.0, 30.0, 10.0]] and data["areas"]["old"]["was"] == "new"
        gone = [n for n in data["areas"] if n.startswith("old-old-")]
        assert len(gone) == 1 and data["areas"][gone[0]]["stage"] == "retired"
        assert AR.in_retired(data, 5, 5) and not AR.in_retired(data, 25, 5)
        assert AR.area_at(data, 25, 5) == "old"


def test_repair_closed_after_a_review_repair():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        data = AR.load(d)
        data["areas"]["g"]["decisions"] = [{"t": 50, "by": "lead-b", "choice": "repair", "why": "x" * 20, "at_review": True}]
        data["areas"]["g"]["history"] = [{"t": 100, "session": 1, "status": "assisted", "repairs_this_session": 3}]
        AR.save(d, data)
        a = AR.load(d)["areas"]["g"]
        assert AR.review_due(a) and AR.repair_closed(a) and "REPAIR CLOSED" in AR.assess(a)
        try:
            AR.decide(d, "lead-b", "g", "repair", "one more try at the feed chest")
            raise AssertionError("repair should be refused")
        except ValueError as e:
            assert "replace" in str(e)
        AR.decide(d, "lead-b", "g", "replace", "build a belt-fed section beside it")
        assert AR.load(d)["areas"]["g"]["mode"] == "replace"


def test_review_repair_that_worked_reopens_repair():
    """Ran unattended after a repair at a review, then broke down: normal two sessions, repair allowed."""
    a = {"name": "g", "stage": "active", "mode": "repair",
         "decisions": [{"t": 50, "choice": "repair", "at_review": True}],
         "history": [{"t": 100, "session": 1, "status": "unattended", "repairs_this_session": 2},
                     {"t": 200, "session": 2, "status": "regressed", "repairs_this_session": 3}]}
    assert not AR.repair_closed(a) and AR.review_threshold(a) == AR.REVIEW_AFTER and not AR.review_due(a)
    a["history"].append({"t": 300, "session": 3, "status": "regressed", "repairs_this_session": 3})
    assert AR.review_due(a) and not AR.repair_closed(a)


def test_no_review_while_being_replaced():
    """Mode replace: repairs keep the old area running while the new one is built, with no review."""
    a = {"name": "g", "stage": "active", "mode": "replace", "replaced_by": "g2", "products": T,
         "decisions": [{"t": 50, "by": "lead-b", "why": "parallel section", "choice": "replace", "at_review": True, "session": 1}],
         "history": [{"t": 100 + i, "session": i, "status": "assisted", "repairs_this_session": 4} for i in range(1, 6)]}
    assert AR.sessions_without_unattended(a) == 5 and not AR.review_due(a, 9)
    assert not AR.replacement_missing(a) and "REPLACEMENT NOT DEFINED" not in AR.assess(a, session=9)


def test_replace_without_a_replacement():
    """Session 29: replace chosen, nothing defined, old area hand-fed all session with no review."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "session.json").write_text('{"started": 1000}')
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        AR.decide(d, "lead-b", "g", "replace", "build green-science-2 beside the old row, fully automated")
        data = AR.load(d)
        a = data["areas"]["g"]
        dec_t = a["decisions"][-1]["t"]
        assert a["decisions"][-1]["session"] == 1000
        assert not AR.replacement_missing(a)                 # no checkpoint since the decision yet
        a["history"].append({"t": dec_t + 60, "session": 1000, "status": "regressed", "repairs_this_session": 2,
                             "hands": {"deposit": 9}})
        AR.save(d, data)
        a = AR.load(d)["areas"]["g"]
        assert AR.replacement_missing(a) and not AR.review_due(a, 1000)
        assert "REPLACEMENT NOT DEFINED" in AR.assess(a, session=1000)
        assert AR.short(a, 1000).endswith("REPLACEMENT NOT DEFINED")
        # the next session: the review comes back; replace again is refused (define it), repair is open
        assert AR.review_due(a, 2000) and "REPLACE NOT STARTED" in AR.assess(a, session=2000)
        (d / "session.json").write_text('{"started": 2000}')
        try:
            AR.decide(d, "lead-b", "g", "replace", "still going to replace it next session")
            raise AssertionError("replace again with nothing defined should be refused")
        except ValueError as e:
            assert "fac_area define" in str(e)
        # defining the replacement ends it: no flag, no review
        AR.define(d, "lead-b", "g2", "Green 2", T, [[20, 0, 30, 10]], "lead-b", [], [], None, "g")
        a = AR.load(d)["areas"]["g"]
        assert a["replaced_by"] == "g2" and not AR.replacement_missing(a) and not AR.review_due(a, 2000)
        assert "Being replaced by g2" in AR.assess(a, session=2000)
        # a retired replacement no longer counts
        data = AR.load(d)
        data["areas"]["g2"]["stage"] = "retired"
        AR.save(d, data)
        assert AR.load(d)["areas"]["g"].get("replaced_by") is None


def test_replace_while_repair_closed_keeps_it_closed():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "session.json").write_text('{"started": 1000}')
        AR.define(d, "op", "g", "Green", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        data = AR.load(d)
        a = data["areas"]["g"]
        a["decisions"] = [{"t": 10, "by": "lead-b", "choice": "repair", "why": "x" * 20, "at_review": True}]
        a["history"] = [{"t": 20, "session": 500, "status": "assisted", "repairs_this_session": 3}]
        AR.save(d, data)
        assert AR.repair_closed(AR.load(d)["areas"]["g"])
        AR.decide(d, "lead-b", "g", "replace", "repair is closed; building the parallel section")
        a = AR.load(d)["areas"]["g"]
        assert a["decisions"][-1]["repair_closed"] and AR.repair_closed(a)
        try:
            AR.decide(d, "lead-b", "g", "repair", "changed my mind, one more patch will do it")
            raise AssertionError("repair should stay closed after a replace made while it was closed")
        except ValueError:
            pass
        # the stale review offers only the definition
        a["history"].append({"t": a["decisions"][-1]["t"] + 60, "session": 1000, "status": "regressed"})
        assert AR.review_due(a, 2000) and "or choose repair" not in AR.review_text(a)
        # once it runs unattended, repair is open again
        a["history"].append({"t": a["decisions"][-1]["t"] + 120, "session": 1000, "status": "unattended"})
        assert not AR.repair_closed(a)


def test_define_lists_every_missing_field():
    with tempfile.TemporaryDirectory() as d:
        try:
            AR.define(Path(d), "lead-a", "", None, None, None, None, None, None, "commissioning", None)
            raise AssertionError("should refuse")
        except ValueError as e:
            assert "name" in str(e) and "products" in str(e) and "boxes" in str(e)


def test_replacement_must_not_overlap():
    """Session 30: green-science-2 was drawn over green's own lab-corner machines and measured them."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "session.json").write_text('{"started": 1000}')
        AR.define(d, "op", "g", "Green", T, [[60, 0, 80, 20], [20, 0, 26, 6]], "lead-b", [], [], "active", None)
        try:
            AR.define(d, "lead-b", "g2", "Green 2", T, [[18, -3, 31, 7]], "lead-b", [], [], None, "g")
            raise AssertionError("an overlapping replacement should be refused")
        except ValueError as e:
            assert "overlap" in str(e)
        assert "g2" not in AR.load(d)["areas"]
        # touching edges is fine: beside, not over
        AR.define(d, "lead-b", "g2", "Green 2", T, [[26, 0, 36, 6]], "lead-b", [], [], None, "g")
        assert AR.load(d)["areas"]["g"]["replaced_by"] == "g2"
        # one drawn over the old area before the rule (written straight into the state) is flagged, doesn't count
        data = AR.load(d)
        data["areas"]["g2"]["boxes"] = [[18, -3, 31, 7]]
        data["areas"]["g"]["mode"] = "replace"
        data["areas"]["g"]["decisions"] = [{"t": 10, "by": "lead-b", "choice": "replace", "why": "x" * 20,
                                            "at_review": True, "session": 1000}]
        data["areas"]["g"]["history"] = [{"t": 20, "session": 1000, "status": "regressed"}]
        data["areas"]["g2"]["history"] = [{"t": 20, "session": 1000, "status": "commissioning", "running": "unattended",
                                           "rates": {"logistic-science-pack": 5}}]
        AR.save(d, data)
        data = AR.load(d)
        g, g2 = data["areas"]["g"], data["areas"]["g2"]
        assert g2["overlaps_replaced"] and g["overlapped_by"] == "g2" and not g.get("replaced_by")
        assert AR.replacement_missing(g) and AR.review_due(g, 2000)
        assert "OVERLAPS g" in AR.assess(g2, session=2000) and "READY TO SWITCH" not in AR.assess(g2, session=2000)
        assert "OVERLAPS g" in AR.short(g2, 2000)
        try:
            AR.switch(d, "lead-b", "g2")
            raise AssertionError("switch should be refused while overlapping")
        except ValueError as e:
            assert "overlap" in str(e)
        # moving its boxes clear of the old area makes it count
        AR.define(d, "lead-b", "g2", None, None, [[30, 0, 40, 6]], None, None, None, None, None)
        g = AR.load(d)["areas"]["g"]
        assert g["replaced_by"] == "g2" and not AR.replacement_missing(g)


def test_workshop_and_mall_kinds():
    """A workshop is hand-fed by design: never judged unattended, never reviewed. Neither it nor a mall feeds science."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "ws", "Workshop", {"inserter": 20}, [[0, 0, 10, 10]], "lead-a", [], [], "active", None,
                  kind="workshop")
        AR.define(d, "op", "mall", "Mall", {"transport-belt": 20}, [[20, 0, 30, 10]], "lead-a", [], [], "active", None,
                  kind="mall")
        AR.define(d, "op", "green", "Green", T, [[40, 0, 50, 10]], "lead-b", [], [], "active", None)
        try:
            AR.define(d, "op", "x", "X", T, [[60, 0, 70, 10]], "lead-b", [], [], "active", None, kind="shop")
            raise AssertionError("bad kind")
        except ValueError:
            pass
        try:
            AR.define(d, "op", "g2", "G2", T, [[80, 0, 90, 10]], "lead-b", [], [], None, "green", kind="workshop")
            raise AssertionError("a replacement can't be a workshop")
        except ValueError:
            pass
        assert AR.classify({"inserter": 30}, {"inserter": 20}, 9, [], "active", "workshop") == \
            {"status": "workshop", "running": "making", "share": None}
        assert AR.classify({"inserter": 0}, {"inserter": 20}, 0, [], "active", "workshop")["running"] == "idle"
        data = AR.load(d)
        ws = data["areas"]["ws"]
        ws["history"] = [{"t": 100 + i, "session": i, "status": "workshop", "running": "making",
                          "repairs_this_session": 4, "hands": {"workshop_load": 3}} for i in range(1, 5)]
        assert not AR.review_due(ws, 99)
        assert "Hand-fed by design" in AR.assess(ws, session=99)
        # carrying construction items into science is flagged; plates are not
        jobs = [{"t": 50, "tool": "deposit", "state": "done", "args": {"position": {"x": 45, "y": 5}, "item": "inserter", "count": 30}},
                {"t": 50, "tool": "insert", "state": "done", "args": {"position": {"x": 45, "y": 5}, "item": "iron-plate", "count": 50}},
                {"t": 50, "tool": "deposit", "state": "done", "args": {"position": {"x": 25, "y": 5}, "item": "inserter", "count": 9}}]
        assert AR.construction_fed(jobs, data["areas"]["green"], 0, data) == {"inserter": 30}
        assert AR.construction_fed(jobs, data["areas"]["mall"], 0, data) == {}       # only science areas
        g = data["areas"]["green"]
        g["history"] = [{"t": 60, "status": "assisted", "rates": {"logistic-science-pack": 5}, "hands": {"deposit": 1},
                         "construction_fed": {"inserter": 30}, "machines": {}}]
        assert "CONSTRUCTION ITEMS CARRIED IN: inserter 30" in AR.assess(g)
        m = data["areas"]["mall"]
        m["leaks"] = 2
        m["history"] = [{"t": 60, "status": "assisted", "rates": {"transport-belt": 20}, "hands": {}, "machines": {}}]
        assert "2 inserters put its output onto a belt or out of the area" in AR.assess(m)


def test_commissioning_only_for_replacements():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        r = AR.define(d, "lead-a", "circuits", "C", T, [[0, 0, 10, 10]], "lead-a", [], [], "commissioning", None)
        assert r["stage"] == "active"
        AR.define(d, "op", "old", "Old", T, [[20, 0, 30, 10]], "lead-b", [], [], "active", None)
        r = AR.define(d, "lead-b", "new", "New", T, [[40, 0, 50, 10]], "lead-b", [], [], "commissioning", "old")
        assert r["stage"] == "commissioning"


def test_job_counts():
    jobs = [{"t": 10, "tool": "deposit", "state": "done", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "deposit", "state": "failed", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "upkeep", "state": "done", "args": {}, "result": {"details": [{"at": {"x": 1, "y": 1}}]}},
            {"t": 10, "tool": "place_belt", "state": "done", "args": {"waypoints": [{"x": 50, "y": 5}, {"x": 5, "y": 5}]}},
            {"t": 1, "tool": "insert", "state": "done", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "insert", "state": "done", "args": {"position": {"x": 50, "y": 50}}}]
    assert AR.job_counts(jobs, [[0, 0, 10, 10]], 5, AR.MANUAL) == {"deposit": 1, "upkeep": 1}
    assert AR.job_counts(jobs, [[0, 0, 10, 10]], 5, AR.REPAIR) == {"place_belt": 1}


def test_commissioning_deadline_and_abandon():
    """Sessions 33-38: five replacements sat in commissioning for 35-64 checkpoints with zero output."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "session.json").write_text('{"started": 3000}')
        AR.define(d, "op", "old", "Old", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        AR.define(d, "lead-b", "new", "New", T, [[20, 0, 30, 10]], "lead-b", [], [], None, "old")
        data = AR.load(d)
        a = data["areas"]["new"]
        a["history"] = [{"t": 1100, "session": 1000, "status": "commissioning", "running": "stalled"}]
        assert not AR.commissioning_overdue(a, 3000)          # one finished session
        a["history"].append({"t": 2100, "session": 2000, "status": "commissioning", "running": "stalled"})
        assert AR.commissioning_overdue(a, 3000) and AR.review_due(a, 3000)
        assert "COMMISSIONING OVERDUE" in AR.review_text(a)
        a["history"].append({"t": 2200, "session": 2000, "status": "commissioning", "running": "unattended"})
        assert not AR.commissioning_overdue(a, 3000)          # it ran: no review
        a["history"].pop()
        AR.save(d, data)
        r = AR.decide(d, "lead-b", "new", "replace", "never ran in two sessions; the old row is the better base")
        assert r["abandoned"] and AR.load(d)["areas"]["new"]["stage"] == "retired"


def test_one_replacement_per_product_and_no_replacing_a_replacement():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        AR.define(d, "op", "old", "Old", T, [[0, 0, 10, 10]], "lead-b", [], [], "active", None)
        AR.define(d, "op", "old2", "Old 2", T, [[40, 0, 50, 10]], "lead-a", [], [], "active", None)
        AR.define(d, "lead-b", "new", "New", T, [[20, 0, 30, 10]], "lead-b", [], [], None, "old")
        try:
            AR.define(d, "lead-a", "new2", "New 2", T, [[60, 0, 70, 10]], "lead-a", [], [], None, "old2")
            raise AssertionError("a second replacement for the same product must be refused")
        except ValueError as exc:
            assert "one replacement per product" in str(exc)
        try:
            AR.define(d, "lead-a", "new3", "New 3", T, [[80, 0, 90, 10]], "lead-a", [], [], None, "new")
            raise AssertionError("replacing a replacement must take the operator")
        except ValueError as exc:
            assert "operator" in str(exc)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
