#!/usr/bin/env python3
"""The grader's own test: every task's reference solution passes and every wrong one fails for the stated reason.

Partial-credit checks (`credit = true`) don't count toward fails_on; a solution can state how many it earns
(`credit = 3`). A wrong solution names the checks it must fail (`fails_on = ["lanes_split"]`; a kind the task uses twice is
numbered, `lane_only#2`); failing a different check, or
passing, is wrong. Any solution placing with errors is wrong unless it states how many (`placement_errors = 1`), so a
broken fixture can't pass as a geometry test.

Every task is checked in its variants too (mirrored, shifted: task.VARIANTS), so the transform is tested by the
same fixtures. `--base` checks the tasks as written only; an id with a variant (`sideload-lane~mx`) is checked as is.

    .venv/bin/python spatial/check_tasks.py [--base] [task ...]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import task as T  # noqa: E402
from instance import Instance  # noqa: E402


def main(ids: list[str], port: int = 34297, variants=T.VARIANTS) -> int:
    bad = 0
    base = [i for i in ids if "~" not in i] or ([] if ids else T.all_tasks())
    ids = T.with_variants(base, list(variants)) + [i for i in ids if "~" in i]
    with Instance(port=port, rcon_port=port - 6982) as g:
        for tid in ids:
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
                kinds = [c["kind"] for c in t["check"]]      # a kind used twice is named with its number: lane_only#2
                failed = sorted({c["kind"] + (f"#{c['i']}" if kinds.count(c["kind"]) > 1 else "")
                                 for c in res["checks"]
                                 if not c.get("ok") and not c.get("credit") and c["kind"] != "within_budget"}
                                | ({"within_budget"} if any(c["kind"] == "within_budget" and not c.get("ok")
                                                            for c in res["checks"]) else set()))
                problems = []
                if got != sol["expect"]:
                    problems.append(f"{got}, expected {sol['expect']}")
                if sol["expect"] == "fail":
                    want = sorted(set(sol.get("fails_on") or []))
                    if not want:
                        problems.append("no fails_on stated")
                    elif failed != want:
                        problems.append(f"failed on {failed}, expected {want}")
                if "credit" in sol and res["credit"] and res["credit"][0] != sol["credit"]:
                    problems.append(f"partial credit {res['credit'][0]}/{res['credit'][1]}, expected {sol['credit']}")
                if len(errs) != sol.get("placement_errors", 0):
                    problems.append(f"{len(errs)} placement errors, expected {sol.get('placement_errors', 0)}: "
                                    + "; ".join(str(e.get("error")) for e in errs)[:200])
                bad += bool(problems)
                why = "; ".join(f"{c['kind']}: {({k: v for k, v in c.items() if k not in ('i', 'kind', 'ok')})}"
                                for c in res["checks"] if not c.get("ok"))
                print(f"{'BAD' if problems else 'ok '} {tid}/{sol['name']}: {got} on {failed or '-'}"
                      + (f" credit {res['credit'][0]}/{res['credit'][1]}" if res["credit"] else "")
                      + (f" | {' / '.join(problems)}" if problems else "") + (f" | {why}"[:300] if why else ""))
    print("all good" if not bad else f"{bad} wrong")
    return 1 if bad else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    sys.exit(main([a for a in args if a != "--base"], variants=() if "--base" in args else T.VARIANTS))
