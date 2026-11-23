"""What controllers remember between sessions (sessions themselves start fresh).

Two kinds, with different lifetimes:
  - world notes: facts about this map (where things are, what's broken, who owns what).
    state/<world>/notes/<controller>.jsonl; gone when the world is regenerated.
  - lessons: how the game works, true in any world. Shared by every lead. A lead proposes one
    (pending); the reviewer, as librarian, accepts (optionally rewording), rejects or retires.
    Accepted: agents/shared/lessons.json, rendered to agents/shared/LESSONS.md (a context file).
    Pending and rejected: state/lessons/ (runtime, not committed).

At session start scripts/wake_seed.py writes agents/<controller>/.pi/wake-seed.md from these.
"""

import functools
import json
import re
import threading
import time
import uuid
from pathlib import Path

from driver import ROOT

SHARED = ROOT / "agents" / "shared"
LESSONS_JSON = SHARED / "lessons.json"
LESSONS_MD = SHARED / "LESSONS.md"
LESSON_STATE = ROOT / "state" / "lessons"
MAX_LESSONS = 50
MAX_TEXT = 600


class MemoryError_(Exception):
    pass


_LOCK = threading.RLock()     # gateway tool calls run in parallel threads; writes read-modify-write


def _locked(fn):
    @functools.wraps(fn)
    def wrap(*a, **k):
        with _LOCK:
            return fn(*a, **k)
    return wrap


def _read_jsonl(p: Path) -> list:
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def _write_jsonl(p: Path, rows: list) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
    tmp.replace(p)


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        raise MemoryError_("empty note")
    return t[:MAX_TEXT]


# ------------------------------------------------------------------ world notes
def notes_file(state_dir: Path, controller: str) -> Path:
    return state_dir / "notes" / f"{controller}.jsonl"


def _same(a: str, b: str) -> bool:
    """The same note again (a retry, or a lightly edited repeat): identical start."""
    na, nb = a.lower()[:80], b.lower()[:80]
    return na == nb


@_locked
def add_world_note(state_dir: Path, controller: str, text: str, session: str | None = None) -> dict:
    p = notes_file(state_dir, controller)
    rows = _read_jsonl(p)
    text = _clean(text)
    for r in rows:
        if _same(r["text"], text):              # a repeat replaces the older copy (keeps its id)
            r["text"], r["t"] = text, round(time.time())
            _write_jsonl(p, rows)
            return {"updated": r["id"], "world_notes": len(rows), "note": "same as an existing note; updated it"}
    nid = f"w{max([int(r['id'][1:]) for r in rows] or [0]) + 1}"
    row = {"id": nid, "t": round(time.time()), "text": _clean(text), **({"session": session} if session else {})}
    rows.append(row)
    _write_jsonl(p, rows)
    return {"saved": nid, "world_notes": len(rows)}


@_locked
def forget_world_note(state_dir: Path, controller: str, nid: str) -> dict:
    p = notes_file(state_dir, controller)
    rows = _read_jsonl(p)
    keep = [r for r in rows if r["id"] != nid]
    if len(keep) == len(rows):
        raise MemoryError_(f"no world note {nid} of yours")
    _write_jsonl(p, keep)
    return {"forgot": nid, "world_notes": len(keep)}


def world_notes(state_dir: Path, controller: str | None = None) -> dict:
    d = state_dir / "notes"
    out = {}
    for p in sorted(d.glob("*.jsonl")) if d.exists() else []:
        if controller and p.stem != controller:
            continue
        out[p.stem] = _read_jsonl(p)
    return out


# ------------------------------------------------------------------ lessons
def lessons() -> list:
    return json.loads(LESSONS_JSON.read_text()) if LESSONS_JSON.exists() else []


def pending() -> list:
    return _read_jsonl(LESSON_STATE / "pending.jsonl")


@_locked
def propose_lesson(controller: str, text: str, world: str) -> dict:
    rows = pending()
    for r in rows:
        if _same(r["text"], text):
            return {"proposed": r["id"], "pending": len(rows), "note": "already proposed"}
    nid = "p" + uuid.uuid4().hex[:6]
    rows.append({"id": nid, "t": round(time.time()), "by": controller, "world": world, "text": _clean(text)})
    _write_jsonl(LESSON_STATE / "pending.jsonl", rows)
    return {"proposed": nid, "pending": len(rows),
            "note": "the reviewer accepts lessons into the shared list at its next checkpoint"}


def _render() -> None:
    ls = lessons()
    lines = ["# Lessons", "",
             "Shared by every lead, true in any world. Proposed by the leads (`fac_note` kind=lesson) and",
             "curated by the reviewer. Trust these over your own guesses; if one turns out wrong, say so",
             "in a note and the reviewer will retire it.", ""]
    lines += [f"- **{l['id']}** {l['text']}" for l in ls] or ["- (none yet)"]
    LESSONS_MD.write_text("\n".join(lines) + "\n")


