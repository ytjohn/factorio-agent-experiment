"""Gateway core: tools, jobs, leases, events, messages and mission claims (docs/gateway.md).

Transport-free so it can be driven in-process (tests, lead.py) or by the websocket server in
gateway.py. One Driver (one RCON connection) is shared by everything; behaviours run as jobs in
threads, one per body. Events go to listeners registered per controller; events for a
controller with no listener are kept (bounded) and handed over when it reconnects.
"""

import json
import math
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import actions as A
import behaviors as B
import building as BL
import plans as PL
import progress as PG
import templates as TP
import connections as CN
import memory as MEM
import planner as PN
import critical as CR
import belt_trace as BT
import areas as AR
import playbook as PB
import template_guard as TG
import blocks as BK
import workshop as WS
import world as W
from driver import ROOT, Driver, JobCancelled

LEASE_TTL_S = 600
POLL_S = 20
SUMMARY_S = 300
KIT_ROUNDS = 6           # build_plan: fetch-from-the-kit-and-build rounds in one job
CHAIN_MAX = 8            # jobs a lead can queue on a body after the first ("then")
CHAIN_NO_READ = {"wait", "right_now", "messages"}   # reads that make no sense mid-chain
CHAIN_READ_CHARS = 1500  # a read's result kept in the chain summary (sa-2 s4: lead-b ended a chain with a trace)
WORLD_SCAN_S = 300       # charted chunks (bodies, radars, players) scanned for resource patches this often
IDLE_WAKE_S = 180        # a held body idle this long wakes its lead (once per idle stretch); pool bodies wake all leads
CRITICAL_S = 120         # critical checks re-measured this often; a change wakes every controller
CHECKPOINT_S = 1200      # factory report to every controller; leads report, the reviewer reviews
VIEWERS = {"web"}         # the web viewer's login (docs/viewer.md): not a controller, only web_chat and reads
REVIEWER_WAKES = {"checkpoint", "message", "chat", "gateway_restart"}   # everything else is background for it
BUILD_JOBS = {"place_pipe", "place_underground", "set_inserter_filter", "set_splitter", "place", "place_many", "place_belt", "build_plan", "rotate", "build_drill", "place_pole_line",
              "pickup", "set_recipe"}   # after these, the job result says whether the area's connections work
MANUAL_TOOLS = {"gather": "hand-mining", "fetch": "carrying", "collect": "carrying", "deposit": "carrying",
                "insert": "carrying", "extract": "carrying", "refuel": "refuelling", "upkeep": "refuelling",
                "keep_fueled": "refuelling", "smelt": "hand-smelting", "load_labs": "carrying", "scoop": "carrying"}
MAX_RESULT_CHARS = 3000
EVENT_BACKLOG = 200
# Event kinds where a newer one replaces the last in an offline controller's backlog: a full factory
# report or a rate summary is stale once the next arrives (session 22: 34 overnight checkpoints,
# ~175k chars, landed in every controller's second message).
SUPERSEDED_KINDS = {"checkpoint", "production"}
SUMMARY_ITEMS = ["iron-plate", "copper-plate", "steel-plate", "coal", "stone", "iron-gear-wheel",
                 "electronic-circuit", "automation-science-pack", "logistic-science-pack"]


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Tool:
    name: str
    kind: str                     # read | instant | job
    description: str
    properties: dict
    required: list
    fn: Callable                  # (core, controller, args) -> result  (job: -> callable)
    body: bool = False            # takes a `body` argument that must be leased by the caller
    min_mod: tuple = (0, 0, 0)    # hidden when the running mod is older


@dataclass
class Job:
    id: str
    body: str
    tool: str
    args: dict
    controller: str
    state: str = "running"        # running | done | failed | interrupted
    result: dict | None = None
    started: float = field(default_factory=time.time)
    ended: float | None = None
    thread: threading.Thread | None = None
    chain: list = field(default_factory=list)       # jobs still to run on this body after this one ("then")
    chain_done: list = field(default_factory=list)  # earlier steps of this chain: short views

    def view(self) -> dict:
        return {"id": self.id, "body": self.body, "tool": self.tool, "args": self.args, "state": self.state,
                "controller": self.controller, "secs": round((self.ended or time.time()) - self.started),
                **({"result": self.result} if self.result is not None else {})}


def _step_view(view: dict) -> dict:
    """A finished chain step, short: tool, state, secs and the result's key lines."""
    r = view.get("result") or {}
    keep = {k: r[k] for k in ("built_now", "still_missing", "placed", "arrived", "kit_fetched", "collected", "error")
            if k in r}
    return {"id": view["id"], "tool": view["tool"], "state": view["state"], "secs": view["secs"], **keep}


def _shrink(obj, limit: int = MAX_RESULT_CHARS):
    s = json.dumps(obj, default=str)
    if len(s) <= limit:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            vs = json.dumps(v, default=str)
            out[k] = v if len(vs) < limit // 4 else (vs[: limit // 4] + "…")
        return out
    return s[:limit] + "…"


