"""Record which harness each play session ran on, for comparing models on the same harness later.

run_session.sh calls this at the start and end of every session; each session is one line in
docs/session-runs.jsonl (committed, machine-written; docs/sessions.toml stays the hand-written
labels). A benchmark can only compare models across sessions whose harness matched, so the line
holds:

  commit        git HEAD when the session started
  dirty         harness files changed or new since that commit (the session ran on those, not HEAD)
  tools_hash    sha256 of the tool schemas a lead is sent (names, descriptions, parameters), and how
                many: the same commit with a different gateway still running would differ here
  prompt_hash   per controller: sha256 of its fixed context files (AGENTS.md, FACTORIO.md, LESSONS.md;
                not the wake seed, which is this world's notes) plus its start prompt
  controllers   per controller: provider, model, thinking level, compaction limit

  .venv/bin/python scripts/session_record.py start <stamp> <minutes> lead-a lead-b reviewer
  .venv/bin/python scripts/session_record.py end <stamp>
"""

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "session-runs.jsonl"
HARNESS_PATHS = ["scripts", "spindle-plugin", "agents", "mod-source"]
WORLD_FILES = {".pi/wake-seed.md"}       # this world's notes: state, not harness


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.rstrip("\n")


def _yaml_value(text: str, key: str) -> str | None:
    """agent.yaml values we need are flat `key: value` lines (no yaml module in the venv)."""
    m = re.search(rf"^\s*{key}:\s*(.+?)\s*(?:#.*)?$", text, re.M)
    return m.group(1).strip().strip('"') if m else None


def controller(name: str) -> dict:
    d = ROOT / "agents" / name
    text = (d / "agent.yaml").read_text()
    files = [f.strip() for f in (_yaml_value(text, "context_files") or "").strip("[]").split(",") if f.strip()]
    h = hashlib.sha256()
    for f in files:
        if f in WORLD_FILES:
            continue
        p = d / f
        h.update(f.encode() + b"\0" + (p.read_bytes() if p.exists() else b"") + b"\0")
    h.update((_yaml_value(text, "on_start_prompt") or "").encode())
    limit = _yaml_value(text, "context_limit")
    return {"provider": _yaml_value(text, "provider"), "model": _yaml_value(text, "model"),
            "thinking": _yaml_value(text, "thinking_level"),
            "compact_limit": int(limit) if limit and limit.isdigit() else None,
            "prompt_hash": h.hexdigest()[:12]}


def lead_tools() -> dict:
    """The tool list a lead is sent, from the running gateway (operator sees all; drop role-only ones)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from gateway_client import GatewayClient
    from gateway_core import Gateway
    c = GatewayClient("operator")
    tools = [t for t in c.welcome.get("tools", []) if t.get("name") not in Gateway.ROLE_TOOLS]
    try:
        c.ws.close()
    except Exception:
        pass
    blob = json.dumps(sorted(tools, key=lambda t: t.get("name", "")), sort_keys=True).encode()
    return {"tools_hash": hashlib.sha256(blob).hexdigest()[:12], "tools": len(tools), "tools_chars": len(blob)}


def _load() -> list:
    return [json.loads(l) for l in OUT.read_text().splitlines() if l.strip()] if OUT.exists() else []


def start(stamp: str, minutes: str, names: list) -> dict:
    dirty = [l[3:] for l in _git("status", "--porcelain", "--", *HARNESS_PATHS).splitlines() if l[:2].strip()]
    rec = {"stamp": stamp, "from": datetime.now().isoformat(timespec="seconds"), "to": None,
           "minutes": int(minutes), "commit": _git("rev-parse", "--short=10", "HEAD"),
           "dirty": dirty, "controllers": {n: controller(n) for n in names}}
    try:
        rec.update(lead_tools())
    except Exception as exc:                  # gateway down: still record the rest
        rec["tools_error"] = str(exc)[:120]
    with OUT.open("a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def end(stamp: str) -> None:
    recs = _load()
    for r in recs:
        if r["stamp"] == stamp:
            r["to"] = datetime.now().isoformat(timespec="seconds")
    OUT.write_text("".join(json.dumps(r) + "\n" for r in recs))


if __name__ == "__main__":
    if sys.argv[1] == "start":
        r = start(sys.argv[2], sys.argv[3], sys.argv[4:])
        print(f"harness: {r['commit']}{' +%d dirty' % len(r['dirty']) if r['dirty'] else ''}, "
              f"tools {r.get('tools_hash', '?')} ({r.get('tools', '?')})")
    elif sys.argv[1] == "end":
        end(sys.argv[2])
