#!/usr/bin/env python3
"""Recovery turns: where an attempt got evidence that something was wrong and then corrected it. A prototype export
that marks them, so a trainer can put the loss on those turns only (or weight them).

    .venv/bin/python training/recovery.py [--name recovery-proto] [--models axel-qwen4,flo-qwen4-q8,...]

Writes training/data/<name>/ (git-ignored):
  sft-train.jsonl   passing attempts on variants that are not held out, in export.py's shape
                    {"messages", "tools", "reasoning_effort", "meta"}, with in meta:
                      recovery_turns          indices into "messages" of the assistant turns that are recovery turns
                      recovery_turn_ordinals  the same turns counted among the assistant turns only (0 = the model's
                                              first turn): what sft.py's segment walk needs
                      evidence_turns          indices of the tool/user messages that carried the evidence
                      recovery_turns_thought  the recovery turns that have thinking (sft.py's skip-turn leaves the
                                              others out of the loss anyway)
                      recovery_episodes       one entry per episode: signals, evidence, turns, corrected, resolved
                      assistant_turns, chars  for the token estimates
  manifest.json     counts by harness / task / model / memory, what was left out and why, token estimates (chars / 4)

Nothing here starts a game. export.py rebuilds a missing start of a conversation by running a grader
(render_heads.py); this file never does: a start comes from the record itself (recorded since 2026-12-11) or from
an earlier export's trajectories.jsonl (--heads-from, default training/data/all), where it was rebuilt and checked
then. Attempts with neither are left out and counted.

Everything about "evidence" and "correction" is a heuristic over the recorded text (see SIGNALS below and
tmp/analysis/recovery/report.md for what it catches and misses):

  evidence    a block of harness messages (the tool results and user messages between two of the model's turns) that
              carries at least one signal: a refused or failed call, or a look / view showing a problem.
  correction  the model's next turns change the layout (spatial: a place or remove that takes effect, or a reset
              after a look; workshop: an order that is not a repeat of the turn that failed), before it looks or
              submits again. Those turns are the recovery turns.
  resolved    the same signal is absent from the next evidence of the same kind (the next place result has no
              error, the next look no longer shows it, the next orders are not refused). None when there is no later
              evidence of that kind.

Held out: spatial variant `shift` (--test-variants) is the test split and is never written. The workshop has no
variants; nothing is excluded there and the task is in meta.
"""

from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import export as E  # noqa: E402   (stdlib only; nothing runs at import)

BASE_MODELS = ("axel-qwen4", "flo-qwen4-q8", "qwen4-hosted", "qwen4-q8")   # the unadapted base, under its aliases

# What counts as evidence of a problem. The signals after the bar are recorded but are not "problems" by default:
# nothing in the layout or plan can answer them (the look budget is spent, the clock ran out) or the answer is
# trivial (the model replied without a tool call and was told to use one).
SPATIAL_PROBLEMS = ("place_malformed", "place_budget", "place_blocked", "place_refused", "remove_error",
                    "look_alert", "look_dead_end", "look_undelivered", "look_wrong_item", "look_lane")
WORKSHOP_PROBLEMS = ("refused", "failed", "event_step_failed", "event_job_stuck", "checkin_no_progress")
OTHER_SIGNALS = ("no_looks_left", "nudge", "event_time_up")
WINDOW = {"spatial": 4, "workshop": 2}       # how many of the model's turns after the evidence may hold the correction
ORDERS = ("walk", "take", "put", "set_recipe", "wait", "job", "cancel")     # workshop calls that change the plan


# ---- reading a record

def calls_of(m: dict) -> list[dict]:
    """An assistant message's tool calls as [{"id", "name", "args" (dict or None), "raw"}]."""
    calls = m.get("tool_calls") or []
    if isinstance(calls, str):
        try:
            calls = json.loads(calls)
        except ValueError:
            calls = []
    out = []
    for c in calls:
        f = c.get("function") or {}
        raw = f.get("arguments")
        args = raw
        if isinstance(raw, str):
            try:
                args = json.loads(raw)
            except ValueError:
                args = None
        out.append({"id": c.get("id"), "name": f.get("name"), "args": args if isinstance(args, dict) else None,
                    "raw": raw if isinstance(raw, str) else json.dumps(raw, sort_keys=True)})
    return out


