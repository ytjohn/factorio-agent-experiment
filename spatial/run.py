#!/usr/bin/env python3
"""Put spatial tasks to a model and grade the answers (docs/spatial-tasks.md "Running and recording").

    doppler run -p ytnoc -c prd --only-secrets OTARI_FLEET_API_KEY -- \\
      .venv/bin/python spatial/run.py --model or-glm-flash --view grid --mode oneshot --rules none [--tasks a,b] [--repeat 1]

Models go through otari's OpenAI-compatible API (GLM, local Qwen, others); claude-* models through the Anthropic SDK
(claude_model.py, key ANTHROPIC_API_KEY). A provider named in ~/.pi/agent/models.json (axel-qwen4) is called at its
own endpoint with its own key and effort map, with no doppler. With OTARI_BASE_URL set to another endpoint (flo's
llama-server, http://localhost:8090/v1) the key is not needed. Each attempt's final placements are graded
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
ENDS = {"context_full": "exceeds the available context size",       # server refusals that end an attempt (run_loop)
        "cut_tool_call": "Failed to parse tool call arguments"}
LOOK_TICKS = 1800


PI_MODELS = Path.home() / ".pi/agent/models.json"


def pi_provider(name: str, path: Path = PI_MODELS) -> tuple[str, str, str, dict] | None:
    """(base URL, model id, key, effort map) for a provider named in pi's models.json whose API is OpenAI-style (e.g.
    axel-qwen4, a local vLLM), or None. The file is only read. A provider with several models answers with its first.
    The effort map is the model's thinkingLevelMap (Qwen4's server takes low/high/xhigh/off and refuses medium)."""
    try:
        prov = json.loads(path.read_text()).get("providers", {}).get(name)
    except (OSError, ValueError):
        return None
    if not prov or prov.get("api") != "openai-completions" or not prov.get("models"):
        return None
    m = prov["models"][0]
    return prov["baseUrl"].rstrip("/"), m["id"], prov.get("apiKey") or "none", m.get("thinkingLevelMap") or {}


class Model:
    """One OpenAI-compatible chat endpoint: otari, or a pi provider called directly."""

    def __init__(self, name: str, effort: str | None, max_tokens: int):
        self.name, self.effort, self.max_tokens = name, effort, max_tokens
        self.base, self.model = OTARI, name
        direct = pi_provider(name)
        if direct:            # a pi provider (~/.pi/agent/models.json) is called at its own endpoint, not through otari
            self.base, self.model, self.key, levels = direct
            self.effort = levels.get(effort, effort) if effort else effort
            return
        self.key = os.environ.get("OTARI_FLEET_API_KEY")
        if not self.key:
            if "OTARI_BASE_URL" not in os.environ:      # otari itself needs the key
                sys.exit("OTARI_FLEET_API_KEY not set: run under doppler (see the docstring)")
            self.key = "none"                           # another endpoint (a local llama-server) takes any

    sampler: dict = {}       # extra request fields (--sampler), e.g. {"min_p": 0}: a llama-server takes them per request

    def chat(self, messages: list, tools: list | None = None) -> dict:
        body = {"model": self.model, "messages": messages, "max_tokens": self.max_tokens, **self.sampler}
        if self.effort:
            body["reasoning_effort"] = self.effort
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(f"{self.base}/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.key}",
                                              "Content-Type": "application/json"})
        # A model host that drops off the network (m5cave did, 2026-11-27) would otherwise fail every remaining
        # attempt in seconds; wait for it, up to about 10 minutes, before giving up on the attempt.
        for attempt in range(20):
            try:
                # long enough for a whole reply at the output cap: at 900 s a turn over about 18k tokens could
                # never finish on flo and was asked for again, up to 20 times (30 such retries in one 48k-cap run)
                with urllib.request.urlopen(req, timeout=max(900, self.max_tokens // 8)) as r:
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


def run_oneshot(g, model: Model, t: dict, view: str, rules: str, log: list, meta: dict) -> list:
    """meta is filled in as the attempt goes (tokens used, turns), so it survives a failed call."""
    a = T.Attempt(g, t)
    try:
        msg = P.user_message(t, V.render(a.view(), a.area, view), "oneshot", rules)
    finally:
        a.close()
    messages = [{"role": "system", "content": P.SYSTEM}, {"role": "user", "content": msg}]
    meta["turns"] = 1
    resp = model.chat(messages)
    _usage(resp, meta)
    m = resp["choices"][0]["message"]
    log += messages + [{"role": "assistant", "content": m.get("content"),
                        "reasoning": m.get("reasoning") or m.get("reasoning_content"),
                        "finish_reason": resp["choices"][0].get("finish_reason")}]
    placements = parse_placements(m.get("content") or "")
    meta.update(parsed=placements is not None, finish_reason=resp["choices"][0].get("finish_reason"))
    return placements or []


def _close(a) -> None:
    """Close an attempt's surface without hiding the error that ended it (a dead grader can't close anything)."""
    try:
        a.close()
    except Exception:
        pass


BAD_PLACE = ('nothing placed: place takes {"placements": [{"name": ..., "position": [x, y], "direction": ...}, ...]}, '
             'a list of objects with position as a list of two numbers')
BAD_REMOVE = 'nothing removed: remove takes {"positions": [[x, y], ...]}'


def tool_args(c: dict) -> dict | None:
    """A tool call's arguments as an object, or None when they aren't one (bad JSON, a list, null...)."""
    try:
        args = json.loads((c.get("function") or {}).get("arguments") or "{}")
    except (json.JSONDecodeError, TypeError):
        return None
    return args if isinstance(args, dict) else None


def drop_old_thinking(messages: list, keep_last: int) -> None:
    """Under memory "keep", leave the thinking on the model's last `keep_last` turns only (0: on all of them).
    Kept thinking is 82 to 90% of a context that fills (2026-12-27), and it fills over many turns at any output cap.
    The reply text and tool calls of older turns stay."""
    if keep_last <= 0:
        return
    mine = [m for m in messages if m.get("role") == "assistant"]
    for m in mine[:-keep_last]:
        m.pop("reasoning_content", None)


def run_loop(g, model: Model, t: dict, view: str, rules: str, loops: int, log: list, meta: dict,
             memory: str = "none", head: dict | None = None, keep_last: int = 0) -> list:
    """memory: what the model gets back of its own earlier turns. "none": its reply text and tool calls (the
    OpenAI-style default; the thinking is dropped). "thinking": the thinking too, as text at the front of its reply
    (plain text, not <think> tags, which a chat template may strip). "notes": as "none", but told so and asked to
    keep a Notes line in its reply text. "keep": its thinking goes back with each turn as reasoning_content, the
    field a reasoning model's chat template renders in that turn's <think> block (Qwen4's interleaved thinking; with
    the others its earlier turns show an empty <think></think>, which it then copies).

    meta is filled in as the attempt goes (tokens, turns, looks...), so it survives a failed call; the attempt's
    surface is closed however the loop ends. head, if given, gets the prompt as sent (system and first user message,
    and the tools), for the attempt's record: the training export needs it (training/export.py)."""
    a = T.Attempt(g, t)
    try:
        msg = P.user_message(t, V.render(a.view(), a.area, view), "loop", rules, loops, LOOK_TICKS // 60, memory)
        messages = [{"role": "system", "content": P.SYSTEM}, {"role": "user", "content": msg}]
        if head is not None:
            head.update(messages=[dict(m) for m in messages], tools=P.TOOLS)
        meta.update(turns=0, looks=0, submitted=False, placement_errors_during=0, resets=0)
        while meta["turns"] < MAX_TURNS and not meta["submitted"]:
            meta["turns"] += 1
            try:
                resp = model.chat(messages, P.TOOLS)
            except RuntimeError as exc:
                # The conversation outgrew the slot, or a tool call cut off at the output cap can't be read back:
                # the attempt is over and what is placed is graded. Until 2026-12-27 these were ERROR rows with
                # no placements and were not counted (green-science read 0 of 2 where it was 0 of 6).
                ended = next((k for k, text in ENDS.items() if text in str(exc)), None)
                if not ended:
                    raise
                meta.update(turns=meta["turns"] - 1, ended=ended)
                break
            _usage(resp, meta)
            m = resp["choices"][0]["message"]
            if resp["choices"][0].get("finish_reason") == "length":
                meta["cut_turns"] = meta.get("cut_turns", 0) + 1
            calls = m.get("tool_calls") or []
            thought = m.get("reasoning") or m.get("reasoning_content")
            content = m.get("content") or ""
            log.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                        "reasoning": thought, "finish_reason": resp["choices"][0].get("finish_reason")})
            if memory == "thinking" and thought:
                content = f"(My reasoning on this turn:)\n{thought}\n\n{content}".rstrip()
            messages.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {}),
                             **({"reasoning_content": thought} if memory == "keep" and thought else {})})
            drop_old_thinking(messages, keep_last)
            if not calls:
                messages.append({"role": "user", "content": "Use the tools: place, remove, look, or submit when done."})
                log.append(messages[-1])
                continue
            for c in calls:
                name = (c.get("function") or {}).get("name")
                args = tool_args(c)
                if name == "place":
                    # Until 2026-11-28 a call without a "placements" list (Qwen often sends one bare placement)
                    # became an empty list and came back "[]", no error: the model thought it had placed something.
                    if args is None or not isinstance(args.get("placements"), list) or not args["placements"]:
                        meta["placement_errors_during"] += 1
                        out = json.dumps([{"error": BAD_PLACE}])
                    else:
                        res = a.place(args["placements"])
                        meta["placement_errors_during"] += sum(1 for r in res if r.get("error"))
                        out = json.dumps(res)
                elif name == "remove":
                    if args is None or not isinstance(args.get("positions"), list) or not args["positions"]:
                        out = json.dumps([{"error": BAD_REMOVE}])
                    else:
                        out = json.dumps(a.remove(args["positions"]))
                elif name == "look":
                    if meta["looks"] >= loops:
                        out = f"No looks left (you had {loops}). Submit when ready."
                    else:
                        meta["looks"] += 1
                        a.run(LOOK_TICKS)
                        out = V.render(a.view(), a.area, view) + f"\n(looks left: {loops - meta['looks']})"
                elif name == "reset":
                    a = a.reset()
                    meta["resets"] += 1
                    out = "Reset: the area is back to its start with your placements; no items anywhere."
                elif name == "submit":
                    meta["submitted"] = True
                    out = "Submitted."
                else:
                    out = f"unknown tool {name}"
                messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
                log.append(messages[-1])
                if meta["submitted"]:
                    break
        return a.placements()
    finally:
        _close(a)


