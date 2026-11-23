#!/usr/bin/env python3
"""Write agents/<controller>/.pi/wake-seed.md before a controller starts (a fresh session).

  python3 scripts/wake_seed.py lead-a [--world sa-1]

The seed is what the controller remembers of this world: its own world notes, the other
controllers' notes, its last checkpoint report and the reviewer's latest review. Shared lessons
(any world) are a separate context file, agents/shared/LESSONS.md. See scripts/memory.py.
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from driver import ROOT  # noqa: E402
import memory as M  # noqa: E402

OWN_NOTES = 12      # the seed is in every call's context: ~500 chars a note (session 16: 27k-char seed)
OTHER_NOTES = 6
OPERATOR_NOTES = 10


def _last(p: Path, pred, n=1) -> list:
    if not p.exists():
        return []
    rows = []
    for line in p.read_text().splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if pred(r):
            rows.append(r)
    return rows[-n:]


def _ago(t: float) -> str:
    h = (time.time() - t) / 3600
    return f"{h * 60:.0f} min ago" if h < 1 else f"{h:.1f} h ago" if h < 48 else f"{h / 24:.0f} days ago"


def seed(controller: str, world: str) -> str:
    sd = ROOT / "state" / world
    out = [f"# Where you left off ({world})", "",
           "Your session starts fresh; this is what you wrote down last time, plus the latest reports. "
           "World notes are facts about THIS map; write new ones with `fac_note` (kind=world) and drop "
           "stale ones with `fac_forget_note`. Lessons about the game in general are in LESSONS.md.", ""]
    notes = M.world_notes(sd)
    mine = notes.pop(controller, [])
    out.append("## Your world notes")
    out += [f"- {n['id']}: {n['text']}" for n in mine[-OWN_NOTES:]] or ["- (none yet: write some this session)"]
    if len(mine) > OWN_NOTES:
        out.append(f"- ({len(mine) - OWN_NOTES} older notes not shown: fac_notes lists them; fac_forget_note the stale ones)")
    for other, rows in sorted(notes.items()):
        if rows:
            head = "Notes from the human operator (trust these)" if other == "operator" else f"{other}'s world notes (latest)"
            out += ["", f"## {head}"] + [f"- {n['text']}" for n in rows[-(OPERATOR_NOTES if other == "operator" else OTHER_NOTES):]]
    rbs = M.rebuilds(sd)
    if rbs:
        out += ["", "## Rebuilds in progress (declared with fac_rebuild_start)"]
        for r in rbs:
            who = "yours" if r["by"] == controller else r["by"] + "'s"
            out.append(f"- {r['id']} ({who}, started {r['age_min']} min ago{', OVERDUE' if r['overdue'] else ''}): "
                       f"{r['what']}. Expect: {r['expect']}." + (f" Needs: {r['needs']}." if r.get("needs") else ""))
        out.append("Carry on with yours, or close it with fac_rebuild_done.")
    rep = _last(sd / "reports.jsonl", lambda r: r.get("from") == controller)
    if rep:
        r = rep[0]
        out += ["", f"## Your last checkpoint report ({_ago(r['t'])})", r["summary"], f"Next: {r['next_improvement']}"]
    rev = _last(sd / "reviews.jsonl", lambda r: True)
    if rev:
        r = rev[0]
        out += ["", f"## The reviewer's latest review ({_ago(r['t'])})", r["assessment"]]
        out += [f"- {i.get('owner')}: {i.get('change')}" for i in r.get("improvements") or []]
    if controller == "reviewer":
        p = M.pending()
        out += ["", f"## Lessons waiting for you to curate: {len(p)}",
                "You are the librarian: at each checkpoint, fac_curate_lessons the pending ones (see AGENTS.md)."]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("controller")
    cur = ROOT / "data" / "current-save"
    ap.add_argument("--world", default=Path(cur.read_text().strip()).stem if cur.exists() else "dev")
    a = ap.parse_args()
    p = ROOT / "agents" / a.controller / ".pi" / "wake-seed.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(seed(a.controller, a.world))
    print(f"wrote {p}")


if __name__ == "__main__":
    main()