def thinking(m: dict) -> str:
    return m.get("reasoning") or m.get("reasoning_content") or ""


def turns_of(log: list) -> list[dict]:
    """The model's turns with what came back: [{"i": index of the assistant message, "calls", "results": [(index,
    call or None, text)]}]. A result with no call is a user message (a nudge, or the workshop's events and view)."""
    out, cur, by_id = [], None, {}
    for i, m in enumerate(log):
        role = m.get("role")
        if role == "assistant":
            cur = {"i": i, "calls": calls_of(m), "results": []}
            by_id = {c["id"]: c for c in cur["calls"]}
            out.append(cur)
        elif cur is not None and role in ("tool", "user"):
            text = m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content"))
            cur["results"].append((i, by_id.get(m.get("tool_call_id")) if role == "tool" else None, text or ""))
    return out


# ---- spatial signals

_spatial_task = None


def spatial_task(task_id: str) -> dict | None:
    """The task as the working tree has it, variant applied (pure Python: spatial/task.py's loader). None if it
    can't be loaded; the look_undelivered and look_wrong_item signals then go unseen."""
    global _spatial_task
    if _spatial_task is None:
        spec = importlib.util.spec_from_file_location("_recovery_spatial_task", ROOT / "spatial" / "task.py")
        _spatial_task = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_spatial_task)
    try:
        return _spatial_task.load(task_id)
    except Exception:          # noqa: BLE001
        return None


def _alert_kinds(view: str) -> set[str]:
    """The kinds of alert a view lists: "items on the ground", "mixed lane", "transport-belt: no power", ..."""
    m = re.match(r"Alerts:(.*?)(?:\n\n|\Z)", view, re.S)
    out = set()
    for line in (m[1] if m else "").splitlines():
        line = line.strip()
        if not line or line == "none":
            continue
        if line.startswith("items on the ground"):
            out.add("items on the ground")
        elif "mixed lane" in line:
            out.add("mixed lane")
        else:
            k = re.match(r"\d+ (.+?) at ", line)
            out.add(k[1] if k else line)
    return out


def _belt_ends(view: str) -> set[str]:
    """Positions "(x,y)" of the belt ends a view lists that no inserter picks up from."""
    m = re.search(r"^Belt ends[^\n]*\n(.*?)(?:\n\n|\Z)", view, re.S | re.M)
    out = set()
    for line in (m[1] if m else "").splitlines():
        p = re.match(r"\s+(\([^)]*\)) facing", line)
        if p and "picks up from here" not in line:
            out.add(p[1])
    return out


def _entity_line(view: str, at: list) -> str | None:
    """The entity-list line of whatever is at a position; None when there is none."""
    pos = "({:g},{:g})".format(*at)
    m = re.search(r"^" + re.escape(pos) + r" ([\w-]+)([^\n]*)$", view, re.M)
    return m[2] if m else None


def _counts(text: str) -> dict:
    return {k: int(v) for k, v in re.findall(r"([\w-]+) (\d+)(?![\d.])", text)}


def _contents(view: str, at: list) -> dict | None:
    """What the entity at a position holds, all its inventories together (a chest's contents, a furnace's fuel,
    input and output), from a view's entity list; None when there is no such line."""
    line = _entity_line(view, at)
    if line is None:
        return None
    return _counts(re.sub(r"\[[^\]]*\]|\([^)]*\)", "", line))


def _lanes(view: str, at: list) -> tuple[dict, dict] | None:
    """(left lane, right lane) of the belt at a position, each {item: count}; None when nothing is there."""
    line = _entity_line(view, at)
    if line is None:
        return None
    m = re.search(r"left lane: ([^;]*); right lane: ([^(\[]*)", line)
    return (_counts(m[1]), _counts(m[2])) if m else ({}, {})


