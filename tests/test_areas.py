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
        assert data["areas"]["old"]["stage"] == "retired" and data["areas"]["new"]["stage"] == "active"
        assert AR.in_retired(data, 5, 5) and not AR.in_retired(data, 25, 5)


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
    a = {"name": "g", "stage": "active", "mode": "replace",
         "decisions": [{"t": 50, "choice": "replace", "at_review": True}],
         "history": [{"t": 100 + i, "session": i, "status": "assisted", "repairs_this_session": 4} for i in range(1, 6)]}
    assert AR.sessions_without_unattended(a) == 5 and not AR.review_due(a)


def test_job_counts():
    jobs = [{"t": 10, "tool": "deposit", "state": "done", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "deposit", "state": "failed", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "upkeep", "state": "done", "args": {}, "result": {"details": [{"at": {"x": 1, "y": 1}}]}},
            {"t": 10, "tool": "place_belt", "state": "done", "args": {"waypoints": [{"x": 50, "y": 5}, {"x": 5, "y": 5}]}},
            {"t": 1, "tool": "insert", "state": "done", "args": {"position": {"x": 5, "y": 5}}},
            {"t": 10, "tool": "insert", "state": "done", "args": {"position": {"x": 50, "y": 50}}}]
    assert AR.job_counts(jobs, [[0, 0, 10, 10]], 5, AR.MANUAL) == {"deposit": 1, "upkeep": 1}
    assert AR.job_counts(jobs, [[0, 0, 10, 10]], 5, AR.REPAIR) == {"place_belt": 1}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
