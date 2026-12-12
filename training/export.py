#!/usr/bin/env python3
"""Turn graded attempts (spatial/results, workshop/results) into training files (training/README.md).

    .venv/bin/python training/export.py [--name all] [--models qwen4,flashnext] [--tokenizer http://axel:8000]

Writes training/data/<name>/ (kept out of git, like the transcripts it is made from):
  sft-train.jsonl, sft-test.jsonl   passing attempts as chat examples: {"messages", "tools", "meta"}
  trajectories.jsonl                every graded attempt, passed or not, with its reward: for RL baselines and
                                    preference pairs
  tasks.jsonl                       the tasks and variants with their split: what an RL run rolls out on
  report.md                         counts by model, task and split, and token lengths

An example is the conversation exactly as the model saw it: the system message, the first user message (the starting
view), then its turns. Each assistant message carries its own thinking as reasoning_content (chat templates show it
for the last turn only, as the model saw its history). Records from before 2026-12-11 lack the start of the
conversation; it is rebuilt with the harness code that made the attempt's prompt hash (training/render_heads.py),
found by checking out the commits from the row's own forward (a run is often made on uncommitted code that is
committed just after). Attempts whose prompt can't be rebuilt are left out and counted in the report.

Split: spatial attempts on the held-out variants (--test-variants, default shift) go to test; so do the tasks named
in --test-tasks. Claude's attempts are left out unless --include-claude: Anthropic's terms bar using its outputs to
train competing models, and a model learns more from its own passing attempts anyway.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SNAPS = HERE / ".snapshots"
PY = ROOT / ".venv/bin/python"
RENDER = HERE / "render_heads.py"


def git(*args) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT, check=True).stdout.strip()


# ---- the records

def records(include_claude: bool, models: list[str]) -> tuple[list[dict], collections.Counter]:
    out, skipped = [], collections.Counter()
    for kind in ("spatial", "workshop"):
        for jl in sorted((ROOT / kind / "results").glob("*.jsonl")):
            for i, line in enumerate(x for x in jl.read_text().splitlines() if x.strip()):
                row = json.loads(line)
                if row.get("passed") is None:
                    skipped["harness error"] += 1
                    continue
                if row["model"].startswith("claude-") and not include_claude:
                    skipped["claude (--include-claude)"] += 1
                    continue
                if models and not any(m in row["model"] for m in models):
                    skipped["other models (--models)"] += 1
                    continue
                f = jl.with_suffix("") / f"{row['task']}-{row['repeat']}.json"
                if not f.is_file():
                    skipped["no transcript"] += 1
                    continue
                out.append({"kind": kind, "row": row, "file": f, "counter": i})
    return out, skipped


def setting(r: dict) -> tuple:
    """What a prompt hash is a hash of."""
    row = r["row"]
    if r["kind"] == "spatial":
        return ("spatial", row.get("mode"), row.get("rules"), row.get("memory") or "none")
    return ("workshop", row.get("memory"), row.get("arm"), row.get("check_in"))


def setting_dict(s: tuple) -> dict:
    if s[0] == "spatial":
        return {"kind": "spatial", "mode": s[1], "rules": s[2], "memory": s[3]}
    return {"kind": "workshop", "memory": s[1], "arm": s[2], "check_in": s[3]}


# ---- the code that made a prompt

def snapshot(commit: str) -> Path:
    d = SNAPS / commit
    if not d.is_dir():
        tmp = SNAPS / (commit + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        paths = [p for p in ("spatial", "workshop", "scripts") if git("ls-tree", "--name-only", commit, p)]
        arch = subprocess.run(["git", "archive", commit, *paths], capture_output=True, cwd=ROOT, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(tmp), "--exclude=*/replays", "--exclude=*/results"],   # code only
                       input=arch, check=True)
        (tmp / "mod-source").symlink_to(ROOT / "mod-source")          # the built mods (not in git)
        tmp.rename(d)
    return d


def run_render(root: Path, what: str, data: list, port: int) -> list:
    p = subprocess.run([str(PY), str(RENDER), "--root", str(root), "--port", str(port), what],
                       input=json.dumps(data), capture_output=True, text=True, cwd=root)
    if "@@RESULT@@" not in p.stdout:
        raise RuntimeError(f"render_heads {what} at {root.name}: {p.stderr[-800:]}")
    return json.loads(p.stdout.split("@@RESULT@@")[-1])


def find_versions(recs: list[dict], port: int) -> dict:
    """{(setting, hash): [roots]} for every prompt that needs rebuilding: each commit from the rows' own forward that
    makes that hash, in order, then the working tree if it does. A task file may come in a later commit than the
    prompt did (a run on uncommitted code), so each attempt takes the first of these that has its task."""
    need = collections.defaultdict(set)              # (setting, hash) -> row commits
    for r in recs:
        need[(setting(r), r["row"].get("prompt"))].add(r["row"].get("commit"))
    order = git("rev-list", "--reverse", "HEAD").split()
    short = {c[:7]: i for i, c in enumerate(order)}
    found: dict = collections.defaultdict(list)
    keys = list(need)

    def check(root: Path, todo: list) -> None:
        got = run_render(root, "hash", [setting_dict(k[0]) for k in todo], port)
        for k, h in zip(todo, got):
            if h == k[1]:
                found[k].append(root)

    start = {k: min((short.get(c[:7], len(order)) for c in need[k] if c), default=0) for k in keys}
    for i in range(min(start.values(), default=len(order)), len(order)):
        todo = [k for k in keys if start[k] <= i]
        if todo:
            check(snapshot(order[i][:12]), todo)
    check(ROOT, keys)
    return found


def task_file(root: Path, kind: str, task: str) -> Path:
    return root / kind / "tasks" / f"{task.split('~')[0]}.toml"


# ---- the examples

def as_sent(log: list, memory: str) -> list:
    """The model's side of the record as it went back to the model, with each turn's own thinking attached."""
    out = []
    for m in log:
        m = dict(m)
        if m.get("role") == "assistant":
            thought = m.pop("reasoning", None) or m.pop("reasoning_content", None)
            if memory == "thinking" and thought:
                m["content"] = f"(My reasoning on this turn:)\n{thought}\n\n{m.get('content') or ''}".rstrip()
            if thought:
                m["reasoning_content"] = thought
            calls = m.get("tool_calls")
            if isinstance(calls, str):
                calls = json.loads(calls)
            if calls:
                for c in calls:
                    f = c.get("function") or {}
                    if not isinstance(f.get("arguments"), str):
                        f["arguments"] = json.dumps(f.get("arguments"))
                m["tool_calls"] = calls
            else:
                m.pop("tool_calls", None)
            m["content"] = m.get("content") or ""
        m.pop("finish_reason", None)
        out.append(m)
    return out


def meta(r: dict, split: str, head_from: str) -> dict:
    row = r["row"]
    checks = row.get("checks") or []
    return {"harness": r["kind"], "task": row["task"], "base": row.get("base") or row["task"].split("~")[0],
            "variant": row.get("variant"), "split": split, "model": row["model"], "passed": bool(row["passed"]),
            "checks_ok": sum(1 for c in checks if c.get("ok")), "checks": len(checks),
            "arm": row.get("arm"), "mode": row.get("mode"), "memory": row.get("memory"),
            "effort": row.get("effort"), "turns": row.get("turns"), "prompt": row.get("prompt"), "commit": row.get("commit"),
            "run": row["run"], "repeat": row["repeat"], "head": head_from}


def _fixed(kind: str, text: str) -> frozenset:
    """The entities a view shows that never move: spatial "(x,y) name ... (given" lines, workshop "id: name at (x,y)"
    machine and chest lines."""
    if kind == "spatial":
        return frozenset(re.findall(r"^\((-?[\d.]+),(-?[\d.]+)\) ([\w-]+)[^\n]*\(given", text, re.M))
    return frozenset(re.findall(r"^\s+([\w-]+): ([\w-]+) at \(([^)]*)\)", text, re.M))


def fits(kind: str, start: str, log: list) -> bool | None:
    """Whether a rebuilt starting view shows the same fixed entities as the attempt's first later view; None when
    there is no later view to check against."""
    want = _fixed(kind, start)
    for m in log:
        if m.get("role") in ("user", "tool") and isinstance(m.get("content"), str):
            got = _fixed(kind, m["content"])
            if got:
                return got == want
    return None


def effort_for(row: dict, effort: str) -> str:
    """The reasoning effort an example is rendered under: one level for every example (the level the trained model
    will be played at), or "row" for the level each attempt was sent. Qwen4's levels are off, low, high and xhigh;
    medium is sent as low, as axel's vLLM map does."""
    e = (row.get("effort") or "medium") if effort == "row" else effort
    return {"medium": "low", "minimal": "low"}.get(e, e)