def grade(g, t: dict, placements: list) -> dict:
    """The final placements on a fresh surface, run for the task's ticks."""
    a = T.Attempt(g, t)
    try:
        res = a.place(placements)
        a.run()
        out = a.grade()
    finally:
        a.close()
    out["placement_errors_final"] = [r for r in res if r.get("error")]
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
    ap.add_argument("--tasks", default="", help="comma-separated task ids (default: all); task~mx is a variant")
    ap.add_argument("--variants", default="", help=f"also run each task's variants: comma-separated, or 'all' "
                    f"({','.join(T.VARIANTS)})")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--memory", choices=["none", "thinking", "notes", "keep"], default="none",
                    help="loop: what the model gets back of its earlier turns (see run_loop)")
    ap.add_argument("--keep-last", type=int, default=0,
                    help="memory keep: thinking stays on the last N of the model's turns only (0: on all)")
    ap.add_argument("--port", type=int, default=34297, help="grader game port (RCON is port - 6982)")
    ap.add_argument("--tag", default="", help="appended to the run name")
    ap.add_argument("--sampler", type=json.loads, default={}, help='extra request fields as JSON, e.g. \'{"min_p": 0}\' '
                    "(not for claude- models); recorded in each row")
    a = ap.parse_args()
    if a.model.startswith("claude-"):
        from claude_model import ClaudeModel   # the Anthropic SDK; key ANTHROPIC_API_KEY
        model = ClaudeModel(a.model, a.effort or None, a.max_tokens)
    else:
        model = Model(a.model, a.effort or None, a.max_tokens)
        model.sampler = a.sampler
    ids = [x for x in a.tasks.split(",") if x] or T.all_tasks()
    ids = T.with_variants(ids, list(T.VARIANTS) if a.variants == "all" else [v for v in a.variants.split(",") if v])
    for tid in ids:
        T.load(tid)        # an unknown task or variant fails here, before any model call
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    run_id = time.strftime("%Y%m%dT%H%M%S") + f"-{re.sub(r"[:/]", "_", a.model)}-{a.view}-{a.mode}-{a.rules}" + (
        f"-mem-{a.memory}" if a.memory != "none" else "") + (f"-{a.tag}" if a.tag else "")
    RESULTS.mkdir(exist_ok=True)
    base, n = run_id, 1
    while True:   # two runs started in the same second get -2, -3, ...
        try:
            (RESULTS / run_id).mkdir()
            break
        except FileExistsError:
            n += 1
            run_id = f"{base}-{n}"
    out = RESULTS / f"{run_id}.jsonl"
    passed = errors = 0
    with Instance(port=a.port, rcon_port=a.port - 6982) as g:
        for tid in ids:
            t = T.load(tid)
            for rep in range(a.repeat):
                log: list = []
                meta: dict = {}
                head: dict = {}
                t0 = time.time()
                try:
                    if a.mode == "oneshot":
                        placements = run_oneshot(g, model, t, a.view, a.rules, log, meta)
                    else:
                        placements = run_loop(g, model, t, a.view, a.rules, a.loops, log, meta, a.memory, head, a.keep_last)
                    res = grade(g, t, placements)
                    err = None
                except Exception as exc:
                    # Not the model's failure: the model host, the grader or the harness broke. Recorded with
                    # passed None (not counted either way) and the tokens used so far; the run exits non-zero.
                    placements, res, err = [], {"passed": None, "checks": []}, f"{type(exc).__name__}: {exc}"
                    errors += 1
                row = {"run": run_id, "model": a.model, "view": a.view, "mode": a.mode, "rules": a.rules,
                       "loops": a.loops if a.mode == "loop" else None,
                       "memory": a.memory if a.mode == "loop" else None, "effort": model.effort or None,
                       "max_tokens": a.max_tokens, **({"keep_last": a.keep_last} if a.keep_last else {}), **({"sampler": a.sampler} if a.sampler else {}),
                       "task": tid, "base": t["base"], "variant": t["variant"] or None,
                       "repeat": rep, "passed": res["passed"], "checks": res["checks"], "credit": res.get("credit"),
                       "placement_errors": len(res.get("placement_errors_final") or []), "placements": len(placements),
                       **meta, "secs": round(time.time() - t0, 1), "prompt": P.prompt_hash(a.mode, a.rules, a.memory),
                       "commit": commit, **({"error": err} if err else {})}
                with out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                (RESULTS / run_id / f"{tid}-{rep}.json").write_text(json.dumps(
                    {"row": row, "placements": placements, **({"head": head} if head else {}), "messages": log}, indent=1, default=str))
                passed += bool(res["passed"])
                fails = [c["kind"] for c in res["checks"] if not c.get("ok") and not c.get("credit")]
                cr = res.get("credit")
                print(f"{'ERROR' if err else 'PASS' if res['passed'] else 'fail'} {tid}#{rep}  {row['secs']}s  turns {meta.get('turns')}  "
                      f"tokens {meta.get('in', 0)}/{meta.get('out', 0)}"
                      + (f"  failed: {','.join(fails)}" if fails else "")
                      + (f"  credit {cr[0]}/{cr[1]}" if cr else "")
                      + (f"  placement errors {row['placement_errors']}" if row["placement_errors"] else "")
                      + (f"  ERROR {err[:120]}" if err else ""), flush=True)
    total = len(ids) * a.repeat
    print(f"{passed}/{total - errors} passed" + (f", {errors} not counted (errors)" if errors else "")
          + f" -> {out.relative_to(ROOT)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