def look_signals(view: str, start: str, task: dict | None) -> list[str]:
    """What a look shows that the start of the attempt didn't and that reads as a problem. A look shows the state
    after 30 game seconds, not the grade: a layout that is merely slow reads as undelivered. Read from the task's
    checks: items_in (a chest or machine holds none of the item, or holds one it must not), lanes_filled, lane_only
    and lanes_split (the belt at the check's position). Not read: fluid_in, powered, working, drills_feed,
    belt_full, ore_covered, made, placed, nothing_on_ground (the alerts cover power and items on the ground)."""
    kinds = _alert_kinds(view) - _alert_kinds(start)
    checks = [c for c in (task or {}).get("check", []) if not c.get("credit")]
    if checks and all(c.get("kind") in ("powered", "working") for c in checks):
        kinds = {k for k in kinds if "power" in k or "fuel" in k}      # a power-only task: nothing is meant to flow
    out = [f"look_alert:{k}" for k in sorted(kinds)]
    goal_ends = {"({:g},{:g})".format(*c["at"]) for c in (task or {}).get("check", []) if "at" in c}
    if _belt_ends(view) - _belt_ends(start) - goal_ends:
        out.append("look_dead_end")
    for c in (task or {}).get("check", []):
        if c.get("credit") or "at" not in c:
            continue
        if c.get("kind") in ("lanes_filled", "lane_only", "lanes_split"):
            lanes = _lanes(view, c["at"])
            if lanes is None:
                out.append("look_lane:no belt")
                continue
            left, right = lanes
            if c["kind"] == "lanes_filled":
                if not (left.get(c["item"]) and right.get(c["item"])):
                    out.append(f"look_lane:{c['item']} not on both lanes")
            elif c["kind"] == "lane_only":
                sides = [s for n, s in (("left", left), ("right", right)) if not c.get("lane") or c["lane"] == n]
                if any(k not in c["items"] for s in sides for k in s):
                    out.append("look_wrong_item:" + ",".join(c["items"]))
                elif not any(s.get(k) for s in sides for k in c["items"]):
                    out.append("look_undelivered:" + ",".join(c["items"]))
            else:
                a, b = c["items"]
                if not ((set(left), set(right)) in (({a}, {b}), ({b}, {a}))):
                    out.append("look_lane:" + ",".join(c["items"]) + " not one a lane")
            continue
        if c.get("kind") != "items_in":
            continue
        have = _contents(view, c["at"])
        if have is None:
            continue
        n = have.get(c["item"], 0)
        if "at_most" in c:
            if n > c["at_most"]:
                out.append(f"look_wrong_item:{c['item']}")
        elif n < 1:                               # nothing of it there yet (the check's own bar may be higher)
            out.append(f"look_undelivered:{c['item']}")
    return out


def _place_signal(err: str) -> str:
    if err.startswith("nothing placed"):
        return "place_malformed"
    if re.search(r"^no .* left \(allowed", err):
        return "place_budget"
    if "cannot place" in err or "in the way" in err:
        return "place_blocked"
    return "place_refused"


def spatial_signals(turn: dict, start: str, task: dict | None) -> list[tuple[int, str]]:
    """(message index, signal) for each problem in what came back from one turn."""
    out = []
    for i, call, text in turn["results"]:
        if call is None:
            if text.startswith("Use the tools"):
                out.append((i, "nudge"))
            continue
        name = call["name"]
        if name in ("place", "remove"):
            try:
                res = json.loads(text)
            except ValueError:
                res = []
            for r in res if isinstance(res, list) else []:
                if isinstance(r, dict) and r.get("error"):
                    out.append((i, _place_signal(r["error"]) if name == "place" else "remove_error"))
        elif name == "look":
            if text.startswith("No looks left"):
                out.append((i, "no_looks_left"))
            else:
                out += [(i, s) for s in look_signals(text, start, task)]
    return out


