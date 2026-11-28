#!/usr/bin/env python3
"""Put spatial tasks to a model and grade the answers (docs/spatial-tasks.md "Running and recording").

    doppler run -p ytnoc -c prd --only-secrets OTARI_FLEET_API_KEY -- \\
      .venv/bin/python spatial/run.py --model or-glm-flash --view grid --mode oneshot --rules none [--tasks a,b] [--repeat 1]

Models go through otari's OpenAI-compatible API (GLM, local Qwen, others); claude-* models through the Anthropic SDK
(claude_model.py, key ANTHROPIC_API_KEY). Each attempt's final placements are graded
on a fresh surface (so looking in loop mode doesn't change the grade). Results: spatial/results/<run>.jsonl, one row
per attempt; transcripts in spatial/results/<run>/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prompts as P  # noqa: E402
import task as T  # noqa: E402
import views as V  # noqa: E402
from instance import Instance  # noqa: E402

ROOT = HERE.parent
RESULTS = HERE / "results"
OTARI = os.environ.get("OTARI_BASE_URL", "http://10.10.0.43:8000/api/v1")
MAX_TURNS = 30          # loop mode: model calls per attempt, whatever the look budget
LOOK_TICKS = 1800


class Model:
    """One OpenAI-compatible chat endpoint (otari)."""

    def __init__(self, name: str, effort: str | None, max_tokens: int):
        self.name, self.effort, self.max_tokens = name, effort, max_tokens
        self.key = os.environ.get("OTARI_FLEET_API_KEY")
        if not self.key:
            sys.exit("OTARI_FLEET_API_KEY not set: run under doppler (see the docstring)")

    def chat(self, messages: list, tools: list | None = None) -> dict:
        body = {"model": self.name, "messages": messages, "max_tokens": self.max_tokens}
        if self.effort:
            body["reasoning_effort"] = self.effort
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(f"{OTARI}/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.key}",
                                              "Content-Type": "application/json"})
        # A model host that drops off the network (m5cave did, 2026-11-27) would otherwise fail every remaining
        # attempt in seconds; wait for it, up to about 10 minutes, before giving up on the attempt.
        for attempt in range(20):
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as exc:     # the server answered: an error, not an outage (context full…)
                if exc.code < 500 or attempt >= 2:
                    raise RuntimeError(f"HTTP {exc.code}: {exc.read()[:300]!r}") from exc
                print(f"  (retry after HTTP {exc.code})", flush=True)
                time.sleep(5)
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt == 19:
                    raise
                print(f"  (retry after {exc})", flush=True)
                time.sleep(5 if attempt < 2 else 30)


def _usage(resp: dict, acc: dict) -> None:
    u = resp.get("usage") or {}
    acc["in"] = acc.get("in", 0) + (u.get("prompt_tokens") or 0)
    acc["out"] = acc.get("out", 0) + (u.get("completion_tokens") or 0)
    r = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if r:
        acc["reasoning"] = acc.get("reasoning", 0) + r


def parse_placements(text: str) -> list | None:
    """The last JSON array in the answer (a ```json block, or bare)."""
    blocks = re.findall(r"```(?:json)?\s*(\[.*?\])\s*```", text or "", re.S)
    cands = blocks or re.findall(r"(\[\s*\{.*\}\s*\])", text or "", re.S)
    for c in reversed(cands):
        try:
            v = json.loads(c)
            if isinstance(v, list):
                return v
        except json.JSONDecodeError:
            continue
    return None


def run_oneshot(g, model: Model, t: dict, view: str, rules: str, log: list) -> tuple[list, dict]:
    a = T.Attempt(g, t)
    msg = P.user_message(t, V.render(a.view(), a.area, view), "oneshot", rules)
    a.close()
    messages = [{"role": "system", "content": P.SYSTEM}, {"role": "user", "content": msg}]
    usage: dict = {}
    resp = model.chat(messages)
    _usage(resp, usage)
    m = resp["choices"][0]["message"]
    log += messages + [{"role": "assistant", "content": m.get("content"),
                        "reasoning": m.get("reasoning") or m.get("reasoning_content"),
                        "finish_reason": resp["choices"][0].get("finish_reason")}]
    placements = parse_placements(m.get("content") or "")
    return placements or [], {**usage, "turns": 1, "parsed": placements is not None,
                              "finish_reason": resp["choices"][0].get("finish_reason")}


def run_loop(g, model: Model, t: dict, view: str, rules: str, loops: int, log: list,
             memory: str = "none") -> tuple[list, dict]:
    """memory: what the model gets back of its own earlier turns. "none": its reply text and tool calls (the
    OpenAI-style default; the thinking is dropped). "thinking": the thinking too, as text at the front of its reply
    (plain text, not <think> tags, which a chat template may strip). "notes": as "none", but told so and asked to
    keep a Notes line in its reply text."""
    a = T.Attempt(g, t)
    msg = P.user_message(t, V.render(a.view(), a.area, view), "loop", rules, loops, LOOK_TICKS // 60, memory)
    messages = [{"role": "system", "content": P.SYSTEM}, {"role": "user", "content": msg}]
    usage: dict = {}
    looks, turns, submitted, place_errors, resets = 0, 0, False, 0, 0
    while turns < MAX_TURNS and not submitted:
        turns += 1
        resp = model.chat(messages, P.TOOLS)
        _usage(resp, usage)
        m = resp["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        thought = m.get("reasoning") or m.get("reasoning_content")
        content = m.get("content") or ""
        log.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                    "reasoning": thought})
        if memory == "thinking" and thought:
            content = f"(My reasoning on this turn:)\n{thought}\n\n{content}".rstrip()
        messages.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})})
        if not calls:
            messages.append({"role": "user", "content": "Use the tools: place, remove, look, or submit when done."})
            log.append(messages[-1])
            continue
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            if name == "place":
                # Until 2026-11-28 a call without a "placements" list (Qwen often sends one bare placement) became
                # an empty list and came back "[]", no error: the model thought it had placed something. Say so.
                if not isinstance(args.get("placements"), list) or not args["placements"]:
                    place_errors += 1
                    out = json.dumps([{"error": 'nothing placed: place takes {"placements": [{"name": ..., '
                                                '"position": [x, y], "direction": ...}, ...]}, a list of objects '
                                                'with position as a list of two numbers'}])
                else:
                    res = a.place(args["placements"])
                    place_errors += sum(1 for r in res if r.get("error"))
                    out = json.dumps(res)
            elif name == "remove":
                if not isinstance(args.get("positions"), list) or not args["positions"]:
                    out = json.dumps([{"error": 'nothing removed: remove takes {"positions": [[x, y], ...]}'}])
                else:
                    out = json.dumps(a.remove(args["positions"]))
            elif name == "look":
                if looks >= loops:
                    out = f"No looks left (you had {loops}). Submit when ready."
                else:
                    looks += 1
                    a.run(LOOK_TICKS)
                    out = V.render(a.view(), a.area, view) + f"\n(looks left: {loops - looks})"
            elif name == "reset":
                a = a.reset()
                resets += 1
                out = "Reset: the area is back to its start with your placements; no items anywhere."
            elif name == "submit":
                submitted = True
                out = "Submitted."
            else:
                out = f"unknown tool {name}"
            messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
            log.append(messages[-1])
            if submitted:
                break
    final = a.placements()
    a.close()
    return final, {**usage, "turns": turns, "looks": looks, "submitted": submitted,
                   "placement_errors_during": place_errors, "resets": resets}


def grade(g, t: dict, placements: list) -> dict:
    """The final placements on a fresh surface, run for the task's ticks."""
    a = T.Attempt(g, t)
    res = a.place(placements)
    a.run()
    out = a.grade()
    out["placement_errors_final"] = [r for r in res if r.get("error")]
    a.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--view", choices=["grid", "json"], default="grid")
    ap.add_argument("--mode", choices=["oneshot", "loop"], default="oneshot")
    ap.add_argument("--rules", choices=["none", "stated"], default="none")
    ap.add_argument("--loops", type=int, default=6)
    ap.add_argument("--effort", default="medium", help="reasoning_effort sent to the model ('' for none)")
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--tasks", default="", help="comma-separated task ids (default: all)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--memory", choices=["none", "thinking", "notes"], default="none",
                    help="loop: what the model gets back of its earlier turns (see run_loop)")
    ap.add_argument("--port", type=int, default=34297, help="grader game port (RCON is port - 6982)")
    a = ap.parse_args()
    if a.model.startswith("claude-"):
        from claude_model import ClaudeModel   # the Anthropic SDK; key ANTHROPIC_API_KEY
        model = ClaudeModel(a.model, a.effort or None, a.max_tokens)
    else:
        model = Model(a.model, a.effort or None, a.max_tokens)
    ids = [x for x in a.tasks.split(",") if x] or T.all_tasks()
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    run_id = time.strftime("%Y%m%dT%H%M%S") + f"-{re.sub(r"[:/]", "_", a.model)}-{a.view}-{a.mode}-{a.rules}" + (
        f"-mem-{a.memory}" if a.memory != "none" else "")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / run_id).mkdir()
    out = RESULTS / f"{run_id}.jsonl"
    passed = 0
    with Instance(port=a.port, rcon_port=a.port - 6982) as g:
        for tid in ids:
            t = T.load(tid)
            for rep in range(a.repeat):
                log: list = []
                t0 = time.time()
                try:
                    if a.mode == "oneshot":
                        placements, meta = run_oneshot(g, model, t, a.view, a.rules, log)
                    else:
                        placements, meta = run_loop(g, model, t, a.view, a.rules, a.loops, log, a.memory)
                    res = grade(g, t, placements)
                    err = None
                except Exception as exc:              # a failed call is a recorded failure, not a crash
                    placements, meta, res, err = [], {}, {"passed": False, "checks": []}, f"{type(exc).__name__}: {exc}"
                row = {"run": run_id, "model": a.model, "view": a.view, "mode": a.mode, "rules": a.rules,
                       "loops": a.loops if a.mode == "loop" else None,
                       "memory": a.memory if a.mode == "loop" else None, "effort": a.effort or None, "task": tid,
                       "repeat": rep, "passed": res["passed"], "checks": res["checks"],
                       "placement_errors": len(res.get("placement_errors_final") or []), "placements": len(placements),
                       **meta, "secs": round(time.time() - t0, 1), "prompt": P.prompt_hash(a.mode, a.rules, a.memory),
                       "commit": commit, **({"error": err} if err else {})}
                with out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                (RESULTS / run_id / f"{tid}-{rep}.json").write_text(json.dumps(
                    {"row": row, "placements": placements, "messages": log}, indent=1, default=str))
                passed += res["passed"]
                fails = [c["kind"] for c in res["checks"] if not c.get("ok")]
                print(f"{'PASS' if res['passed'] else 'fail'} {tid}#{rep}  {row['secs']}s  turns {meta.get('turns')}  "
                      f"tokens {meta.get('in', 0)}/{meta.get('out', 0)}"
                      + (f"  failed: {','.join(fails)}" if fails else "")
                      + (f"  placement errors {row['placement_errors']}" if row["placement_errors"] else "")
                      + (f"  ERROR {err[:120]}" if err else ""), flush=True)
    total = len(ids) * a.repeat
    print(f"{passed}/{total} passed -> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
