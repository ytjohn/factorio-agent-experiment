"""Which model ran each agent in each session, and what it cost: read from the transcripts.

The transcripts are the ground truth (a config file in git says what was committed, not what ran):
  - Python era (E10-E13, scripts/lead.py): runs/*.jsonl rows with kind "llm" carry model and usage.
  - spindle era (E14 on): pi session files carry a model_change entry and, on every assistant
    message, provider, model and usage. They live in agents/.pi-agent/sessions/ (current),
    ~/.pi/agent/sessions/ (the first smoke runs) and runs/archive/*/ (copies kept between runs).

Each transcript becomes one row: agent, start/end, model(s), thinking level, model calls, tokens,
cost, largest context, tool calls and tool errors. docs/sessions.toml labels the rows (which
session, what the harness had at the time, what went wrong and whether that was the model's
judgement or the harness); scripts/model_history.py --write renders both into
docs/model-history.md.

  .venv/bin/python scripts/model_history.py            # table to stdout
  .venv/bin/python scripts/model_history.py --json     # rows as JSON
  .venv/bin/python scripts/model_history.py --write    # docs/model-history.md
"""

import argparse
import json
import re
import sys
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PI_DIRS = [ROOT / "agents" / ".pi-agent" / "sessions", Path.home() / ".pi" / "agent" / "sessions",
           ROOT / "runs" / "archive"]
SESSIONS_TOML = ROOT / "docs" / "sessions.toml"
OUT_MD = ROOT / "docs" / "model-history.md"
RUNS = ROOT / "docs" / "session-runs.jsonl"     # harness version per session (scripts/session_record.py)


def _ts(s) -> float:
    if isinstance(s, (int, float)):
        return float(s) / (1000 if s > 1e11 else 1)
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def _local(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


JOB_FAILED = re.compile(r"job j\w+ \S+ on \S+: failed after")


def _error_kind(txt: str, validation: bool) -> str:
    """Rough split for judging model vs harness: bad arguments the schema caught, refusals by the
    game or gateway rules (often the model's call), and internal errors (the harness's bug)."""
    if validation or txt.startswith("error Validation failed"):
        return "bad_args"
    t = txt.lower()
    if "internal" in t[:40] or "traceback" in t or "attempt to index" in t or "lua" in t[:60]:
        return "internal"
    return "refused"


def pi_transcript(p: Path) -> dict | None:
    row = {"file": str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p), "harness": "spindle/pi",
           "models": Counter(), "thinking": None, "calls": 0, "input": 0, "output": 0, "cache_read": 0,
           "cache_write": 0, "cost": 0.0, "max_context": 0, "tools": Counter(), "tool_errors": 0,
           "api_errors": 0, "start": None, "end": None, "agent": None, "id": None,
           "errors_by_tool": Counter(), "error_kinds": Counter(), "jobs_failed": 0}
    for line in p.open():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = r.get("timestamp")
        if t:
            t = _ts(t)
            row["start"] = row["start"] or t
            row["end"] = t
        kind = r.get("type")
        if kind == "session":
            row["id"] = r.get("id")
            row["agent"] = Path(r.get("cwd", "")).name
        elif kind == "thinking_level_change":
            row["thinking"] = r.get("thinkingLevel")
        elif kind == "message":
            m = r.get("message") or {}
            if m.get("role") == "assistant":
                u = m.get("usage") or {}
                if m.get("stopReason") in ("error", "aborted"):
                    row["api_errors"] += 1
                if not u:
                    continue
                row["calls"] += 1
                row["models"][f"{m.get('provider')}/{m.get('model')}"] += 1
                for k, src in (("input", "input"), ("output", "output"), ("cache_read", "cacheRead"),
                               ("cache_write", "cacheWrite")):
                    row[k] += u.get(src) or 0
                row["cost"] += (u.get("cost") or {}).get("total") or 0
                row["max_context"] = max(row["max_context"],
                                         (u.get("input") or 0) + (u.get("cacheRead") or 0) + (u.get("cacheWrite") or 0))
                for c in m.get("content") or []:
                    if c.get("type") == "toolCall":
                        row["tools"][c.get("name")] += 1
            elif m.get("role") == "toolResult":
                txt = "".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict))
                if m.get("isError") or txt.startswith("error "):     # pi validation, or a gateway error
                    row["tool_errors"] += 1
                    row["errors_by_tool"][m.get("toolName")] += 1
                    row["error_kinds"][_error_kind(txt, m.get("isError"))] += 1
            elif m.get("role") == "user":
                txt = "".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict)) \
                    if isinstance(m.get("content"), list) else str(m.get("content") or "")
                row["jobs_failed"] += len(JOB_FAILED.findall(txt))
    return row if row["calls"] else None