def _spatial_change(turn: dict, after_look: bool) -> bool:
    """Whether a turn changed the layout: a place or remove that took effect. After a look that showed a problem a
    reset counts too (the prompt's own advice: items from an earlier layout stay until a reset)."""
    for _, call, text in turn["results"]:
        if call is None:
            continue
        if call["name"] in ("place", "remove"):
            try:
                res = json.loads(text)
            except ValueError:
                continue
            if isinstance(res, list) and any(isinstance(r, dict) and not r.get("error") for r in res):
                return True
        elif call["name"] == "reset" and after_look:
            return True
    return False


# ---- workshop signals

def _state(view: str) -> list[str]:
    """The machine and chest lines of a workshop view (what progress shows in), bodies left out."""
    m = re.search(r"^Machines:\n(.*?)^Bodies:", view, re.S | re.M)
    return [ln.strip() for ln in (m[1] if m else "").splitlines() if ln.startswith("  ")]


def workshop_signals(turn: dict, prev_state: list[str] | None) -> tuple[list[tuple[int, str]], list[str] | None]:
    """(message index, signal) for one turn's results, and the state its last view shows."""
    out, state = [], prev_state
    for i, call, text in turn["results"]:
        if call is not None:
            first = text.split("\n", 1)[0]
            if first.startswith("refused"):
                out.append((i, f"refused:{call['name']}"))
            elif first.startswith("failed"):
                out.append((i, f"failed:{call['name']}"))
            if call["name"] == "look" and _state(text):
                state = _state(text)
            continue
        if text.startswith("Use the tools"):
            out.append((i, "nudge"))
            continue
        ev = text.split("\n", 1)[0]
        if "time is up" in ev:
            out.append((i, "event_time_up"))
        if " stuck after " in ev:
            out.append((i, "event_job_stuck"))
        if re.search(r"agent_\d+: \w+: ", ev):
            out.append((i, "event_step_failed"))
        now = _state(text)
        if "check-in" in ev and now and prev_state is not None and now == prev_state:
            out.append((i, "checkin_no_progress"))
        if now:
            state = now
    return out, state


def _orders(turn: dict) -> set[tuple]:
    return {(c["name"], c["raw"]) for c in turn["calls"] if c["name"] in ORDERS}


# ---- episodes

def episodes(kind: str, log: list, start: str = "", task: dict | None = None,
             problems: tuple | None = None) -> list[dict]:
    """The evidence in an attempt's record, one episode per block of harness messages that carries a problem signal:
        {"turn": index of the model's turn the evidence answers, "evidence": [message indices], "signals": [...],
         "next_turn": index of the model's next turn (None at the end), "recovery_turns": [indices], "corrected",
         "resolved" (True / False / None)}
    Indices are into `log`. `start` is the starting view (the first user message), which the spatial look signals
    are compared with."""
    problems = problems or (SPATIAL_PROBLEMS if kind == "spatial" else WORKSHOP_PROBLEMS)
    turns = turns_of(log)
    sigs, state = [], (_state(start) or None)
    for t in turns:
        if kind == "spatial":
            sigs.append(spatial_signals(t, start, task))
        else:
            s, state = workshop_signals(t, state)
            sigs.append(s)

    def is_problem(s: str) -> bool:
        return s.split(":")[0] in problems

    out = []
    for k, t in enumerate(turns):
        mine = [(i, s) for i, s in sigs[k] if is_problem(s)]
        if not mine:
            continue
        names = sorted({s for _, s in mine})
        from_look = any(s.startswith("look_") for s in names)
        ep = {"turn": t["i"], "evidence": sorted({i for i, _ in mine}), "signals": names,
              "next_turn": turns[k + 1]["i"] if k + 1 < len(turns) else None,
              "recovery_turns": [], "corrected": False, "resolved": None}
        window = turns[k + 1:k + 1 + WINDOW[kind]]
        for j, w in enumerate(window, start=k + 1):
            if kind == "spatial":
                if _spatial_change(w, from_look):
                    ep["recovery_turns"].append(w["i"])
                if any(c["name"] in ("look", "submit") for c in w["calls"]):
                    break
            else:
                orders = _orders(w)
                if orders and not orders <= _orders(t):        # an order, and not just the failed turn's again
                    ep["recovery_turns"].append(w["i"])
                    break
        ep["corrected"] = bool(ep["recovery_turns"])
        if ep["corrected"]:
            ep["resolved"] = _resolved(kind, names, turns, sigs, k, ep["recovery_turns"])
        out.append(ep)
    return out


