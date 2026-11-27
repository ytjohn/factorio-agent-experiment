#!/usr/bin/env python3
"""The grader's own test: every task's reference solution passes and every wrong one fails.

    .venv/bin/python spatial/check_tasks.py [task ...]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import task as T  # noqa: E402
from instance import Instance  # noqa: E402


def main(ids: list[str]) -> int:
    bad = 0
    with Instance() as g:
        for tid in ids or T.all_tasks():
            t = T.load(tid)
            if not t["solutions"]:
                print(f"{tid}: NO SOLUTIONS")
                bad += 1
            for sol in t["solutions"]:
                a = T.Attempt(g, t)
                errs = [r for r in a.place(T.expand(sol)) if r.get("error")]
                a.run()
                res = a.grade()
                a.close()
                got = "pass" if res["passed"] else "fail"
                ok = got == sol["expect"]
                bad += not ok
                why = "; ".join(f"{c['kind']}: {({k: v for k, v in c.items() if k not in ('i', 'kind', 'ok')})}"
                                for c in res["checks"] if not c.get("ok"))
                print(f"{'ok ' if ok else 'BAD'} {tid}/{sol['name']}: {got} (expected {sol['expect']})"
                      + (f" placement errors {len(errs)}" if errs else "") + (f" | {why}"[:300] if why else ""))
    print("all good" if not bad else f"{bad} wrong")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