class Gateway:
    def __init__(self, d: Driver, world_id: str, state_root: Path | None = None, start_poller: bool = True,
                 record: bool = True):
        self.d = d
        self.world_id = world_id
        self.dir = (state_root or ROOT / "state") / world_id
        self.dir.mkdir(parents=True, exist_ok=True)
        # Per-world state files for the existing modules
        W.STATE = self.dir / "world.json"
        PL.PLANS = self.dir / "plans.json"
        PG.configure(self.dir)                         # the world's mission ladder (world-config.json)
        self.lock = threading.RLock()
        self.listeners: dict[str, Callable[[dict], None]] = {}
        self.backlog: dict[str, deque] = {}
        self.last_seen: dict[str, float] = {}
        self.jobs: dict[str, Job] = {}
        self.running: dict[str, Job] = {}          # body -> job
        self.messages: deque = deque(maxlen=50)
        self.idle_since: dict[str, float] = {}     # body -> when it last became idle (job end, lease change, start)
        self.idle_told: set = set()                # bodies whose current idle stretch was already announced
        self.critical_cache: dict = {}             # last critical check: {"t", "open": [...], "ok": [...]}
        self._last_critical = 0.0
        self._last_world_scan = 0.0
        self._cache: dict = {}                     # small read caches for right_now: key -> (t, value)
        self.offers: dict[str, dict] = {}
        self.world_cfg = self._load_json("world.json.meta", {})
        self.leases: dict[str, str | None] = self._load_json("leases.json", {})
        self.claims: dict[str, str] = self._load_json("claims.json", {})
        self._check_world()
        self.bodies = self._discover_bodies()
        for b in self.bodies:
            self.leases.setdefault(b, None)
        for ctrl, bodies in (self.world_cfg.get("bodies") or {}).items():
            for b in bodies:
                if b in self.leases and self.leases[b] is None:
                    self.leases[b] = ctrl
        self._save_json("leases.json", self.leases)
        for b in self.bodies:
            self.apply_label(b)
            # No job survives a gateway restart: stop movement left over from one, or the next walk
            # is refused with "already walking" (sa-1: agent_1 was blocked for 6 minutes).
            for m in ("stop_walking", "stop_mining"):
                try:
                    self.d.call(b, m, log=False)
                except Exception:
                    pass
        from explorers import SharedWorld
        self.shared_world = SharedWorld(d, self.bodies)
        self.shared_world.active = set()
        mv = tuple(int(x) for x in self.mod_version().split('.'))
        self.tools = {t.name: t for t in build_tools() if mv >= t.min_mod}
        self._known_tech = None
        self._mission_states = None
        self._last_summary = time.time()
        self._last_checkpoint = time.time()
        # Restart notices only for controllers that were connected just before this gateway started
        # (from the last heartbeat); a normal session start gets none (it raced the start prompt).
        prev = self._load_json("gateway.json", {})
        recent = time.time() - float(prev.get("t") or 0) < 120
        self._restart_told: set = set() if recent else {"*all*"}
        self._was_connected = set(prev.get("connected") or []) if recent else set()
        self.reviewers = set(self.world_cfg.get("reviewers") or ["reviewer"])
        self._stop = threading.Event()
        self.recorder = None
        if start_poller:
            threading.Thread(target=self._poll_loop, name="gateway-poll", daemon=True).start()
            if record:
                from recorder import Recorder       # replay log for the web viewer (docs/viewer.md)
                self.recorder = Recorder(d, world_id, self.dir / "replay", gateway=self).start()

    # ------------------------------------------------------------------ persistence
    def _load_json(self, name: str, default):
        p = self.dir / name
        return json.loads(p.read_text()) if p.exists() else default

    _save_lock = threading.Lock()

    def _save_json(self, name: str, obj) -> None:
        """Whole-file replace through a temp file of its own: two threads sharing one temp name wrote into
        the same file and left leases.json with trailing bytes (after session 25: the gateway wouldn't start)."""
        p = self.dir / name
        text = json.dumps(obj, indent=1, default=str)
        with self._save_lock:
            tmp = p.with_suffix(p.suffix + f".{threading.get_ident()}.tmp")
            tmp.write_text(text)
            tmp.replace(p)

    def _append_log(self, name: str, rec: dict) -> None:
        with (self.dir / name).open("a") as f:
            f.write(json.dumps({"t": round(time.time(), 3), **rec}, default=str) + "\n")

    def _check_world(self) -> None:
        seed = self.d.lua("rcon.print(game.surfaces[1].map_gen_settings.seed)")
        if not self.world_cfg:
            self.world_cfg = {"world_id": self.world_id, "seed": seed, "created": time.time(), "bodies": {}}
            self._save_json("world.json.meta", self.world_cfg)
        elif self.world_cfg.get("seed") != seed:
            raise ToolError("world_changed", f"map seed {seed} does not match world {self.world_id} "
                                             f"(seed {self.world_cfg.get('seed')})")

    def _discover_bodies(self) -> list[str]:
        res = self.d.call("agent", "list_agent_meta", log=False)
        if not res or not res.get("ok"):
            raise ToolError("game_error", f"list_agent_meta failed: {res}")
        return [m["interface_name"] for m in res["result"]]

    def stop(self) -> None:
        self._stop.set()
        if self.recorder:
            self.recorder.stop()

    # ------------------------------------------------------------------ controllers + events
    def connect(self, controller: str, listener: Callable[[dict], None]) -> dict:
        with self.lock:
            self.listeners[controller] = listener
            self.last_seen[controller] = time.time()
            late = list(self.backlog.pop(controller, []))
        for ev in late:
            listener({**ev, "late": True})
        if controller not in self._restart_told and controller in self._was_connected:
            self._restart_told.add(controller)
            listener({"type": "event", "class": "wake", "kind": "gateway_restart", "t": round(time.time(), 3),
                      "note": "The gateway restarted: jobs that were running are gone and won't report. "
                              "Check fac_list_bodies and restart your bodies' jobs (including fuel duty)."})
        return {"world_id": self.world_id, "tick": self.d.tick(), "bodies": self.my_bodies(controller),
                "mod_version": self.mod_version(),
                "backlog_delivered": len(late)}

    def mod_version(self) -> str:
        v = self.d.lua("rcon.print(script.active_mods['fv_embodied_agent'])")
        return v.get("_raw") if isinstance(v, dict) else str(v)

    def disconnect(self, controller: str) -> None:
        with self.lock:
            self.listeners.pop(controller, None)
            self.last_seen[controller] = time.time()

    def touch(self, controller: str) -> None:
        self.last_seen[controller] = time.time()

    def emit(self, to: str | list, cls: str, kind: str, **payload) -> None:
        targets = [c for c in list(self.listeners) + [c for c in set(self.leases.values()) | set(self.last_seen) if c]
                   if c not in VIEWERS] if to == "all" else ([to] if isinstance(to, str) else to)
        ev = {"type": "event", "class": cls, "kind": kind, "tick": None, "t": round(time.time(), 3), **payload}
        try:
            ev["tick"] = self.d.tick()
        except Exception:
            pass
        if getattr(self, "recorder", None):
            self.recorder.event(ev, list(dict.fromkeys(targets)))
        for c in dict.fromkeys(targets):
            ev_c = ev
            if c in getattr(self, "reviewers", set()) and cls == "wake" and kind not in REVIEWER_WAKES:
                ev_c = {**ev, "class": "ambient"}   # the reviewer wakes on checkpoints, not every event
            with self.lock:
                fn = self.listeners.get(c)
                if not fn:
                    q = self.backlog.setdefault(c, deque(maxlen=EVENT_BACKLOG))
                    if kind in SUPERSEDED_KINDS:      # only the newest is worth reading on return
                        for old in [e for e in q if e.get("kind") == kind]:
                            q.remove(old)
                    q.append(ev_c)
                    continue
            try:
                fn(ev_c)
            except Exception:
                pass

    def controllers(self) -> set:
        return ({c for c in self.leases.values() if c} | set(self.listeners) | set(self.last_seen)) - VIEWERS

    # ------------------------------------------------------------------ leases
    def my_bodies(self, controller: str) -> list[str]:
        return sorted(b for b, h in self.leases.items() if h == controller)

    def require_lease(self, controller: str, body: str) -> None:
        if body not in self.leases:
            raise ToolError("bad_args", f"unknown body {body}; bodies: {sorted(self.leases)}")
        holder = self.leases[body]
        if holder != controller:
            raise ToolError("not_leased", f"{body} is " + (f"leased to {holder}" if holder else "in the pool (lease_take it)"))

    def apply_label(self, body: str, role: str | None = None) -> str:
        """Visible label = '<holder>/<role>' (just '<role>' in the pool). The role is whatever follows
        the holder prefix today unless a new one is given."""
        holder = self.leases.get(body)
        cur = ""
        try:
            cur = self.d.call(body, "get_meta", log=False)["result"]["label"]
        except Exception:
            pass
        if role is None:
            role = cur.split("/", 1)[1] if "/" in cur else cur
        role = (role or body).strip()[:30]
        label = f"{holder}/{role}" if holder else role
        if label != cur:
            try:
                self.d.call(body, "set_label", label[:40], log=False)
            except Exception:
                pass
        return label

    def set_lease(self, body: str, holder: str | None, reason: str) -> None:
        prev = self.leases.get(body)
        self.leases[body] = holder
        self._save_json("leases.json", self.leases)
        if body not in self.running:
            self.idle_since[body] = time.time()
        self.idle_told.discard(body)
        try:
            if holder:
                self.d.call(body, "set_meta", {"owner": holder}, log=False)
            else:
                self.d.call(body, "clear_meta", ["owner"], log=False)
        except Exception:
            pass
        self.apply_label(body)
        self._append_log("leases.jsonl", {"body": body, "from": prev, "to": holder, "reason": reason})
        for c in {prev, holder} - {None}:
            self.emit(c, "wake", "lease", body=body, previous=prev, holder=holder, reason=reason)

    def note_removal(self, controller: str, args: dict, before: dict, working: bool = True) -> None:
        """A lead picked up a production machine. Every one is logged (removals.jsonl) and listed by
        unrebuilt() until one of its kind stands near the spot again; a working one (or full, or waiting)
        is also told to the others at once. Not refused: rebuilding is legitimate. Session 12: 32 furnaces
        and the copper drills removed to pass a check, unnoticed; the drills were never rebuilt."""
        p = args.get("position") or {}
        rec = {"by": controller, "entity": args.get("entity"), "type": before.get("type"),
               "resource": before.get("resource"), "x": p.get("x"), "y": p.get("y"), "working": working,
               "status": before.get("status"), "recipe": before.get("recipe"), "note": args.get("note"),
               "in_rebuild": any(MEM.in_area(r.get("area"), p.get("x", 0), p.get("y", 0))
                                 for r in MEM.rebuilds(self.dir) if r["by"] == controller)
                             or AR.in_retired(AR.load(self.dir), p.get("x", 0), p.get("y", 0))}
        self._append_log("removals.jsonl", rec)
        if working and not rec["in_rebuild"]:
            others = sorted(self.controllers() - {controller, "operator"})
            self.emit(others, "ambient", "removal", removal=rec)

    def removals(self, window_s: float) -> list:
        p = self.dir / "removals.jsonl"
        if not p.exists():
            return []
        since = time.time() - window_s
        out = []
        for line in p.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("t", 0) >= since:
                out.append(r)
        return out

    def unrebuilt(self, limit: int = 6) -> list:
        """Production machines picked up with nothing of the same kind (a drill: on the same ore) built
        back within REBUILT_R tiles since. Grouped by who, what and where; no time limit: a patch left
        unmined stays listed until someone mines it again."""
        retired = AR.load(self.dir)
        rs = [r for r in self.removals(10 ** 9) if r.get("x") is not None and r.get("type")
              and not AR.in_retired(retired, r["x"], r["y"])
              and r.get("status") != "no_minable_resources"]      # a drill off mined-out ground: redeployed, not lost
        if not rs:
            return []
        q = [{"i": i, "type": r["type"], "resource": r.get("resource"), "x": r["x"], "y": r["y"]} for i, r in enumerate(rs)]
        back = set(self.d.lua(REBUILT_LUA.replace("QUERY", json.dumps(q)).replace("RADIUS", str(REBUILT_R))) or [])
        groups: dict = {}
        for i, r in enumerate(rs):
            if i in back:
                continue
            what = r["entity"] + (f" on {r['resource']}" if r.get("resource") else "")
            key = (r["by"], what, round(r["x"] / 24), round(r["y"] / 24))
            g = groups.setdefault(key, {"by": r["by"], "what": what, "n": 0, "xs": [], "ys": [], "t": r["t"],
                                        "working": 0})
            g["n"] += 1
            g["xs"].append(r["x"])
            g["ys"].append(r["y"])
            g["working"] += 1 if r.get("working") else 0
            g["unknown"] = g.get("unknown", 0) + (1 if r.get("working") is None else 0)
            g["t"] = max(g["t"], r["t"])
        out = []
        for g in sorted(groups.values(), key=lambda g: -g["n"]):
            out.append({"by": g["by"], "what": g["what"], "count": g["n"],
                        "working_when_removed": g["working"] if not g.get("unknown") else "not logged",
                        "around": {"x": round(sum(g["xs"]) / g["n"]), "y": round(sum(g["ys"]) / g["n"])},
                        "days_ago": round((time.time() - g["t"]) / 86400, 1)})
        return out[:limit]

    def session_start(self) -> float | None:
        """When the current play session began (reset_leases, called by run_session.sh at each start)."""
        try:
            return json.loads((self.dir / "session.json").read_text()).get("started")
        except (OSError, json.JSONDecodeError):
            return None

    def commitment(self, controller: str) -> dict | None:
        """What a lead said, in its last report of the previous session, it would build next: carried into
        this session until it reports it done or dropped (fac_report previous). Sessions 17-20: leads named
        the right build at every session end (the copper belt; the pack-maker loader three times running)
        and a fresh session started on whatever looked urgent instead."""
        start = self.session_start()
        p = self.dir / "reports.jsonl"
        if not start or not p.exists():
            return None
        last, closed = None, None
        for line in p.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("from") != controller:
                continue
            if r.get("t", 0) < start:
                last = r
            elif r.get("previous") in ("done", "dropped"):
                closed = r
        if not last or not last.get("next_improvement"):
            return None
        out = {"text": last["next_improvement"][:300], "said_min_ago": round((time.time() - last["t"]) / 60),
               "status": closed["previous"] if closed else "open"}
        if last.get("area"):
            a = AR.load(self.dir)["areas"].get(last["area"])
            out["area"] = AR.short(a, start) if a else last["area"]
        if closed:
            out["closed_note"] = closed.get("summary", "")[:160]
        return out

    def reset_leases(self, split: dict) -> dict:
        """Give each controller in `split` that many bodies, the rest to the pool. A lead keeps bodies it
        already holds where it can (fewest moves); a body running a job stays with its holder."""
        with self.lock:
            keep: dict = {c: [] for c in split}
            for b in sorted(self.leases):                      # running jobs first: they can't move
                h = self.leases[b]
                if b in self.running and h in keep:
                    keep[h].append(b)
            for b in sorted(self.leases):
                h = self.leases[b]
                if h in keep and b not in keep[h] and b not in self.running and len(keep[h]) < split[h]:
                    keep[h].append(b)
            placed = {b for bs in keep.values() for b in bs}
            free = [b for b in sorted(self.leases) if b not in placed and b not in self.running]
            for c in split:
                while len(keep[c]) < split[c] and free:
                    keep[c].append(free.pop(0))
            want = {b: c for c, bs in keep.items() for b in bs}
            (self.dir / "session.json").write_text(json.dumps({"started": round(time.time(), 3), "split": split}))
            try:
                AR.snapshot(self.d, self.dir)       # production areas: the session's first window starts now
            except Exception:
                pass
            for b in sorted(self.leases):
                if b in self.running and b not in want:
                    continue                                    # busy and not in the split: leave it
                to = want.get(b)
                if self.leases.get(b) != to:
                    self.set_lease(b, to, "operator: body split reset for the session")
        return {"leases": dict(self.leases)}

    def expire_leases(self) -> None:
        now = time.time()
        for body, holder in list(self.leases.items()):
            if holder and holder not in self.listeners and now - self.last_seen.get(holder, now) > LEASE_TTL_S:
                if body not in self.running:
                    self.set_lease(body, None, f"{holder} disconnected for over {LEASE_TTL_S}s")

    # ------------------------------------------------------------------ calls
    ROLE_TOOLS = {"curate_lessons": "reviewer", "session_ending": "operator", "reset_leases": "operator",
                  "block_designate": "reviewer"}

    def tool_list(self, controller: str | None = None) -> list[dict]:
        out = []
        for t in self.tools.values():
            if t.name in ("web_chat", "right_now"):   # called by name (viewer, plugin); not model tools
                continue
            role = self.ROLE_TOOLS.get(t.name)       # every tool's schema is in every call's context:
            if controller and role and not (controller == role or (role == "reviewer" and controller in self.reviewers)
                                            or controller == "operator"):
                continue                             # don't show a lead tools only another role may use
            props = dict(t.properties)
            req = list(t.required)
            if t.body:
                props = {"body": {"type": "string", "description": "Body id, e.g. agent_3 (must be leased to you)"}, **props}
                req = ["body", *req]
            if t.kind == "job":
                props["note"] = {"type": "string", "description": "Optional short line the body says in game chat"}
                props["then"] = {"type": "array", "description": (
                    "Optional: more jobs for this body to run after this one, in order, without waiting for "
                    "you: [{\"tool\": \"build_plan\", \"args\": {\"plan_id\": \"...\"}}, ...]. Reads (e.g. "
                    "trace_belt, check_ports) may be steps too: their results come back in the summary. You are "
                    "woken once, when the chain finishes or a step fails (the rest then doesn't run)."),
                    "items": {"type": "object", "properties": {"tool": {"type": "string"}, "args": {"type": "object"}},
                              "required": ["tool"]}}
            out.append({"name": t.name, "kind": t.kind, "description": t.description,
                        "input_schema": {"type": "object", "properties": props, "required": req,
                                         "additionalProperties": False}})
        return out

    def call(self, controller: str, tool: str, args: dict | None = None) -> dict:
        """Run one tool for a controller. Returns the result or raises ToolError."""
        if isinstance(args, str):      # some models send the arguments object as a JSON string
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                raise ToolError("bad_args", "arguments must be an object, not a string")
        args = dict(args or {})
        for k, v in list(args.items()):   # ...or one argument (an object/array) as a JSON string
            if isinstance(v, str) and v[:1] in "{[" and k not in ("text", "note", "summary", "description", "reason"):
                try:
                    args[k] = json.loads(v)
                except json.JSONDecodeError:
                    pass
        self.touch(controller)
        t = self.tools.get(tool)
        if not t:
            raise ToolError("unknown_tool", f"unknown tool {tool}")
        if (controller in VIEWERS) != (tool == "web_chat") and not (controller in VIEWERS and t.kind == "read"):
            raise ToolError("not_allowed", "web_chat is for the web viewer, which may only read and chat")
        missing = [k for k in (["body"] if t.body else []) + t.required if args.get(k) is None and k not in args]
        if missing:
            raise ToolError("bad_args", f"missing fields: {missing}")
        if t.body:
            self.require_lease(controller, args["body"])
        try:
            res = t.fn(self, controller, args) if t.kind != "job" else self.start_job(controller, t, args)
        except ToolError as exc:
            if self.recorder:
                self.recorder.call(controller, tool, args, False, error=f"{exc.code}: {exc}")
            raise
        except Exception as exc:
            if self.recorder:
                self.recorder.call(controller, tool, args, False, error=f"{type(exc).__name__}: {exc}"[:400])
            raise ToolError("game_error", f"{type(exc).__name__}: {str(exc)[:400]}")
        if self.recorder:
            self.recorder.call(controller, tool, args, True, result=res)
        return res

    # ------------------------------------------------------------------ jobs
    def _kit_boxes(self) -> list:
        """[x0, y0, x1, y1] of the kit depot blocks (blocks kind 'kit')."""
        try:
            return [BK.bounds(b) for b, k in BK.load(self.dir)["kinds"].items() if k == "kit"]
        except Exception:
            return []

    def _chain_steps(self, controller: str, body: str, then) -> list:
        """Validate a 'then' list: [{tool, args}] of job tools for the same body. Raises ToolError."""
        if then in (None, []):
            return []
        if not isinstance(then, list):
            raise ToolError("bad_args", "then: a list of {tool, args} jobs to run on this body after this one")
        if len(then) > CHAIN_MAX:
            raise ToolError("bad_args", f"then: at most {CHAIN_MAX} jobs")
        steps = []
        for i, st in enumerate(then):
            if not isinstance(st, dict) or not st.get("tool"):
                raise ToolError("bad_args", f"then[{i}]: {{tool, args}}")
            name = str(st["tool"]).removeprefix("fac_")
            t = self.tools.get(name)
            if not t or t.kind not in ("job", "read") or name in CHAIN_NO_READ:
                raise ToolError("bad_args", f"then[{i}]: {name} is not a job or read tool")
            a = dict(st.get("args") or {})
            a.pop("then", None)
            if a.get("body", body) != body:
                raise ToolError("bad_args", f"then[{i}]: a chain runs on one body ({body})")
            missing = [k for k in t.required if a.get(k) is None]
            if missing:
                raise ToolError("bad_args", f"then[{i}] ({name}): missing fields {missing}")
            steps.append({"tool": name, "args": a})
        return steps

    def _continue_chain(self, job: "Job", view: dict) -> bool:
        """After a step finished: start the next one (no wake). False if the chain ends or can't go on.
        Read steps (a trace after a build) run here, in order, and their results go into the chain summary."""
        if job.state != "done" or not job.chain:
            return False
        done = job.chain_done + [_step_view(view)]
        rest = list(job.chain)
        while rest and self.tools[rest[0]["tool"]].kind == "read":
            st = rest.pop(0)
            try:
                res = self.call(job.controller, st["tool"], dict(st["args"]))
                done.append({"tool": st["tool"], "state": "done", "read": _shrink(res, CHAIN_READ_CHARS)})
            except ToolError as exc:
                done.append({"tool": st["tool"], "state": "failed", "error": f"{exc.code}: {exc}"[:300]})
        if not rest:                            # the chain ended on reads: wake once with all of it
            self.emit(job.controller, "wake", "job", job={**view, "chain": {"done": done, "all_done": True}})
            return True
        nxt, rest = rest[0], rest[1:]
        t = self.tools[nxt["tool"]]
        try:
            self.require_lease(job.controller, job.body)
            self.start_job(job.controller, t, {**nxt["args"], "body": job.body}, chain=rest, chain_done=done)
            return True
        except ToolError as exc:
            # the next step couldn't start: wake the lead with why, as a failed step
            self.emit(job.controller, "wake", "job", job={
                **view, "chain": {"done": done,
                                  "stopped_at": {"tool": nxt["tool"], "args": nxt["args"],
                                                 "error": f"{exc.code}: {exc}"[:300]},
                                  "not_run": rest}})
            return True

    def start_job(self, controller: str, t: Tool, args: dict, chain: list | None = None,
                  chain_done: list | None = None) -> dict:
        body = args["body"]
        then = args.pop("then", None)
        steps = self._chain_steps(controller, body, then) if chain is None else chain
        with self.lock:
            if body in self.running:
                j = self.running[body]
                raise ToolError("busy", f"{body} is running {j.tool} ({j.id}); cancel_job it or wait")
            job = Job(id="j" + uuid.uuid4().hex[:8], body=body, tool=t.name,
                      args={k: v for k, v in args.items() if k not in ("body", "note")}, controller=controller,
                      chain=steps, chain_done=list(chain_done or []))
            block_warn = self._block_check(controller, t.name, args)   # refuses when enforce is 'refuse'
            why = TG.check(self.dir, controller, t.name, args)          # built block templates stay as drawn
            if why:
                raise ToolError("refused", why + " Nothing done.")
            work = t.fn(self, controller, args)           # validate args before the thread starts
            self.jobs[job.id] = job
            self.running[body] = job
            self.idle_since.pop(body, None)
            self.idle_told.discard(body)
        note = args.get("note")
        if note:
            try:
                self.d.call(body, "say", str(note)[:300], log=False)
            except Exception:
                pass

        def run():
            try:
                fetched: dict = {}
                for attempt in range(KIT_ROUNDS + 1):
                    try:
                        res = work()
                        break
                    except B.MissingItems as exc:
                        # building from the kit: fetch the shortfall from the depot and go on (a job that ran
                        # short part-way through, like a pole line, can come back for more)
                        boxes = self._kit_boxes() if job.tool in BUILD_JOBS else []
                        if not boxes or attempt == KIT_ROUNDS:
                            raise
                        got = B.kit_fetch(self.d, body, exc.short, boxes)
                        if not got["took"]:
                            raise A.ActionError(f"{exc} The kit depot has none of it left.")
                        for k, v in got["took"].items():
                            fetched[k] = fetched.get(k, 0) + v
                if fetched:
                    res = {**(res if isinstance(res, dict) else {"result": res}), "kit_fetched": fetched}
                res = res if isinstance(res, dict) else {"result": res}
                if job.tool in BUILD_JOBS:
                    res = {**res, "connections": self._connections_after(job)}
                job.state, job.result = "done", _shrink(res)
            except JobCancelled:
                job.state, job.result = "interrupted", {"reason": "cancelled"}
            except Exception as exc:
                job.state = "failed"
                job.result = {"error": f"{type(exc).__name__}: {str(exc)[:400]}"}
                try:
                    job.result["inventory"] = A.inventory(self.d, body)
                except Exception:
                    pass
            job.ended = time.time()
            if getattr(job.thread, "fac_cancelled", False) and job.state == "done":
                job.state = "interrupted"
            with self.lock:
                self.running.pop(body, None)
                self.idle_since[body] = time.time()
                self.idle_told.discard(body)
            self._append_log("jobs.jsonl", job.view())
            view = job.view()
            if not self._continue_chain(job, view):
                if job.chain_done or job.chain:
                    view = {**view, "chain": {"done": job.chain_done,
                                              **({"stopped_at_this_job": True, "not_run": job.chain}
                                                 if job.chain else {"all_done": True})}}
                self.emit(job.controller, "wake", "job", job=view)
            others = self.controllers() - {job.controller}
            if others:
                self.emit(sorted(others), "ambient", "job", job={k: view[k] for k in ("id", "body", "tool", "state", "controller", "secs")})

        th = threading.Thread(target=run, name=f"job-{body}-{job.id}", daemon=True)
        job.thread = th
        th.start()
        out = {"job_id": job.id, "body": body, "tool": t.name, "state": "running"}
        if block_warn:
            out["BLOCKS"] = ("Started, but this breaks the city-block rules (they will refuse it soon): "
                             + " | ".join(block_warn))
        return out

    def _block_items(self, tool: str, args: dict) -> list:
        """[(entity, x, y)] a placing job will put down, for the block rules."""
        if tool == "place":
            p = args.get("position") or {}
            return [(args.get("entity", ""), float(p.get("x", 0)), float(p.get("y", 0)))]
        if tool == "place_many":
            return [(args.get("entity", ""), float(p.get("x", 0)), float(p.get("y", 0))) for p in args.get("positions") or []]
        if tool == "place_template":
            world = TP.plan_world(self.d, args["name"], args.get("at"), args.get("block"))["world"]
            return [(e["name"], e["x"], e["y"]) for e in world]
        if tool == "build_plan":
            items = (PL._load().get(args.get("plan_id")) or {}).get("items") or []
            return [(i.get("name", ""), float((i.get("pos") or {}).get("x", 0)), float((i.get("pos") or {}).get("y", 0)))
                    for i in items]
        return []

    def _block_check(self, controller: str, tool: str, args: dict) -> list:
        if tool not in ("place", "place_many", "place_template", "build_plan"):
            return []
        try:
            s = BK.load(self.dir)
            if s.get("enforce", "off") == "off":
                return []
            found = BK.problems(s, AR.load(self.dir), controller, self._block_items(tool, args))
        except Exception:
            return []
        if found and s.get("enforce") == "refuse":
            raise ToolError("refused", "city-block rules: " + " | ".join(found) + ". Nothing placed.")
        return found

    def _connections_after(self, job: "Job"):
        """Connection check around what a build job touched: 'ok', or what can't work as built."""
        try:
            items = None
            if job.tool == "build_plan":
                items = (PL._load().get(job.args.get("plan_id")) or {}).get("items")
            pos = None
            try:
                pos = A.position(self.d, job.body)
            except Exception:
                pass
            area = CN.job_area(job.args, pos, items)
            return CN.brief(self.d, area) if area else None
        except Exception as exc:
            return f"check failed: {str(exc)[:120]}"

    def cancel_job(self, controller: str, job_id: str, end_duty: bool = False, reason: str = "") -> dict:
        job = self.jobs.get(job_id)
        if not job:
            raise ToolError("bad_args", f"no job {job_id}")
        self.require_lease(controller, job.body)
        if job.state != "running":
            return {"job_id": job_id, "state": job.state}
        if job.tool == "keep_fueled":
            # E14: a controller cancelled its fuel keeper to load labs and furnaces ran dry.
            if not end_duty or not reason.strip():
                raise ToolError("duty", f"{job.body} is the fuel keeper. Use another body for other work. To end the "
                                        f"duty anyway, cancel_job with end_duty=true and a reason; every controller is told.")
            self.emit("all", "wake", "duty_ended", body=job.body, by=controller, reason=reason.strip()[:300],
                      steer=True)
        job.thread.fac_cancelled = True
        for m in ("stop_walking", "stop_mining"):
            try:
                self.d.call(job.body, m, log=False)
            except Exception:
                pass
        return {"job_id": job_id, "state": "cancelling"}

    # ------------------------------------------------------------------ messages
    def message(self, sender: str, to: str, text: str) -> dict:
        text = str(text)[:1000]
        rec = {"from": sender, "to": to, "text": text, "t": round(time.time(), 3)}
        self.messages.append(rec)
        self._append_log("messages.jsonl", rec)
        chat = text.replace("]==]", "] ==]").replace("\n", " ")
        try:
            self.d.lua(f"game.print('[{sender} → {to}] ' .. [==[{chat}]==], {{color={{r=0.6,g=0.9,b=1}}}}) rcon.print('1')")
        except Exception:
            pass
        targets = sorted(self.controllers() - {sender}) if to == "all" else [to]
        self.emit(targets, "wake", "message", message=rec, steer=True)
        return {"delivered_to": targets}

    # ------------------------------------------------------------------ human chat
    def human_chat(self, player: str, text: str) -> dict:
        """A player's game chat line. @name mentions go to those controllers; plain chat goes to all.
        Humans are rare and worth answering, so chat always wakes."""
        import re
        text = str(text)[:1000]
        names = self.controllers() - {"operator"}
        mentioned = {m for m in re.findall(r"@([a-z][a-z0-9-]*)", text.lower()) if m in names or m == "all"}
        targets = sorted(names) if (not mentioned or "all" in mentioned) else sorted(mentioned)
        rec = {"from": f"human:{player}", "to": ",".join(targets), "text": text, "t": round(time.time(), 3),
               "mentioned": bool(mentioned)}
        self.messages.append(rec)
        self._append_log("messages.jsonl", rec)
        self.emit(targets, "wake", "chat", player=player, text=text, mentioned=bool(mentioned), steer=True)
        return {"delivered_to": targets}

    # ------------------------------------------------------------------ background poll
    def _poll_loop(self) -> None:
        while not self._stop.wait(POLL_S):
            try:
                self.poll_once()
            except Exception as exc:
                self._append_log("errors.jsonl", {"where": "poll", "error": repr(exc)[:400]})

    def poll_once(self) -> None:
        self.expire_leases()
        tech = B.technology(self.d)
        now = {x["name"]: x for x in tech["researched"]}
        if self._known_tech is not None:
            for name in sorted(set(now) - self._known_tech):
                self.emit("all", "wake", "research", technology=name, unlocks=now[name]["unlocks"])
        self._known_tech = set(now)
        missions = PG.evaluate(self.d)
        states = {m["id"]: (m["state"], tuple(c["ok"] for c in m["criteria"])) for m in missions}
        if self._mission_states is not None:
            for m in missions:
                if states[m["id"]] != self._mission_states.get(m["id"]):
                    self.emit("all", "wake", "mission", mission=self._mission_view(m))
        self._mission_states = states
        if time.time() - self._last_summary >= SUMMARY_S:
            self._last_summary = time.time()
            self.emit("all", "ambient", "production", rates_per_min=self.rates())
        if time.time() - self._last_critical >= CRITICAL_S:
            self.refresh_critical(missions)
        self.check_idle()
        if time.time() - self._last_world_scan >= WORLD_SCAN_S:
            self._last_world_scan = time.time()
            self.scan_world()
        if time.time() - self._last_checkpoint >= CHECKPOINT_S:
            self.checkpoint()

    def scan_world(self) -> None:
        """Resource patches in every chunk the force has charted (bodies walking, radars, players): new ones are
        told to the leads (sa-2: fac_gather knew no patch on a fresh map until a body explored)."""
        sw = self.shared_world
        with sw.lock:
            upd = sw.world.update(self.d)
            sw.world.save()
        found = [{"id": p["id"], "name": p["name"], "center": p["center"], "tiles": p.get("tiles")}
                 for p in upd.get("discoveries") or []]
        if found:
            self.emit(sorted(self.controllers() - {"operator"} - VIEWERS), "ambient", "patches_found",
                      patches=found[:12], how="fac_world_summary lists every known patch")

    # ------------------------------------------------------------------ idle bodies and critical state
    def check_idle(self) -> None:
        """Wake a lead whose body has stood idle IDLE_WAKE_S (an idle body makes no event of its own:
        session 10, lead-a waited 11 minutes holding no work). Pool bodies idle that long wake every lead."""
        now = time.time()
        # only connected leads: a queued idle wake would arrive next session with the wrong age
        leads = set(self.listeners) - self.reviewers - {"operator"} - VIEWERS
        for body, holder in list(self.leases.items()):
            if body in self.running or body in self.idle_told:
                continue
            since = self.idle_since.setdefault(body, now)
            if now - since < IDLE_WAKE_S or not (holder in leads or (holder is None and leads)):
                continue
            self.idle_told.add(body)
            pos = None
            try:
                pos = A.position(self.d, body)
            except Exception:
                pass
            mins = round((now - since) / 60)
            if holder in leads:
                self.emit(holder, "wake", "idle", body=body, minutes=mins, position=pos, pool=False)
            elif holder is None and leads:
                self.emit(sorted(leads), "wake", "idle", body=body, minutes=mins, position=pos, pool=True)

    def refresh_critical(self, missions: list | None = None) -> dict:
        self._last_critical = time.time()
        cur = self._critical(missions if missions is not None else PG.evaluate(self.d))
        if "error" in cur:
            return cur
        before = {r["id"] for r in (self.critical_cache.get("open") or [])} if self.critical_cache else None
        self.critical_cache = {**cur, "t": time.time()}
        now_open = {r["id"] for r in cur["open"]}
        if before is not None and now_open != before:
            opened, closed = sorted(now_open - before), sorted(before - now_open)
            self.emit(sorted(self.controllers() - {"operator"}), "wake", "critical",
                      opened=[r for r in cur["open"] if r["id"] in opened], closed=closed, steer=True)
        return cur

    def _cached(self, key: str, ttl: float, fn):
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        val = fn()
        self._cache[key] = (time.time(), val)
        return val

    def right_now(self, controller: str) -> dict:
        """The state a lead needs on every model call, cheap enough to ask for each one (see the plugin's
        right-now block): its bodies and what each is doing, idle pool bodies, power, open critical items,
        its own plan and the other leads', science now, humans in the game."""
        now = time.time()
        bodies = []
        for b in self.my_bodies(controller):
            j = self.running.get(b)
            bodies.append({"body": b, "job": j.tool, "min": round((now - j.started) / 60)} if j else
                          {"body": b, "idle_min": round((now - self.idle_since.get(b, now)) / 60)})
        pool = [b for b, h in self.leases.items() if h is None]
        world = self._cached("rn_world", 15, lambda: self.d.lua(RIGHT_NOW_LUA) or {})
        rates = self._cached("rn_rates", 30, self.rates)
        plans: dict = {}
        p = self.dir / "reports.jsonl"
        if p.exists():
            for line in p.read_text().splitlines()[-40:]:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if now - r.get("t", 0) > 3600:      # an earlier session's plan: the wake seed carries that
                    continue
                plans[r.get("from")] = {"next": r.get("next_improvement", "")[:200],
                                        "min_ago": round((now - r.get("t", now)) / 60)}
        crit = self.critical_cache or {}
        extra = {}
        try:
            bs = BK.load(self.dir)
            if bs.get("enforce", "off") != "off":
                mine = sorted(b for b, (_, o) in BK.claims(AR.load(self.dir)).items() if o == controller)
                extra["blocks"] = {"rules": bs["enforce"], "yours": mine,
                                   "bus": sorted(b for b, k in bs["kinds"].items() if k == "bus")}
        except Exception:
            pass
        power = dict(world.get("power") or {})
        if power:
            # until a steam engine has run once, "no fuel" is a block still being built, not power out (sa-2 s1)
            pf = self.dir / "power.json"
            ever = pf.exists()
            if not ever and power.get("engines_working"):
                pf.write_text(json.dumps({"first_on": time.time()}))
                ever = True
            if not ever:
                power["first_build"] = True
        return {**extra, "bodies": bodies, "pool": pool, "power": power or None, "players": world.get("players") or [],
                "critical_open": [{"id": r["id"], "measured": r.get("measured", "")} for r in crit.get("open") or []],
                "science_per_min": {k.replace("-science-pack", ""): v for k, v in rates.items() if "science-pack" in k},
                "my_plan": plans.get(controller),
                "my_commitment": (lambda m: m if m and m["status"] == "open" else None)(self.commitment(controller)),
                "others": {c: v for c, v in plans.items() if c != controller and c not in self.reviewers and c != "operator"},
                "my_rebuilds": [r["id"] + ": " + r["what"][:80] for r in MEM.rebuilds(self.dir) if r["by"] == controller],
                "my_areas": [AR.short(a, self.session_start()) for a in AR.load(self.dir)["areas"].values()
                             if a.get("owner") == controller and a.get("stage", "active") not in ("retired", "archived")]}

    # ------------------------------------------------------------------ checkpoints and review
    def factory_report(self, window_s: float = CHECKPOINT_S) -> dict:
        """How automated the factory is, for checkpoints and the reviewer."""
        since = time.time() - window_s
        manual: dict = {}
        jobs_by_ctrl: dict = {}
        p = self.dir / "jobs.jsonl"
        if p.exists():
            for line in p.read_text().splitlines():
                try:
                    j = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if j.get("t", 0) < since:
                    continue
                jobs_by_ctrl.setdefault(j["controller"], {}).setdefault(j["tool"], 0)
                jobs_by_ctrl[j["controller"]][j["tool"]] += 1
                kind = MANUAL_TOOLS.get(j["tool"])
                if kind:
                    m = manual.setdefault(kind, {"jobs": 0, "body_minutes": 0.0})
                    m["jobs"] += 1
                    m["body_minutes"] = round(m["body_minutes"] + j.get("secs", 0) / 60, 1)
        plant = self.d.lua(PLANT_LUA) or {}
        flows = self.d.lua(FLOWS_LUA) or {}
        carried: dict = {}
        if p.exists():
            for line in p.read_text().splitlines():
                try:
                    j = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if j.get("t", 0) < since or MANUAL_TOOLS.get(j["tool"]) != "carrying" or j.get("state") != "done":
                    continue
                a, r = j.get("args") or {}, j.get("result") or {}
                got = r.get("collected") or r.get("inserted") or r.get("deposited")
                if isinstance(got, dict):
                    for item, n in got.items():
                        carried[item] = carried.get(item, 0) + int(n or 0)
                elif a.get("item"):
                    n = r.get("got") if j["tool"] == "fetch" else a.get("count")
                    carried[a["item"]] = carried.get(a["item"], 0) + int(n or 0)
        flows["items_carried_by_bodies"] = dict(sorted(carried.items(), key=lambda kv: -kv[1]))
        ms = PG.evaluate(self.d)
        active = [m for m in ms if m["state"] == "active"]
        crit = self._critical(ms)
        if "error" not in crit:
            self.critical_cache, self._last_critical = {**crit, "t": time.time()}, time.time()
        return {"critical": crit,
                "window_min": round(window_s / 60), "rates_per_min": self.rates(),
                "missions": [{"id": m["id"], "state": m["state"], "claimed_by": self.claims.get(m["id"]),
                              "open": [c["what"] for c in m["criteria"] if not c["ok"]]} for m in active],
                "missions_done": [m["id"] for m in ms if m["state"] == "done"],
                "stalls": self.d.lua(STALLS_LUA) or {}, "plant": plant, "flows": flows,
                "areas": self._areas(),
                "blocks": self._blocks_summary(),
                "playbook_ports": self._playbook_ports(),
                "rebuilds": MEM.rebuilds(self.dir),
                "removed_working_production": self._removal_summary(window_s),
                "removed_not_rebuilt": self._unrebuilt(),
                "commitments": {l: self.commitment(l) for l in sorted(self.controllers() - self.reviewers - {"operator"} - VIEWERS)
                                if self.commitment(l)},
                "connections": self._connections_summary(),
                "science": self._science_plan(active),
                "manual_work": manual, "jobs_by_controller": jobs_by_ctrl,
                "bodies": {b: h for b, h in self.leases.items()},
                "note": "manual_work and flows.items_carried_by_bodies are what bodies did by hand in the window; "
                        "flows shows how resources move (drill->furnace/chest/belt, furnaces fed by drill/inserter/hand). "
                        "Anything carried is a refactoring target."}

    def _critical(self, missions: list) -> dict:
        """Power and fuel the whole factory stops without (scripts/critical.py), open ones first."""
        try:
            rows = CR.check(self.d, missions, self.dir)
        except Exception as exc:
            return {"error": str(exc)[:160]}
        crit = [r for r in rows if r.get("level", "critical") == "critical"]
        adv = [r for r in rows if r.get("level") == "advisory" and not r["ok"]]
        return {"open": [r for r in crit if not r["ok"]], "ok": [r["id"] for r in crit if r["ok"]],
                "advisories": adv,
                "note": "Open critical items come before science work: everything stops without them. Advisories are "
                        "manual work to automate when you can. Pass a check by building, never by removing working "
                        "machines."}

    def _areas(self) -> list:
        """Each production area's assessment (scripts/areas.py): measured now if a window has passed since
        the last checkpoint, else as recorded there."""
        try:
            cur = AR.measure(self.d, self.dir)
        except Exception:
            cur = None
        try:
            return AR.assessments(self.dir, cur)
        except Exception as exc:
            return [f"areas: {str(exc)[:120]}"]

    def _unrebuilt(self) -> list:
        try:
            return self.unrebuilt()
        except Exception as exc:
            return [{"error": str(exc)[:120]}]

    def _removal_summary(self, window_s: float) -> dict:
        rs = [r for r in self.removals(window_s) if not r.get("in_rebuild") and r.get("working", True)]
        by: dict = {}
        for r in rs:
            k = f"{r['by']}: {r['entity']}"
            by[k] = by.get(k, 0) + 1
        return {"outside_declared_rebuilds": by, "examples": [{k: r[k] for k in ("by", "entity", "x", "y", "status")}
                                                               for r in rs[:4]]} if rs else {}

    def _science_plan(self, active: list) -> dict | None:
        """Bottlenecks behind the active missions' science targets (the planner, measured)."""
        targets = {}
        for m in active:
            for c in m["criteria"]:
                spec = c.get("spec") or {}
                item = spec.get("rate") or spec.get("consumed")
                if item and "science-pack" in item:
                    targets[item] = max(targets.get(item, 0), float(spec.get("per_min") or 0))
        if not targets:
            return None
        try:
            p = PN.plan(self.d, targets)
            return {"targets": targets, "bottlenecks": p.get("bottlenecks"), "stranded": p.get("stranded"),
                    "backed_up": p.get("backed_up"), "surplus": p.get("surplus"),
                    "note": "stranded: stock in chests nothing unloads (put an inserter from the chest onto the belt "
                            "that needs it); backed_up: machines stopped with full output (their consumer is the "
                            "limit). fac_plan_production for the full chain"}
        except Exception as exc:
            return {"error": str(exc)[:120]}

    def _connections_summary(self) -> dict:
        try:
            r = CN.check(self.d, limit=40, min_sev="broken")
            areas = [(rb["id"], rb["by"], rb.get("area")) for rb in MEM.rebuilds(self.dir) if rb.get("area")]
            broken, expected = [], []
            for p in r["problems"]:
                hit = next((f"{i} ({by})" for i, by, ar in areas if MEM.in_area(ar, p["x"], p["y"])), None)
                (expected if hit else broken).append(p["what"] + (f" [inside rebuild {hit}]" if hit else ""))
            out = {"counts": r["counts"], "broken": broken[:8],
                   "note": "fac_check_connections for the full list (warnings: hand-fed machines, unloaded outputs)"}
            if expected:
                out["expected_inside_rebuilds"] = expected[:6]
            return out
        except Exception as exc:
            return {"error": str(exc)[:120]}

    def _playbook_ports(self) -> dict:
        """Placed playbook steps not yet running: their input ports' check (scripts/port_check.py)."""
        out = {}
        try:
            if not PB.state(self.dir).get("anchor"):
                return out
            for row in PB.status(self.d, self.dir)["steps"]:
                if row.get("ports") and row.get("state") != "running":
                    out[row["template"]] = row["ports"]
        except Exception as exc:
            return {"error": str(exc)[:200]}
        return out

    def _blocks_summary(self) -> dict:
        try:
            bs = BK.load(self.dir)
            if bs.get("enforce", "off") == "off":
                return {"rules": "off (until M1)"}
            cl = BK.claims(AR.load(self.dir))
            return {"rules": bs["enforce"],
                    "starter": sorted(b for b, k in bs["kinds"].items() if k == "starter"),
                    "bus": sorted(b for b, k in bs["kinds"].items() if k == "bus"),
                    "claimed": {b: f"{a} ({o})" for b, (a, o) in sorted(cl.items())},
                    "note": "fac_blocks for the map: free blocks with their ore, water, cliffs and trees"}
        except Exception as exc:
            return {"error": str(exc)[:120]}

    def checkpoint(self) -> dict:
        self._last_checkpoint = time.time()
        try:
            AR.record(self.d, self.dir)             # production areas: close this window, open the next
        except Exception as exc:
            self._append_log("errors.jsonl", {"where": "areas.record", "error": str(exc)[:200]})
        rep = self.factory_report()
        try:                                        # city blocks: on at the first checkpoint with M1 done
            if BK.load(self.dir).get("enforce", "off") == "off" and "M1" in (rep.get("missions_done") or []):
                on = BK.turn_on(self.d, self.dir, "gateway", "warn")
                rep["blocks_on"] = (f"M1 is done: city blocks are on. The starter district is {', '.join(on['starter'])} "
                                    "(keeps running until replaced); new areas go in free blocks (fac_blocks, fac_area "
                                    "define blocks=[...]). The guide's 'City blocks' section says how.")
        except Exception as exc:
            self._append_log("errors.jsonl", {"where": "blocks.turn_on", "error": str(exc)[:200]})
        self._append_log("checkpoints.jsonl", rep)
        leads = sorted(self.controllers() - self.reviewers - {"operator"})
        self.emit(leads, "wake", "checkpoint", report=rep, role="lead")
        revs = sorted(self.reviewers & (set(self.listeners) | set(self.last_seen)))
        if revs:
            self.emit(revs, "wake", "checkpoint", report=rep, role="reviewer", pending_lessons=MEM.pending())
        return {"sent_to": leads + revs}

    def rates(self) -> dict:
        lua = ("local st=game.forces.player.get_item_production_statistics(game.surfaces[1]) local o={} "
               "for _,n in pairs(helpers.json_to_table([==[" + json.dumps(SUMMARY_ITEMS) + "]==])) do "
               "o[n]=st.get_flow_count{name=n,category='input',precision_index=defines.flow_precision_index.ten_minutes} end "
               "rcon.print(helpers.table_to_json(o))")
        return {k: round(v, 1) for k, v in (self.d.lua(lua) or {}).items() if v}

    def _mission_view(self, m: dict) -> dict:
        return {**m, "claimed_by": self.claims.get(m["id"])}