def _resolved(kind: str, names: list[str], turns: list, sigs: list, k: int, rec: list[int]) -> bool | None:
    """Whether the next evidence of the same kind no longer carries the episode's signals."""
    first = next(j for j, t in enumerate(turns) if t["i"] == rec[0])
    if kind == "workshop":
        later = {s.split(":")[0] for _, s in sigs[first]}
        return not (later & {"refused", "failed", "event_step_failed", "event_job_stuck"})
    verdicts = []
    place_names = [s for s in names if s.startswith(("place_", "remove_"))]
    if place_names:
        for j in range(first, len(turns)):
            if any(c["name"] in ("place", "remove") for c in turns[j]["calls"]):
                verdicts.append(not any(s.startswith(("place_", "remove_")) for _, s in sigs[j]))
                break
    look_names = {s for s in names if s.startswith("look_")}
    if look_names:
        for j in range(first, len(turns)):
            looked = [c for _, c, txt in turns[j]["results"] if c and c["name"] == "look"
                      and not txt.startswith("No looks left")]
            if looked:
                verdicts.append(not (look_names & {s for _, s in sigs[j]}))
                break
    return all(verdicts) if verdicts else None


def unprompted_revisions(kind: str, log: list, eps: list[dict]) -> list[int]:
    """The model's turns that undo its own work with no harness evidence behind them (its own realisation, or
    evidence the detector doesn't see): spatial turns with a remove that took effect, a reset, or a placement that
    replaced one of its own; workshop turns that cancel a job. Turns already marked as recovery turns are left out."""
    marked = {i for e in eps for i in e["recovery_turns"]}
    out = []
    for t in turns_of(log):
        if t["i"] in marked:
            continue
        hit = False
        for _, call, text in t["results"]:
            if call is None:
                continue
            if kind == "spatial":
                hit |= call["name"] == "reset" or (call["name"] == "remove" and '"removed"' in text) \
                    or (call["name"] == "place" and '"replaced": true' in text)
            else:
                hit |= call["name"] == "cancel" and "stopped its job" in text
        if hit:
            out.append(t["i"])
    return out


# ---- the export

def held_out(row: dict, test_variants: set[str]) -> bool:
    """A spatial attempt on a held-out variant (any of the variant's ops: mx~shift is held out too)."""
    return bool(set((row.get("variant") or "").split("~")) & test_variants)


def head_of(rec: dict) -> tuple[list, list | None, list, str] | None:
    """(head messages, tools, the model's side, how the head was got) from the record alone; None when the record
    doesn't have the start of the conversation."""
    log = rec.get("messages") or []
    if rec.get("head"):
        return rec["head"]["messages"], rec["head"]["tools"], log, "recorded"
    if log and log[0].get("role") == "system":
        return log[:2], None, log[2:], "recorded"
    return None


def earlier_heads(path: Path, want: set[tuple]) -> dict:
    """Starts rebuilt (and checked) by an earlier export.py run, from its trajectories.jsonl: {(harness, run, task,
    repeat): (head messages, tools, how got)} for the attempts in `want`."""
    out = {}
    if not path.is_file() or not want:
        return out
    with path.open() as f:
        for line in f:
            ex = json.loads(line)
            meta = ex["meta"]
            key = (meta["harness"], meta["run"], meta["task"], meta["repeat"])
            if key in want:
                out[key] = (ex["messages"][:2], ex["tools"], ex["meta"]["head"] + ", from an earlier export")
    return out


def _chars(m: dict) -> int:
    n = len(m.get("content") or "") + len(m.get("reasoning_content") or "")
    return n + sum(len(json.dumps(c)) for c in m.get("tool_calls") or [])


