"""Check every workshop task's fixtures in the game: the reference solution passes, and each wrong solution fails
for its stated reason (`fails_on`, the checks that fail, as `kind#i`) with the stated number of failed steps
(`errors`, default 0; a job that ends stuck counts as one). A solution's steps are orders (`{body, walk = ...}`) or
jobs (`{body, job = {steps, repeat, stop_when}}`), all given at the start.

    .venv/bin/python workshop/check_tasks.py [task ...] [--port 34313]
"""

import argparse
import sys
import time

import shop as W


def run_solution(g, t: dict, sol: dict) -> tuple[dict, list[str]]:
    a = W.Attempt(g, t)
    try:
        for s in sol["steps"]:
            if "job" in s:
                a.give_job(s["body"], s["job"])
            else:
                a.order(s["body"], {k: v for k, v in s.items() if k != "body"})
        while any(b["queue"] or b.get("job") for b in a.bodies.values()) and a.used() < a.budget:
            a.advance()
        failed = [f"{b['name']}: {e['result']}" for b in a.bodies.values() for e in b["log"] if e["status"] == "failed"]
        failed += [f"{b['name']}: job {j['name']} {j['status']}: {j['why']}" for b in a.bodies.values()
                   for j in b["jobs"] if j["status"] == "stuck"]
        return a.grade(), failed
    finally:
        a.close()


def main(ids: list[str], port: int = 34313) -> int:
    ids = ids or W.all_tasks()
    bad = 0
    t0 = time.time()
    with W.Instance(port=port, rcon_port=port - 6982, mods=W.MODS) as g:
        for tid in ids:
            t = W.load(tid)
            for sol in t["solutions"]:
                r, failed = run_solution(g, t, sol)
                fails = sorted(f"{c['kind']}#{c['i']}" for c in r["checks"] if not c["ok"])
                want = sorted(sol.get("fails_on", []))
                ok = fails == want and len(failed) == sol.get("errors", 0)
                credit = f"  credit {r['credit'][0]}/{r['credit'][1]}" if r["credit"] else ""
                print(f"{'ok ' if ok else 'BAD'} {tid}:{sol['name']:<20} fails {fails or '-'} (want {want or '-'})  "
                      f"failed steps {len(failed)} (want {sol.get('errors', 0)})  {r['ticks'] / 60:.1f} s{credit}")
                for f in failed:
                    print(f"      {f}")
                bad += not ok
    print(f"{'all fixtures as stated' if not bad else f'{bad} fixture(s) not as stated'} in {time.time() - t0:.0f} s")
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("tasks", nargs="*")
    ap.add_argument("--port", type=int, default=34313)
    a = ap.parse_args()
    sys.exit(main(a.tasks, a.port))