# ====================================================================== tools

POS = {"type": "object", "properties": {"x": {"type": "number"}, "y": {"type": "number"}}, "required": ["x", "y"]}


def _t(name, kind, desc, props=None, required=None, body=False):
    def deco(fn):
        _TOOLS.append(Tool(name, kind, desc, props or {}, required or [], fn, body))
        return fn
    return deco


_TOOLS: list[Tool] = []


def build_tools() -> list[Tool]:
    return list(_TOOLS)


def _any_body(g: Gateway, controller: str) -> str:
    mine = g.my_bodies(controller)
    if not mine:
        raise ToolError("not_leased", "you hold no bodies")
    return mine[0]


# ---- reads -----------------------------------------------------------------

@_t("tools", "read", "This tool list with schemas.")
def _tools(g, c, a):
    return {"tools": g.tool_list(c)}


@_t("list_bodies", "read", "Every body: label, holder, position, busy job, inventory (inventory only for your bodies).")
def _list_bodies(g, c, a):
    metas = g.d.call("agent", "list_agent_meta", log=False)["result"]
    out = []
    for m in metas:
        b = m["interface_name"]
        job = g.running.get(b)
        row = {"body": b, "label": m["label"], "holder": g.leases.get(b),
               "position": {k: round(v, 1) for k, v in (m.get("position") or {}).items()},
               "busy": job.view() if job else None}
        if m.get("position"):
            row["block"] = BK.tag(m["position"].get("x", 0), m["position"].get("y", 0)).strip(" []")
        if g.leases.get(b) == c:
            row["inventory"] = A.inventory(g.d, b)
        out.append(row)
    return {"bodies": out, "you": c}