def count_tokens(url: str, model: str, ex: dict) -> int | None:
    body = {"model": model, "messages": ex["messages"], "add_generation_prompt": False,
            "chat_template_kwargs": {"reasoning_effort": ex["reasoning_effort"]},
            **({"tools": ex["tools"]} if ex.get("tools") else {})}
    req = urllib.request.Request(url.rstrip("/") + "/tokenize", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())["count"]
    except Exception:          # noqa: BLE001
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="all")
    ap.add_argument("--models", default="", help="comma-separated parts of model names to keep (default: all)")
    ap.add_argument("--include-claude", action="store_true")
    ap.add_argument("--test-variants", default="shift")
    ap.add_argument("--test-tasks", default="", help="comma-separated base task ids held out for test")
    ap.add_argument("--tokenizer", default="", help="a vLLM server to count tokens with its chat template, "
                                                     "e.g. http://axel:8000")
    ap.add_argument("--tokenizer-model", default="Qwen4-35B-A3B")
    ap.add_argument("--unverified", action="store_true",
                    help="also export rebuilt starts that couldn't be checked (no later view, and the code versions "
                         "with its prompt disagree or there is only one)")
    ap.add_argument("--effort", default="low",
                    help="the reasoning effort each example is rendered under (Qwen4's template states it in a system "
                         "line and says high when none is given): a level for all, matching how the trained model "
                         "will be played (axel-qwen4 sends low), or 'row' for each attempt's own (default low)")
    ap.add_argument("--port", type=int, default=34391)
    a = ap.parse_args()

    recs, skipped = records(a.include_claude, [m for m in a.models.split(",") if m])
    test_variants = {v for v in a.test_variants.split(",") if v}
    test_tasks = {t for t in a.test_tasks.split(",") if t}
    print(f"{len(recs)} attempts ({dict(skipped)} left out)", flush=True)

    # the heads: recorded, in the log (one-shot), or rebuilt
    for r in recs:
        r["rec"] = json.loads(r["file"].read_text())
    rebuild = [r for r in recs if not r["rec"].get("head")
               and not (r["rec"].get("messages") and r["rec"]["messages"][0].get("role") == "system")]
    versions = find_versions(rebuild, a.port) if rebuild else {}
    print(f"{len(rebuild)} heads to rebuild; prompt versions found for "
          f"{sum(1 for r in rebuild if (setting(r), r['row'].get('prompt')) in versions)}", flush=True)
    # Each attempt tries its candidate code versions in order until the start rebuilt with one shows the same fixed
    # entities as the attempt's own later views (the prompt hash doesn't cover the task files).
    for r in rebuild:
        roots = versions.get((setting(r), r["row"].get("prompt"))) or []
        r["roots"] = [x for x in roots if task_file(x, r["kind"], r["row"]["task"]).is_file()]
        if not r["roots"]:
            r["why"] = ("no code version makes its prompt hash" if not roots
                        else "no code version with its prompt has its task")
    built: dict = {}
    pending = [r for r in rebuild if r["roots"]]
    rnd = 0
    while pending:
        jobs = collections.defaultdict(dict)        # root -> {job key: job}
        for r in pending:
            root, row = r["roots"][0], r["row"]
            if r["kind"] == "spatial":
                key = ("spatial", row["task"], row.get("view"), row.get("rules"), row.get("loops"), row.get("memory"))
                job = {"kind": "spatial", "task": row["task"], "view": row.get("view"), "mode": row.get("mode"),
                       "rules": row.get("rules"), "loops": row.get("loops"), "memory": row.get("memory") or "none"}
            else:
                key = ("workshop", row["task"], row.get("arm"), row.get("memory"), row.get("check_in"), r["counter"])
                job = {"kind": "workshop", "task": row["task"], "arm": row.get("arm"), "memory": row.get("memory"),
                       "check_in": row.get("check_in"), "counter": r["counter"]}
            r["job"] = (root, key)
            if (root, key) not in built:
                jobs[root].setdefault(key, {"id": len(jobs[root]), **job})
        for root, js in jobs.items():
            print(f"  round {rnd}: rendering {len(js)} starts with "
                  f"{'the working tree' if root == ROOT else root.name}", flush=True)
            res = run_render(root, "heads", list(js.values()), a.port)
            by_id = {x["id"]: x for x in res}
            for key, j in js.items():
                built[(root, key)] = by_id.get(j["id"], {"error": "missing"})
        nxt = []
        for r in pending:
            b = built[r["job"]]
            if "messages" not in b:
                r["why"] = b.get("error", "?")
            else:
                r["verified"] = fits(r["kind"], b["messages"][1]["content"], r["rec"].get("messages") or [])
                if r["verified"] is not False:
                    continue
                r["why"] = "the rebuilt start doesn't match the attempt's later views"
            r["roots"] = r["roots"][1:]
            if r["roots"]:
                r.pop("why", None)
                nxt.append(r)
        pending, rnd = nxt, rnd + 1

    # An attempt with no later view (it placed and submitted without looking) can't be checked that way: render its
    # start with every candidate version, and count it as checked if they all agree.
    unchecked = [r for r in rebuild if r.get("roots") and "why" not in r and r.get("verified") is None]
    agree = collections.defaultdict(dict)
    for r in unchecked:
        for root in r["roots"][1:]:
            key = r["job"][1]
            if (root, key) not in built:
                row = r["row"]
                agree[root][key] = {"id": len(agree[root]), "kind": "spatial", "task": row["task"],
                                    "view": row.get("view"), "mode": row.get("mode"), "rules": row.get("rules"),
                                    "loops": row.get("loops"), "memory": row.get("memory") or "none"}
    for root, js in agree.items():
        print(f"  checking {len(js)} starts with {root.name if root != ROOT else 'the working tree'}", flush=True)
        by_id = {x["id"]: x for x in run_render(root, "heads", list(js.values()), a.port)}
        for key, j in js.items():
            built[(root, key)] = by_id.get(j["id"], {"error": "missing"})
    for r in unchecked:
        starts = {json.dumps(built.get((root, r["job"][1]), {}).get("messages")) for root in r["roots"]}
        if len(starts) == 1 and len(r["roots"]) > 1:
            r["verified"] = "agree"
        elif len(r["roots"]) == 1:
            r["verified"] = "only"

    out_dir = HERE / "data" / a.name
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {n: (out_dir / f"{n}.jsonl").open("w") for n in ("sft-train", "sft-test", "trajectories")}
    tasks: dict = {}
    stats = collections.Counter()
    lost = collections.Counter()
    table = collections.defaultdict(lambda: collections.Counter())
    lengths = []
    for r in recs:
        rec, row = r["rec"], r["row"]
        log = rec.get("messages") or []
        if rec.get("head"):
            head, tools, head_from = rec["head"]["messages"], rec["head"]["tools"], "recorded"
        elif log and log[0].get("role") == "system":
            head, tools, head_from, log = log[:2], None, "recorded", log[2:]
        elif (r.get("roots") and "why" not in r and "messages" in built.get(r["job"], {})
              and (a.unverified or r.get("verified") in (True, "agree"))):
            b = built[r["job"]]
            head, tools = b["messages"], b["tools"]
            head_from = (("rebuilt (working tree)" if r["job"][0] == ROOT else f"rebuilt ({r['job'][0].name[:7]})")
                         + ("" if r.get("verified") is True else ", every version agrees" if r.get("verified") == "agree"
                            else ", one version" if r.get("verified") == "only" else ", unverified"))
        else:
            err = r.get("why") or ("its rebuilt start can't be checked (--unverified)" if r.get("roots") else "?")
            lost[err or "?"] += 1
            continue
        base = row.get("base") or row["task"].split("~")[0]
        split = "test" if (row.get("variant") in test_variants or base in test_tasks) else "train"
        ex = {"messages": [dict(m) for m in head] + as_sent(log, row.get("memory") or "none"), "tools": tools,
              "reasoning_effort": effort_for(row, a.effort), "meta": meta(r, split, head_from)}
        if a.tokenizer:
            ex["meta"]["tokens"] = count_tokens(a.tokenizer, a.tokenizer_model, ex)
            if ex["meta"]["tokens"]:
                lengths.append((ex["meta"]["tokens"], bool(row["passed"]), r["kind"], row["model"]))
        traj = dict(ex, reward=1.0 if row["passed"] else 0.0)
        files["trajectories"].write(json.dumps(traj) + "\n")
        if row["passed"]:
            sft = dict(ex)
            while sft["messages"] and sft["messages"][-1]["role"] != "assistant":   # end on the model's last turn
                sft["messages"] = sft["messages"][:-1]
            files[f"sft-{split}"].write(json.dumps(sft) + "\n")
            stats[f"sft-{split}"] += 1
        stats["trajectories"] += 1
        stats[f"head {head_from.split(' (')[0]}" + ("".join(", " + x for x in head_from.split(", ")[1:]))] += 1
        tkey = (r["kind"], row["task"])
        tasks.setdefault(tkey, {"harness": r["kind"], "task": row["task"], "base": base, "variant": row.get("variant"),
                                "split": split})
        table[(r["kind"], row["model"])][("pass" if row["passed"] else "fail", split)] += 1
    for f in files.values():
        f.close()
    with (out_dir / "tasks.jsonl").open("w") as f:
        for t in sorted(tasks.values(), key=lambda t: (t["harness"], t["task"])):
            f.write(json.dumps(t) + "\n")

    lines = [f"# Training export `{a.name}`", "",
             f"From {len(recs)} graded attempts; left out before export: {dict(skipped) or 'none'}.",
             f"Lost in export (no rebuildable start): {dict(lost) or 'none'}.", "",
             "| file | examples |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(stats.items())]
    lines += ["", "| harness | model | train pass | train fail | test pass | test fail |", "|---|---|---|---|---|---|"]
    for (kind, model), c in sorted(table.items()):
        lines.append(f"| {kind} | {model} | {c[('pass', 'train')]} | {c[('fail', 'train')]} | "
                     f"{c[('pass', 'test')]} | {c[('fail', 'test')]} |")
    if lengths:
        lines += ["", f"Tokens ({a.tokenizer_model} chat template, tools included):", "",
                  "| harness | attempts | passed | passed <= 32k | passed <= 64k | longest passed |", "|---|---|---|---|---|---|"]
        for kind in ("spatial", "workshop"):
            ls = [x for x in lengths if x[2] == kind]
            p = [x[0] for x in ls if x[1]]
            if ls:
                lines.append(f"| {kind} | {len(ls)} | {len(p)} | {sum(1 for x in p if x <= 32768)} | "
                             f"{sum(1 for x in p if x <= 65536)} | {max(p, default=0)} |")
    (out_dir / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
