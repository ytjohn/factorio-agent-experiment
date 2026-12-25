#!/usr/bin/env python3
"""A model's dev-split screen against a bar: prints solved by stage and attempt, exits 0 if the total reaches --min.

    .venv/bin/python sokoban/screen.py flo-qwen4-q8-sok-C --min 126

Reads sokoban/results/*-<model>-oneshot-*dev*.jsonl (the one-shot dev runs of exactly that model). Made for a
queue line: `screen.py <model> --min N && <the full test run>` (training/queue.sh).
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--min", type=int, required=True, help="solved attempts needed to pass")
    a = ap.parse_args()
    rows = []
    for f in sorted(glob.glob(str(HERE / "results" / "*dev*.jsonl"))):
        rows += [r for r in map(json.loads, Path(f).read_text().splitlines())
                 if r["model"] == a.model and r["mode"] == "oneshot" and r["split"] == "dev"
                 and r.get("prompt", "sokoban-prompt-1") == "sokoban-prompt-1"]   # not the --answer spaced arm
    if not rows:
        print(f"no dev rows for {a.model}", file=sys.stderr)
        return 2
    by = collections.Counter()
    for r in rows:
        by[(r["stage"], r["repeat"])] += bool(r["solved"])
    reps = sorted({r["repeat"] for r in rows})
    for st in sorted({r["stage"] for r in rows}):
        n = len({r["puzzle_id"] for r in rows if r["stage"] == st})
        print(f"{st} ({n}): " + ", ".join(str(by[(st, k)]) for k in reps))
    total = sum(by.values())
    errors = sum(r["solved"] is None for r in rows)
    print(f"{a.model}: {total} of {len(rows)} attempts solved" + (f" ({errors} not counted)" if errors else "")
          + f"; bar {a.min}: {'PASS' if total >= a.min else 'below'}")
    return 0 if total >= a.min else 1


if __name__ == "__main__":
    sys.exit(main())