@_t("world_summary", "read", "Known resource patches, charted reach from spawn, structures and technology.")
def _world_summary(g, c, a):
    with g.shared_world.lock:
        patches = g.shared_world.world.patches()
        charted = list(g.shared_world.world.charted)
    names = ["east", "south-east", "south", "south-west", "west", "north-west", "north", "north-east"]
    reach = {}
    for cx, cy in charted:
        x, y = cx * 32 + 16, cy * 32 + 16
        bn = names[int(((math.degrees(math.atan2(y, x)) + 22.5) % 360) // 45)]
        reach[bn] = max(reach.get(bn, 0), int(math.hypot(x, y)))
    t = B.technology(g.d)
    return {"charted_chunks": len(charted), "charted_reach_from_spawn_tiles": reach,
            "patches": [{"id": p["id"], "name": p["name"], "tiles": p["tiles"], "center": p["center"],
                         "distance_from_spawn": int(math.hypot(p["center"]["x"], p["center"]["y"]))} for p in patches],
            "structures": B.structures(g.d),
            "technology": {"researched": [x["name"] for x in t["researched"]], "current": t["current"], "next": t["next"]}}


@_t("recipe", "read", "Recipe ingredients, craft time, whether unlocked/hand-craftable, which tech unlocks it.",
    {"name": {"type": "string"}}, ["name"])
def _recipe(g, c, a):
    return B.recipe(g.d, a["name"])


@_t("technology", "read", "Researched technologies, current research and what can be researched next.")
def _technology(g, c, a):
    return B.technology(g.d)


PLANT_LUA = """
local s=game.surfaces[1] local o={}
local function n(x) return s.count_entities_filtered{force='player', name=x} end
o.burner_drills=n('burner-mining-drill') o.electric_drills=n('electric-mining-drill')
o.stone_furnaces=n('stone-furnace') o.steel_furnaces=n('steel-furnace')
o.assemblers=n('assembling-machine-1')+n('assembling-machine-2') o.labs=n('lab')
o.belts=n('transport-belt') o.burner_inserters=n('burner-inserter') o.inserters=n('inserter')+n('fast-inserter')+n('long-handed-inserter')
o.steam_engines=n('steam-engine') o.boilers=n('boiler') o.poles=n('small-electric-pole')+n('medium-electric-pole')
local into={chest=0, belt=0, furnace=0, drill=0, ground=0}
for _,d in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local dp=d.drop_position
  local t=s.find_entities_filtered{area={{dp.x-0.05,dp.y-0.05},{dp.x+0.05,dp.y+0.05}}, force='player'}
  local k='ground'
  for _,e in pairs(t) do
    if e.type=='container' or e.type=='logistic-container' then k='chest'
    elseif e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then k='belt'
    elseif e.type=='furnace' then k='furnace' elseif e.type=='mining-drill' then k='drill' end end
  into[k]=into[k]+1 end
o.drills_output_into=into
rcon.print(helpers.table_to_json(o))
"""


FLOWS_LUA = """
local s=game.surfaces[1] local function key(e) return e.position.x..','..e.position.y end
local function at(p)
  return s.find_entities_filtered{area={{p.x-0.05,p.y-0.05},{p.x+0.05,p.y+0.05}}, force='player'} end
local function kind(e)
  if e.type=='container' or e.type=='logistic-container' then return 'chest'
  elseif e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then return 'belt'
  elseif e.type=='furnace' then return 'furnace' elseif e.type=='mining-drill' then return 'drill' end end
local drills={} local fed={} local chest_in={} local chest_out={}
for _,d in pairs(s.find_entities_filtered{force='player', type='mining-drill'}) do
  local res=d.mining_target and d.mining_target.name or '?'
  local into='ground'
  for _,e in pairs(at(d.drop_position)) do local k=kind(e) if k then into=k
    if k=='furnace' then fed[key(e)]='drill' end
    if k=='chest' then chest_in[key(e)]=true end end end
  drills[res]=drills[res] or {}
  drills[res][into]=(drills[res][into] or 0)+1
end
for _,i in pairs(s.find_entities_filtered{force='player', type='inserter'}) do
  for _,e in pairs(at(i.drop_position)) do if kind(e)=='furnace' and not fed[key(e)] then fed[key(e)]='inserter' end end
  for _,e in pairs(at(i.pickup_position)) do if kind(e)=='chest' then chest_out[key(e)]=true end end
end
local furn={drill=0, inserter=0, hand=0}
for _,f in pairs(s.find_entities_filtered{force='player', type='furnace'}) do
  local how=fed[key(f)] or 'hand' furn[how]=furn[how]+1 end
local chests={drill_filled_emptied_by_inserter=0, drill_filled_emptied_by_hand=0, other=0}
for _,c in pairs(s.find_entities_filtered{force='player', type='container'}) do
  local k=key(c)
  if chest_in[k] and chest_out[k] then chests.drill_filled_emptied_by_inserter=chests.drill_filled_emptied_by_inserter+1
  elseif chest_in[k] then chests.drill_filled_emptied_by_hand=chests.drill_filled_emptied_by_hand+1
  else chests.other=chests.other+1 end end
rcon.print(helpers.table_to_json({drills_by_resource=drills, furnaces_fed_by=furn, chests=chests,
  belts=s.count_entities_filtered{force='player', type='transport-belt'}}))
"""


PICKUP_LUA = """
local e=game.surfaces[1].find_entities_filtered{{position=helpers.json_to_table([==[{q}]==]), name={name}, radius=0.6}}[1]
local names={{}} for k,v in pairs(defines.entity_status) do names[v]=k end
rcon.print(helpers.table_to_json(e and {{type=e.type, status=e.status and names[e.status] or nil,
  resource=e.type=='mining-drill' and e.mining_target and e.mining_target.valid and e.mining_target.name or nil,
  recipe=(function() local ok,r=pcall(function() return e.get_recipe() end) return ok and r and r.name or nil end)()}} or {{}}))
"""


# which logged removals have something of the same kind (a drill: on the same ore) back near the spot
REBUILT_R = 12
REBUILT_LUA = """
local s=game.surfaces[1] local out={}
for _,q in pairs(helpers.json_to_table([==[QUERY]==])) do
  local found=false
  for _,e in pairs(s.find_entities_filtered{force='player', type=q.type, position={q.x, q.y}, radius=RADIUS}) do
    if not q.resource then found=true break end
    local m=e.mining_target if m and m.valid and m.name==q.resource then found=true break end
  end
  if found then out[#out+1]=q.i end
end
rcon.print(helpers.table_to_json(out))
"""


RIGHT_NOW_LUA = """
local s=game.surfaces[1] local b=s.find_entities_filtered{force='player', type='boiler'}
local nf=0 for _,e in pairs(b) do if e.status==defines.entity_status.no_fuel then nf=nf+1 end end
local pl={} for _,p in pairs(game.connected_players) do
  pl[#pl+1]={name=p.name, x=p.character and math.floor(p.position.x) or nil, y=p.character and math.floor(p.position.y) or nil} end
local ew=0 for _,e in pairs(s.find_entities_filtered{force='player', type='generator'}) do
  if e.status==defines.entity_status.working then ew=ew+1 end end
rcon.print(helpers.table_to_json({power={boilers=#b, boilers_no_fuel=nf, engines_working=ew}, players=pl}))
"""


STALLS_LUA = """
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
local want={no_fuel=1, no_ingredients=1, no_minable_resources=1, waiting_for_space_in_destination=1, full_output=1,
  missing_science_packs=1, no_power=1, low_power=1, no_recipe=1, low_input_fluid=1}
local o={}
for _,e in pairs(game.surfaces[1].find_entities_filtered{force='player', type={'mining-drill','furnace','assembling-machine','lab','boiler','inserter'}}) do
  local st=e.status and names[e.status]
  if st and want[st] then local k=e.name..': '..st
    if not o[k] then o[k]={count=0, example={x=e.position.x,y=e.position.y}} end
    o[k].count=o[k].count+1 end
end
rcon.print(helpers.table_to_json(o))
"""


@_t("progress", "read", "Mission ladder (docs/missions.toml) evaluated against the live game, with claims.",
    {"mission": {"type": "string", "description": "Optional mission id"}})
def _progress(g, c, a):
    ms = [g._mission_view(m) for m in PG.evaluate(g.d)]
    if a.get("mission"):
        ms = [m for m in ms if m["id"] == a["mission"]]
    stalls = g.d.lua(STALLS_LUA) or {}
    return {"critical": g._critical(PG.evaluate(g.d)), "missions": ms, "stalls": stalls,
            "stalls_note": "machines that are stopped, by name and reason, with one example position"}


@_t("factory_report", "read", "How automated the factory is: rates, active missions and what's open, stalls, the plant "
    "(burner vs electric drills, what drills output into: chest/belt/furnace), and manual work bodies did in the window "
    "(hand-mining, carrying, refuelling: the refactoring targets).", {"window_min": {"type": "number"}})
def _factory_report(g, c, a):
    return g.factory_report(float(a.get("window_min") or CHECKPOINT_S / 60) * 60)


@_t("report", "instant", "Checkpoint report: how things are going and the ONE improvement you'll make next. "
    "Shown in game chat for the humans watching; the reviewer reads it. Your last report of a session is your "
    "commitment for the next one: `previous` says what became of the one you carried in (done, in_progress, or "
    "dropped: say why in summary).",
    {"summary": {"type": "string"}, "next_improvement": {"type": "string"},
     "previous": {"type": "string", "enum": ["done", "in_progress", "dropped"]},
     "area": {"type": "string", "description": "the production area next_improvement is for (fac_area list)"}},
    ["summary", "next_improvement"])
def _report(g, c, a):
    rec = {"from": c, "summary": str(a["summary"])[:800], "next_improvement": str(a["next_improvement"])[:400],
           "t": round(time.time(), 3)}
    if a.get("previous") in ("done", "in_progress", "dropped"):
        rec["previous"] = a["previous"]
    if a.get("area"):
        rec["area"] = str(a["area"])[:60]
    g._append_log("reports.jsonl", rec)
    line = f"{rec['summary'][:200]} | next: {rec['next_improvement'][:160]}".replace("]==]", "] ==]").replace("\n", " ")
    g.d.lua(f"game.print('[{c} checkpoint] ' .. [==[{line}]==], {{color={{r=0.7,g=1,b=0.7}}}}) rcon.print('1')")
    g.emit(sorted(g.controllers() - {c} - {"operator"}), "ambient", "report", report=rec)
    return {"recorded": True}


@_t("reports", "read", "Recent checkpoint reports and reviews (newest last).", {"limit": {"type": "integer"}})
def _reports(g, c, a):
    out = []
    for name in ("reports.jsonl", "reviews.jsonl"):
        p = g.dir / name
        if p.exists():
            out += [json.loads(l) | {"kind": name[:-7]} for l in p.read_text().splitlines()[-20:]]
    out.sort(key=lambda r: r.get("t", 0))
    return {"items": out[-int(a.get("limit") or 10):]}


@_t("review", "instant", "Reviewer only: record a review (assessment + up to 3 concrete improvements, each with an owner) "
    "and send each owner its items as a message.",
    {"assessment": {"type": "string"},
     "improvements": {"type": "array", "maxItems": 3, "items": {"type": "object", "properties": {
         "owner": {"type": "string"}, "change": {"type": "string"}, "why": {"type": "string"}},
         "required": ["owner", "change", "why"]}}}, ["assessment", "improvements"])
def _review(g, c, a):
    if c not in g.reviewers:
        raise ToolError("not_allowed", "only a reviewer records reviews")
    rec = {"from": c, "assessment": str(a["assessment"])[:1500], "improvements": a["improvements"][:3],
           "t": round(time.time(), 3)}
    g._append_log("reviews.jsonl", rec)
    by: dict = {}
    for it in rec["improvements"]:
        by.setdefault(it["owner"], []).append(f"- {it['change']} (why: {it['why']})")
    for owner, items in by.items():
        g.message(c, owner, "Review suggestions for you:\n" + "\n".join(items))
    head = rec["assessment"][:220].replace("]==]", "] ==]").replace("\n", " ")
    g.d.lua(f"game.print('[{c}] ' .. [==[{head}]==], {{color={{r=0.85,g=0.75,b=1}}}}) rcon.print('1')")
    return {"recorded": True, "sent_to": sorted(by)}


@_t("checkpoint_now", "instant", "Operator/reviewer: send a checkpoint (factory report) to every controller now.")
def _checkpoint_now(g, c, a):
    if c not in g.reviewers | {"operator"}:
        raise ToolError("not_allowed", "only the operator or a reviewer can call a checkpoint")
    return g.checkpoint()


@_t("stocks", "read", "Items already stored in chests and furnace outputs (plan hoppers excluded): totals and "
    "the nearest stores. Check this before hand-mining or smelting: collecting is much faster.",
    {"item": {"type": "string", "description": "Optional: one item"}, "near": POS})
def _stocks(g, c, a):
    return B.stocks(g.d, a.get("item"), a.get("near"))


@_t("plan_status", "read", "A plan's progress: missing entities, furnace states, hopper/collector contents.",
    {"plan_id": {"type": "string"}}, ["plan_id"])
def _plan_status(g, c, a):
    st = PL.plan_status(g.d, a["plan_id"])
    plan = PL._load().get(st["plan_id"]) or {}
    if TG.footprint(plan):
        f = TG.foreign(g.d, plan)
        st["foreign"] = f[:20]
        if f:
            st["foreign_note"] = (f"{len(f)} things inside the block that its template doesn't have (poles aside): "
                                  "each changes what the template does (a join, a filter, a chest). Pick them up; "
                                  "feed the block at its ports instead.")
    return st


@_t("find_site", "read", "Nearest origin where a layout fits on clear ground off ore.",
    {"layout": {"type": "string", "enum": ["smelting_column"]}, "n_per_side": {"type": "integer"}, "near": POS},
    ["layout", "n_per_side", "near"])
def _find_site(g, c, a):
    return PL.find_site(g.d, a["layout"], int(a["n_per_side"]), a["near"])


@_t("jobs", "read", "Running jobs (all controllers) and your recent finished jobs.")
def _jobs(g, c, a):
    running = [j.view() for j in g.running.values()]
    recent = [j.view() for j in list(g.jobs.values())[-30:] if j.controller == c and j.state != "running"]
    return {"running": running, "recent": recent[-10:]}


@_t("messages", "read", "Recent controller messages (last 50).", {"since": {"type": "number", "description": "Unix time"}})
def _messages(g, c, a):
    since = a.get("since") or 0
    return {"messages": [m for m in g.messages if m["t"] > since]}


# ---- instant ---------------------------------------------------------------

@_t("research", "instant", "Queue a technology in the labs.", {"technology": {"type": "string"}}, ["technology"])
def _research(g, c, a):
    b = _any_body(g, c)
    return g.d.call(b, "enqueue_research", a["technology"]).get("result")


@_t("plan_layout", "instant", "Place a layout as ghosts and record it as a plan; any body can then build_plan it.",
    {"layout": {"type": "string", "enum": ["smelting_column"]}, "origin": POS, "n_per_side": {"type": "integer"},
     "ore": {"type": "string", "enum": ["iron-ore", "copper-ore"]}}, ["layout", "origin", "n_per_side", "ore"])
def _plan_layout(g, c, a):
    return PL.plan_layout(g.d, _any_body(g, c), a["layout"], a["origin"], int(a["n_per_side"]), ore=a["ore"])


@_t("say", "instant", "Make a body say something in game chat.", {"text": {"type": "string"}}, ["text"], body=True)
def _say(g, c, a):
    return g.d.call(a["body"], "say", str(a["text"])[:500]).get("result")


@_t("set_label", "instant", "Set a body's role, shown over it in game as '<you>/<role>' (e.g. fuel-keeper, builder). "
    "The id stays the same; the prefix follows the lease.", {"label": {"type": "string", "description": "Role, e.g. builder"}},
    ["label"], body=True)
def _set_label(g, c, a):
    role = str(a["label"]).split("/", 1)[-1]
    return {"body": a["body"], "label": g.apply_label(a["body"], role)}


@_t("cancel_job", "instant", "Cancel a running job on one of your bodies (it stops at its next game call). The fuel "
    "keeper's keep_fueled duty needs end_duty=true and a reason, and every controller is told.",
    {"job_id": {"type": "string"}, "end_duty": {"type": "boolean"}, "reason": {"type": "string"}}, ["job_id"])
def _cancel_job(g, c, a):
    return g.cancel_job(c, a["job_id"], bool(a.get("end_duty")), str(a.get("reason") or ""))


@_t("chat", "instant", "Say something in game chat under your controller name, for the humans playing or watching "
    "(answer when they talk to you; keep it short).", {"text": {"type": "string"}}, ["text"])
def _chat(g, c, a):
    t = str(a["text"])[:500].replace("]==]", "] ==]").replace("\n", " ")
    g.d.lua(f"game.print('[{c}] ' .. [==[{t}]==], {{color={{r=1,g=0.85,b=0.4}}}}) rcon.print('1')")
    g._append_log("messages.jsonl", {"from": c, "to": "game-chat", "text": t, "t": round(time.time(), 3)})
    return {"said": t}


@_t("trace_belt", "read", "Follow a belt line from any tile on it and say where it goes and why items stop: the "
    "route as straight runs (with the items on each), the item front (the last tile items reach), what the last belt "
    "points at (an empty tile, a belt facing another way, a machine) and what takes items off, plus what feeds it. "
    "Follows corners, side-loads onto other belts, and underground pairs. Use it instead of scooping to find a gap.",
    {"position": POS, "max_tiles": {"type": "integer", "description": "default 400"}}, ["position"])
def _trace_belt(g, c, a):
    return BT.trace(g.d, a["position"], int(a.get("max_tiles") or 400))


@_t("check_ports", "read", "A playbook block's input ports against what each must carry: per port fed, empty, "
    "unfed (nothing reaches it: names the tile your belt must end on, or the underground entrance to place), "
    "wrong_item (an item the port doesn't take, either lane: names where it joins the belt, a splitter, side-load or "
    "drill) or wrong_direction, plus drills feeding it without power. Run it after building a feed, before waiting "
    "for the block to run.", {"template": {"type": "string", "description": "the step's template, e.g. p1-smelting-iron-a"}},
    ["template"])
def _check_ports(g, c, a):
    try:
        return PB.check_ports(g.d, PB.state(g.dir), a["template"])
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))


