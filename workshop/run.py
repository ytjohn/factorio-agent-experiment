#!/usr/bin/env python3
"""Put workshop tasks to a model and grade them (docs/workshop-tasks.md). Two arms: hand (every step is a tool call) and
jobs (the hand arm's tools plus job, cancel and pass_time: a body runs a list of steps by itself).

    doppler run -p ytnoc -c prd --only-secrets OTARI_FLEET_API_KEY -- \\
      .venv/bin/python workshop/run.py --model m5cave:flashnext-oq6e [--arm hand|jobs] [--tasks w0-furnace] [--repeat 1] [--port 34297]

A turn's tool calls are orders, queued per body in the order given. After the turn the game runs (it is paused
while the model thinks) until a body that had orders finishes them or fails a step, or time is up; then each call
gets its step's outcome, and the model a fresh view. Results: workshop/results/<run>.jsonl, one row per attempt;
transcripts in workshop/results/<run>/. The model clients are spatial/run.py's (otari, OpenRouter, claude-*); a pi
provider name (--model axel-qwen4) is called at the endpoint ~/.pi/agent/models.json gives it, with no doppler.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "spatial"))
import importlib.util  # noqa: E402

import shop as W  # noqa: E402

_spec = importlib.util.spec_from_file_location("spatial_run", HERE.parent / "spatial" / "run.py")
SR = importlib.util.module_from_spec(_spec)      # spatial/run.py, by path: this file is also called run.py
_spec.loader.exec_module(SR)
Model, _usage, tool_args = SR.Model, SR._usage, SR.tool_args

ROOT = HERE.parent
RESULTS = HERE / "results"
MAX_TURNS = 60          # high for the smoke runs; to be brought down from what attempts use (docs: Decisions)

SYSTEM = """You run a small Factorio workshop. Machines and chests are already placed; you have bodies (agent_1, ...)
that walk, carry items and feed machines by hand. Bodies cannot craft: every item is made in a machine.

Each tool call is an order for one body. Calls in one turn queue up per body and run in order. The game is paused
while you think; after your turn it runs until a body finishes its orders or one fails, or time is up. Then each
call tells you what happened and you see the workshop again.

A body reaches about 10 tiles; walk closer to anything further away. Machines show their recipe, input, output
and status. Use `wait` to let machines work. Call submit when the goal is met."""

NOTES = ("\n\nYou won't see your earlier reasoning again, only your replies and tool calls. Keep a line starting "
         "'Notes:' in each reply with what you've learned and your plan.")


def _body() -> dict:
    return {"type": "string", "description": "agent_1, agent_2, ..."}


def _fn(name: str, desc: str, props: dict, required: list) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS = [
    _fn("look", "See the workshop again (takes no game time).", {}, []),
    _fn("walk", "Walk a body to a machine or chest (by id) or to a position [x, y].",
        {"body": _body(), "to": {"description": "an id, or [x, y]"}}, ["body", "to"]),
    _fn("take", "A body takes items from a chest, or from a machine (its output, or else what was put in).",
        {"body": _body(), "from": {"type": "string"}, "item": {"type": "string"},
         "count": {"description": "a number, or \"all\""}}, ["body", "from", "item"]),
    _fn("put", "A body puts items it carries into a chest, a machine's input, or a furnace (coal goes to fuel).",
        {"body": _body(), "into": {"type": "string"}, "item": {"type": "string"},
         "count": {"description": "a number, \"all\" or \"half\""}}, ["body", "into", "item"]),
    _fn("set_recipe", "Set what an assembling machine makes (refused while it holds items: take them out first).",
        {"body": _body(), "machine": {"type": "string"}, "recipe": {"type": "string"}}, ["body", "machine", "recipe"]),
    _fn("wait", "A body waits: a number of ticks (60 a second), or until a machine's output has at least N of an item.",
        {"body": _body(), "ticks": {"type": "integer"}, "machine": {"type": "string"},
         "output": {"type": "string"}, "at_least": {"type": "integer"}}, ["body"]),
    _fn("submit", "Done: the goal is met (or you give up).", {}, []),
]


JOBS = """

