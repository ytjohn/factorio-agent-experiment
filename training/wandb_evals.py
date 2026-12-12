# /// script
# requires-python = ">=3.11"
# dependencies = ["weave>=0.54"]
# ///
"""Log graded harness runs to W&B Weave as evaluations, so they can be compared and shared.

One evaluation per results file (a run). Its model is the model as named in training/models.toml (the results use
local aliases: otari routes, pi providers, local servers), with its quant and host, plus the harness settings: e.g.
"Qwen4-35B-A3B FP8 @axel vLLM / grid-loop-none-mem-notes". The alias and those parts are kept as the model's
metadata. Its dataset is the set of tasks the run
attempted, named by harness, count and a hash of the task list, so runs on the same tasks share a dataset and line up
under Evals -> Compare. Each attempt is a prediction: inputs task/base/variant, trial index the repeat, output the
row's stats, scores `passed` (bool) and `checks` (the fraction of grade checks met).

The results were computed earlier, so Weave records no token counts of its own: they are in each output, and
their totals in the summary.

Without --push it only prints what it would log. Runs already logged are kept in training/data/wandb-logged.json
and skipped.

    uv run training/wandb_evals.py --since 20261210                       # dry run
    doppler run -p ytnoc -c prd --only-secrets WANB_API_KEY -- uv run training/wandb_evals.py --since 20261210 --push
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LEDGER = HERE / "data" / "wandb-logged.json"
MODELS = tomllib.loads((HERE / "models.toml").read_text())

SETTINGS = ("view", "mode", "rules", "loops", "memory", "arm", "check_in", "effort")
BULK = {"run", "model", "task", "base", "variant", "repeat", "passed", "prompt", "commit"} | set(SETTINGS)


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", s).strip("-")


def runs(since: str, match: list[str]) -> list[dict]:
    out = []
    for kind in ("spatial", "workshop"):
        for jl in sorted((ROOT / kind / "results").glob("*.jsonl")):
            name = jl.stem
            if since and name[:8] < since:
                continue
            if match and not any(m in name for m in match):
                continue
            rows = [json.loads(x) for x in jl.read_text().splitlines() if x.strip()]
            rows = [r for r in rows if r.get("passed") is not None]       # harness errors aren't graded
            if rows:
                out.append({"harness": kind, "run": name, "rows": rows})
    return out


def config(run: str, alias: str) -> str:
    """The harness settings: the run name without its timestamp and model alias."""
    rest = run.split("-", 1)[1] if re.match(r"\d{8}T\d{6}-", run) else run
    for a in (alias, alias.replace(":", "_").replace("/", "_"), alias.replace(":", "-").replace("/", "-")):
        if rest.startswith(a + "-"):
            return rest[len(a) + 1:]
    return rest


def model_ref(run: str, row: dict) -> dict:
    alias = row["model"]
    m = MODELS.get(alias, {})
    name = m.get("model") or alias
    label = " ".join(x for x in (name, m.get("quant")) if x) + (f" @{m['where'].split(',')[0]}" if m.get("where") else "")
    settings = config(run, alias)
    return {"name": f"{label} / {settings}",
            "metadata": {"alias": alias, "model": name, "quant": m.get("quant", ""), "where": m.get("where", ""),
                         "settings": settings}}


def task_rows(rows: list[dict]) -> list[dict]:
    seen = {}
    for r in rows:
        seen.setdefault(r["task"], {"task": r["task"], "base": r.get("base") or r["task"].split("~")[0],
                                    "variant": r.get("variant") or ""})
    return [seen[t] for t in sorted(seen)]


def dataset_name(harness: str, tasks: list[dict]) -> str:
    h = hashlib.sha256("\n".join(t["task"] for t in tasks).encode()).hexdigest()[:6]
    return f"{harness}-{len(tasks)}tasks-{h}"


def checks_frac(r: dict) -> float:
    cs = r.get("checks") or []
    return sum(1 for c in cs if c.get("ok")) / len(cs) if cs else float(bool(r["passed"]))


def describe(run: dict) -> dict:
    rows = run["rows"]
    tasks = task_rows(rows)
    first = rows[0]
    return {
        "name": run["run"],
        "model": model_ref(run["run"], first),
        "dataset": dataset_name(run["harness"], tasks),
        "tasks": tasks,
        "attributes": {"harness": run["harness"], "run": run["run"], "model": first["model"],
                       "model_name": model_ref(run["run"], first)["metadata"]["model"],
                       "prompt": first.get("prompt"), "commit": first.get("commit"),
                       **{k: first[k] for k in SETTINGS if first.get(k) is not None}},
        "passed": sum(1 for r in rows if r["passed"]),
        "attempts": len(rows),
    }


def summary(rows: list[dict]) -> dict:
    tot = lambda k: sum(r.get(k) or 0 for r in rows)          # noqa: E731
    return {"attempts": len(rows), "passed": sum(1 for r in rows if r["passed"]),
            "pass_rate": sum(1 for r in rows if r["passed"]) / len(rows),
            "tokens_in": tot("in"), "tokens_out": tot("out"), "tokens_reasoning": tot("reasoning"),
            "secs": round(tot("secs"), 1), "turns_mean": tot("turns") / len(rows)}


def push(run: dict, d: dict) -> str:
    import weave
    from weave import EvaluationLogger

    ds = weave.Dataset(name=d["dataset"], rows=d["tasks"])
    ev = EvaluationLogger(name=d["name"], model=d["model"], dataset=ds, eval_attributes=d["attributes"],
                          scorers=["passed", "checks"])
    for r in run["rows"]:
        out = {k: v for k, v in r.items() if k not in BULK}
        inputs = {"task": r["task"], "base": r.get("base") or r["task"].split("~")[0], "variant": r.get("variant") or ""}
        pred = ev.log_prediction(inputs=inputs, output=out, example_id=r["task"], trial_index=r.get("repeat"))
        pred.log_score(scorer="passed", score=bool(r["passed"]))
        pred.log_score(scorer="checks", score=checks_frac(r))
        pred.finish()
    ev.log_summary(summary(run["rows"]))
    return ev.ui_url if isinstance(ev.ui_url, str) else ev.ui_url()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default="factorio", help="W&B project ([entity/]project; default factorio)")
    ap.add_argument("--since", default="", help="only runs from this date on (YYYYMMDD)")
    ap.add_argument("--runs", default="", help="comma-separated parts of run names to keep")
    ap.add_argument("--again", action="store_true", help="log runs already logged once more")
    ap.add_argument("--push", action="store_true", help="send them (default: print what would be sent)")
    a = ap.parse_args()

    done = json.loads(LEDGER.read_text()) if LEDGER.is_file() else {}
    todo = [r for r in runs(a.since, [m for m in a.runs.split(",") if m]) if a.again or r["run"] not in done]
    for r in todo:
        d = describe(r)
        print(f"{d['model']['name']:70} {d['passed']:>3}/{d['attempts']:<3} {d['dataset']}")
    print(f"{len(todo)} runs, {sum(len(r['rows']) for r in todo)} attempts"
          + ("" if a.push else " (dry run; --push to send)"))
    if not a.push or not todo:
        return 0

    key = os.environ.get("WANDB_API_KEY") or os.environ.get("WANB_API_KEY")
    if not key:
        print("no WANDB_API_KEY (or WANB_API_KEY) in the environment; run it under doppler", file=sys.stderr)
        return 2
    os.environ["WANDB_API_KEY"] = key
    import weave
    client = weave.init(a.project)
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    for r in todo:
        url = push(r, describe(r))
        done[r["run"]] = url
        LEDGER.write_text(json.dumps(done, indent=1) + "\n")
        print(f"logged {r['run']}: {url}", flush=True)
    # Weave sends in the background and a batch can be lost ("Cannot end call ... no start found"): read each
    # evaluation back, and delete and unlist one whose summary didn't arrive, so the next --push logs it again.
    client.flush()
    bad = 0
    for r in todo:
        cid = done[r["run"]].rsplit("/", 1)[-1]
        out = client.get_call(cid).output or {}
        if (out.get("output") or {}).get("attempts") != len(r["rows"]):
            bad += 1
            client.delete_calls(call_ids=[cid])
            del done[r["run"]]
            print(f"incomplete, deleted: {r['run']} (run --push again)", flush=True)
    LEDGER.write_text(json.dumps(done, indent=1) + "\n")
    print(f"{len(todo) - bad} of {len(todo)} evaluations arrived whole")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
