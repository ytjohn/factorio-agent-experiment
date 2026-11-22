# Web viewer

Status: **built, first version**: recorder (`scripts/recorder.py`, in the gateway), server
(`scripts/viewer.py`), page (`viewer/index.html`).

Run: `.venv/bin/python scripts/viewer.py` (add `--host 0.0.0.0` for the LAN), then open
`http://127.0.0.1:27200/#t=<FAC_VIEWER_TOKEN>` once (the token is in
`~/.config/factorio-agents/web.env`, created on first start); the page remembers it.
Keys: `space` pause, `b` background mode, `f` hide the feed. Drag to pan, wheel to zoom, click a
body in the top-left list to follow it. Hover a building for what it is, its status, recipe and
inserter filters (as recorded at that moment); click it for what it contains **now** (a live read
through the gateway, marked as such). Click a body to follow it.

A page for watching the agents without the game client: a drawn map with the bodies moving on
it, a feed of everything that happens (game chat, agent messages, jobs, reviews), and a box to
chat into the game. For the operator, on this machine or the LAN; one token.

## The idea: everything is a replay

The gateway records the world into a replay log. The page never asks the game anything; it
plays the log. "Live" is the log played **~45 s behind** the present (configurable). Because
of that:

- bodies move smoothly: the page already holds the next samples and interpolates between them;
- the recorder can poll slowly (bodies twice a second, buildings every 10 s) and nobody notices;
- live and history are the same code: pause, drag back, play at 4× or 16×;
- the viewer adds no load to the game no matter how many tabs are open.

```
factorio ──RCON── gateway ──► state/<world>/replay/<start>.jsonl ──► viewer.py ──ws──► page
                     ▲                                                   │
                     └────────────── chat in (as login "web") ◄──────────┘
```

## Recorder (in the gateway)

One JSON line per record: `{"t": unix, "tick": game tick, "k": kind, …}`. One file per gateway
start, `state/<world>/replay/<YYYYmmddTHHMMSS>.jsonl`. The gateway owns RCON already, so the
recorder shares its connection; nothing else talks to the game.

| `k` | when | content |
|---|---|---|
| `header` | first line | world id, seed, bodies, recorder version, cadences |
| `terrain` | start, then every 10 min | bounding box of the charted area; ground colour per 4×4 cell (tile names + index grid); resource tiles `[name, x, y, amount]`; water tiles as runs per row; tree count per 4×4 cell; rock positions |
| `ents` | start, then every 5 min (keyframe) | every player building: `[id, name, x, y, dir, status, details]` (details: recipe `r`, inserter filters `f` and mode `m`, or null) |
| `ent+` / `ent-` / `ent~` | every 10 s, if anything changed | added buildings; removed ids; `[id, status, dir, details]` changes |
| `bodies` | every 0.5 s (when someone moved; at least every 5 s) | `[[agent_id, x, y, label], …]` |
| `body` | when it changes | one body's lease holder and running job (id, tool, target position) |
| `ev` | every gateway event | the event as controllers get it (`job`, `message`, `chat`, `lease`, `research`, `mission`, `checkpoint`, `report`, `review`, …), with `to` |
| `call` | every tool call | controller, tool, args, ok, result or error (shortened) |

Ids are unit numbers (or name@x,y for the few entities without one). Seeking to time T: load the
last `terrain` and `ents` before T and apply `ent±~` up to T; bodies are the nearest `bodies` lines.

Cost (sa-1, 285 buildings, 3 bodies): body poll 6 ms, building scan 70 ms / 16 KB, terrain
~30 ms. Recording is about 1–2 MB an hour before compression.

## Viewer server (`scripts/viewer.py`)

- Serves the page and a WebSocket. Reads replay files directly; tails the newest one for live.
- On connect the page gets a session index (files, start and end times); it asks for a start
  time and a speed, and the server streams records from the nearest keyframe on.
- Chat in: the server connects to the gateway as the login `web` and calls a `web_chat` tool
  (only that login may). The gateway treats it like game chat from a human: it prints
  `[web] <name>: text` in game and wakes the agents the same way (`@lead-a` mentions work).
- Auth: one token in `~/.config/factorio-agents/web.env` (`FAC_VIEWER_TOKEN`), checked on the
  WebSocket hello; the page asks for it once and keeps it in localStorage. Binds 127.0.0.1 by
  default, `--host 0.0.0.0` for the LAN. More tokens (friends) later, if wanted.

## The page

One HTML file with inline JS and canvas; no build step.

- **Map** (the background, full window): ground colours, ore patches tinted with amount as
  opacity, water, tree density, buildings as simple shapes by type (drill, furnace, assembler,
  inserter, chest, belt with direction arrows, pole, lab, boiler/engine), pulsing red when stuck
  (no fuel, output full, no power, no ingredients). Bodies as coloured dots with their label, a
  short trail, and a faint line to the current job's target. Pan and zoom; follows the action
  (or one body) until you grab it.
- **Feed** (right side, collapsible; corner overlay in background mode): game chat, agent
  messages, job results in short form ("body-2 placed 4 stone-furnace"), lease trades, reviews,
  research, missions. Filters: chat only / social / everything.
- **Chat box** under the feed.
- **Time bar**: "live (−45 s)" at the right; drag back to replay; 1× / 4× / 16×.
- **Background mode**: map only, feed fading in at a corner.

## Order of work

1. Recorder. Done.
2. Viewer server, feed, chat box. Done. (A gateway started before `web_chat` existed gets the
   chat as a `message` to all instead.)
3. Map: terrain, buildings, moving bodies. Done, first version.
4. Time bar and replay of older sessions. Done, first version (seek, 1×/4×/16×, back to live).

Later: a panel per body (inventory, current job), mission board, cost per controller; the
agents' own model turns from their session files.