def example(r: dict, head: list, tools: list | None, log: list, head_from: str, effort: str = "low",
            task: dict | None = None) -> dict:
    """One attempt as export.py's example, ending on the model's last turn, with the recovery markers in meta."""
    row = r["row"]
    msgs = [dict(m) for m in head] + E.as_sent(log, row.get("memory") or "none")
    while msgs and msgs[-1]["role"] != "assistant":
        msgs.pop()
    start = next((m["content"] for m in head if m.get("role") == "user"), "")
    eps = episodes(r["kind"], log, start, task)
    off = len(head)
    last = len(msgs) - 1
    for e in eps:                                  # indices into the example's messages
        for k in ("evidence", "recovery_turns"):
            e[k] = [i + off for i in e[k]]
        e["turn"] += off
        e["next_turn"] = e["next_turn"] + off if e["next_turn"] is not None else None
    rec_turns = sorted({i for e in eps for i in e["recovery_turns"] if i <= last})
    asst = [i for i, m in enumerate(msgs) if m["role"] == "assistant"]
    meta = E.meta(r, "train", head_from)
    meta.update(
        recovery_turns=rec_turns,
        recovery_turn_ordinals=[asst.index(i) for i in rec_turns],
        evidence_turns=sorted({i for e in eps for i in e["evidence"]}),
        recovery_episodes=eps,
        unprompted_revisions=[i + off for i in unprompted_revisions(r["kind"], log, eps)],
        assistant_turns=len(asst),
        chars={"all": sum(_chars(m) for m in msgs) + len(json.dumps(tools or [])),
               "assistant": sum(_chars(msgs[i]) for i in asst),
               "recovery": sum(_chars(msgs[i]) for i in rec_turns),
               "recovery_thinking": sum(len(msgs[i].get("reasoning_content") or "") for i in rec_turns),
               "recovery_thought": sum(_chars(msgs[i]) for i in rec_turns if msgs[i].get("reasoning_content"))},
        recovery_turns_thought=[i for i in rec_turns if msgs[i].get("reasoning_content")])
    return {"messages": msgs, "tools": tools, "reasoning_effort": E.effort_for(row, effort), "meta": meta}


def mask_to_recovery(segs: list, ordinals) -> tuple[int, int]:
    """For sft.py: leave only the recovery turns trainable in the encoder's segment list, in place. Turns are found
    the way sft.mask_empty_thinking finds them (an asst/role control segment starting "<|im_start|>" to the one
    holding "<|im_end|>") and counted from 0; `ordinals` is the example's meta["recovery_turn_ordinals"]. Returns
    (assistant turns, turns left trainable)."""
    keep, n, cur = set(ordinals), 0, None
    for s in segs:
        if s.tag == "asst/role" and s.allow_special and s.text.startswith("<|im_start|>"):
            cur = n
        if cur is not None and cur not in keep:
            s.trainable = False
        if cur is not None and s.tag == "asst/role" and s.allow_special and "<|im_end|>" in s.text:
            cur, n = None, n + 1
    return n, len([o for o in keep if o < n])