@_locked
def curate(curator: str, accept: list | None = None, reject: list | None = None, retire: list | None = None) -> dict:
    """accept: [{id, text?}] (text rewords it); reject: [{id, reason}]; retire: [{id, reason}] (accepted ones)."""
    pend = {r["id"]: r for r in pending()}
    ls = lessons()
    by_id = {l["id"]: l for l in ls}
    done = {"accepted": [], "rejected": [], "retired": [], "errors": []}
    log = []
    for r in retire or []:
        l = by_id.pop(r.get("id"), None)
        if not l:
            done["errors"].append(f"retire {r.get('id')}: no such lesson")
            continue
        log.append({"action": "retire", "lesson": l, "reason": r.get("reason", ""), "by": curator})
        done["retired"].append(l["id"])
    for r in reject or []:
        p = pend.pop(r.get("id"), None)
        if not p:
            done["errors"].append(f"reject {r.get('id')}: not pending")
            continue
        log.append({"action": "reject", "proposal": p, "reason": r.get("reason", ""), "by": curator})
        done["rejected"].append(p["id"])
    nxt = max([int(i[1:]) for i in by_id] or [0]) + 1
    for r in accept or []:
        p = pend.get(r.get("id"))
        if not p:
            done["errors"].append(f"accept {r.get('id')}: not pending")
            continue
        if len(by_id) >= MAX_LESSONS:
            done["errors"].append(f"accept {p['id']}: the list is full ({MAX_LESSONS}); retire or merge some first")
            continue
        pend.pop(p["id"])
        lid = f"L{nxt}"
        nxt += 1
        by_id[lid] = {"id": lid, "text": _clean(r.get("text") or p["text"]), "by": p["by"], "curated_by": curator,
                      "t": round(time.time()), "from": p["id"]}
        log.append({"action": "accept", "proposal": p, "as": by_id[lid], "by": curator})
        done["accepted"].append(lid)
    SHARED.mkdir(parents=True, exist_ok=True)
    LESSONS_JSON.write_text(json.dumps(list(by_id.values()), indent=1) + "\n")
    _render()
    _write_jsonl(LESSON_STATE / "pending.jsonl", list(pend.values()))
    LESSON_STATE.mkdir(parents=True, exist_ok=True)
    with (LESSON_STATE / "decisions.jsonl").open("a") as f:
        for e in log:
            f.write(json.dumps({"t": round(time.time()), **e}) + "\n")
    return {**done, "lessons": len(by_id), "still_pending": len(pend)}


# ------------------------------------------------------------------ declared rebuilds
# A lead tearing something down to rebuild it says so first, so a drop in the numbers reads as
# planned work, not a failure (the user, 2026-11-22). state/<world>/rebuilds.json.

def _rebuilds_file(state_dir: Path) -> Path:
    return state_dir / "rebuilds.json"


def rebuilds(state_dir: Path, active_only: bool = True) -> list:
    p = _rebuilds_file(state_dir)
    rows = json.loads(p.read_text()) if p.exists() else []
    now = time.time()
    out = []
    for r in rows:
        if active_only and r["state"] != "active":
            continue
        age = (now - r["started"]) / 60
        out.append({**r, "age_min": round(age), "overdue": bool(r.get("eta_min")) and age > r["eta_min"] * 1.5})
    return out


@_locked
def rebuild_start(state_dir: Path, by: str, what: str, why: str, expect: str, needs: str = "",
                  area: list | None = None, eta_min: float | None = None) -> dict:
    p = _rebuilds_file(state_dir)
    rows = json.loads(p.read_text()) if p.exists() else []
    rid = f"r{len(rows) + 1}"
    row = {"id": rid, "by": by, "what": _clean(what), "why": _clean(why), "expect": _clean(expect),
           "needs": str(needs or "")[:MAX_TEXT], "area": area, "eta_min": eta_min, "started": round(time.time()),
           "state": "active"}
    rows.append(row)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rows, indent=1))
    return row


@_locked
def rebuild_done(state_dir: Path, by: str, rid: str, result: str, abandoned: bool = False) -> dict:
    p = _rebuilds_file(state_dir)
    rows = json.loads(p.read_text()) if p.exists() else []
    for r in rows:
        if r["id"] == rid and r["state"] == "active":
            if r["by"] != by and by != "operator":
                raise MemoryError_(f"{rid} is {r['by']}'s rebuild")
            r.update({"state": "abandoned" if abandoned else "done", "result": _clean(result),
                      "ended": round(time.time()), "minutes": round((time.time() - r["started"]) / 60)})
            p.write_text(json.dumps(rows, indent=1))
            return r
    raise MemoryError_(f"no active rebuild {rid}")


def in_area(area: list | None, x: float, y: float) -> bool:
    if not area:
        return False
    (a, b) = area
    return min(a["x"], b["x"]) <= x <= max(a["x"], b["x"]) and min(a["y"], b["y"]) <= y <= max(a["y"], b["y"])