@_t("right_now", "read", "(Plugin only.) The per-call right-now state for this controller.")
def _right_now(g, c, a):
    return g.right_now(c)


@_t("web_chat", "instant", "(Web viewer only.) A human's chat line from the web viewer: printed in game chat and "
    "delivered to the controllers like game chat (@name mentions work).",
    {"player": {"type": "string"}, "text": {"type": "string"}}, ["player", "text"])
def _web_chat(g, c, a):
    player = str(a["player"])[:30] or "web"
    t = str(a["text"])[:500].replace("]==]", "] ==]").replace("\n", " ")
    p = player.replace("]==]", "")
    g.d.lua(f"game.print('[web] ' .. [==[{p}]==] .. ': ' .. [==[{t}]==], {{color={{r=0.75,g=1,b=0.75}}}}) rcon.print('1')")
    return g.human_chat(f"{player} (web)", t)


@_t("message", "instant", "Send a message to another controller (or 'all'); it wakes them and shows in game chat.",
    {"to": {"type": "string"}, "text": {"type": "string"}}, ["to", "text"])
def _message(g, c, a):
    return g.message(c, a["to"], a["text"])


@_t("claim_mission", "instant", "Claim a mission so the other controller knows you are working it.",
    {"mission": {"type": "string"}}, ["mission"])
def _claim(g, c, a):
    holder = g.claims.get(a["mission"])
    if holder and holder != c:
        raise ToolError("claimed", f"{a['mission']} is claimed by {holder}")
    g.claims[a["mission"]] = c
    g._save_json("claims.json", g.claims)
    g.emit(sorted(g.controllers() - {c}), "ambient", "claim", mission=a["mission"], claimed_by=c)
    return {"mission": a["mission"], "claimed_by": c}


@_t("release_mission", "instant", "Release a mission you claimed.", {"mission": {"type": "string"}}, ["mission"])
def _release(g, c, a):
    if g.claims.get(a["mission"]) == c:
        g.claims.pop(a["mission"])
        g._save_json("claims.json", g.claims)
    return {"mission": a["mission"], "claimed_by": g.claims.get(a["mission"])}


@_t("lease_offer", "instant", "Offer one of your bodies to another controller (they lease_accept it).",
    {"to": {"type": "string"}, "reason": {"type": "string"}}, ["to"], body=True)
def _lease_offer(g, c, a):
    if len(g.my_bodies(c)) <= 1 and c not in g.reviewers and c != "operator":
        raise ToolError("not_allowed", "that is your last body; each lead keeps at least one (lend another, "
                                       "or ask the other lead to do the work)")
    if a["body"] in g.running:
        raise ToolError("busy", f"{a['body']} is running a job; wait or cancel_job first")
    oid = "o" + uuid.uuid4().hex[:6]
    g.offers[oid] = {"offer_id": oid, "body": a["body"], "from": c, "to": a["to"], "reason": a.get("reason", "")}
    g.emit(a["to"], "wake", "lease_offer", offer=g.offers[oid], steer=True)
    return g.offers[oid]


@_t("lease_accept", "instant", "Accept a lease offer made to you.", {"offer_id": {"type": "string"}}, ["offer_id"])
def _lease_accept(g, c, a):
    off = g.offers.get(a["offer_id"])
    if not off or off["to"] != c:
        raise ToolError("bad_args", "no such offer for you")
    if c in g.reviewers:
        raise ToolError("not_allowed", "reviewers don't hold bodies")
    if g.leases.get(off["body"]) != off["from"]:
        g.offers.pop(a["offer_id"], None)
        raise ToolError("not_leased", f"{off['from']} no longer holds {off['body']}")
    g.offers.pop(a["offer_id"])
    g.set_lease(off["body"], c, f"offer from {off['from']}: {off['reason']}")
    return {"body": off["body"], "holder": c}


@_t("lease_request", "instant", "Ask another controller (or 'all') for bodies; they get a wake event.",
    {"from": {"type": "string"}, "count": {"type": "integer"}, "reason": {"type": "string"}}, ["from", "count", "reason"])
def _lease_request(g, c, a):
    targets = sorted(g.controllers() - {c}) if a["from"] == "all" else [a["from"]]
    g.emit(targets, "wake", "lease_request", request={"by": c, "count": a["count"], "reason": a["reason"]}, steer=True)
    return {"asked": targets}


@_t("lease_release", "instant", "Put one of your bodies back in the pool.", {}, [], body=True)
def _lease_release(g, c, a):
    if a["body"] in g.running:
        raise ToolError("busy", f"{a['body']} is running a job")
    g.set_lease(a["body"], None, f"released by {c}")
    return {"body": a["body"], "holder": None}


@_t("lease_take", "instant", "Take a body from the pool (holder null).", {"target": {"type": "string"}}, ["target"])
def _lease_take(g, c, a):
    b = a["target"]
    if b not in g.leases:
        raise ToolError("bad_args", f"unknown body {b}")
    if g.leases[b] is not None:
        raise ToolError("not_leased", f"{b} is leased to {g.leases[b]}")
    if c in g.reviewers:
        raise ToolError("not_allowed", "reviewers don't hold bodies")
    g.set_lease(b, c, "taken from pool")
    return {"body": b, "holder": c}


# ---- jobs (return a callable run in the body's job thread) ------------------

def _job(name, desc, props=None, required=None):
    return _t(name, "job", desc + " Runs as a job; the result arrives as a job event.", props, required, body=True)


@_job("goto", "Walk to a position.", {"x": {"type": "number"}, "y": {"type": "number"}}, ["x", "y"])
def _goto(g, c, a):
    return lambda: B.goto(g.d, a["body"], float(a["x"]), float(a["y"]))