You can also give a body a job: a list of steps (the same as the order tools: walk, take, put, set_recipe, wait)
that it runs by itself, once, a number of passes, or over and over until a stop condition. A job reports back only
when it ends: finished, or stuck (a step failed 3 times in a row; after each failure the job waits 5 s and tries
that step again, without redoing the steps before it). A body runs one job at a time and takes no other orders while on it (orders given before the job run first);
cancel stops it. Use
pass_time to let the game run while jobs work."""

_STEP = {"type": "object", "description": (
    'one step, e.g. {"walk": "furnace"}, {"take": {"from": "chest", "item": "iron-ore", "count": 20}}, '
    '{"put": {"into": "furnace", "item": "iron-ore", "count": "all"}}, '
    '{"set_recipe": {"machine": "asm", "recipe": "iron-gear-wheel"}}, {"wait": 120}, '
    '{"wait": {"machine": "asm", "output": "iron-gear-wheel", "at_least": 5}}')}

JOB_TOOLS = [
    _fn("job", "Give a body a job: steps it runs by itself, reporting when the job ends.",
        {"body": _body(), "name": {"type": "string"},
         "steps": {"type": "array", "items": _STEP},
         "repeat": {"description": "false (once, the default), true (until stop_when or time is up), or a number of passes"},
         "stop_when": {"type": "object", "description": '{"made": item, "at_least": n} (made since the start) or '
                       '{"in": chest id, "item": item, "at_least": n}; checked after each pass'}},
        ["body", "steps"]),
    _fn("cancel", "Stop a body's job and any orders it has queued.", {"body": _body()}, ["body"]),
    _fn("pass_time", "Let the game run for a number of ticks (60 a second), or until a job ends, whichever is first.",
        {"ticks": {"type": "integer"}}, ["ticks"]),
]


CHECK_IN = 900      # ticks: while only jobs run, the model gets a turn every 15 s of game time (0: only when one ends)


def check_in_text(check_in: int) -> str:
    return (f" While only jobs are running you also get a turn every {check_in / 60:g} s of game time, to check on"
            " them. A turn in which you change nothing lets them run on; pass_time sets your own wake instead."
            if check_in else "")


def arm_prompt(arm: str, memory: str, check_in: int = CHECK_IN) -> tuple[str, list]:
    system = SYSTEM + (JOBS + check_in_text(check_in) if arm == "jobs" else "") + (NOTES if memory == "notes" else "")
    return system, TOOLS[:-1] + (JOB_TOOLS if arm == "jobs" else []) + TOOLS[-1:]


def prompt_hash(memory: str, arm: str = "hand", check_in: int = CHECK_IN) -> str:
    if arm == "hand":       # as it was before the jobs arm, so hand rows stay comparable
        return hashlib.sha256((SYSTEM + json.dumps(TOOLS) + (NOTES if memory == "notes" else "")).encode()).hexdigest()[:12]
    system, tools = arm_prompt(arm, memory, check_in)
    return hashlib.sha256((system + json.dumps(tools)).encode()).hexdigest()[:12]


def sent_back(m: dict, memory: str) -> dict:
    """The model's turn as it goes back to it. memory "keep": with its thinking as reasoning_content, the field a
    reasoning model's chat template renders in that turn's <think> block (as spatial/run.py does; there it beat
    notes and both adapters, 2026-12-13). Otherwise the reply text and tool calls only."""
    calls, thought = m.get("tool_calls") or [], m.get("reasoning") or m.get("reasoning_content")
    return {"role": "assistant", "content": m.get("content") or "", **({"tool_calls": calls} if calls else {}),
            **({"reasoning_content": thought} if memory == "keep" and thought else {})}


def to_step(name: str, args: dict) -> dict:
    """A tool call as a step (shop.VERBS), or raises shop.StepError."""
    if name == "walk":
        return {"walk": args.get("to")}
    if name == "take":
        return {"take": {"from": args.get("from"), "item": args.get("item"), "count": args.get("count", "all")}}
    if name == "put":
        return {"put": {"into": args.get("into"), "item": args.get("item"), "count": args.get("count", "all")}}
    if name == "set_recipe":
        return {"set_recipe": {"machine": args.get("machine"), "recipe": args.get("recipe")}}
    if name == "wait":
        if args.get("machine") is not None:
            return {"wait": {"machine": args.get("machine"), "output": args.get("output"), "at_least": args.get("at_least")}}
        return {"wait": args.get("ticks")}
    raise W.StepError(f"unknown tool {name}")


def run_loop(g, model, t: dict, log: list, meta: dict, memory: str = "notes", max_turns: int = MAX_TURNS,
             arm: str = "hand", check_in: int = CHECK_IN, head: dict | None = None) -> W.Attempt:
    a = W.Attempt(g, t)
    max_turns = min(max_turns, int(t.get("turns", max_turns)))         # a task may cap the turns (W7)
    check_in = round(t["check_in"] * 60) if "check_in" in t and check_in else check_in   # and set its check-in
    check_in = check_in if arm == "jobs" else 0
    system, tools = arm_prompt(arm, memory, check_in)
    goal = (f"Goal: {t['goal']}\n\nYou have {a.budget / 60:.0f} s of game time and up to {max_turns} turns.\n\n"
            + a.view())
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": goal}]
    if head is not None:        # the prompt as sent, for the attempt's record (training/export.py)
        head.update(messages=[dict(m) for m in messages], tools=tools)
    meta.update(turns=0, submitted=False, orders=0, refused=0, failed_steps=0, time_up=False,
                **({"jobs": 0, "jobs_stuck": 0, "check_in": check_in, "wakes": {}} if arm == "jobs" else {}))
    try:
        while meta["turns"] < max_turns and not meta["submitted"] and not meta["time_up"]:
            meta["turns"] += 1
            resp = model.chat(messages, tools)
            _usage(resp, meta)
            m = resp["choices"][0]["message"]
            calls = m.get("tool_calls") or []
            content = m.get("content") or ""
            log.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                        "reasoning": m.get("reasoning") or m.get("reasoning_content")})
            messages.append(sent_back(m, memory))
            if not calls:
                messages.append({"role": "user", "content": "Use the tools: give orders, look, or submit when done."})
                log.append(messages[-1])
                continue
            pending = []      # (call, body, log index) for orders queued this turn
            replies: dict = {}
            run = False       # a job given or time passed on purpose: the game runs this turn
            run_for = None
            for c in calls:
                name = (c.get("function") or {}).get("name")
                args = tool_args(c)
                if name == "submit":
                    meta["submitted"] = True
                    replies[c.get("id")] = "Submitted."
                    continue
                if name == "look":
                    replies[c.get("id")] = a.view()
                    continue
                if args is None:
                    meta["refused"] += 1
                    replies[c.get("id")] = "refused: the arguments must be a JSON object"
                    continue
                if arm == "jobs" and name in ("job", "cancel", "pass_time"):
                    try:
                        if name == "job":
                            replies[c.get("id")] = "accepted: " + a.give_job(
                                args.get("body"), {k: args[k] for k in W.JOB_KEYS if k in args})
                            meta["jobs"] += 1
                            run = True
                        elif name == "cancel":
                            replies[c.get("id")] = "done: " + a.cancel(args.get("body"))
                        else:
                            n = args.get("ticks")
                            n = int(n) if isinstance(n, str) and n.strip().isdigit() else n
                            if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
                                raise W.StepError("pass_time takes a number of ticks (60 a second)")
                            run_for = n if run_for is None else max(run_for, n)
                            run = True
                            replies[c.get("id")] = f"the game runs up to {n} ticks"
                    except W.StepError as exc:
                        meta["refused"] += 1
                        replies[c.get("id")] = f"refused: {exc}"
                    continue
                try:
                    idx = a.order(args.get("body"), to_step(name, args))
                    meta["orders"] += 1
                    pending.append((c, args.get("body"), idx))
                except W.StepError as exc:
                    meta["refused"] += 1
                    replies[c.get("id")] = f"refused: {exc}"
            jobs_on = check_in and any(b.get("job") for b in a.bodies.values())   # after a check-in, they run on
            ran = (pending or run or jobs_on) and not meta["submitted"]
            events = a.advance(run_for, check_in) if ran else []
            if ran and arm == "jobs":     # what woke the model, to learn which events are worth a wake
                for ev in events:
                    k = ("check-in" if ev.startswith("check-in") else "time up" if ev == "time is up"
                         else "pass_time" if ev.endswith("ticks passed") else "job stuck" if " stuck " in ev
                         else "job ended" if "'s job '" in ev else "orders done" if "done its orders" in ev
                         else "wait failed" if "would never end" in ev else "step failed")
                    meta["wakes"][k] = meta["wakes"].get(k, 0) + 1
            meta["time_up"] = a.used() >= a.budget
            for c, body, idx in pending:
                e = a.bodies[body]["log"][idx]
                meta["failed_steps"] += e["status"] == "failed"
                replies[c.get("id")] = f"{e['status']}" + (f": {e['result']}" if e.get("result") else "")
            for c in calls:
                messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": replies.get(c.get("id"), "")})
                log.append(messages[-1])
            if ran:
                messages.append({"role": "user", "content": ("Events: " + "; ".join(events) + "\n\n" if events else "")
                                 + a.view()})
                log.append(messages[-1])
        if arm == "jobs":
            meta["jobs_stuck"] = sum(j["status"] == "stuck" for b in a.bodies.values() for j in b["jobs"])
        return a
    except BaseException:
        _close(a)
        raise


def _close(a) -> None:
    try:
        a.close()
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--tasks", default="")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--memory", choices=["none", "notes", "keep"], default="notes",
                    help="keep: the model's thinking goes back with each of its turns (no Notes line is asked for)")
    ap.add_argument("--arm", choices=["hand", "jobs"], default="hand")
    ap.add_argument("--check-in", type=float, default=CHECK_IN / 60,
                    help="jobs arm: seconds of game time between turns while only jobs run (0: only when one ends)")
    ap.add_argument("--max-turns", type=int, default=MAX_TURNS)
    ap.add_argument("--port", type=int, default=34297)
    a = ap.parse_args()
    if a.model.startswith("claude-"):
        from claude_model import ClaudeModel
        model = ClaudeModel(a.model, a.effort or None, a.max_tokens)
    else:
        model = Model(a.model, a.effort or None, a.max_tokens)
    ids = [x for x in a.tasks.split(",") if x] or W.all_tasks()
    for tid in ids:
        W.load(tid)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    run_id = time.strftime("%Y%m%dT%H%M%S") + f"-{re.sub(r'[:/]', '_', a.model)}-{a.arm}-mem-{a.memory}"
    RESULTS.mkdir(exist_ok=True)
    base, n = run_id, 1
    while True:
        try:
            (RESULTS / run_id).mkdir()
            break
        except FileExistsError:
            n += 1
            run_id = f"{base}-{n}"
    out = RESULTS / f"{run_id}.jsonl"
    passed = errors = 0
    with W.Instance(port=a.port, rcon_port=a.port - 6982, mods=W.MODS) as g:
        for tid in ids:
            t = W.load(tid)
            for rep in range(a.repeat):
                log: list = []
                meta: dict = {}
                head: dict = {}
                t0 = time.time()
                att = None
                try:
                    att = run_loop(g, model, t, log, meta, a.memory, a.max_turns, a.arm, round(a.check_in * 60), head)
                    res, err = att.grade(), None
                    steps = {n_: b["log"] for n_, b in att.bodies.items()}
                    jobs = {n_: b["jobs"] for n_, b in att.bodies.items() if b["jobs"]}
                except Exception as exc:
                    res, err, steps, jobs = {"passed": None, "checks": []}, f"{type(exc).__name__}: {exc}", {}, {}
                    errors += 1
                finally:
                    if att is not None:
                        _close(att)
                row = {"run": run_id, "model": a.model, "arm": a.arm, "memory": a.memory, "effort": model.effort or None,
                       "task": tid, "repeat": rep, "passed": res["passed"], "checks": res["checks"],
                       "credit": res.get("credit"), "ticks": res.get("ticks"), **meta,
                       "secs": round(time.time() - t0, 1), "prompt": prompt_hash(a.memory, a.arm, meta.get("check_in", round(a.check_in * 60))), "commit": commit,
                       **({"error": err} if err else {})}
                with out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                (RESULTS / run_id / f"{tid}-{rep}.json").write_text(json.dumps(
                    {"row": row, "steps": steps, "jobs": jobs, **({"head": head} if head else {}), "messages": log}, indent=1, default=str))
                passed += bool(res["passed"])
                fails = [f"{c['kind']}#{c['i']}" for c in res["checks"] if not c.get("ok") and not c.get("credit")]
                print(f"{'ERROR' if err else 'PASS' if res['passed'] else 'fail'} {tid}#{rep}  {row['secs']}s  "
                      f"turns {meta.get('turns')}  game {(res.get('ticks') or 0) / 60:.0f}s  "
                      f"tokens {meta.get('in', 0)}/{meta.get('out', 0)}  refused {meta.get('refused', 0)}  "
                      f"failed steps {meta.get('failed_steps', 0)}"
                      + (f"  failed: {','.join(fails)}" if fails else "") + (f"  ERROR {err[:160]}" if err else ""),
                      flush=True)
    print(f"{passed}/{len(ids) * a.repeat - errors} passed" + (f", {errors} errors" if errors else "")
          + f" -> {out.relative_to(ROOT)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