def base_records(models: tuple = BASE_MODELS) -> tuple[list[dict], collections.Counter]:
    """export.py's graded records, narrowed to exactly these model aliases (export matches by substring, which
    would let the adapters through: flo-qwen4-q8-sft-...)."""
    recs, skipped = E.records(False, list(models))
    keep = [r for r in recs if r["row"]["model"] in models]
    skipped["an adapter or another model"] += len(recs) - len(keep)
    return keep, skipped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="recovery-proto")
    ap.add_argument("--models", default=",".join(BASE_MODELS), help="exact model aliases (default: the base's)")
    ap.add_argument("--test-variants", default="shift", help="held-out spatial variants: never written")
    ap.add_argument("--heads-from", default=str(HERE / "data" / "all" / "trajectories.jsonl"),
                    help="an earlier export's trajectories.jsonl, for starts the records don't have")
    ap.add_argument("--effort", default="low")
    a = ap.parse_args()

    test_variants = {v for v in a.test_variants.split(",") if v}
    recs, skipped = base_records(tuple(m for m in a.models.split(",") if m))
    left = collections.Counter()
    todo = []
    for r in recs:
        if not r["row"]["passed"]:
            left["failed attempts (not SFT data)"] += 1
        elif r["kind"] == "spatial" and held_out(r["row"], test_variants):
            left["passed, held-out variant (" + ",".join(sorted(test_variants)) + ")"] += 1
        else:
            r["rec"] = json.loads(r["file"].read_text())
            todo.append(r)
    need = {(r["kind"], r["row"]["run"], r["row"]["task"], r["row"]["repeat"]) for r in todo if not head_of(r["rec"])}
    old = earlier_heads(Path(a.heads_from), need)

    out_dir = HERE / "data" / a.name
    out_dir.mkdir(parents=True, exist_ok=True)
    by = collections.defaultdict(collections.Counter)
    total = collections.Counter()
    heads = collections.Counter()
    with (out_dir / "sft-train.jsonl").open("w") as f:
        for r in todo:
            row = r["row"]
            got = head_of(r["rec"])
            if got:
                head, tools, log, head_from = got
            else:
                key = (r["kind"], row["run"], row["task"], row["repeat"])
                if key not in old:
                    left["passed, no start of the conversation (not recorded, not in --heads-from)"] += 1
                    continue
                (head, tools, head_from), log = old[key], r["rec"].get("messages") or []
            task = spatial_task(row["task"]) if r["kind"] == "spatial" else None
            ex = example(r, head, tools, log, head_from, a.effort, task)
            assert not held_out(ex["meta"], test_variants)
            f.write(json.dumps(ex) + "\n")
            m = ex["meta"]
            heads[head_from.split(" (")[0] + (", from an earlier export" if "earlier" in head_from else "")] += 1
            c = {"examples": 1, "with recovery": bool(m["recovery_turns"]), "recovery turns": len(m["recovery_turns"]),
                 "assistant turns": m["assistant_turns"], "episodes": len(m["recovery_episodes"]),
                 "tokens all": m["chars"]["all"] // 4, "tokens assistant": m["chars"]["assistant"] // 4,
                 "tokens recovery": m["chars"]["recovery"] // 4,
                 "recovery turns with thinking": len(m["recovery_turns_thought"]),
                 "with a thought recovery turn": bool(m["recovery_turns_thought"]),
                 "tokens recovery, turns with thinking": m["chars"]["recovery_thought"] // 4,
                 "under 8k tokens": m["chars"]["all"] // 4 <= 8192, "under 16k tokens": m["chars"]["all"] // 4 <= 16384,
                 "under 16k with a thought recovery turn": m["chars"]["all"] // 4 <= 16384 and bool(m["recovery_turns_thought"]),
                 "under 8k with a thought recovery turn": m["chars"]["all"] // 4 <= 8192 and bool(m["recovery_turns_thought"])}
            c = {k: int(v) for k, v in c.items()}
            for key in (("harness", m["harness"]), ("task", f"{m['harness']}/{m['base']}"), ("model", m["model"]),
                        ("memory", f"{m['harness']}/{m['memory']}"), ("variant", f"{m['harness']}/{m['variant']}")):
                by[key].update(c)
            total.update(c)
    manifest = {"name": a.name, "models": a.models.split(","), "held_out_variants": sorted(test_variants),
                "token_estimate": "characters / 4 (content, thinking, tool calls; 'all' adds the tool list)",
                "graded_attempts": len(recs), "left_out_before": dict(skipped), "left_out": dict(left),
                "heads": dict(heads), "total": dict(total),
                **{g: {k[1]: dict(v) for k, v in sorted(by.items()) if k[0] == g}
                   for g in ("harness", "memory", "model", "variant", "task")}}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps({k: manifest[k] for k in ("graded_attempts", "left_out", "heads", "total", "harness", "memory")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