@_job("fetch", "Get items into this body's inventory: collect from the nearest chests and furnace outputs first, "
      "then hand-mine only the shortfall (raw resources). Prefer this over gather.",
      {"item": {"type": "string"}, "count": {"type": "integer"},
       "mine_rest": {"type": "boolean", "description": "Hand-mine what stores can't cover (default true)"}},
      ["item", "count"])
def _fetch(g, c, a):
    return lambda: B.fetch(g.d, a["body"], a["item"], int(a["count"]), mine_rest=a.get("mine_rest", True) is not False)


@_job("gather", "Walk to a patch and hand-mine (iron-ore, copper-ore, coal, stone, wood). Slow: use fetch, "
      "which collects from stores first, unless you know nothing is stored.",
      {"resource": {"type": "string", "enum": ["iron-ore", "copper-ore", "coal", "stone", "wood"]},
       "count": {"type": "integer"}, "patch_id": {"type": ["integer", "null"]}}, ["resource", "count"])
def _gather(g, c, a):
    return lambda: B.gather(g.d, a["body"], a["resource"], int(a["count"]), a.get("patch_id"))


@_job("craft", "Hand-craft from the body's inventory.", {"recipe": {"type": "string"}, "count": {"type": "integer"}},
      ["recipe", "count"])
def _craft(g, c, a):
    return lambda: B.craft(g.d, a["body"], a["recipe"], int(a["count"]))


@_job("smelt", "Smelt ore from inventory in a nearby furnace and take the plates (max 50).",
      {"ore": {"type": "string", "enum": ["iron-ore", "copper-ore"]}, "count": {"type": "integer"}}, ["ore", "count"])
def _smelt(g, c, a):
    return lambda: B.smelt(g.d, a["body"], a["ore"], int(a["count"]))


@_job("build_drill", "Burner drill on a patch with a chest/furnace output, or a coal 'pair'.",
      {"patch_id": {"type": "integer"}, "output": {"type": "string", "enum": ["chest", "furnace", "pair"]},
       "fuel": {"type": "integer"}}, ["patch_id", "output", "fuel"])
def _build_drill(g, c, a):
    return lambda: B.build_drill(g.d, a["body"], int(a["patch_id"]), a["output"], max(2, min(10, int(a["fuel"]))))


@_job("build_plan", "Fill a plan's ghosts from this body's inventory, nearest first.", {"plan_id": {"type": "string"}},
      ["plan_id"])
def _build_plan(g, c, a):
    def run():
        res = PL.build_plan(g.d, a["body"], a["plan_id"])
        boxes = g._kit_boxes()
        built, fetched = res["built_now"], {}
        for _ in range(KIT_ROUNDS):          # building from the kit: fetch what's missing, build, until done
            if not boxes or not res.get("still_missing"):
                break
            got = B.kit_fetch(g.d, a["body"], res["still_missing"], boxes)
            if not got["took"]:
                break
            for k, v in got["took"].items():
                fetched[k] = fetched.get(k, 0) + v
            res = PL.build_plan(g.d, a["body"], a["plan_id"])
            built += res["built_now"]
            if not res["built_now"]:
                break
        return {**res, "built_now": built, **({"kit_fetched": fetched} if fetched else {})}
    return run


@_job("load_plan", "Fuel a plan's burner inserters and stock its hoppers.",
      {"plan_id": {"type": "string"}, "ore_per_side": {"type": "integer"}}, ["plan_id"])
def _load_plan(g, c, a):
    return lambda: PL.load_plan(g.d, a["body"], a["plan_id"], ore_per_side=int(a.get("ore_per_side") or 0))


@_job("deposit", "Put items into the chest at a position.",
      {"position": POS, "item": {"type": "string"}, "count": {"type": "integer"}}, ["position", "item", "count"])
def _deposit(g, c, a):
    return lambda: B.deposit(g.d, a["body"], a["position"], a["item"], int(a["count"]))


@_job("collect", "Take items from a chest or furnace output (count null = all).",
      {"position": POS, "item": {"type": "string"}, "count": {"type": ["integer", "null"]}}, ["position", "item"])
def _collect(g, c, a):
    return lambda: B.collect(g.d, a["body"], a["position"], a["item"], a.get("count"))


@_job("refuel", "Put coal from inventory into a drill or furnace.", {"position": POS, "coal": {"type": "integer"}},
      ["position", "coal"])
def _refuel(g, c, a):
    return lambda: B.refuel(g.d, a["body"], a["position"], int(a["coal"]))


@_job("upkeep", "One maintenance round: refuel everything low on coal, fetching coal as needed.",
      {"min_coal": {"type": "integer"}})
def _upkeep(g, c, a):
    return lambda: B.upkeep(g.d, a["body"], int(a.get("min_coal") or 4))


@_job("keep_fueled", "Standing duty for one body: an upkeep round every interval_s for `minutes` (max 60), "
      "refuelling every drill, furnace, boiler and burner inserter low on coal. Reports once at the end; "
      "cancel_job to reassign the body. Give one body this duty and keep it there. A STOPGAP: it ends with the "
      "session, so the power goes out between sessions until the boilers are fed by belt (critical check power_fuel "
      "in fac_progress / checkpoints). Automate that first.",
      {"minutes": {"type": "number"}, "interval_s": {"type": "number"}, "min_coal": {"type": "integer"}})
def _keep_fueled(g, c, a):
    # sa-1: a keeper went on duty with 2 furnaces to tend and stood idle through bootstrap.
    n = g.d.lua("local s=game.surfaces[1] rcon.print(s.count_entities_filtered{force='player',name='burner-mining-drill'}"
                "+ 3*s.count_entities_filtered{force='player',name='boiler'})")
    if (n or 0) < 3:
        raise ToolError("too_early", f"nothing much to fuel yet ({n} burner drills/boilers); keep this body on "
                                     f"bootstrap work and start fuel duty once there are 3+ burner drills or a boiler")
    return lambda: B.keep_fueled(g.d, a["body"], float(a.get("minutes") or 30), float(a.get("interval_s") or 120),
                                 int(a.get("min_coal") or 5))


@_job("load_labs", "Split this body's science packs between all labs.", {"pack": {"type": "string"}}, ["pack"])
def _load_labs(g, c, a):
    return lambda: B.load_labs(g.d, a["body"], a["pack"])


@_job("explore", "Walk a heading charting the map; stops on newly found resources.",
      {"heading_deg": {"type": "number", "description": "0=east, 90=south, 180=west, 270=north"},
       "max_distance": {"type": "number"}, "stop_on": {"type": "array", "items": {"type": "string"}}},
      ["heading_deg", "max_distance"])
def _explore(g, c, a):
    from explore_leg import explore_leg
    body = a["body"]
    sw = g.shared_world

    def run():
        with sw.lock:
            sw.active.add(body)
            sw.inbox.setdefault(body, [])
            sw.enemy_inbox.setdefault(body, [])
        try:
            r = explore_leg(g.d, body, float(a["heading_deg"]), max(64.0, min(800.0, float(a["max_distance"]))), 64,
                            set(a.get("stop_on") or []) or None, world=sw)
        finally:
            sw.finish(body)
        return {k: r.get(k) for k in ("stop_reason", "start", "end", "distance", "errors")} | {
            "discoveries": [{"id": p["id"], "name": p["name"], "tiles": p["tiles"], "center": p["center"]}
                            for p in r.get("discoveries", [])]}
    return run


# ---- general building (E14: controllers had no way to place electric drills or assemblers) ----

DIR = {"type": ["string", "integer"], "description": "north/east/south/west (or 0/4/8/12). Inserters: the side they pick up from."}
INV = {"type": "string", "description": "fuel, chest, input, output, lab, ammo… (as the mod names inventories)"}


@_t("entities", "read", "Your force's entities near a point: counts by name in the radius, plus the nearest ones with "
    "position, direction, status, recipe and (contents=true) inventories. Use it to find machines, power and labs.",
    {"near": POS, "radius": {"type": "number"}, "names": {"type": "array", "items": {"type": "string"}},
     "type": {"type": "string", "description": "Entity type filter, e.g. assembling-machine, mining-drill, lab"},
     "limit": {"type": "integer"}, "contents": {"type": "boolean"}}, ["near"])
def _entities(g, c, a):
    return BL.entities(g.d, a["near"], a.get("radius") or 40, a.get("names"), a.get("type"),
                       int(a.get("limit") or 40), bool(a.get("contents")))


@_t("find_spot", "read", "Free tile-aligned spots for an entity near a point (non-overlapping). on_resource: only "
    "spots whose mining area is mostly that resource (for drills).",
    {"entity": {"type": "string"}, "near": POS, "count": {"type": "integer"}, "radius": {"type": "integer"},
     "direction": DIR, "on_resource": {"type": "string"}, "gap": {"type": "integer", "description": "Tiles kept clear around each (default 1 for entities bigger than 1x1)"}},
    ["entity", "near"])
def _find_spot(g, c, a):
    return BL.find_spots(g.d, a["entity"], a["near"], int(a.get("count") or 1), int(a.get("radius") or 30),
                         BL._dir(a.get("direction")) or 0, a.get("on_resource"),
                         None if a.get("gap") is None else int(a["gap"]))


@_job("place", "Place an entity from this body's inventory at a position (walks into reach).",
      {"entity": {"type": "string"}, "position": POS, "direction": DIR}, ["entity", "position"])
def _place(g, c, a):
    def run():
        r = BL.place(g.d, a["body"], a["entity"], a["position"], a.get("direction"))
        if "splitter" in a["entity"]:     # what feeds each half and where each goes (fac_set_splitter for priority)
            try:
                r = {**(r if isinstance(r, dict) else {"placed": r}), "splitter": BL.splitter_info(g.d, a["position"])}
            except Exception:
                pass
        if "chest" in a["entity"]:        # a chest against a machine catches nothing (session 22: 4 such)
            try:
                ms = BL.unloaded_machines_next_to(g.d, a["position"])
            except Exception:
                ms = []
            if ms:
                r = {**(r if isinstance(r, dict) else {"placed": r}), "NOTE": (
                    "this chest touches " + ", ".join(f"{m['name']} ({m['x']},{m['y']})" for m in ms[:3])
                    + " that nothing unloads. " + BL.NO_OUTPUT_SIDE
                    + " Put an inserter between them, picking from the machine, or the chest stays empty.")}
        return r
    return run


@_job("place_many", "Place the same entity at several positions, nearest first (e.g. drills from find_spot).",
      {"entity": {"type": "string"}, "positions": {"type": "array", "items": POS}, "direction": DIR},
      ["entity", "positions"])
def _place_many(g, c, a):
    return lambda: BL.place_many(g.d, a["body"], a["entity"], a["positions"], a.get("direction"))


PRODUCTION = ("furnace", "assembling-machine", "mining-drill", "lab", "boiler", "generator", "rocket-silo")


CLEARABLE = ("transport-belt", "fast-transport-belt", "underground-belt", "fast-underground-belt", "splitter",
             "fast-splitter", "pipe", "pipe-to-ground", "small-electric-pole", "medium-electric-pole",
             "big-electric-pole", "inserter", "fast-inserter", "long-handed-inserter", "burner-inserter",
             "wooden-chest", "iron-chest", "steel-chest", "stone-furnace", "electric-mining-drill",
             "burner-mining-drill", "offshore-pump")
AREA_LUA = """
local s=game.surfaces[1] local o={{}}
for _,e in pairs(s.find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},force='player',name={names}}}) do
  local st=nil for k,v in pairs(defines.entity_status) do if v==e.status then st=k end end
  o[#o+1]={{name=e.name,type=e.type,x=e.position.x,y=e.position.y,status=st}} end
rcon.print(helpers.table_to_json(o))
"""


@_job("pickup_area", "Pick up every entity of the given kinds in a box, nearest first, in one job: clearing a "
      "broken belt or pipe run, poles, a mis-placed line. Box at most 64x64; entities inside a built playbook block "
      "are left alone (fac_pickup those one by one). Working drills and furnaces are noted like fac_pickup.",
      {"x0": {"type": "number"}, "y0": {"type": "number"}, "x1": {"type": "number"}, "y1": {"type": "number"},
       "names": {"type": "array", "items": {"type": "string"},
                 "description": "entity names, e.g. [\"pipe\", \"pipe-to-ground\"]"}},
      ["x0", "y0", "x1", "y1", "names"])
def _pickup_area(g, c, a):
    x0, x1 = sorted((float(a["x0"]), float(a["x1"])))
    y0, y1 = sorted((float(a["y0"]), float(a["y1"])))
    if x1 - x0 > 64 or y1 - y0 > 64:
        raise ToolError("bad_args", "box at most 64x64 tiles")
    names = [n for n in a["names"] if n in CLEARABLE]
    if not names:
        raise ToolError("bad_args", f"names: entities this clears: {', '.join(CLEARABLE)}")

    def run():
        found = g.d.lua(AREA_LUA.format(x0=x0, y0=y0, x1=x1, y1=y1, names=json.dumps(names).replace("[", "{").replace("]", "}"))) or []
        fps = [p["footprint"] for p in TG.template_plans()]
        todo = [e for e in found if not any(TG._inside(fp, e["x"], e["y"]) for fp in fps)]
        kept = len(found) - len(todo)
        picked, errors = {}, []
        while todo and len(errors) <= 5:
            here = A.position(g.d, a["body"])
            todo.sort(key=lambda e: A.dist(here, e))
            e = todo.pop(0)
            try:
                BL.pickup(g.d, a["body"], e["name"], {"x": e["x"], "y": e["y"]})
                picked[e["name"]] = picked.get(e["name"], 0) + 1
                if e["type"] in PRODUCTION:
                    g.note_removal(c, {**a, "entity": e["name"], "position": {"x": e["x"], "y": e["y"]}}, e,
                                   e.get("status") == "working")
            except Exception as exc:
                errors.append(f"{e['name']}@({e['x']},{e['y']}): {str(exc)[:80]}")
        return {"picked_up": picked, "left": len(todo), **({"inside_playbook_blocks_left": kept} if kept else {}),
                **({"errors": errors} if errors else {}), "inventory": A.inventory(g.d, a["body"])}
    return run


@_job("pickup", "Pick up (mine) one of your entities back into inventory, with its contents. Picking up a "
      "production machine (furnace, assembler, drill, lab, boiler, engine) that is working is noted to the other lead "
      "and the reviewer: say why in `note`, or declare a rebuild first.",
      {"entity": {"type": "string"}, "position": POS}, ["entity", "position"])
def _pickup(g, c, a):
    def run():
        before = g.d.lua(PICKUP_LUA.format(q=json.dumps(a["position"]), name=json.dumps(a["entity"]))) or {}
        res = BL.pickup(g.d, a["body"], a["entity"], a["position"])
        if before.get("type") in PRODUCTION:
            working = before.get("status") in ("working", "full_output", "waiting_for_space_in_destination",
                                               "low_power", "no_ingredients")
            g.note_removal(c, a, before, working)        # every one is logged: listed until rebuilt nearby
            if working:
                res["noted"] = (f"removed a {before.get('status')} {a['entity']}: the other lead and the reviewer are "
                                "told, and it is listed as removed until one is built back near here.")
        return res
    return run


@_job("set_recipe", "Set an assembler's (or chemical plant's) recipe; null clears it.",
      {"entity": {"type": "string"}, "position": POS, "recipe": {"type": ["string", "null"]}}, ["entity", "position", "recipe"])
def _set_recipe(g, c, a):
    return lambda: BL.set_recipe(g.d, a["body"], a["entity"], a["position"], a.get("recipe"))


@_job("insert", "Put items from this body into an entity's inventory (fuel, input, chest, lab…).",
      {"entity": {"type": "string"}, "position": POS, "inventory": INV, "item": {"type": "string"}, "count": {"type": "integer"}},
      ["entity", "position", "inventory", "item", "count"])