def py_transcript(p: Path) -> dict | None:
    row = {"file": str(p.relative_to(ROOT)), "harness": "python (scripts/lead.py)", "models": Counter(),
           "thinking": None, "calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "cost": 0.0,
           "max_context": 0, "tools": Counter(), "tool_errors": 0, "api_errors": 0, "start": None, "end": None,
           "agent": "lead.py", "id": p.stem,
           "errors_by_tool": Counter(), "error_kinds": Counter(), "jobs_failed": 0}
    for line in p.open():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = r.get("t")
        if t:
            row["start"] = row["start"] or t
            row["end"] = t
        if r.get("kind") == "llm":
            u = r.get("usage") or {}
            row["calls"] += 1
            row["models"][f"anthropic/{r.get('model')}"] += 1
            row["input"] += u.get("in") or 0
            row["output"] += u.get("out") or 0
            row["cache_read"] += u.get("cache_read") or 0
            row["cache_write"] += u.get("cache_write") or 0
            row["cost"] = max(row["cost"], r.get("cost_so_far") or 0)
            row["max_context"] = max(row["max_context"], (u.get("in") or 0) + (u.get("cache_read") or 0)
                                     + (u.get("cache_write") or 0))
        elif r.get("kind") == "tool":
            row["tools"][r.get("name")] += 1
            out = r.get("output")
            if isinstance(out, dict) and out.get("error"):
                row["tool_errors"] += 1
                row["errors_by_tool"][r.get("name")] += 1
                row["error_kinds"]["tool"] += 1
        elif r.get("kind") == "start" and r.get("effort"):
            row["thinking"] = f"effort {r['effort']}"
    return row if row["calls"] else None


def scan() -> list:
    rows, seen = [], set()
    for d in PI_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.jsonl")):
            if "factorio-agents" not in str(p) and d != ROOT / "runs" / "archive":
                continue
            r = pi_transcript(p)
            if r and r["id"] not in seen:        # archive copies repeat the live file
                seen.add(r["id"])
                rows.append(r)
    for p in sorted((ROOT / "runs").glob("*.jsonl")):
        head = p.open().read(4000)
        if '"kind": "llm"' in head or '"kind":"llm"' in head:
            r = py_transcript(p)
            if r:
                rows.append(r)
    rows.sort(key=lambda r: r["start"])
    for r in rows:
        r["model"] = ", ".join(m for m, _ in r["models"].most_common())
        r["minutes"] = round((r["end"] - r["start"]) / 60)
    return rows


def label(rows: list) -> list:
    """Attach the session from docs/sessions.toml: the session whose window holds the row's start."""
    if not SESSIONS_TOML.exists():
        return []
    sessions = tomllib.loads(SESSIONS_TOML.read_text()).get("session", [])
    for s in sessions:
        s["_from"] = datetime.fromisoformat(s["from"]).timestamp()
        s["_to"] = datetime.fromisoformat(s["to"]).timestamp()
        s["rows"] = []
    runs = [json.loads(l) for l in RUNS.read_text().splitlines() if l.strip()] if RUNS.exists() else []
    for s in sessions:
        s["run"] = next((x for x in runs if s["_from"] - 600 <= datetime.fromisoformat(x["from"]).timestamp() <= s["_to"]), None)
    for r in rows:
        if r["agent"] == ROOT.name:              # pi run from the repo root: an operator's test call
            continue
        for s in sessions:
            if s["_from"] <= r["start"] <= s["_to"]:
                s["rows"].append(r)
                r["session"] = s["name"]
                break
    return sessions


def _fmt_row(r: dict) -> str:
    return (f"| {r['agent']} | {r['model']} | {r.get('thinking') or ''} | {r['calls']} | "
            f"${r['cost']:.2f} | {r['max_context'] // 1000}k | {sum(r['tools'].values())} | {r['tool_errors']} | "
            f"{_kinds(r)} | {r['jobs_failed']} |")


def _harness(run: dict | None) -> str:
    """Short harness id: commit (+ uncommitted files) / tool-schema hash. Equal ids = same harness."""
    if not run:
        return "-"
    return f"`{run['commit'][:7]}`{'+%d' % len(run['dirty']) if run.get('dirty') else ''} / `{run.get('tools_hash', '?')[:7]}`"


def _kinds(r: dict) -> str:
    return " ".join(f"{k} {v}" for k, v in r["error_kinds"].most_common())