def _insert(g, c, a):
    return lambda: BL.insert(g.d, a["body"], a["entity"], a["position"], a["inventory"], a["item"], int(a["count"]))


@_job("extract", "Take items from an entity's inventory into this body (count null = all).",
      {"entity": {"type": "string"}, "position": POS, "inventory": INV, "item": {"type": "string"},
       "count": {"type": ["integer", "null"]}}, ["entity", "position", "inventory", "item"])
def _extract(g, c, a):
    return lambda: BL.extract(g.d, a["body"], a["entity"], a["position"], a["inventory"], a["item"], a.get("count"))


@_job("rotate", "Turn an entity to face a direction: pass direction (north/east/south/west) and it turns until it "
      "faces that way. (For an inserter that is the side it picks up from; for a belt, the way it flows.) Without "
      "direction: one quarter turn like the R key (reverse: shift-R). The result says which way it faced before and after.",
      {"entity": {"type": "string"}, "position": POS, "direction": DIR, "reverse": {"type": "boolean"}},
      ["entity", "position"])
def _rotate(g, c, a):
    def run():
        r = BL.rotate(g.d, a["body"], a["entity"], a["position"], bool(a.get("reverse")), a.get("direction"))
        if a["entity"].startswith("assembling-machine") or "furnace" in a["entity"]:
            r = {**(r if isinstance(r, dict) else {"rotated": r}), "NOTE": "Turning a machine only moves its fluid "
                 "pipes (recipes with fluids); it doesn't send items anywhere. " + BL.NO_OUTPUT_SIDE}
        return r
    return run


@_job("place_blueprint", "Place a blueprint string as ghosts at a position; then build them with build_plan-style "
      "placement (place on each ghost) or robots.",
      {"blueprint": {"type": "string"}, "position": POS, "direction": DIR}, ["blueprint", "position"])
def _place_bp(g, c, a):
    return lambda: BL.place_blueprint(g.d, a["body"], a["blueprint"], a["position"], a.get("direction"))


@_t("area", "instant", "Production areas: is each part of the factory dependable? An area runs UNATTENDED when its "
    "machines make its target rate with no body feeding, emptying or refuelling it; that, measured at checkpoints, is "
    "its success, not a finished build. action list: every area's assessment. show: one area's record. define: a new "
    "area or change one (name, title, products {item: target/min}, blocks [\"NN73\"] (one city block, or up to 4 forming "
    "a rectangle, fac_blocks; boxes [[x1,y1,x2,y2]] only inside the starter district), owner, inputs, outputs, stage, "
    "replaces). decide: the owner chooses repair or replace, with why (due at a REDESIGN REVIEW; the owner's "
    "call, not the reviewer's). A repair's why must name what will make the area run with NO hands that the last "
    "repairs didn't (a chest a body restocks is still a hand); a repair chosen at a review gets one session. Replace = a "
    "parallel section: define a new area beside the old (stage commissioning, replaces=<old>) in the same session you "
    "choose replace (until then the old one reads REPLACEMENT NOT DEFINED), in its own free block(s), build and test "
    "it while the old keeps running, then switch: once the new one runs unattended at a checkpoint it takes the old "
    "one's name, and the old one is retired (renamed <name>-old-<date>) and may be picked up; once nothing is left "
    "standing there it is archived.",
    {"action": {"type": "string", "enum": ["list", "show", "define", "decide", "switch"]},
     "name": {"type": "string"}, "title": {"type": "string"},
     "products": {"type": "object", "description": "{item: target per minute}, e.g. {\"logistic-science-pack\": 5}"},
     "blocks": {"type": "array", "items": {"type": "string"},
                "description": "city blocks the area stands in: one, or up to 4 forming a rectangle, e.g. [\"NN73\"]"},
     "boxes": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
               "description": "starter district only: rectangles [x1,y1,x2,y2] the area's machines and belts stand in"},
     "owner": {"type": "string"}, "inputs": {"type": "array", "items": {"type": "string"}},
     "outputs": {"type": "array", "items": {"type": "string"}},
     "stage": {"type": "string", "enum": ["active", "commissioning"]},
     "kind": {"type": "string", "enum": ["production", "mall", "workshop"],
              "description": "production (default); mall: automated, makes construction items into chests; workshop: "
                             "hand-fed assemblers batch-making construction items. Neither mall nor workshop feeds science"},
     "replaces": {"type": "string"},
     "choice": {"type": "string", "enum": ["repair", "replace"]}, "why": {"type": "string"}},
    ["action"])
def _area(g, c, a):
    act = a["action"]
    try:
        if act == "list":
            return {"areas": AR.assessments(g.dir, AR.measure(g.d, g.dir))}
        name = a.get("name") or ""
        if act == "show":
            ar = AR.load(g.dir)["areas"].get(name)
            if not ar:
                raise ValueError(f"no area {name!r}; fac_area list")
            cur = AR.measure(g.d, g.dir, names=[name]).get(name)
            return {"assessment": AR.assess(ar, cur, AR.session_start(g.dir)), "record": {k: v for k, v in ar.items() if k not in ("snapshot", "history")},
                    "history": [{k: h.get(k) for k in ("t", "status", "rates", "hands", "repairs_this_session")}
                                for h in (ar.get("history") or [])[-8:]]}
        if act == "define":
            ar = AR.load(g.dir)["areas"].get(name)
            if ar and ar.get("owner") not in (c, None) and c not in g.reviewers and c != "operator":
                raise ValueError(f"{name} is {ar.get('owner')}'s area: they change it (or ask them)")
            r = AR.define(g.dir, c, name, a.get("title"), a.get("products"), a.get("boxes"), a.get("owner"),
                          a.get("inputs"), a.get("outputs"), a.get("stage"), a.get("replaces"), blocks=a.get("blocks"),
                          kind=a.get("kind"))
            try:
                AR.snapshot(g.d, g.dir)
            except Exception:
                pass
            return {"defined": r, "note": "measured from now; the first status comes at the next checkpoint"}
        if act == "decide":
            ar = AR.load(g.dir)["areas"].get(name)
            if ar and ar.get("owner") not in (c, None) and c not in g.reviewers and c != "operator":
                raise ValueError(f"{name} is {ar.get('owner')}'s area: they decide (or ask the reviewer)")
            r = AR.decide(g.dir, c, name, a.get("choice") or "", a.get("why") or "")
            for o in sorted(g.controllers() - {c, "operator"}):
                g.message(c, o, f"Area {name}: {c} chose {r['mode']}. {a.get('why', '')[:200]}")
            return r
        if act == "switch":
            r = AR.switch(g.dir, c, name)
            for o in sorted(g.controllers() - {c, "operator"}):
                g.message(c, o, f"Area switch: {r['switched']}; {r['retired']} is retired.")
            return r
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))
    raise ToolError("bad_args", "action: list, show, define, decide or switch")


@_t("blocks", "read", "The city-block map: the map is cut into 50x50 blocks named like NN53 (fac_list_bodies "
    "and positions tell you which block you are in). For each block around a point: who has it (starter district, bus, "
    "an area, or free), its ore, water tiles, cliffs, trees, rocks and how much is built. Choose free blocks with no "
    "water or cliffs for new areas; streets (the outer 2 tiles of each block, 4-tile roads) carry belts, poles and pipes only.",
    {"block": {"type": "string", "description": "centre block, e.g. NN63 (default: where your first body stands)"},
     "radius": {"type": "integer", "description": "blocks each way, 1-4 (default 2: a 5x5 map)"}})
def _blocks(g, c, a):
    center = a.get("block")
    if not center:
        bodies = g.my_bodies(c)
        p = A.position(g.d, bodies[0]) if bodies else {"x": 0, "y": 0}
        center = BK.block_at(p["x"], p["y"])
    try:
        center = BK.normalize([center])[0]
        return BK.block_map(g.d, BK.load(g.dir), AR.load(g.dir), center, int(a.get("radius") or 2))
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))


@_t("block_designate", "instant", "Reviewer or operator: mark city blocks as the bus (belts, undergrounds, splitters, "
    "poles and pipes only: a main bus between production blocks) or free them again. Operator also: rules "
    "off/warn/refuse.",
    {"blocks": {"type": "array", "items": {"type": "string"}}, "kind": {"type": "string", "enum": ["bus", "kit", "free"],
     "description": "kit (operator only): the depot of build-material chests; hands there are expected"},
     "rules": {"type": "string", "enum": ["off", "warn", "refuse"]}})
def _block_designate(g, c, a):
    if c not in g.reviewers and c != "operator":
        raise ToolError("not_allowed", "the reviewer designates blocks; ask it (fac_message reviewer)")
    out = {}
    try:
        if a.get("blocks"):
            if a.get("kind") == "kit" and c != "operator":
                raise ToolError("not_allowed", "the operator sets the kit depot")
            out = BK.set_kind(g.dir, a["blocks"], a.get("kind") or "bus", c, AR.load(g.dir))
        if a.get("rules"):
            if c != "operator":
                raise ToolError("not_allowed", "only the operator changes the rules")
            if a["rules"] != "off" and BK.load(g.dir).get("enforce", "off") == "off":
                out["on"] = BK.turn_on(g.d, g.dir, c, a["rules"])
            else:
                st = BK.load(g.dir)
                st["enforce"] = a["rules"]
                BK.save(g.dir, st)
                out["rules"] = a["rules"]
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))
    if a.get("blocks"):
        for o in sorted(g.controllers() - {c, "operator"}):
            g.message(c, o, f"Blocks {', '.join(out['blocks'])} are now {out['kind']}.")
    return out


@_job("clear_block", "Mine the trees and rocks in a city block (or the part nearest this body), nearest first, so the "
      "block is ready to build on. Long: about 3 seconds a tree; up to `max` per job, run it again for the rest.",
      {"block": {"type": "string"}, "max": {"type": "integer", "description": "default 120"}}, ["block"])
def _clear_block(g, c, a):
    try:
        name = BK.normalize([a["block"]])[0]
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))
    x0, y0, x1, y1 = BK.bounds(name)
    limit = max(1, min(300, int(a.get("max") or 120)))

    def run():
        found = g.d.lua(
            f"local o={{}} for _,e in pairs(game.surfaces[1].find_entities_filtered{{area={{{{{x0},{y0}}},{{{x1},{y1}}}}},"
            "type={'tree','simple-entity'}}) do o[#o+1]={type=e.type,name=e.name,x=e.position.x,y=e.position.y} end "
            "rcon.print(helpers.table_to_json(o))") or []
        here = A.position(g.d, a["body"])
        found.sort(key=lambda o: A.dist(here, o))
        r = TP._clear(g.d, a["body"], found[:limit])
        return {"block": name, "cleared": r["cleared"], "left": max(0, len(found) - r["cleared"]),
                "failed": r["failed"][:3]}
    return run


def _workshop_area(g, c, name: str) -> dict:
    ar = AR.load(g.dir)["areas"].get(name or "")
    if not ar:
        raise ToolError("bad_args", f"no area {name!r}: define it first (fac_area define kind=workshop, blocks=[...])")
    if ar.get("kind") != "workshop":
        raise ToolError("bad_args", f"{name} is a {ar.get('kind', 'production')} area: these jobs are for a workshop "
                                    "(hand-fed); a mall or production area is fed by belts")
    return ar


@_job("workshop_load", "Workshop (hand-fed assemblers making construction items): set `recipe` on the workshop's "
      "assemblers and fill as many as this body's inventory covers with ingredients for `crafts` crafts each, in one "
      "job. The assemblers then work while the body does other things; fac_workshop_collect gathers the output. The "
      "output (in the body or a workshop chest) is for building blocks only: never onto a belt, into a machine or "
      "into science.",
      {"area": {"type": "string", "description": "the workshop area"}, "recipe": {"type": "string"},
       "crafts": {"type": "integer", "description": "crafts per assembler (e.g. 20)"},
       "machines": {"type": "integer", "description": "at most this many assemblers (default: all that fit)"}},
      ["area", "recipe", "crafts"])
def _workshop_load(g, c, a):
    ar = _workshop_area(g, c, a["area"])
    return lambda: WS.load(g.d, a["body"], ar["boxes"], a["recipe"], max(1, min(200, int(a["crafts"]))),
                           int(a["machines"]) if a.get("machines") else None)


@_job("workshop_collect", "Workshop: take every finished item out of the workshop's assemblers into this body "
      "(or only `item`), nearest first.",
      {"area": {"type": "string"}, "item": {"type": "string"}}, ["area"])
def _workshop_collect(g, c, a):
    ar = _workshop_area(g, c, a["area"])
    return lambda: WS.collect(g.d, a["body"], ar["boxes"], a.get("item"))


@_t("workshop_status", "read", "Workshop: its assemblers by recipe, how many are working, what is finished and "
    "what is still to craft.", {"area": {"type": "string"}}, ["area"])
def _workshop_status(g, c, a):
    ar = _workshop_area(g, c, a["area"])
    return WS.status(g.d, ar["boxes"])


@_t("rebuild_start", "instant", "Declare that you are tearing something down to rebuild it (or building a clean "
    "replacement nearby), BEFORE you start. Production will drop while you work; declared, that reads as planned work, "
    "not a failure. Say what, why, what will drop, what you must make first, the area, and a rough ETA. The reviewer and "
    "the other lead are told; checkpoint reports show it with its age.",
    {"what": {"type": "string", "description": "e.g. 'Rebuild the iron drill field as electric drills onto one belt'"},
     "why": {"type": "string"}, "expect": {"type": "string", "description": "What drops, e.g. 'iron plates near 0 for ~30 min'"},
     "needs": {"type": "string", "description": "What must be made first, e.g. '100 belts, 10 assemblers, 20 inserters'"},
     "area": {"type": "array", "items": POS, "minItems": 2, "maxItems": 2}, "eta_minutes": {"type": "number"}},
    ["what", "why", "expect"])
def _rebuild_start(g, c, a):
    try:
        r = MEM.rebuild_start(g.dir, c, a["what"], a["why"], a["expect"], a.get("needs") or "", a.get("area"),
                              a.get("eta_minutes"))
    except MEM.MemoryError_ as exc:
        raise ToolError("bad_args", str(exc))
    eta = f" (about {r['eta_min']:g} min)" if r.get("eta_min") else ""
    text = (f"Rebuild {r['id']} started by {c}{eta}: {r['what']}. Why: {r['why']}. Expect: {r['expect']}."
            + (f" Needs first: {r['needs']}." if r["needs"] else ""))
    others = sorted((g.controllers() - {c, "operator"}))
    if others:
        for o in others:
            g.message(c, o, text)
    return {**r, "told": others, "next": "fac_rebuild_done{id, result} when it runs again (or abandoned=true)"}


@_t("rebuild_done", "instant", "Close a rebuild you declared: it runs again (say how well), or abandoned=true.",
    {"id": {"type": "string"}, "result": {"type": "string"}, "abandoned": {"type": "boolean"}}, ["id", "result"])
def _rebuild_done(g, c, a):
    try:
        r = MEM.rebuild_done(g.dir, c, a["id"], a["result"], bool(a.get("abandoned")))
    except MEM.MemoryError_ as exc:
        raise ToolError("bad_args", str(exc))
    for o in sorted(g.controllers() - {c, "operator"}):
        g.message(c, o, f"Rebuild {r['id']} {r['state']} after {r['minutes']} min: {r['result']}")
    return r


@_t("note", "instant", "Write something down for your next session (sessions start fresh; notes don't). "
    "kind=world: a fact about this map (where things are, what you own, what's broken or fixed). "
    "kind=lesson: how the game works, true in any world (e.g. 'a belt must end in an inserter or the drills on it "
    "back up'); it goes to the reviewer, who adds good ones to the shared LESSONS.md every lead reads.",
    {"kind": {"type": "string", "enum": ["world", "lesson"]}, "text": {"type": "string", "description": "One fact, one line"}},
    ["kind", "text"])