def render(rows: list, sessions: list) -> str:
    out = ["# Model history", "",
           "Which model ran each agent in each session, read from the transcripts by",
           "`scripts/model_history.py` (regenerate with `--write`). Session labels, harness state and the",
           "judgement-vs-harness notes come from `docs/sessions.toml`; per-session detail is in",
           "`docs/experiments.md`.", "",
           "Columns: model calls, cost (as the harness priced it), the largest context sent in one call,",
           "tool calls, tool calls that returned an error (kinds: bad_args = the schema rejected the arguments;",
           "refused = the game or a gateway rule said no; internal = a harness bug), and jobs that failed.", ""]
    out += ["## Timeline", "", "| session | harness | leads | reviewer | calls | cost | judgement / harness notes |",
            "|---|---|---|---|---|---|---|"]
    for s in sessions:
        leads = sorted({r["model"].split("/")[-1] for r in s["rows"] if r["agent"] != "reviewer"})
        rev = sorted({r["model"].split("/")[-1] for r in s["rows"] if r["agent"] == "reviewer"})
        out.append(f"| {s['name']} | {_harness(s.get('run'))} | {', '.join(leads) or '-'} | {', '.join(rev) or '-'} | "
                   f"{sum(r['calls'] for r in s['rows'])} | ${sum(r['cost'] for r in s['rows']):.2f} | "
                   f"{len(s.get('judgement', []))} / {len(s.get('harness_issues', []))} |")
    out += ["", "Notes counts include good calls under judgement; read the session for which way each went.",
            "Harness: git commit (+ files changed since it) / hash of the tool schemas a lead is sent, recorded",
            "at session start in `docs/session-runs.jsonl` (from session 18; earlier sessions: see Setup).", ""]
    head = ("| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |\n"
            "|---|---|---|---|---|---|---|---|---|---|")
    for s in sessions:
        out += [f"## {s['name']}", "", f"{_local(s['_from'])} to {_local(s['_to'])[11:]}. {s.get('summary', '')}".strip(), ""]
        if s.get("harness"):
            out += [f"**Setup:** {s['harness']}", ""]
        if s.get("run"):
            run = s["run"]
            prompts = ", ".join(f"{n} `{c['prompt_hash'][:7]}`" for n, c in run["controllers"].items())
            out += [f"**Harness:** commit `{run['commit']}`"
                    + (f", uncommitted: {', '.join(run['dirty'])}" if run.get("dirty") else "")
                    + f"; {run.get('tools', '?')} lead tools ({run.get('tools_chars', '?')} chars, `{run.get('tools_hash', '?')}`)"
                    + f"; prompts {prompts}", ""]
        if s["rows"]:
            out += [head] + [_fmt_row(r) for r in s["rows"]] + [""]
        elif s.get("models"):
            out += [f"**Models** (no transcript kept): {s['models']}", ""]
        for key, title in (("judgement", "Model judgement"), ("harness_issues", "Harness issues"), ("unclear", "Unclear")):
            if s.get(key):
                out += [f"**{title}:**", ""] + [f"- {x}" for x in s[key]] + [""]
    rest = [r for r in rows if not r.get("session")]
    if rest:
        out += ["## Unlabelled transcripts", "", "Tests and smoke runs outside any session window.", "",
                "| start | agent | model | calls | cost | file |", "|---|---|---|---|---|---|"]
        out += [f"| {_local(r['start'])} | {r['agent']} | {r['model']} | {r['calls']} | ${r['cost']:.2f} | `{r['file']}` |"
                for r in rest]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    rows = scan()
    sessions = label(rows)
    if a.json:
        json.dump([{**r, **{k: dict(r[k]) for k in ("models", "tools", "errors_by_tool", "error_kinds")}} for r in rows],
                  sys.stdout, indent=1)
        return
    if a.write:
        OUT_MD.write_text(render(rows, sessions))
        print(f"wrote {OUT_MD.relative_to(ROOT)}: {len(rows)} transcripts, {len(sessions)} sessions")
        return
    for r in rows:
        print(f"{_local(r['start'])} {r['minutes']:>4}m {r.get('session', '-'):<14} {r['agent']:<10} {r['model']:<32} "
              f"{r['calls']:>4} calls ${r['cost']:6.2f} ctx {r['max_context'] // 1000:>4}k "
              f"tools {sum(r['tools'].values()):>4} err {r['tool_errors']:>3} [{_kinds(r)}] jobfail {r['jobs_failed']:>3}")


if __name__ == "__main__":
    main()