def _note(g, c, a):
    try:
        if a["kind"] == "lesson":
            return MEM.propose_lesson(c, a["text"], g.world_id)
        return MEM.add_world_note(g.dir, c, a["text"])
    except MEM.MemoryError_ as exc:
        raise ToolError("bad_args", str(exc))


@_t("forget_note", "instant", "Remove one of your world notes that is no longer true (ids from fac_notes or your seed).",
    {"id": {"type": "string"}}, ["id"])
def _forget_note(g, c, a):
    try:
        return MEM.forget_world_note(g.dir, c, a["id"])
    except MEM.MemoryError_ as exc:
        raise ToolError("bad_args", str(exc))


@_t("notes", "read", "World notes (yours and the other controllers'), the shared lessons, and lessons waiting for "
    "the reviewer.")
def _notes(g, c, a):
    return {"world_notes": MEM.world_notes(g.dir), "lessons": MEM.lessons(), "pending_lessons": MEM.pending()}


@_t("curate_lessons", "instant", "Reviewer only (the librarian): decide on pending lessons. accept [{id, text?}] adds one "
    "to the shared LESSONS.md (text rewords it: make it general, short and true); reject [{id, reason}]; retire "
    "[{id, reason}] removes an accepted lesson (L-number) that proved wrong or is merged into another.",
    {"accept": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "text": {"type": "string"}},
                                          "required": ["id"]}},
     "reject": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "reason": {"type": "string"}},
                                          "required": ["id", "reason"]}},
     "retire": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "reason": {"type": "string"}},
                                          "required": ["id", "reason"]}}})
def _curate_lessons(g, c, a):
    if c not in g.reviewers and c != "operator":
        raise ToolError("not_allowed", "the reviewer curates lessons; propose one with fac_note kind=lesson")
    return MEM.curate(c, a.get("accept"), a.get("reject"), a.get("retire"))


@_t("session_ending", "instant", "Operator: tell every controller the session ends in N minutes, so they write their "
    "notes for next time.", {"minutes": {"type": "number"}}, ["minutes"])
def _session_ending(g, c, a):
    if c != "operator":
        raise ToolError("not_allowed", "operator only")
    targets = sorted(g.controllers() - {"operator"})
    g.emit(targets, "wake", "session_ending", minutes=a["minutes"], steer=True)
    return {"told": targets}


@_t("reset_leases", "instant", "Operator: set the body split at a session start, e.g. {\"lead-a\": 2, \"lead-b\": 2}; "
    "the rest go to the pool. Leases carry over between sessions, so the split drifts (session 13: 4 to 1).",
    {"split": {"type": "object"}}, ["split"])
def _reset_leases(g, c, a):
    if c != "operator":
        raise ToolError("not_allowed", "operator only")
    return g.reset_leases({k: int(v) for k, v in dict(a["split"]).items()})


GUIDE_DIR = ROOT / "agents" / "shared" / "guide"


@_t("guide", "read", "The playbook: how the game progresses and the mechanics behind common mistakes. Topics: "
    "progression, science (chains and ratios), smelting, power, belts-inserters, main-bus. No topic lists them.",
    {"topic": {"type": "string"}})
def _guide(g, c, a):
    topics = sorted(p.stem for p in GUIDE_DIR.glob("*.md"))
    t = str(a.get("topic") or "").strip().lower()
    if t not in topics:
        return {"topics": topics, "note": "fac_guide{topic} for one" + (f" ('{t}' is not a topic)" if t else "")}
    return {"topic": t, "text": (GUIDE_DIR / f"{t}.md").read_text()}


@_t("plan_production", "read", "What it takes to make items at a rate, from the game's own recipes: every step down to "
    "ore, with rates, the machine and how many, drills for the ores; and (measure, default true) what the factory makes "
    "now, how many machines are set to each recipe and working, and the BOTTLENECKS (short steps, deepest first) and "
    "SURPLUS (don't add more of those). Use it to decide what to build next: e.g. {\"logistic-science-pack\": 10}.",
    {"targets": {"type": "object", "additionalProperties": {"type": "number"},
                 "description": "item -> per minute, e.g. {\"automation-science-pack\": 10, \"logistic-science-pack\": 10}"},
     "measure": {"type": "boolean"}}, ["targets"])
def _plan_production(g, c, a):
    try:
        return PN.plan(g.d, a["targets"], a.get("measure", True) is not False)
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))


@_t("check_connections", "read", "Find builds that can't work as built: inserters dropping on the ground or picking "
    "from nothing, drills dropping on the ground, belt lines nothing takes items off (they back up every drill on them), "
    "machines nothing loads or unloads, electric machines without a pole. Whole base, or near a point.",
    {"near": POS, "radius": {"type": "number"},
     "min_severity": {"type": "string", "enum": ["broken", "warn", "info"], "description": "default warn"}})
def _check_connections(g, c, a):
    return CN.check(g.d, a.get("near"), a.get("radius"), limit=30, min_sev=a.get("min_severity") or "warn")


@_t("templates", "read", "Tested layouts you can build instead of designing one (smelter rows, science "
    "assemblers…): size, what goes in and out where (ports), power point, bill of materials.")
def _templates(g, c, a):
    return TP.templates()


@_t("playbook", "read", "THE PLAN for this world: Nilaus's Nauvis base, block by block. next = your next step as a "
    "brief (the city block, the template, its ports in world coordinates and what each carries, the bill of "
    "materials, the commands in order, and the check that says it is done); status = every step and its state "
    "(not started, building, built not running, running); take = claim a step so the other lead skips it; "
    "brief = one step's brief by template name.",
    {"action": {"type": "string", "enum": ["next", "status", "take", "brief", "anchor"]},
     "template": {"type": "string", "description": "take/brief: the step's template, e.g. p1-smelting-iron-a"},
     "block": {"type": "string", "description": "anchor (operator only): the block where the bus's row 0 goes; with template, the block for a step chosen per world (the steam block)"}},
    ["action"])
def _playbook(g, c, a):
    act = a["action"]
    try:
        if act == "anchor":
            if c != "operator":
                raise ToolError("not_allowed", "the operator sets the playbook's anchor")
            if a.get("template"):
                return PB.set_block(g.dir, a["template"], a.get("block") or "", c)
            return PB.set_anchor(g.dir, a.get("block") or "", c)
        if act == "status":
            return PB.status(g.d, g.dir)
        if act == "take":
            return PB.take(g.dir, c, a.get("template") or "")
        if act == "brief":
            return PB.brief(g.d, g.dir, a.get("template") or "")
        return PB.next_step(g.d, g.dir, c)
    except ValueError as exc:
        raise ToolError("bad_args", str(exc))


@_job("place_template", "Lay out a template (fac_templates) as ghosts: a city-block template (Nilaus's blocks) at "
      "`block`, any other with its top-left corner at `at`, after checking the whole area is free (nothing is placed "
      "if not). Only what your force can make is laid; research-locked parts, lamps and labels are left out (listed "
      "in left_out). Returns a plan id for fac_build_plan, and the ports and power point in world coordinates.",
      {"name": {"type": "string"}, "at": POS,
       "block": {"type": "string", "description": "city block for a block template, e.g. NN83 (claim it first)"},
       "clear": {"type": "boolean", "description": "Clear trees, rocks and items in the way first (default true)"}},
      ["name"])
def _place_template(g, c, a):
    if not a.get("at") and not a.get("block"):
        raise ToolError("bad_args", "pass block (a city-block template) or at (any other template's top-left corner)")
    return lambda: TP.place_template(g.d, a["body"], a["name"], a.get("at"), a.get("clear", True) is not False,
                                     block=a.get("block"))


@_job("save_template", "Save a build that WORKS as a template, so the next one is a copy instead of a new design. "
      "Refused unless at least half the machines in the area are working and nothing is unbuilt. Give the ports in "
      "world coordinates: the tile just outside the block where a belt must arrive or leaves, and its flow direction.",
      {"name": {"type": "string", "description": "e.g. iron-smelter-8"},
       "area": {"type": "array", "items": POS, "minItems": 2, "maxItems": 2},
       "ports": {"type": "array", "items": {"type": "object", "properties": {
           "name": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"},
           "flow": {"type": "string", "enum": ["north", "east", "south", "west"]},
           "carries": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}},
           "required": ["name", "x", "y", "flow"]}},
       "power": POS, "description": {"type": "string"}, "replace": {"type": "boolean"}},
      ["name", "area", "ports", "description"])
def _save_template(g, c, a):
    return lambda: TP.save_template(g.d, a["body"], c, a["name"], a["area"], a["ports"], a["description"],
                                    a.get("power"), bool(a.get("replace")))


@_t("ghosts", "read", "Unbuilt ghosts in the world (a human or a template laid them out), grouped by area, with "
    "the bill of materials each group needs and its plan id if one exists.")
def _ghosts(g, c, a):
    return TP.ghost_groups(g.d)


@_t("adopt_ghosts", "instant", "Record the ghosts in an area (from fac_ghosts) as a plan, keeping their recipes and "
    "settings; fac_build_plan then builds it from a body's inventory.",
    {"area": {"type": "array", "items": POS, "minItems": 2, "maxItems": 2}, "name": {"type": "string"}}, ["area"])
def _adopt_ghosts(g, c, a):
    return TP.adopt_ghosts(g.d, a["area"], str(a.get("name") or "ghosts"))


@_job("capture_blueprint", "Capture an area (two corners) as a blueprint string to reuse elsewhere.",
      {"area": {"type": "array", "items": POS, "minItems": 2, "maxItems": 2}}, ["area"])
def _capture_bp(g, c, a):
    return lambda: BL.capture_blueprint(g.d, a["body"], a["area"])


@_job("place_belt", "Lay a transport belt through axis-aligned waypoints (corners included); each tile faces "
      "the next, flowing from the first waypoint to the last. Checks the whole route first: trees, rocks and items on "
      "the ground in the way are cleared (clear=false to only report them); buildings, ghosts or water in the way are "
      "named and nothing is placed. A tile that already holds a belt facing another way (another line) is refused "
      "too, unless turn_existing=true. Then fac_trace_belt to check items get through.",
      {"waypoints": {"type": "array", "items": POS, "minItems": 2},
       "entity": {"type": "string", "description": "transport-belt (default)"},
       "clear": {"type": "boolean", "description": "clear trees/rocks/items on the route first (default true)"},
       "turn_existing": {"type": "boolean", "description": "re-point existing belts on the route that face another way (default false)"}},
      ["waypoints"])
def _belt(g, c, a):
    return lambda: _with_ports(g, BL.place_belt(g.d, a["body"], a["waypoints"], a.get("entity") or "transport-belt",
                                                a.get("clear") is not False, a.get("turn_existing") is True),
                               a["waypoints"][-1])


def _with_ports(g, res, end: dict):
    """A belt job ending at (or near) a playbook block's input port: that port's check, so a wrong item or a
    missing entrance shows now, not when the block fails to run (sa-2 s3: coal port fed copper ore)."""
    try:
        near = PB.ports_near(g.d, g.dir, end)
    except Exception:
        return res
    if near and isinstance(res, dict):
        res = {**res, "ports_here": [{k: r[k] for k in ("template", "port", "state", "fix", "foreign", "where")
                                      if k in r} for r in near]}
    return res


@_job("place_pipe", "Lay a pipe run through axis-aligned waypoints, source first (an offshore pump's output tile, a "
      "tank's connection): plain pipe at the ends and corners, the straight stretches as underground pipe pairs "
      "(pipe-to-ground, up to 10 tiles apart), so bodies and belts cross over it instead of walking around a wall of "
      "pipe. Checks the run is one fluid system. into_underground=true: the last waypoint is a template's water port "
      "(a pipe-to-ground whose underground side faces the run): the run ends with an entrance within 10 tiles of it.",
      {"waypoints": {"type": "array", "items": POS, "minItems": 2},
       "into_underground": {"type": "boolean"}}, ["waypoints"])
def _place_pipe(g, c, a):
    return lambda: BL.place_pipe(g.d, a["body"], a["waypoints"], a.get("into_underground") is True)


@_job("set_inserter_filter", "Set which items an inserter moves, like a player in its window: items (up to 5) with "
      "mode whitelist (only these) or blacklist (never these); items=[] clears the filter. The body walks within reach. "
      "Use it where an inserter takes from a mixed belt or chest, so it can't grab something it can't drop and jam.",
      {"position": POS, "items": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
       "mode": {"type": "string", "description": "whitelist (default) or blacklist"}}, ["position", "items"])
def _inserter_filter(g, c, a):
    return lambda: BL.set_inserter_filter(g.d, a["body"], a["position"], a["items"], a.get("mode") or "whitelist")


@_job("set_splitter", "Set a splitter like a player in its window. Left/right are as seen looking the way it faces "
      "(the result names which compass half each is). input_priority: take from that input first. output_priority: "
      "send out that side first, the other only when it backs up (main line + overflow). filter: that item leaves by "
      "the output_priority side, everything else by the other (needs output_priority left/right; \"\" clears). "
      "Omitted settings stay. The result shows what feeds each half and where each goes.",
      {"position": POS,
       "input_priority": {"type": "string", "enum": ["left", "right", "none"]},
       "output_priority": {"type": "string", "enum": ["left", "right", "none"]},
       "filter": {"type": "string", "description": "item name, or \"\" to clear"}}, ["position"])
def _set_splitter(g, c, a):
    return lambda: BL.set_splitter(g.d, a["body"], a["position"], a.get("input_priority"),
                                   a.get("output_priority"), a.get("filter"))


@_job("place_underground", "An underground belt pair that carries a belt under whatever is between entrance and exit "
      "(same row or column; yellow: up to 5 tiles apart). Flows entrance -> exit; checks the pair connected. Lay "
      "fac_place_belt up to the entrance and on from the exit. (fac_place can't make the exit end.) An end on a belt "
      "of this line (facing the same way) replaces it, as in the game; any other building there is named and refused. "
      "An end already there facing the pair's way is kept (a playbook block's port is an exit already in place: "
      "give it as exit and only the entrance is placed).",
      {"entrance": POS, "exit": POS, "entity": {"type": "string", "description": "underground-belt (default)"}},
      ["entrance", "exit"])
def _underground(g, c, a):
    return lambda: _with_ports(g, BL.place_underground(g.d, a["body"], a["entrance"], a["exit"],
                                                       a.get("entity") or "underground-belt"), a["exit"])


@_job("scoop", "Walk next to a belt and take items off it (belts within 1.5 tiles), like the pickup key. Optional item "
      "filter and maximum. For grabbing a few items; for steady flow put an inserter and chest at the belt's end.",
      {"position": POS, "item": {"type": "string"}, "max_count": {"type": "integer"}}, ["position"])
def _scoop(g, c, a):
    def run():
        B._near(g.d, a["body"], a["position"])
        A.walk(g.d, a["body"], a["position"], timeout_s=30)
        return A._ok(g.d.call(a["body"], "pickup_from_belts", 1.5, a.get("item"), a.get("max_count")), "pickup_from_belts")
    return run


_TOOLS[-1].min_mod = (1, 0, 0)


@_job("place_pole_line", "Lay electric poles from start to end, each within wire reach of the last. Which pole: "
      "big-electric-pole for long runs between areas (30 reach, but it powers only a 4x4 square around itself: "
      "machines and drills next to a big pole line get no power); medium-electric-pole (default, 9 reach, powers a "
      "7x7 square) for everything else: drill fields, a block's power point, short links; small-electric-pole only "
      "when out of medium. A drill field needs medium poles among the drills, however the power got there.",
      {"start": POS, "end": POS, "pole": {"type": "string", "enum": list(BL.POLE_REACH)}}, ["start", "end"])
def _poles(g, c, a):
    return lambda: BL.place_pole_line(g.d, a["body"], a["start"], a["end"], a.get("pole") or "medium-electric-pole")
