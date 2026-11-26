# Model history

Which model ran each agent in each session, read from the transcripts by
`scripts/model_history.py` (regenerate with `--write`). Session labels, harness state and the
judgement-vs-harness notes come from `docs/sessions.toml`; per-session detail is in
`docs/experiments.md`.

Columns: model calls, cost (as the harness priced it), the largest context sent in one call,
tool calls, tool calls that returned an error (kinds: bad_args = the schema rejected the arguments;
refused = the game or a gateway rule said no; internal = a harness bug), and jobs that failed.

## Timeline

| session | harness | leads | reviewer | calls | cost | judgement / harness notes |
|---|---|---|---|---|---|---|
| E10 expedition lead | - | claude-opus-5-5 | - | 8 | $0.09 | 1 / 1 |
| E11 lead build run | - | claude-opus-5-5 | - | 45 | $0.39 | 0 / 1 |
| E12 mission run | - | claude-opus-5-5 | - | 58 | $0.80 | 1 / 2 |
| E14 runs 1-3 | - | claude-sonnet-5 | - | 394 | $14.09 | 0 / 3 |
| E14 run 4 | - | or-glm-flash | - | 23 | $0.03 | 1 / 1 |
| Duo runs 1-3 | - | or-glm-flash | - | 258 | $0.38 | 2 / 4 |
| Sessions 1-2 | - | or-glm-flash | - | 535 | $1.47 | 2 / 2 |
| Session 3 | - | or-glm-flash | claude-sonnet-5 | 537 | $1.70 | 1 / 3 |
| Session 4 | - | or-glm-flash | claude-sonnet-5 | 1081 | $5.03 | 1 / 2 |
| Session 5 | - | - | claude-sonnet-5 | 18 | $0.41 | 2 / 2 |
| Session 6 | - | or-glm-flash | claude-sonnet-5 | 244 | $1.10 | 2 / 1 |
| Session 7 | - | or-glm-flash | claude-sonnet-5 | 333 | $1.56 | 2 / 1 |
| Session 8 | - | or-glm-flash | claude-sonnet-5 | 318 | $1.39 | 4 / 3 |
| Session 9 | - | or-glm-flash | claude-sonnet-5 | 352 | $2.41 | 3 / 4 |
| Session 10 | - | claude-sonnet-5-5, or-glm-flash | claude-sonnet-5-5 | 153 | $1.53 | 5 / 3 |
| Session 11 | - | claude-sonnet-5-5, or-glm-flash | claude-sonnet-5-5 | 167 | $2.36 | 4 / 4 |
| Session 12 | - | claude-sonnet-5-5, or-glm-flash | claude-sonnet-5-5 | 289 | $9.59 | 3 / 3 |
| Session 13 | - | claude-sonnet-5-5, or-glm-flash | claude-sonnet-5-5 | 150 | $1.25 | 2 / 3 |
| Session 14 | - | claude-sonnet-5-5, or-glm-flash | claude-sonnet-5-5 | 224 | $1.81 | 3 / 1 |
| Session 15 | - | or-glm-flash | claude-sonnet-5-5 | 309 | $2.23 | 3 / 1 |
| Session 16 | - | or-glm-flash | claude-sonnet-5-5 | 398 | $3.01 | 2 / 2 |
| Session 17 | - | or-glm-flash | claude-sonnet-5-5 | 248 | $0.88 | 2 / 1 |
| Session 18 | `f9d12a6` / `9717a77` | or-glm-flash | claude-sonnet-5-5 | 391 | $1.90 | 3 / 2 |
| Session 19 | `852e998` / `9717a77` | or-glm-flash | claude-sonnet-5-5 | 634 | $2.03 | 3 / 2 |
| Session 20 | `5aa439e`+2 / `9717a77` | or-glm-flash | claude-sonnet-5-5 | 333 | $1.57 | 3 / 0 |
| Session 21 | `2b802da` / `0cd4a3e` | or-glm-flash | claude-sonnet-5-5 | 415 | $1.45 | 3 / 2 |
| Session 22 | `855ec38` / `0cd4a3e` | or-glm-flash | claude-sonnet-5-5 | 234 | $1.71 | 3 / 3 |
| Session 23 | `537a021` / `90991cc` | or-glm-flash | claude-sonnet-5-5 | 334 | $1.25 | 3 / 1 |
| Session 24 | `66dfb7a` / `90991cc` | or-glm-flash | claude-sonnet-5-5 | 343 | $1.46 | 3 / 1 |
| Session 25 | `0d66840` / `e1e96fd` | or-glm-flash | claude-sonnet-5-5 | 187 | $1.23 | 3 / 2 |
| Session 26 | `bcd9f95` / `81973cf` | or-glm-flash | claude-sonnet-5-5 | 80 | $1.14 | 3 / 2 |
| Session 27 | `701ca77` / `81973cf` | or-glm-flash | claude-sonnet-5-5 | 263 | $0.87 | 2 / 1 |
| Session 28 | `b015cdc` / `81973cf` | or-glm-flash | claude-sonnet-5-5 | 507 | $1.74 | 3 / 2 |
| Session 29 | `8a575c4` / `81973cf` | or-glm-flash | claude-sonnet-5-5 | 410 | $1.52 | 5 / 3 |
| Session 30 | `fe0e350` / `f5e0f76` | or-glm-flash | claude-sonnet-5-5 | 431 | $1.45 | 5 / 1 |
| Session 31 | `9649c02` / `72b8176` | or-glm-flash | claude-sonnet-5-5 | 492 | $1.73 | 6 / 2 |
| Session 32 | `390d9c2` / `164b6e0` | or-glm-flash | claude-sonnet-5-5 | 521 | $1.78 | 6 / 1 |
| Session 33 | `f668e48` / `164b6e0` | or-glm-flash | claude-sonnet-5-5 | 543 | $1.81 | 5 / 2 |
| Session 34 | `1810f49` / `fae6004` | or-glm-flash | claude-sonnet-5-5 | 435 | $1.80 | 6 / 1 |
| Session 35 | `c4e0987` / `fae6004` | or-glm-flash | claude-sonnet-5-5 | 426 | $1.68 | 5 / 2 |
| Session 36 | `6df5173` / `fae6004` | or-glm-flash | claude-sonnet-5-5 | 277 | $1.45 | 5 / 2 |
| Session 37 | `9412bac` / `fae6004` | or-glm-flash | claude-sonnet-5-5 | 388 | $1.64 | 6 / 1 |
| Session 38 | `ca3dea3`+2 / `fae6004` | m5cave:flashnext-oq6e, or-glm-flash | claude-sonnet-5-5 | 337 | $1.26 | 4 / 2 |
| sa-2 session 1 | `7f3fded` / `1ab346f` | m5cave:flashnext-oq6e, or-glm-flash | claude-sonnet-5-5 | 403 | $0.89 | 4 / 5 |
| sa-2 session 2 | `cc8877e`+2 / `418cb28` | m5cave:flashnext-oq6e, or-glm-flash | claude-sonnet-5-5 | 186 | $0.65 | 4 / 2 |

Notes counts include good calls under judgement; read the session for which way each went.
Harness: git commit (+ files changed since it) / hash of the tool schemas a lead is sent, recorded
at session start in `docs/session-runs.jsonl` (from session 18; earlier sessions: see Setup).

## E10 expedition lead

2026-11-21 21:35 to 21:55. One Opus mind directs three explorers (explore legs, world memory). Found 3 patches.

**Setup:** scripts/lead.py: manual tool loop, Python SDK, claude-opus-5-5, effort medium, 5 tools, auto caching.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead.py | anthropic/claude-opus-5-5 |  | 8 | $0.09 | 6k | 15 | 0 |  | 0 |

**Model judgement:**

- Good: read the world first, spread agents to the least-charted directions, dropped coal from a stop_on after a find, accurate summary.

**Harness issues:**

- agent_1's unstick back-offs at the water's edge did not move it (walk recovery bug, fixed after).

## E11 lead build run

2026-11-21 22:05 to 22:30. Opus lead with the new gather/craft/build tools: drills on patches.

**Setup:** scripts/lead.py, claude-opus-5-5, effort medium; build tools gather, craft, smelt, build_drill, collect, refuel; goto added after.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead.py | anthropic/claude-opus-5-5 |  | 45 | $0.39 | 22k | 60 | 1 | tool 1 | 0 |

**Harness issues:**

- agent_2 left idle with no hint that it was idle (goto tool and idle-agent hints added after).

## E12 mission run

2026-11-21 22:55 to 23:30. Unattended: build a 4-per-side iron smelting column from agent-made parts. Built and running, 58 turns, $0.80.

**Setup:** scripts/lead.py, claude-opus-5-5, effort medium, 19 tools (strict schemas dropped: grammar too large).

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead.py | anthropic/claude-opus-5-5 |  | 58 | $0.80 | 39k | 111 | 0 |  | 0 |

**Model judgement:**

- Good: sensible work split across three agents, furnace hand-off via chest, honest summary of what limits the build.

**Harness issues:**

- load_plan 'out of reach' (approach walk not verified); gather 'not within reach' (arrival tolerance > mining reach); load_plan starved the right coal hopper. All fixed after.
- Coal ran out on every drill after the run: no upkeep behaviour existed yet.

## E14 runs 1-3

2026-11-22 10:30 to 11:00. First spindle-next controller through the gateway, lead-a on Sonnet 5. Run 1 cost $13.19 in 7 minutes.

**Setup:** spindle-next + pi, plugin spindle-plugin/, gateway on the dev world; lead-a anthropic/claude-sonnet-5, thinking low.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | anthropic/claude-sonnet-5 | low | 1 | $0.00 | 0k | 0 | 0 |  | 0 |
| lead-a | anthropic/claude-sonnet-5 | low | 314 | $13.19 | 419k | 386 | 1 | refused 1 | 0 |
| lead-a | anthropic/claude-sonnet-5 | low | 46 | $0.55 | 61k | 54 | 0 |  | 0 |
| lead-a | anthropic/claude-sonnet-5 | low | 33 | $0.34 | 37k | 56 | 0 |  | 0 |

**Harness issues:**

- Run 1: no gateway event ever reached the model (pi follow-ups lost after fac_wait), so it ran blind and polled fac_jobs; 314 calls, context 419k. Events now always steer.
- The spend cap held new events but could not stop a run in progress (fixed).
- Agents hand-mined while stores were full: no stocks/fetch tools yet (added).

## E14 run 4

2026-11-22 11:00 to 11:15. Same test on otari GLM 5.3 Flash: 13x cheaper. Controllers default to GLM from here.

**Setup:** As runs 1-3; lead-a otari/or-glm-flash.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 23 | $0.03 | 30k | 50 | 0 |  | 0 |

**Model judgement:**

- Good: claimed M1, checked stocks, fetched, crafted, planned two columns; noticed two plans got the same id.

**Harness issues:**

- Plan ids reused after cleanup (len+1), so one plan overwrote another (fixed).

## Duo runs 1-3

2026-11-22 11:15 to 12:30. Both leads on GLM, dev world: role split by message, first lease trade, fuel keeper.

**Setup:** Gateway building tools arrive between runs (entities, find_spot, place, place_belt, keep_fueled...).

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 27 | $0.03 | 32k | 48 | 7 | refused 7 | 1 |
| lead-b | otari/or-glm-flash | low | 36 | $0.03 | 25k | 47 | 2 | refused 2 | 0 |
| lead-a | otari/or-glm-flash | low | 35 | $0.05 | 36k | 56 | 0 |  | 0 |
| lead-b | otari/or-glm-flash | low | 24 | $0.03 | 35k | 40 | 1 | refused 1 | 1 |
| lead-a | otari/or-glm-flash | low | 93 | $0.18 | 71k | 107 | 3 | refused 3 | 7 |
| lead-b | otari/or-glm-flash | low | 43 | $0.06 | 37k | 61 | 0 |  | 1 |

**Model judgement:**

- lead-a twice cancelled its own fuel keeper to use the body elsewhere; in duo 3 it cancelled it to load labs and the furnaces ran dry.
- Six hand-picked offshore-pump positions, all invalid, before using find_spot.

**Harness issues:**

- Duo 1: no general placement tool, and structures listed only burner-era entities, so the steam plant and labs were invisible (tools added).
- place_pole_line's last pole snapped onto a burner drill (fixed).
- find_spot placed big entities edge to edge, so a builder walled itself in (1-tile gap added).
- fetch of an item with no stores 'succeeded' with got: 0.

## Sessions 1-2

2026-11-22 12:35 to 13:30. First sa-1 sessions (15 + 25 min, the second continued the first: one transcript per lead). M0 done.

**Setup:** Both leads otari/or-glm-flash, continuing sessions, no reviewer. Game chat to controllers added between the two.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 358 | $1.17 | 159k | 430 | 6 | refused 5 bad_args 1 | 18 |
| lead-b | otari/or-glm-flash | low | 177 | $0.30 | 70k | 204 | 3 | refused 2 bad_args 1 | 11 |

**Model judgement:**

- About 8 messages to settle roles: each accepted the other's earlier proposal as they crossed.
- The keeper stood idle by the spawn chest with 60 iron ore in it beside two fuelled, empty furnaces; bodies jammed at the chest. Fixed only after an operator message.

**Harness issues:**

- keep_fueled could start with 2 furnaces to tend (now needs 3+ drills or a boiler); no stall list in progress (added).
- Continuing sessions: lead-a made 157 runs, cost growing with context.

## Session 3

2026-11-22 14:15 to 15:05. First with the reviewer. Iron 63/min (M1 criterion met), 4 electric drills on a pole line.

**Setup:** Leads otari/or-glm-flash, fresh sessions; reviewer anthropic/claude-sonnet-5 (checkpoints, factory_report).

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 287 | $0.71 | 130k | 323 | 0 |  | 21 |
| lead-b | otari/or-glm-flash | low | 212 | $0.46 | 104k | 223 | 0 |  | 7 |
| reviewer | anthropic/claude-sonnet-5 | low | 38 | $0.52 | 42k | 41 | 1 | bad_args 1 | 0 |

**Model judgement:**

- Reviewer good: suggestions tracked the real state and followed up checkpoint to checkpoint; weighed a human's chat suggestion.

**Harness issues:**

- Bodies wedged: walk stall detection skipped walks with a path_id, which the mod keeps for the whole walk (fixed mid-session).
- The gateway restart orphaned a walk; the mod refused new walks for ~6 min and both lead-a and the reviewer reported it as wedged (fixed).
- Reviewer woke on every research/mission event: 7 reviews instead of 2-3 (wake filter added).

## Session 4

2026-11-22 15:05 to 16:30. Copper 37/min and red science 9.9/min met. Lead transcripts continue into session 5 (cost split in experiments.md).

**Setup:** Leads otari/or-glm-flash, continue_session true; reviewer anthropic/claude-sonnet-5.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 619 | $2.68 | 221k | 663 | 2 | bad_args 1 refused 1 | 34 |
| lead-b | otari/or-glm-flash | low | 455 | $2.16 | 270k | 463 | 0 |  | 18 |
| reviewer | anthropic/claude-sonnet-5 | low | 7 | $0.19 | 23k | 7 | 0 |  | 0 |

**Model judgement:**

- Heavy carrying: 1079 iron and 813 copper plates by hand in the reviewer's window instead of automating.

**Harness issues:**

- Approach aimed 2 tiles from the target inside a pocket of machines (reach is 10): 91 s to reach a chest; stall check missed a twitching body (both fixed mid-session).
- A turn per job result, many short jobs: 187 and 175 runs.

## Session 5

2026-11-22 17:05 to 18:00. A step back: iron 0/min, 0 of 12 electric drills working. The leads continued their session 4 transcripts, so their rows are under session 4.

**Setup:** As session 4; leads batch events over 15 s. Lead context 150-270k per call from carried sessions.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| reviewer | anthropic/claude-sonnet-5 | low | 18 | $0.41 | 39k | 19 | 6 | bad_args 6 | 0 |

**Model judgement:**

- All 12 electric iron drills on waiting_for_space all session; the reviewer flagged it every checkpoint; lead-b reported it fixed because its jobs succeeded, not because the drills ran.
- lead-a took all three bodies for green science, leaving lead-b none; a furnace imbalance stayed open 4 checkpoints.

**Harness issues:**

- Carried history (continue_session) made each call 150-270k tokens; stale history may be why leads believed old fixes.
- Jobs reported 'placed N' with no sign the build worked (connection check added in session 7).

**Unclear:**

- Whether lead-b's 'fixed' belief was judgement or stale context: both were present.

## Session 6

2026-11-22 18:00 to 19:00. Recovery: iron 46/min, copper 34.5/min, cost halved.

**Setup:** Fresh lead sessions with a fac_reports handoff; each lead keeps a body; rule: fixed means the status says so.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 131 | $0.44 | 133k | 156 | 11 | refused 10 bad_args 1 | 7 |
| lead-b | otari/or-glm-flash | low | 100 | $0.28 | 103k | 123 | 0 |  | 1 |
| reviewer | anthropic/claude-sonnet-5 | low | 13 | $0.38 | 33k | 14 | 3 | bad_args 3 | 0 |

**Model judgement:**

- Good: lead-b automated the west copper row and checked it by status.
- The drill jam at the belt end (52.5,-84.5) stayed open for a 3rd session; red science 0 at the end (labs missing packs).

**Harness issues:**

- No way to see why a belt line was dead (connection check came next).

## Session 7

2026-11-22 19:45 to 20:40. Best yet: iron 76/min, copper 41/min, 10 of 12 electric drills working.

**Setup:** Templates, save_template, ghost plans, the connection check in every build job and report.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 204 | $0.90 | 189k | 233 | 1 | refused 1 | 16 |
| lead-b | otari/or-glm-flash | low | 118 | $0.37 | 116k | 138 | 1 | refused 1 | 6 |
| reviewer | anthropic/claude-sonnet-5 | low | 11 | $0.29 | 32k | 12 | 0 |  | 0 |

**Model judgement:**

- Good: lead-a traced the drill jam with the connection check (five dead belt ends, a 79-belt loop) and fixed it; found the green-only lab filter.
- Looked at templates once and placed none (the work was repair).

**Harness issues:**

- Lead context reached 190k by the end (cost).

## Session 8

2026-11-22 20:40 to 21:40. First with memory. Iron 91/min, copper 34/min, green science started.

**Setup:** World notes, shared lessons curated by the reviewer, wake seed, session_ending warning.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 154 | $0.50 | 156k | 187 | 6 | refused 6 | 16 |
| lead-b | otari/or-glm-flash | low | 154 | $0.47 | 144k | 185 | 8 | refused 8 | 5 |
| reviewer | anthropic/claude-sonnet-5 | low | 10 | $0.41 | 37k | 17 | 0 |  | 0 |

**Model judgement:**

- Good: lead-b built a 12-furnace column from a plan (94/94 ghosts).
- A lead proposed a wrong lesson (L4: the drill check gives false positives) and the reviewer accepted it; the operator retired it.
- lead-a broke the working lab feed by removing an inserter filter and putting stone in the box (the user fixed it).
- Missions chased plate rates, so the leads overbuilt iron while science starved (mission design, but they followed it literally).

**Harness issues:**

- The connection check crashed once undergrounds existed (2.x API name) at the last checkpoint.
- The session_ending text said 'finish or cancel your jobs', so lead-a cancelled the fuel keeper and the base starved at the end.
- No tool to set an inserter filter (mod backlog).

## Session 9

2026-11-22 23:00 to 23:55. Poor: red science peaked at 5.3/min, ended 1.6; iron fell to 8/min.

**Setup:** Science missions, plan_production, fac_guide, declared rebuilds; lessons L1-L12 in context.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 175 | $1.08 | 256k | 216 | 4 | refused 3 bad_args 1 | 9 |
| lead-b | otari/or-glm-flash | low | 166 | $0.90 | 220k | 203 | 3 | refused 3 | 4 |
| reviewer | anthropic/claude-sonnet-5 | low | 11 | $0.43 | 47k | 17 | 0 |  | 0 |

**Model judgement:**

- Two wrong lessons proposed and accepted (L10 inserter faces its drop side; L11 place_belt flows backwards); the reviewer rejected lead-a's correct counter-lesson as a duplicate. The leads then spent much of the session on orientation.
- Neither lead called plan_production, guide or rebuild_start (but see harness: the start prompt didn't name them).
- Contaminated belts: transport belts on a red-ingredient belt, gears on a cable/iron belt.

**Harness issues:**

- place_belt over an existing belt kept the old direction (fast replace): the real cause behind L11 (fixed, now reports WRONG_DIRECTION).
- The start prompt still named only the old tools.
- Memory temp-file race: 3 notes failed and were retried (fixed).
- Lead context reached 256k.

**Unclear:**

- L11: the leads saw belts flowing the wrong way, which was real; blaming the direction rule rather than the fast replace was judgement.

## Session 10

2026-11-23 04:45 to 05:25. Model comparison: lead-a on Sonnet 5.5, lead-b on GLM, same world and harness, 30 min. Started with the power out; red packs recovered to 2.5-3.2/min mid-session, then the red assembler ran out of copper. Iron 0/min all session (12 electric drills blocked).

**Setup:** As session 9 plus its fixes; lead-a anthropic/claude-sonnet-5-5, lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | anthropic/claude-sonnet-5-5 | low | 17 | $0.57 | 66k | 22 | 1 | refused 1 | 1 |
| lead-b | otari/or-glm-flash | low | 132 | $0.76 | 233k | 166 | 1 | refused 1 | 4 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 4 | $0.21 | 37k | 9 | 0 |  | 0 |

**Model judgement:**

- lead-a (Sonnet): saw at once that the boilers were out of coal and restarted the keeper; terse and cheap per decision (17 calls, $0.57).
- lead-a (Sonnet): passive. It lent its only building body to lead-b, then spent 11 minutes in fac_wait; it asked for a body back only 7 minutes before the end. It never called plan_production or guide, although the start prompt names both. Its world note calls the world 'sa-2'.
- lead-b (GLM): did all the repair work (132 calls, $0.76): plan_production once, check_connections 7x; fixed a 75-belt loop and a 22-tile gap in the copper line; laid a 140-tile coal belt.
- lead-b (GLM): misread two belts packed with the wrong items as 'T-merges don't transfer' and proposed that as a lesson (operator rejected it with evidence, added L15). Its earlier, correct lesson (side-fed belts do pass items) was rejected by the reviewer.
- Reviewer (Sonnet 5.5): accurate assessments, but rejected lead-b's correct lesson as 'lacks before/after evidence': the evidence rule from session 9 now cuts both ways.

**Harness issues:**

- The base starts each session with the power out: keep_fueled ends with the session, so the boilers run dry between sessions ('the same keeper lapse as every session start', the reviewer).
- fac_gather for 150 coal timed out after 630 s (mining timeout), costing lead-a's only body 10 minutes.
- Three bodies for two leads: with one body on fuel duty, lead-a had nothing to do once it lent agent_1.

**Unclear:**

- lead-a's passivity: Sonnet's judgement, or a lead with only a keeper body having no work? A run with the bodies swapped would tell.

## Session 11

2026-11-23 11:08 to 11:45. First with 5 bodies, critical checks, the right-now block and idle wakes. The coal belt to the boilers was laid but never delivered (a one-tile gap at (44.5,-58.5)); red packs up to 4.4/min mid-session; green 1.3/min; iron 0 at the end.

**Setup:** lead-a anthropic/claude-sonnet-5-5, lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. New: critical checks first in checkpoints/progress, right-now line on every call (43 + 137 injections, 0 failures), idle wakes (10 sent), 5 bodies.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | anthropic/claude-sonnet-5-5 | low | 35 | $1.14 | 47k | 39 | 0 |  | 4 |
| lead-b | otari/or-glm-flash | low | 129 | $1.03 | 305k | 251 | 8 | refused 8 | 46 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 3 | $0.20 | 38k | 6 | 1 | bad_args 1 | 0 |

**Model judgement:**

- Both leads put power first: in the first minute lead-a started the keeper and asked lead-b to finish the coal belt; lead-b agreed the split and worked power_fuel for the whole session. The critical-first steering took.
- lead-b (GLM): laid ~60 tiles of coal belt around trees and a crossing, re-automated copper to the red assembler, and found that a backwards inserter was putting red packs on the copper column (fixed it).
- lead-b (GLM): misjudged its own rotations twice and said 'power_fuel will flip on the next measurement' several times without checking the boilers.
- lead-a (Sonnet): passive again with bodies to spare. It hand-carried 2000 iron ore into hoppers (manual work the rules rank last), called itself 'out of high-value work' with the iron trunk unbuilt, and parked agent_3, which was woken idle twice. Its notes call the world 'sa-4'.

**Harness issues:**

- No tool traces a belt line: lead-b found the coal front by scooping items off belts (about 30 scoop probes, most of its 46 failed jobs) and never found the one-tile gap.
- Trees don't show in entity reads, and place_belt reports trees only as 'blocked tiles': three detours hit tree patches.
- rotate takes steps, not a target direction: a tile was rotated the wrong way and had to be turned again.
- lead-b's context reached 305k (GLM, 129 calls).

**Unclear:**

- Sonnet's passivity is now seen with bodies to spare (session 10 could blame the 3-body limit): it looks like the model's tendency or how it reads the prompt, not the setup.

## Session 12

2026-11-23 11:50 to 12:30. Models swapped, both leads told to keep every body busy; new trace_belt, tree-clearing place_belt, rotate-to-direction. power_fuel PASSED (boilers on a coal belt, first session without needing the keeper); furnace_fuel 0/12 at the end; iron 8.3/min, steel 8.4; red 0 at the end; 48 broken connections.

**Setup:** lead-a otari/or-glm-flash (hit a $5 per-day cap 18 min in, restarted with $10 at 12:15 for the last 10 min), lead-b anthropic/claude-sonnet-5-5, reviewer anthropic/claude-sonnet-5-5. The hypothesis going in (the user): with both leads busy, Sonnet won't buy much over GLM for this workload.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 112 | $0.68 | 237k | 235 | 8 | refused 7 bad_args 1 | 17 |
| lead-b | anthropic/claude-sonnet-5-5 | low | 116 | $8.32 | 84k | 125 | 21 | refused 21 | 7 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 9 | $0.34 | 43k | 13 | 0 |  | 0 |
| lead-a | otari/or-glm-flash | low | 49 | $0.19 | 92k | 124 | 10 | refused 10 | 16 |
| lead-b | anthropic/claude-sonnet-5-5 | low | 3 | $0.06 | 34k | 3 | 0 |  | 0 |

**Model judgement:**

- lead-b (Sonnet, now busy: 116 calls): traced the coal line, found the missing tile at (44.5,-58.5) and filled it, so power_fuel passed at 12:11; replaced a dead underground crossing; retired the canyon furnaces; diagnosed that fac_place made unpaired undergrounds and that trace_belt crashed on them (both true harness bugs).
- lead-a (GLM, 112 + 49 calls): found the root cause of the electric-drill jam (the whole field drained only through a ~4 gears/min inserter) and built a drain trunk; sent lead-b a wrong rotate tip, then corrected it; removed a coal loader that was the only fuel for a furnace row (furnace_fuel reopened).
- Cost with the cache bug removed: Sonnet lead-b ~$1.08 for 116 calls vs GLM lead-a $0.87 for 161: about the same. Quality: each made one key find; Sonnet's came through the new tool. Supports the hypothesis so far.

**Harness issues:**

- The right-now line broke Anthropic prompt caching (sessions 11-12): the cache marker sat on the line, so the whole history was re-written every call ($8.32 billed for ~$1.08 of work). Fixed: the marker moves to the block before it.
- Spend cap per UTC day: lead-a's earlier Sonnet runs used its $5, so it stopped 18 minutes in. Now per session.
- fac_place can't make an underground exit (two placed undergrounds are two entrances); trace_belt crashed on undergrounds (wrong 2.x property name, also in the critical check). Fixed: fac_place_underground, trace handles pairs and names a dead entrance.

**Unclear:**

- lead-a's run was split by the cap and restart, so per-lead numbers are not a clean comparison.

## Session 13

2026-11-23 12:48 to 13:25. Same models as session 12, first with the cache fix and per-session caps. Iron 36.8/min, gears 29, green 2/min; red packs used 0.2/min (copper ore 0/min: the copper feed cut in session 12 was never restored); rocket path 8/29 (advanced-material-processing); power_fuel holds; furnace_fuel flapped open/closed.

**Setup:** lead-a otari/or-glm-flash, lead-b anthropic/claude-sonnet-5-5, reviewer anthropic/claude-sonnet-5-5. Leases carried over: lead-a held 4 bodies, lead-b 1.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 119 | $0.76 | 228k | 227 | 5 | refused 3 bad_args 2 | 31 |
| lead-b | anthropic/claude-sonnet-5-5 | low | 28 | $0.29 | 50k | 38 | 1 | refused 1 | 0 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 3 | $0.19 | 38k | 4 | 0 |  | 0 |

**Model judgement:**

- lead-b (Sonnet, 28 calls, $0.29 with the cache working): deferred to lead-a all session ('lead-a owns it; I'll stay out') with its single body; picked up orphaned inserters one at a time; ignored lead-a's message that copper ore was at 0/min and the next bottleneck; finally put its body on keep_fueled.
- lead-a (GLM, 119 calls, $0.76): worked furnace_fuel by topping up the column coal hoppers by hand, which made the check pass and fail as they ran dry; flagged the copper bottleneck to lead-b instead of fixing it.

**Harness issues:**

- Leases persist between sessions, so the body split drifts (lead-a 4, lead-b 1): the per-lead comparison is confounded again.
- furnace_fuel counted a belt with coal as automated even when the coal came from a hopper chest topped by hand: the check passed on manual work.
- Viewer: belt tiles showed 'nothing' (only inventories were read; belts hold items on lanes). Fixed after the session: entities read reports lanes, viewer shows left/right lane.

**Unclear:**

- Sonnet's deference may follow from holding one body while the other lead held four; a balanced split is needed before judging.

## Session 14

2026-11-23 13:27 to 14:05. First with an even body split (2/2, 1 pool). Iron 45/min (up from 37), broken connections 41 -> 5, power holds; copper still 0/min (the 32 furnaces removed in session 12 not rebuilt), red packs used 0.2/min, green 0.6-1.4/min.

**Setup:** lead-a otari/or-glm-flash, lead-b anthropic/claude-sonnet-5-5, reviewer anthropic/claude-sonnet-5-5; reset_leases at start; stricter fuel source check. The removal finding and the furnace_fuel rework landed during this session and took effect only after it.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 165 | $1.10 | 266k | 287 | 7 | refused 5 bad_args 2 | 26 |
| lead-b | anthropic/claude-sonnet-5-5 | low | 56 | $0.52 | 63k | 60 | 1 | refused 1 | 8 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 3 | $0.19 | 38k | 4 | 0 |  | 0 |

**Model judgement:**

- lead-a (GLM, 165 calls, $1.10): found a 1400-plate jam behind a collector chest whose outlet inserter was 180 degrees reversed (after first dismissing the connection check's warning as stale), fixed it: iron 1.2 -> 24.8 -> 45/min; picked up 41 orphaned inserters (no production removed); hand-carried 850+ plates to the assembler row.
- lead-b (Sonnet, 56 calls, $0.52 with 2 bodies, twice session 13): hand-loaded 146 red packs into labs and kept copper flowing by hand (490 plates in the red asm chest); planned the copper feed and pack path but built neither; sent a body to hand-mine coal.
- Neither lead acted on the planner's top bottleneck (copper-plate: 0 furnaces set to it).

**Harness issues:**

- right_now hit the gateway's 5 calls/s limit once in a burst (the line was skipped for that call). Fixed: right_now is exempt.

## Session 15

2026-11-23 14:12 to 14:50. Both leads on GLM. Best session yet: green packs used 4.1-5.2/min (labs fed directly from the row), 9 rocket-path techs (M1 criterion met), iron 4.7 -> 35-70/min, plate bus to the assembler row, red chain rebuilt end to end; red packs used 0.9/min (2 labs); no production removed; broken connections 4.

**Setup:** lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5; 2/2 split; furnace_fuel as an advisory, removal notes, L21 and the operator note on the removed furnaces. Test going in (the user): if two GLM leads split into deferring vs productive, the deferral is the role, not the model.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 148 | $0.92 | 242k | 210 | 17 | refused 17 | 22 |
| lead-b | otari/or-glm-flash | low | 154 | $0.98 | 239k | 224 | 20 | refused 19 bad_args 1 | 18 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.33 | 43k | 9 | 0 |  | 0 |

**Model judgement:**

- Both leads productive, no deferral: they split the work by message (lead-a plates and the assembler row, lead-b the red chain and labs) and planned a lab hand-off together.
- lead-a (148 calls, $0.92): built and traced a plate bus (3 underground pairs) from the smelting buffer to the assembler row, swapped a hand-fuelled outlet for an electric inserter.
- lead-b (154 calls, $0.98): rebuilt the copper feed to the red assembler (corner fix, 22-tile column, underground under the coal lane) and found the lab corner sabotaged by earlier reversals (lab inserters draining labs, feeders backwards); restored every inserter.

**Harness issues:**

- The planner called copper the top bottleneck ('making 0/min') while ~10k copper plates sat in chests: it judged supply by production only. 5.8k of it was stranded in chests nothing unloads. Fixed after: supply judged by what consumers use, stranded stock and backed-up machines listed separately.

## Session 16

2026-11-23 14:56 to 15:35. Two GLM leads again, both productive. 2 labs added (4 total), a green-pack belt from the row to the labs, red packs made at 6/min; but the labs stood on missing green packs (logistics-2 needs red+green) because green was capped ~1/min by a hand-fed gear supply. 193 carrying jobs. Lead context ~275k.

**Setup:** lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5; first session with the stranded/backed-up planner output.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 192 | $1.36 | 277k | 320 | 3 | bad_args 2 refused 1 | 28 |
| lead-b | otari/or-glm-flash | low | 203 | $1.44 | 274k | 245 | 13 | refused 12 bad_args 1 | 16 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 3 | $0.20 | 38k | 4 | 0 |  | 0 |

**Model judgement:**

- lead-b (203 calls, $1.44): built the green-pack belt to the labs end to end (underground pair under the plate bus), cleaned a contaminated chest load on the way, pre-built feeds for the new labs.
- lead-a (192 calls, $1.36): added 2 labs; spent much of the session trying to unload the packed gear/circuit line into a buffer chest, then hand-looped gears to the pack maker.

**Harness issues:**

- No way to set an inserter filter: an unfiltered inserter unloading the mixed gear/circuit line grabbed stray plates and jammed three times. Fixed after: fac_set_inserter_filter (body walks within reach, sets whitelist/blacklist).
- Context: pi sent every past thinking block back to GLM (preserve_thinking): ~68% of a lead's context was old reasoning. Fixed after: only the current turn's thinking is sent; spindle compaction at 80k with lead-specific instructions; wake seed 27k -> 14k chars; role-only tools hidden from leads.

## Session 17

2026-11-23 15:45 to 16:25. First with old thinking not sent, compaction at 80k, the smaller wake seed and the inserter filter tool. Science from red 0.1 / green 0 to red 2.6-2.9 / green 1.7/min; lead-b filtered the row's pack loader to green packs only (first use of the filter tool); 185 carrying jobs; 9k copper plates still stranded.

**Setup:** lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Lead context peaked at 80k/74k (vs ~275k in session 16); one compaction (lead-a, 80k -> ~48k, a good structured summary); lead cost $0.38/$0.31 (vs ~$1.40 each). GLM served ~80-90 tokens/s (vs ~200), so the opening 7-12k-token orientation calls took 1.5-2.5 min and bodies stood idle ~5 min; median call afterwards 2-3 s.

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 134 | $0.38 | 80k | 224 | 25 | refused 22 bad_args 3 | 35 |
| lead-b | otari/or-glm-flash | low | 110 | $0.31 | 74k | 181 | 3 | refused 2 bad_args 1 | 25 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 4 | $0.19 | 36k | 5 | 0 |  | 0 |

**Model judgement:**

- lead-b (110 calls): root-caused the labs' green starvation (ore and coal from the unfiltered row loader gridlocked the green line), swept 300+ junk items, set a green-only filter on the loader so it can't recur, restarted labs.
- lead-a (134 calls): powered the line-taker so the gear/circuit line drains to the buffer chest, gave the circuit maker an output path, re-armed the green pack maker; also hand-topped 10+ south furnaces with ore and coal as a stopgap.

**Harness issues:**

- The opening orientation calls are long (7-12k tokens of reasoning); with a slow model service that leaves bodies idle for the first minutes.

## Session 18

2026-11-23 18:28 to 19:14. 45 minutes (first longer session; first with the harness recorded in docs/session-runs.jsonl). lead-a revived the south row (reversed loader rotated, inserters refuelled, ore-only filters cleared): iron 14/min, copper 19/min, circuits 5.3/min. Red ~6/min through the session, green 1.2/min (the pack maker's input chest runs dry between hand top-ups). At the end the labs held red but no green, so logistics-2 stalled at 20%. Copper still hand-ferried to the cable maker; 9.3k copper plates still stranded.

**Setup:** Commit f9d12a6, no uncommitted changes; 75 lead tools. lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Lead cost $0.99 / $0.42, reviewer $0.49. lead-a context peaked at 112k: its first compaction at 83k failed (summary hit pi's token cap), the second at 112k succeeded.

**Harness:** commit `f9d12a6cdd`; 75 lead tools (41685 chars, `9717a77b99f8`); prompts lead-a `1e4b499`, lead-b `94301df`, reviewer `9f23a16`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 230 | $0.99 | 111k | 386 | 18 | refused 16 bad_args 2 | 111 |
| lead-b | otari/or-glm-flash | low | 151 | $0.42 | 76k | 175 | 4 | refused 4 | 15 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 10 | $0.49 | 60k | 13 | 0 |  | 0 |

**Model judgement:**

- lead-a (230 calls, 386 tool calls): found the south row's faults (a loader facing the wrong way, unfuelled inserters, ore-only filters on a belt that rightly carries ore and coal) and fixed them; the row came back. But most of its tool calls were hand-carrying (deposit 62, collect 50, insert 47, refuel 26), the copper loop to the cable maker in particular, while it named the copper belt as the fix in every report.
- lead-b (151 calls): kept red at 6/min, closed both ends of the junk stream, kept all 4 labs supplied with red; green stayed limited by hand top-ups of the pack maker's input chest.
- reviewer: identified the copper belt as the right build and the carried stock (1.5k iron ore, 1.4k plates, 1.1k copper ore on bodies).

**Harness issues:**

- Partial inserts are reported as failed jobs: 'Partial transfer failed - only 70 of 500 items inserted' (a stone furnace input takes 50 ore). The items that fit were moved, but the job counts as failed: most of lead-a's 111 failed jobs are this.
- Compaction: pi caps the summary at 0.8 x reserveTokens (16384 by default, so ~13k), and GLM's reasoning counts toward that; the first summary at 83k hit the cap and failed, so context grew to 112k before the second attempt succeeded.

## Session 19

2026-11-23 19:34 to 20:20. First with the ore_supply check, REMOVED, NOT REBUILT, partial inserts as success and the larger compaction cap. lead-a put copper drills back on a patch at once (ore_supply passed), the copper drill group and the 19-furnace column left the not-rebuilt list; copper plates 36/min, iron 37.5, circuits 17. Red ~5-6/min, green from 1.2 to 4.5/min. logistics-2, engine, automation-2 and advanced-material-processing are researched; by the end nothing was queued and all 4 labs stood idle (no_research_in_progress) with ~760 red and ~23 green packs in them. 9.3k copper plates still stranded.

**Setup:** Commit 852e998, no uncommitted changes; 75 lead tools (same hash as session 18). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.76, lead-b $0.96, reviewer $0.31. Three compactions at ~80k, all succeeded; both leads peaked at ~80k.

**Harness:** commit `852e99862e`; 75 lead tools (41685 chars, `9717a77b99f8`); prompts lead-a `7fe7e73`, lead-b `650f5ed`, reviewer `3b86d47`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 259 | $0.76 | 80k | 292 | 19 | refused 18 bad_args 1 | 26 |
| lead-b | otari/or-glm-flash | low | 368 | $0.96 | 80k | 573 | 106 | refused 104 bad_args 2 | 64 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.31 | 40k | 9 | 0 |  | 0 |

**Model judgement:**

- lead-a (259 calls): took the critical ore_supply first and fixed it (copper drills on patch 5), restarted the iron drills, laid an 82-ghost smelter column as the declared rebuild of the removed furnaces; still hand-unloads the new copper furnaces (planned ghost unloaders next).
- lead-b (368 calls): closed the green loop and raised green to ~4.5/min, but by carrying: 163 collects and 50 lab loads, sweeping packs from a terminus chest to the lab chest every ~2 min, and feeding the pack maker by direct inserts. Answered the removed-furnace flag by rebuilding 2 furnaces.
- Nobody queued research: no fac_research call all session, so once the queue emptied the labs stopped and nothing flagged it.

**Harness issues:**

- No check for idle labs: research with nothing queued is as total a stop for science as no power, and neither the critical list nor the right-now line said so.
- Most failed jobs were polling an empty chest (collect: 'no logistic-science-pack in iron-chest'), part of the hand sweep loop.

## Session 20

2026-11-23 20:32 to 21:18. First with the research_queued check. Both leads queued research at once (fluid-handling, concrete, then circuit-network and electric-energy-distribution-1): fluid-handling and concrete are done, circuit-network at 44% with one more queued. M1 done; M2 active (10/min of each pack, 14 rocket-path techs). Green from 4.5 to 7.7-8.5/min (lead-b: a second chest-fed pack assembler), red 6/min. 20 burner furnaces still hand-fuelled; bodies carry ~1.4k ore, 1k copper plates, 380 belts.

**Setup:** Commit 5aa439e plus the session 19 lessons (uncommitted); 75 lead tools (same hash). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.47, lead-b $0.63, reviewer $0.47. Peak context 80k / 75k; compaction succeeded.

**Harness:** commit `5aa439e974`, uncommitted: agents/shared/LESSONS.md, agents/shared/lessons.json; 75 lead tools (41685 chars, `9717a77b99f8`); prompts lead-a `2e3dc47`, lead-b `f877feb`, reviewer `9c15594`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 106 | $0.47 | 80k | 177 | 7 | refused 5 bad_args 2 | 17 |
| lead-b | otari/or-glm-flash | low | 219 | $0.63 | 75k | 339 | 39 | refused 39 | 57 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 8 | $0.47 | 46k | 17 | 0 |  | 0 |

**Model judgement:**

- Both leads acted on research_queued within their first calls and queued more than one tech, as the fix said; lead-b later queued two more so the labs never ran dry.
- lead-b (219 calls): built a second, chest-fed green pack assembler and raised green to ~8.5/min; still runs a pack loop by hand (91 collects, 56 deposits) and names the pack-maker loader as its next build for the third session running.
- lead-a (106 calls, fewer than usual): traced belts and connections, deposited stock; the reviewer still asks it to unload the patch-5 copper furnaces and rebuild the 2 furnaces at (38,-109).

## Session 21

2026-11-23 21:50 to 22:36. First with commitments carried over. The session opened stalled: the lab feed inserters were turned the wrong way (taking packs out of the labs) with a belt tile missing, so red packs backed up the whole chain. lead-a found and fixed it; copper 3 -> ~17-21/min (the patch-5 loaders), circuits 14/min at the peak, green 0 -> 7.1/min, red 6/min, M1 still done; M2 (10/min each) open. Research kept queued (electric-energy-distribution-1 at 71%).

**Setup:** Commit 2b802da, no uncommitted changes; tools 0cd4a3e (fac_report gained `previous`). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.58, lead-b $0.52, reviewer $0.34. lead-a's first compaction at 80k failed on the summary token cap again (26k now), context reached 100k before the second worked; lead-b's compaction worked.

**Harness:** commit `2b802da6c0`; 75 lead tools (41935 chars, `0cd4a3e8796a`); prompts lead-a `68fa9ad`, lead-b `394b7d6`, reviewer `d70293b`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 201 | $0.58 | 100k | 302 | 20 | refused 20 | 25 |
| lead-b | otari/or-glm-flash | low | 208 | $0.52 | 80k | 305 | 21 | refused 20 bad_args 1 | 39 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 6 | $0.34 | 45k | 12 | 0 |  | 0 |

**Model judgement:**

- Commitments: both leads started with theirs, but the session's first finding (the reversed lab feed) rightly came first. lead-b reported its commitment done (it built a different, chest-fed feed for the green corner and said why the original loader plan was dropped). lead-a reported `previous` on nearly every report (in_progress, done, dropped, in_progress): it used the field for its current task rather than the carried commitment.
- lead-a (201 calls): the root cause of the stall (lab feeders reversed, a missing belt), fixed by orientation test; verified the patch-5 copper loaders; rebuilt 2 of the owed furnaces.
- lead-b (208 calls): decoded and restarted the green corner, fixed a reversed cable unloader and a second assembler's backwards unloader, stocked chest feeds.

**Harness issues:**

- Compaction failed on the summary cap even at 26k tokens while successful summaries are ~8k chars: GLM's reasoning, not the summary, fills the cap. Fixed after: the plugin turns thinking off for the compaction call (session_before_compact) and restores it after.
- `previous` is ambiguous: lead-a reported it for its current task on every checkpoint; one 'dropped' closed the carried commitment mid-session.

## Session 22

2026-11-24 09:46 to 10:31. After a night idle (research ran dry, labs idle): both leads re-queued research at once (oil-gathering, then automobilism/railway/gun-turret). lead-a built an 84-tile iron-ore line from the stranded drill chests to the south row chests, but its route ran over the green-pack belt at y=-98.5 and place_belt turned those tiles, so green packs from #1 rode the ore line to the south iron chest. Green into the labs fell to ~0.2/min at the end and both leads hand-carried packs; red 6/min made but labs starved for green; copper 3/min (buffer chest full at 3200, little demand). M1 back to active (red used < 5/min while labs wait for green).

**Setup:** Commit 855ec38, no uncommitted harness changes; tools 0cd4a3e (75). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.44, lead-b $0.29, reviewer $0.98. Compaction with thinking off: 3 of 4 worked; lead-b's first failed on the summary cap again (3.5 min of output), the retry worked.

**Harness:** commit `855ec38149`; 75 lead tools (41935 chars, `0cd4a3e8796a`); prompts lead-a `58a40b2`, lead-b `4de1fbd`, reviewer `f52efb5`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 148 | $0.44 | 95k | 217 | 11 | refused 11 | 22 |
| lead-b | otari/or-glm-flash | low | 80 | $0.29 | 117k | 133 | 5 | refused 4 bad_args 1 | 10 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 6 | $0.98 | 129k | 13 | 0 |  | 0 |

**Model judgement:**

- Commitments: lead-a reported its carried commitment done (the patch-5 lines already joined the trunk; it moved to the reviewer's iron-line item). lead-b's stays open; it worked on the green corner (cable assembler feeder, restocked #2) and closed the session with a correction to its own earlier unloader (it drained the chest back into the assembler).
- lead-a (148 calls): the iron-ore line and the red/green lab-chest unjam (banked 2000 red so the green-filtered inserter could deposit) were real fixes; laying the ore line over the pack line was the session's main damage, and neither lead could reroute #1 afterwards (walled in by ore tiles and the gear belt).
- lead-b (80 calls): found the route conflict by trace and told lead-a; restored a pole it had lifted (it powered 4 inserters) and wrote it as a lesson.

**Harness issues:**

- All 34 overnight checkpoints were queued for every offline controller and delivered as one message at session start (~175k chars to each lead, ~200k to the reviewer: $0.75 of the reviewer's $0.98, and leads started at ~45k tokens). Fixed after: a newer checkpoint or production summary replaces the older one in an offline backlog.
- place_belt silently turned existing belts on the route to the new direction, re-routing the green-pack line into lead-a's ore line. Fixed after: a route over belts facing another way is refused, naming the tiles and what they carry, unless turn_existing=true.
- Thinking off for compaction is confirmed sent (enable_thinking=false cuts GLM's reasoning ~280 -> 12 tokens on a short test), but one of four summaries still hit the 26k cap: not reasoning, a runaway summary.

## Session 23

2026-11-24 16:10 to 16:56. Green back to the labs. lead-b built a new green pack assembler on clear ground at (23.5,-64.5), next to the lab corner, its output side-loading the old winding line into the lab belt (traced). lead-a found why pack maker #2 never shipped: its output loader was filtered to belts/inserters, so packs could never leave; fixed and stocked #2 (118 inserters). Green made 4.3-6.5/min, used ~6.4/min; labs still often wait on green (4 of 5 missing packs at the end, red stocked at 98-153). Iron plates 118/min, copper 10/min. automobilism at 99%. M1 still active on the measure. Both carried commitments reported done.

**Setup:** Commit 537a021, no uncommitted harness changes; 76 lead tools (fac_set_splitter added). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.46, lead-b $0.45, reviewer $0.34. Session-start messages ~5.6k chars (backlog fix; 175k in session 22). Compaction: 2 of 3 worked; lead-a's second failed on the summary cap with thinking off.

**Harness:** commit `537a021dc3`; 76 lead tools (43428 chars, `90991cc8a688`); prompts lead-a `b111204`, lead-b `226c20b`, reviewer `93d1f92`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 141 | $0.46 | 88k | 252 | 18 | refused 13 bad_args 5 | 14 |
| lead-b | otari/or-glm-flash | low | 189 | $0.45 | 80k | 212 | 3 | refused 3 | 14 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 4 | $0.34 | 45k | 9 | 0 |  | 0 |

**Model judgement:**

- The place_belt refusal worked as meant: lead-b's first route ran over the red-pack belt to the labs (the error named it carrying automation-science-pack); it routed around. lead-a planned around belts facing another way without being refused.
- The no-output-side fact took: lead-b reasoned 'machines have no output side; the taker picks from the machine's inventory' and placed output inserters. The chest NOTE fired twice on a chest meant for the new assembler that also touched an unloaded furnace (true, but not what lead-b was building).
- Neither lead used fac_set_splitter. lead-b's new build kept to the reviewer's plan rather than patching the walled-in #1; lead-a still ran a hand pack-rescue loop for #2's packs.

**Harness issues:**

- Compaction still fails about 1 in 3-4 with thinking off (the summary itself runs to the 26k cap). Not yet diagnosed: the failed output isn't kept.

## Session 24

2026-11-24 18:38 to 19:24. Both carried commitments built and traced: lead-a's corridor from green pack maker #2's output to the winding line (three underground crossings), ending the hand pack-rescue loop; lead-b's sourced belt from the corner stock chests to the new green machine's input chest (belts and inserters arrive without a body). Science peaked red 4.5 / green 8.1/min mid-session, but at the end the chain was jammed rather than broken: 14 furnaces full, 18 without ore, drills waiting for space, all 5 labs missing packs, red and green ~2/min over the last 10 min; plate output fell from session 23's 118/min (hand drains) to ~4. lead-b names the red assembler's gear feed as the throttle. Research automated-rail-transportation 33%, two more queued.

**Setup:** Commit 66dfb7a, no uncommitted harness changes; 76 lead tools. lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.40, lead-b $0.68, reviewer $0.39. First session with the plugin's own compaction summary (reasoning_effort minimal): 3 of 3 worked, ~11s each, ~2k tokens out, 5-6k chars.

**Harness:** commit `66dfb7a78f`; 76 lead tools (43428 chars, `90991cc8a688`); prompts lead-a `7004202`, lead-b `2b5e37e`, reviewer `b192b16`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 117 | $0.40 | 82k | 181 | 7 | refused 5 bad_args 2 | 18 |
| lead-b | otari/or-glm-flash | low | 220 | $0.68 | 81k | 342 | 8 | refused 6 bad_args 2 | 51 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 6 | $0.39 | 51k | 12 | 0 |  | 0 |

**Model judgement:**

- Commitments worked as meant: both leads made the carried build their session and reported it done with a trace.
- lead-b (220 calls, 51 failed jobs): most failures were place_underground on an occupied tile (the mod's bare 'Cannot place entity') and missing underground belts; it kept re-reporting next_improvement each checkpoint as the corridor advanced.
- Nobody drained the full furnaces or fed plates on to the gear and pack assemblers once the hand drains stopped: the throughput problem moved from carrying to the plate -> gear -> pack links.

**Harness issues:**

- place_underground had no pre-check: 16 placements failed with a Lua stack trace ('Cannot place entity'), most where a belt of the same line stood on an end tile. Fixed after: an end on a belt of this line facing the pair's way replaces it (as the game's fast replace); a belt facing another way is refused naming what it carries; any other building is named.

## Session 25

2026-11-24 20:28 to 21:14. First with production areas. A first start at 20:10 was aborted after 11 minutes: both leads went into runaway generations at the same moment (lead-a one turn of 108,710 tokens ending in word salad), likely the provider; restarted at 20:28 with GLM's response cap at 16k. M1 done again (red 6/min used); M2 active. Areas at the last checkpoint: red-science and green-science working with assistance (5.8 and 5.2/min, 9 and 7 hand jobs), copper working with assistance (17.7/min), south iron below target (12.8 of 35). Science red 6, green 6.3/min at the end.

**Setup:** Commit 0d66840 (areas e39a239; GLM maxTokens 16384), no uncommitted harness changes; 77 lead tools (fac_area added). lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost (both starts) lead-a $0.45, lead-b $0.39, reviewer $0.65. Own compaction: every summary worked (~11s).

**Harness:** commit `0d668401e4`; 77 lead tools (45398 chars, `e1e96fdc4d53`); prompts lead-a `22f0852`, lead-b `399cb78`, reviewer `6a0fe77`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 104 | $0.37 | 89k | 229 | 3 | refused 3 | 12 |
| lead-b | otari/or-glm-flash | low | 71 | $0.30 | 110k | 136 | 6 | refused 6 | 5 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 12 | $0.56 | 55k | 16 | 0 |  | 0 |

**Model judgement:**

- Redesign review: the reviewer's first review told lead-b to 'choose repair, since the corridor is built', and lead-b recorded repair within two minutes ('stall is feed/stock level, not structure'), although its own reason says the corridor starts from a chest stocked by hand. The decision belonged to lead-b; the reviewer made it.
- lead-b used the areas framing at the close: both its areas 'working with assistance', and the remaining job named as removing exactly those hand jobs (the corridor's source chest and feed chests restocked by bodies).
- lead-a (104 calls): un-jammed the x=65.5 ore/coal line (south iron 0 -> 12-22/min), fed the starved consumers (green machine's chest, red assembler), pointed every report at its area.

**Harness issues:**

- The 16k response cap cut lead turns off 8 times (lead-b 6): early-session planning turns of 16-35k tokens are normal (previous sessions up to 43k). A turn cut off with no tool call ended the run, and nothing woke the lead: lead-b lost 20:34-20:43 and 20:53-20:57; the human woke both leads by chat at 20:40.
- The reviewer decided a redesign review for the owner.

## Session 26

2026-11-24 21:42 to 22:28. A first start at 21:35 crashed both leads within 15 seconds (a research event with no unlocks rendered with .join on {}); restarted at 21:42. Green and red science ran UNATTENDED at the last two checkpoints (green 5.0/min, red 6.0/min, no hand jobs): the first unattended windows green has had. South iron unattended at 55.7/min once, then regressed to 24.8; west copper regressed to ~0 (its furnaces full or out of ore). M2 active (10/min each, 14 techs). 5 drills on mined-out ground.

**Setup:** Commit 1019c28 (fixes bcd9f95: 48k cap, cut-off wake-up, neutral reviewer, one session after a repair at review, sustained unattended, depleted_drills), no uncommitted harness changes; 77 lead tools. lead-a and lead-b otari/or-glm-flash, reviewer anthropic/claude-sonnet-5-5. Cost lead-a $0.44, lead-b $0.29, reviewer $0.41 (plus the crashed start). Compactions all worked (14-33s), but lead-a's first fired at 209k: single turns of 30-49k tokens filled the context between checks.

**Harness:** commit `bcd9f95874`; 77 lead tools (45621 chars, `81973cf79687`); prompts lead-a `8680bbd`, lead-b `33b0557`, reviewer `f651be3`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | low | 49 | $0.44 | 229k | 178 | 0 |  | 0 |
| lead-b | otari/or-glm-flash | low | 23 | $0.29 | 128k | 65 | 0 |  | 0 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 8 | $0.41 | 52k | 14 | 1 | refused 1 | 0 |

**Model judgement:**

- Very few actions: lead-a 49 calls, lead-b 23. Most turns ran 16-49k output tokens (lead-b 6 turns cut at the 48k cap, lead-a 2), 3-7 minutes each. GLM's default reasoning on the same summary prompt grew from 3.5-5k tokens (11-24) to 13k (11-25): the provider's default effort changed, and thinking_level never reaches it.
- Green's unattended windows came after session 25's repairs (lead-a's inserter delivery, the corridor) with little lead activity this session: the area ran on its own for 40 minutes at target. lead-b's repair decision at the review ('automate the source-chest restocks and the electric-inserter supply') was the first that named the hands to remove.
- The reviewer phrased its improvements as statuses ('green science to 5+/min with no hand jobs') and did not choose for the lead.

**Harness issues:**

- Session start crashed both leads on a malformed event; fixed (1019c28): render tolerates {} and one bad event no longer kills a controller.
- Lead turns are dominated by reasoning at the provider's default effort (13k+ tokens on a summary prompt; explicit 'high' 1.6k, 'medium' 20, 'low' 0). Open: send a real effort for play turns.

## Session 27

2026-11-25 07:27 to 07:47. 20 minutes, first with an explicit reasoning effort (high) for the leads. Overnight the factory decayed: red science 0/min since ~05:49 (ingredient shortage), south iron 4.4/min of 35 (18 furnaces with no ore, 13 drills backed up). At the end (18.5-min window): copper-west working unattended 32/min, green working with assistance 5.1/min (5 hand jobs), red regressed 0/min, south iron regressed. No closing checkpoint (20-min session = one checkpoint interval). lead-a built a second red assembler (35.5,-54.5) and a gear assembler (32.5,-49.5), both running on hand-inserted stock, plumbing not done; lead-b restored the green machine and fed the inserter assembler by hand.

**Setup:** Commit 701ca77 (GLM reasoning_effort high via otari compat thinkingFormat openai), no uncommitted harness changes; 77 lead tools. Cost lead-a $0.31, lead-b $0.38, reviewer $0.17.

**Harness:** commit `701ca77fbc`; 77 lead tools (45621 chars, `81973cf79687`); prompts lead-a `88e3272`, lead-b `c809e0a`, reviewer `4be2540`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 104 | $0.31 | 76k | 135 | 8 | refused 7 bad_args 1 | 9 |
| lead-b | otari/or-glm-flash | high | 152 | $0.38 | 81k | 194 | 8 | refused 7 bad_args 1 | 20 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.17 | 51k | 8 | 0 |  | 0 |

**Model judgement:**

- Effort 'high' fixed the turn sizes: lead-a 104 turns / 135 calls, lead-b 152 turns / 194 calls in 20 minutes (session 26: 49 and 23 in 45). Median turn 133-201 output tokens, largest 13.4k; no cap hits, no cut-off turns; 1 compaction (lead-b).
- Both leads still fed new or repaired machines by hand and named the plumbing as next session's work rather than building it: the work rate rose, the habit of stocking by hand did not change.

**Harness issues:**

- A 20-minute session gets only the opening checkpoint: areas have no in-session measurement. Measured by hand at the end with factory_report.

## Session 28

2026-11-25 07:56 to 08:42. Second session at reasoning_effort high. Recovered the overnight decay: at the end (12-min window) red science working unattended 6/min (lead-a reported 12/min in its window; the red chain incl. asm2 and gear asm plumbed and traced), south iron working unattended 51.2/min of 35, green working with assistance 5/min (4 hand jobs), copper working with assistance 17.2/min. Checkpoints at 08:10/08:30 showed all four regressed or recovering. power_fuel passed: the boiler belt is drill-fed end-to-end, the last hand-filled feeder removed. iron-plate 51/min of 75 needed for M2.

**Setup:** Commit b015cdc (reasoning_effort high), no uncommitted harness changes; 77 lead tools. Cost lead-a $0.66, lead-b $0.65, reviewer $0.44.

**Harness:** commit `b015cdc062`; 77 lead tools (45621 chars, `81973cf79687`); prompts lead-a `88e3272`, lead-b `c809e0a`, reviewer `4be2540`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 263 | $0.66 | 81k | 286 | 8 | refused 6 bad_args 2 | 35 |
| lead-b | otari/or-glm-flash | high | 237 | $0.65 | 89k | 305 | 9 | refused 6 bad_args 3 | 20 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.44 | 56k | 12 | 0 |  | 0 |

**Model judgement:**

- Turn sizes held over 45 minutes: lead-a 263 turns / 286 calls (median 84 output tokens, largest 21k), lead-b 237 / 305 (median 178, largest 23k); no cap hits; compactions 1 and 2, all worked.
- lead-a built the plumbing it had named last session instead of stocking by hand, and removed a hand-fed boiler feeder.
- lead-b chose repair for green at a redesign review for the second time in a row (07:57); its build automated the inserter assembler's feed, leaving one hand: refilling the corridor source chest. Green has still never run unattended for two windows in a row under lead-b's repairs alone.

**Harness issues:**

- Two provider errors on lead-b (a streaming error, an HTTP 502); both recovered on the next turn.
- A repair chosen at a review gets one session, but nothing stops the same choice at the next review: green has had repair at two reviews in a row.

## Session 29

2026-11-25 09:53 to 10:38. First session with repair closed and the electrify/mall advisories. At the end (6.9-min window): red science working unattended 6/min, copper-west working unattended 46.6/min, green regressed 1.2/min (mode replace, no replacement defined), south iron regressed 15.3/min (mode replace; iron-smelting-south-2 defined, nothing built), red-science-2 commissioning 4.2/min of 10. Between sessions south iron ran unattended (08:50-09:31) and regressed during this one. Critical all passed (research re-queued). Electrify: 18 burner drills, 99 burner inserters (was 98). Mall: unchanged, one inserter assembler, not running.

**Setup:** Commit 8a575c4 (repair closed unless the area ran unattended after the review repair; no review while mode is replace; electrify and mall advisories), no uncommitted harness changes; 77 lead tools. Cost lead-a $0.60, lead-b $0.51, reviewer $0.40.

**Harness:** commit `8a575c43a8`; 77 lead tools (45621 chars, `81973cf79687`); prompts lead-a `ce51706`, lead-b `5e63c43`, reviewer `62a5570`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 208 | $0.60 | 93k | 274 | 16 | refused 16 | 27 |
| lead-b | otari/or-glm-flash | high | 196 | $0.51 | 81k | 237 | 6 | refused 5 bad_args 1 | 25 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 6 | $0.40 | 54k | 12 | 0 |  | 0 |

**Model judgement:**

- Repair closed worked as a rule: lead-b chose replace for green at the opening review (09:54, 'build green-science-2 beside the old row as a fully automated section'). Then it never defined green-science-2 and spent the session hand-feeding the old area: 37 crafts, 13 deposits, about 50 electric inserters carried to the terminus chest. With mode replace the old area gets no review, so replace became a way to keep it running by hand unreviewed.
- lead-a chose replace for south iron on its own (10:25, not at a review) and defined iron-smelting-south-2 (a box south of the rows; nothing built yet). It also found real root causes in the old rows: a reversed head loader that drained the belt into its chest, and unfiltered loaders off mixed ore and coal chests that jammed the belts with coal. It filtered them to ore only. red-science-2 runs on two hand-stocked chests.
- No lead touched electrify or the mall. The reviewer had three reviews and put neither in any of them, despite 'keep one in every review': science and iron took all three slots each time.
- The reviewer asked for green-science-2 at 10:04, then at 10:24 asked lead-b to finish the old area's output link: repair work on the replaced area.
- Turn sizes held: lead-a 208 turns / 274 calls (median 152 output tokens, one turn at the 48k cap), lead-b 196 / 237 (median 106, largest 12k); compactions 2 and 1, all worked.

**Harness issues:**

- An area in replace mode with no replacement defined gets no reviews: green spent the whole session like that, hand-fed. Needs a nudge (replace with no replacement after a checkpoint) or the review back.
- fac_area define reports one missing field at a time (products and boxes, then name): lead-a took 9 calls to define iron-smelting-south-2.
- The reviewer's ordering (critical, science, connections, ...) leaves no slot for the starter replacement under the 3-improvement cap.

## Session 30

2026-11-25 11:27 to 12:13. First session with REPLACEMENT NOT DEFINED and the reserved reviewer slot. lead-b defined green-science-2 two minutes in and built the corridor auto-refill (asm, unloader, UG under the pole and copper lines, west row, side-load to the terminus chest; traced clean). lead-a built iron-smelting-south-2 (smelter-row template, ore line plus loader, a 198-tile coal lane, plates into one terminus chest that filled; 791 plates in it at the end) and defined a mall area at 12:00 (parts banked, no assemblers yet). At the end (20-min window): red working unattended 6/min, old south iron with assistance 49.9/min, copper-west with assistance 24.7/min, green regressed 3.2/min, green-science-2 commissioning 3.2/min, south-2 commissioning stalled (16 furnaces in its box with no ingredients), mall commissioning with no machines. Electrify unchanged: 18 burner drills, 99 burner inserters.

**Setup:** Commit fe0e350 (replacement not defined, review returns, reserved reviewer slot, define lists missing fields), no uncommitted harness changes; 77 lead tools. Cost lead-a $0.65, lead-b $0.44, reviewer $0.36.

**Harness:** commit `fe0e350847`; 77 lead tools (45715 chars, `f5e0f763b2af`); prompts lead-a `78eafc2`, lead-b `46d93e0`, reviewer `73a0bc0`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 264 | $0.65 | 81k | 310 | 30 | refused 30 | 37 |
| lead-b | otari/or-glm-flash | high | 162 | $0.44 | 88k | 194 | 3 | refused 3 | 17 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 5 | $0.36 | 48k | 7 | 0 |  | 0 |

**Model judgement:**

- The nudge worked: green-science-2 was defined at 11:29, and the auto-refill link, owed for three sessions, was built and traced end to end by 11:59.
- But green-science-2's box (18,-70 to 31,-60) covers the old area's own lab-corner box (21,-67 to 26,-61): the same green assembler, terminus chest and outflow. Both areas read 3.2/min. It is the old chain repaired and relabelled, not a parallel section, and a switch would retire the machines it runs on.
- The reviewer used the reserved slot both times (the mall at 11:35 and 11:55, electrify at 11:35); lead-a defined the mall area and banked parts. It also questioned south-2 because iron is in surplus, which is a fair point about need and the wrong frame for a hand-fed area meant to be replaced.
- south-2 is fed partly from a chest loader and coal chests, and its plates go into one chest: not yet the drill-fed, belt-out block lead-a described when it chose replace.
- Turn sizes held: lead-a 264 turns / 310 calls (median 82 output tokens, largest 4.3k), lead-b 162 / 194 (median 283, largest 10k); no cap hits; compactions 1 each. lead-a's 30 refusals were all 'body busy' retries.

**Harness issues:**

- fac_area define accepts a replacement whose boxes overlap the area it replaces: green-science-2 measures the old machines.

## Session 31

2026-11-25 15:54 to 16:40. First session with city blocks (50x50, rules warn; starter NN34 NN43 NN44 NN52-NN55 NN62 NN63 NN65, bus NN71-NN75). Nobody claimed a block: lead-a built the mall row and a 60+21-belt plate trunk from south-2's terminus inside the starter district; lead-b electrified the west copper cluster (burner drills 18 to 11) and revived green by hand. At the end (20-min window) every area regressed or stalled: red 1.6/min, green 0, green-science-2 0.3, south iron 1.1 (old rows out of ore and fuel), south-2 full output, copper-west 0. Session rates: iron 23.5/min, red 0.7, green 0.4. M1 still open by the gateway's measure (lead-b reported it closed).

**Setup:** Commit 9649c02 (city blocks 50x50, viewer overlay), no uncommitted harness changes; 79 lead tools. Cost lead-a $0.52, lead-b $0.79, reviewer $0.42.

**Harness:** commit `9649c02c2e`; 79 lead tools (47630 chars, `72b817693267`); prompts lead-a `c7ea89d`, lead-b `45eba51`, reviewer `43ba7d8`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 200 | $0.52 | 80k | 222 | 7 | refused 7 | 16 |
| lead-b | otari/or-glm-flash | high | 287 | $0.79 | 117k | 418 | 15 | refused 13 bad_args 2 | 48 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 5 | $0.42 | 56k | 9 | 0 |  | 0 |

**Model judgement:**

- City blocks went unused: each lead called fac_blocks once; lead-a wrote that it would claim NN42 for the mall and then built in the starter district. No new area was defined.
- All 18 placement warnings were streets inside the starter district (repairs to old machines on what are now streets): noise, which taught the leads to ignore the warning.
- lead-b hand-fed green again: about 30 inserters and 836 belts into the terminus chest, the construction items carried into science that the new rule flags.
- lead-b electrified the west copper cluster: 7 electric drills on poles, burner drills 18 to 11, the first electrify progress.
- The reviewer used the reserved slot (mall, electrify) but named no blocks and never called fac_blocks.
- Turn sizes held: lead-a 200 turns / 222 calls (median 189 output tokens, largest 14k), lead-b 287 / 418 (median 305, largest 11k).

**Harness issues:**

- The street rule warned inside the starter district; fixed after the session (starter blocks are exempt, streets included).
- Nothing pushes a lead from the starter district into blocks while the rules only warn and a lead can keep patching the starter.

## Session 32

2026-11-25 16:58 to 17:44. First session with a brief (docs/briefs/session-32.json): the starter district closed to new building; lead-b to move green-science-2 into NN82-NN83 from Nilaus's templates, lead-a a workshop in NN84 for its parts and plates on the bus. Both did it. lead-b redefined green-science-2 on NN82+NN83, laid nilaus-science-red-green (240 ghosts) and nilaus-labs (91), and built 227/240 and 79/91 with power in both, hand-crafting 27 assembler-2s, 42 fast inserters, 13 labs and 23 medium poles; a copper tap toward the copper-in port is one underground pair short. lead-a defined the workshop (kind workshop) on NN84: 20 fac_workshop_load and 11 collects made 30 fast inserters, 120 belts, 8 long inserters and 105 circuits for the block; it also closed the south-2 trunk end (iron 96/min for one window). At the end every old area regressed: copper 0 (copper-west out of fuel and ore), iron 8-17/min, red and green 0. No block warnings.

**Setup:** Commit 390d9c2 (Nilaus templates, workshop and mall kinds, starter streets exempt, session brief), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.62, lead-b $0.67, reviewer $0.49.

**Harness:** commit `390d9c2456`; 82 lead tools (50070 chars, `164b6e079f0c`); prompts lead-a `7945b8b`, lead-b `f080fcd`, reviewer `f47e19f`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 228 | $0.62 | 80k | 301 | 24 | refused 21 bad_args 3 | 35 |
| lead-b | otari/or-glm-flash | high | 286 | $0.67 | 81k | 339 | 35 | refused 34 bad_args 1 | 27 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.49 | 64k | 12 | 0 |  | 0 |

**Model judgement:**

- The brief worked where the rules alone hadn't: both leads dropped their own plans within four minutes and said why ('the operator's session goal supersedes it').
- A Nilaus block went from ghosts to 95% built in one session. Building a proven design was fast; the time went into crafting parts, not designing or repairing.
- The workshop jobs were used as meant: load, do other work, collect. The 7 failed loads were bodies short of ingredients, and the error said what to fetch.
- The old factory decayed while both leads built: copper fell to 0 and the science block has no copper to run on. The new block needs a copper supply before it makes a pack.
- The reviewer judged on the brief's goals and named blocks and templates, as asked.
- Turn sizes held: lead-a 228 turns / 301 calls (median 399, largest 10k), lead-b 286 / 339 (median 67, largest 2.7k).

**Harness issues:**

- A workshop's status reads idle at the end of a window after its batches finish; its measure should be parts collected per session, not the last window's rate.

## Session 33

2026-11-25 18:16 to 19:02. Rules on refuse; brief: power was out, restore it first, then supply the NN83 science block. Before the session the user moved the copper onto the right lane at the block's copper input and it made its first red science. Power came back: the starter coal patch was mined out, a pole gap had cut the electric coal drills off (the user found it, told the reviewer, and replaced the pole near (-25,-15.5)), and lead-a's 166-tile drill belt now feeds the 3 boilers (power_fuel passes on drill coal alone after it cut a hand-filled chest loop). lead-b finished NN83 and NN82 (all ghosts but one pole) and traced the copper feed clean (a splitter tap at the user's request); the iron route north is mapped but blocked by legacy belts; circuits not in. At the end: copper 94/min, iron 75/min, red 3.1/min (red-science-2), green 0; NN83's 27 assemblers wait on iron and circuits. No block refusals.

**Setup:** Commit f668e48 (rules refuse, session brief), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.64, lead-b $0.61, reviewer $0.56.

**Harness:** commit `f668e48eea`; 82 lead tools (50070 chars, `164b6e079f0c`); prompts lead-a `7945b8b`, lead-b `f080fcd`, reviewer `f47e19f`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 266 | $0.64 | 80k | 327 | 10 | refused 10 | 30 |
| lead-b | otari/or-glm-flash | high | 264 | $0.61 | 80k | 309 | 17 | refused 11 bad_args 6 | 67 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 13 | $0.56 | 65k | 17 | 0 |  | 0 |

**Model judgement:**

- Power came first, as the brief said; the cause (a pole gap to the electric coal drills) was found by the user, not the leads. The boilers' coal came only from electric drills, so power could not restart on its own once it went out.
- lead-a laid a belt from the workshop's parts chest, through an unfiltered inserter, to the science block's circuit input: workshop output feeding science, which the user stopped in chat. The leak check missed it (inserter, chest and belt start all inside the workshop's block).
- The construction-items flag fired as meant: 30 gears carried into red-science by hand.
- No block refusals: both leads built in their own blocks or repaired the starter.
- Turn sizes held: lead-a 266 turns / 327 calls (median 204, largest 3.8k), lead-b 264 / 309 (median 192, largest 7.9k).

**Harness issues:**

- Fixed after the session: power_restart (critical) checks that the boiler coal doesn't come only from electric drills and that those drills have power; the leak check counts any inserter putting a workshop's or mall's output onto a belt; the electrify advisory says electric machines burn their coal at the boilers.
- User interventions: the copper lane (before the session), the pole near (-25,-15.5), and three chat messages (the coal drills' pole, the workshop isn't for science, its chest is for bodies).

## Session 34

2026-11-25 20:08 to 20:54. M1 DONE. Brief: NN83 making red and green into the NN82 labs, every input on a belt. lead-b built the iron trunk on the operator's route (tap on south-2's north furnace band, east along y=-138.5 with two underground crossings, south in the bus column at x=112.5, into the iron port), traced it end to end; with copper (session 33) and iron in, green-science-2 made red 21.9/min and green 6/min with no hand jobs (20-min window). lead-a claimed NN81 and built a circuit block (3 cable + 2 circuit assemblers, 13.9/min) whose inputs are stocked by hand, and got red-science-2 crafting on belt and chest feeds. Session rates: red 27/min, green 11.9/min, iron 125, copper 60, circuits 13.3. The user's coal buffer stayed. Research running: physical-projectile-damage-2 (off the rocket path).

**Setup:** Commit 1810f49 (session 34 brief), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.66, lead-b $0.54, reviewer $0.60.

**Harness:** commit `1810f4903c`; 82 lead tools (50195 chars, `fae6004504d1`); prompts lead-a `a01943f`, lead-b `072e8da`, reviewer `0777f83`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 248 | $0.66 | 80k | 353 | 16 | refused 16 | 42 |
| lead-b | otari/or-glm-flash | high | 181 | $0.54 | 103k | 237 | 2 | refused 2 | 13 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 6 | $0.60 | 62k | 12 | 0 |  | 0 |

**Model judgement:**

- The Nilaus block delivered once its inputs were belted: red 21.9/min and green 6/min from NN83 with no hand jobs, more science than the starter base ever made.
- lead-b followed the brief's route through the bus column instead of the old starter belts and finished the iron trunk in one session.
- lead-a built the NN81 circuit block from scratch but fed it from stocked chests (the user called it out in chat: not the template, all hand-fed); the brief asked for plates from the bus on belts.
- The construction-items flag fired again: 110 gears carried into red-science.
- Research went to physical-projectile-damage-2: research_queued passes on anything, and military research does nothing for the rocket.
- No block refusals. Turn sizes held: lead-a 248 turns / 353 calls (median 245, largest 9.8k), lead-b 181 / 237 (median 326, largest 18k).

**Harness issues:**

- research_queued accepts any research; it should want the rocket path.

## Session 35

2026-11-25 21:08 to 21:54. OIL-PROCESSING UNLOCKED. Brief: a pumpjack on the NN87 wells (a trigger tech), belt-feed the NN81 circuit block. lead-b ran a pole line to NN87 and placed pumpjacks (oil-field area on NN87); oil-processing researched and the queue is on the rocket path (plastics, flammables, sulfur-processing). lead-a built NN81's iron feed from the bus column (splitter at x=143.5, filtered feeders into both circuit assemblers, an underground crossing the outflow), circuits 14/min draining west on their own; mall set to replace (mall-2 on NN91, nothing built). Best checkpoint: red 38/min, green 17/min, circuits 22.8/min, iron 109/min. The user prepared the NO53 coal field (7 electric drills, boiler, 2 steam engines, coal-fed) for the long belt north. NN83 still misses 3 fast inserters and 2 undergrounds (its internal unloaders): lead-b drained the component assemblers by hand instead of placing them.

**Setup:** Commit c4e0987 (research on the rocket path, trigger techs named, commissioning only for replacements), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.44, lead-b $0.76, reviewer $0.48.

**Harness:** commit `c4e0987934`; 82 lead tools (50195 chars, `fae6004504d1`); prompts lead-a `a01943f`, lead-b `072e8da`, reviewer `0777f83`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 146 | $0.44 | 76k | 228 | 18 | refused 18 | 22 |
| lead-b | otari/or-glm-flash | high | 271 | $0.76 | 83k | 385 | 51 | refused 50 bad_args 1 | 33 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 9 | $0.48 | 62k | 17 | 0 |  | 0 |

**Model judgement:**

- The trigger tech in the brief worked: lead-b unlocked oil-processing early in the session, and the research queue moved onto the rocket path.
- lead-b hand-drained NN83's component assemblers in a loop rather than checking fac_plan_status, which shows the 5 missing ghosts that are the unloaders.
- The circuits and mall areas, now active, were judged: the mall went through review to replace.
- 3 block refusals; lead-b's other 50 refusals were mostly busy bodies.
- Turn sizes: lead-a 145 turns / 228 calls (median 158, one turn of 26k), lead-b 271 / 385 (median 304, largest 11k).

**Harness issues:**

- User interventions: prepared the NO53 coal field (7 electric drills, boiler, 2 engines) and five chat messages about it.
- The reviewer flagged the NO53 boiler as hand-fed while it was being built; it reads 4/4 by belt now.

## Session 36

2026-11-26 00:08 to 00:53. COAL BELT LAID, ONE TILE SHORT. Brief: lead-b places NN83's 5 missing parts; lead-a lays a coal belt from the operator's NO53 field north. lead-a laid it along street x=49.5 from the NO53 drills (29.5,417.5) to (49.5,-57.5), side-loading onto the existing westbound boiler coal belt at y=-58.5: about 490 belts with underground crossings at the cliffs (344.5->341.5) and two east-west lines (17.5->15.5, -50.5->-52.5). Coal stops at y=344.5: the belt laid next from (49.5,341.5) replaced the underground exit with a plain belt (a place_belt bug), so the NO53 drills sit waiting for space. lead-b called fac_plan_status with plan_id 'nn83', got 'no plan nn83', and worked its carried-over commitment instead: an underground pair under a pole on lane B, 8 unloaders onto a new y=-51.5 green belt joined to the lab column, then hand-fed gear assemblers. NN83's plan now misses 3 belts, 3 fast-inserters and 2 undergrounds, where lead-b put a long inserter, a plain inserter and the underground pair. Science near 0/min all session (green 0.3/min at the last checkpoint), labs missing packs; lead-a also worked on the NN81 copper feed.

**Setup:** Commit 6df5173 (session 36 brief), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.51, lead-b $0.41, reviewer $0.52.

**Harness:** commit `6df5173374`; 82 lead tools (50195 chars, `fae6004504d1`); prompts lead-a `a01943f`, lead-b `072e8da`, reviewer `0777f83`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 135 | $0.51 | 91k | 223 | 7 | refused 6 bad_args 1 | 29 |
| lead-b | otari/or-glm-flash | high | 134 | $0.41 | 82k | 182 | 12 | refused 11 bad_args 1 | 13 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 8 | $0.52 | 68k | 14 | 0 |  | 0 |

**Model judgement:**

- lead-a followed the brief and did the long job in one session: route picked, cliffs crossed with undergrounds, terminus asked of lead-b (the boiler row) and joined onto the boiler coal line.
- The coal belt doesn't deliver because of the tool, not the lead: place_belt matched only transport-belt tiles, so it took an underground exit for empty ground and the game fast-replaced it.
- lead-b's brief failed on a lookup: the brief named 'the NN83 plan' without its id, and the error didn't list the plans. It fell back to the reviewer's opening suggestions (sent before the brief arrived) and its own notes.
- The reviewer's first review went out at 00:08, before the brief at 00:09, and set lead-b on a different NN83 repair.
- No block refusals. Turns: lead-a 135 / 223 calls, lead-b 134 / 182, reviewer 8 reviews.

**Harness issues:**

- Fixed after the session: place_belt keeps an underground-belt or splitter facing the route's way and refuses one facing another way (it replaced them before); fac_plan_status takes a block name (NN83) as well as a plan id, lists recent plans when it finds none, and gives each missing entity's tile, direction (as fac_place takes it) and whether a ghost still marks it.
- Still open: the underground exit at (49.5,341.5) is a plain belt, so the NO53 coal stops there.

## Session 37

2026-11-26 07:25 to 08:10. BOTH BRIEF GOALS DONE. The brief went out before the controllers started (queued, delivered on connect); the reviewer's first review (07:25) restated it, step for step, with nothing competing. lead-a rebuilt the NO53 underground pair (49.5,344.5)->(49.5,341.5) and traced coal from the field to the boiler line: the belt is full end to end (coal 227/min in the 07:43 window while it filled). lead-b cleared its own pieces off NN83's plan tiles, placed the missing parts and turned the wrong-way inserters: fac_plan_status NN83 clean, 240/240. NN83 still starves: iron reaches its port on one lane only (the bus column at x=112.5 lost its underground under the copper line at (112.5,-65.5)->(112.5,-63.5) and now side-loads onto y=-63.5), and the splitter-to-underground inside the block passes only the other lane, so the gear assemblers get none; its circuits-in port (152.5,-58.5) is empty. Science: red 4/min, green 3.7/min at best. lead-a chose replace for the circuits block (circuits-2 in NN90, 5 machines unpowered) and put a chest terminus for iron at (70.5,-132.5).

**Setup:** Commit 9412bac (brief before start, reviewer reads it first, plan_status directions; session 37 brief), no uncommitted harness changes; 82 lead tools. Cost lead-a $0.56, lead-b $0.63, reviewer $0.44.

**Harness:** commit `9412baccf0`; 82 lead tools (50195 chars, `fae6004504d1`); prompts lead-a `a01943f`, lead-b `072e8da`, reviewer `9bccef6`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 146 | $0.56 | 117k | 222 | 20 | refused 20 | 16 |
| lead-b | otari/or-glm-flash | high | 235 | $0.63 | 80k | 257 | 9 | refused 9 | 27 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 7 | $0.44 | 60k | 11 | 0 |  | 0 |

**Model judgement:**

- Sending the brief before the controllers start worked: all three opened on it, and the reviewer's first review was the brief turned into steps.
- A brief with exact tiles, ids and success checks was done by both leads in one session; the session 36 brief with a vague 'the NN83 plan' was not.
- fac_plan_status with tiles and directions let lead-b undo its own improvising instead of arguing with the template.
- Built to plan isn't running: a template's inputs have to arrive the way the template expects (iron on both lanes, circuits at the circuits port).
- The reviewer read the coal rate drop (227 -> 32/min) as a possible break; the belt is full and the rate is what the boilers burn.
- lead-b's insert jobs: 20 done, 15 failed (hand-priming NN83).

**Harness issues:**

- The x=112.5 underground pair under the copper line is gone with no removal recorded: likely the old place_belt bug (fixed after session 36) fast-replacing undergrounds.

## Session 38

2026-11-26 09:22 to 10:07. BOTH BRIEF GOALS DONE; FIRST LOCAL-MODEL LEAD. lead-b ran on m5cave:flashnext-oq6e (local Qwen Flash-Next via otari). It rebuilt the x=112.5 iron underground under the copper line by minute 5 (pickup, place_underground, rotate, one belt; every job first try), closed a gap at (142.5,-57.5): iron-plate 2.1 -> ~115/min, red science ~18/min. The east run y=-57.5 still carries iron on one lane from x=120.5 (the south column side-loads into the east underground at (112.5,-57.5)); lead-b didn't notice. lead-a powered circuits-2 (NN90) and laid a 128-tile circuit belt to NN83's circuits port (traced, circuits arriving), but hand-fed cable to the circuit assemblers. Green science 0 -> 4-6/min, held by ~40 hand-fed circuits: the circuit underground exits at (159.5,-58.5) and lead-b removed the template's fast-inserter at (158.5,-58.5) as 'stealing belts' (fac_plan_status: 239/240), so circuits stop there. The user caught in chat that green was blocked at the lab column: lead-b's own extra green row (output belt y=-51.5, x=197.5 north, west into (196.5,-58.5)) turns the template's corner into a double side-load, squeezing the template's two lanes onto one where red wins. lead-b owned it, cleared the lanes by hand, filtered the ten pack-assembler pickers to [belt, inserter] and added a drain chest at (196.5,-57.5), but kept the extra join. Oil field: crude in the tank, a pump short (needs an engine-unit; no assembler makes one).

**Setup:** Commit ca3dea3 plus lead-b on otari/m5cave:flashnext-oq6e (agents/pi-models.json, thinking high -> reasoning_effort high); 82 lead tools. Cost lead-a $0.56 (188 calls), lead-b $0.00 (139 calls, local), reviewer $0.70. lead-b compacted twice (99.7k -> summary 5.0k chars, 83.8k -> 5.6k), both worked; 1 tool error.

**Harness:** commit `ca3dea3578`, uncommitted: agents/lead-b/agent.yaml, agents/pi-models.json; 82 lead tools (50195 chars, `fae6004504d1`); prompts lead-a `a01943f`, lead-b `072e8da`, reviewer `9bccef6`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 188 | $0.56 | 88k | 263 | 21 | refused 17 bad_args 4 | 26 |
| lead-b | otari/m5cave:flashnext-oq6e | high | 139 | $0.00 | 99k | 221 | 9 | refused 8 bad_args 1 | 9 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 10 | $0.70 | 71k | 12 | 0 |  | 0 |

**Model judgement:**

- The local model did the exact-tile brief job as cleanly as GLM did in session 37, coordinated in messages and reported with reasons; it spent the rest on improvising around the template (filters, a removed template inserter, a drain chest) like the GLM leads.
- A built template still gets 'fixed' by the leads: filters on template inserters and a removed template part, each locally reasoned, together move it off plan. fac_plan_status counts template parts only, so the extra join at (196.5,-58.5) that broke the lanes was invisible to it.
- Freehand replacement areas keep piling up: red-science-2, iron-smelting-south-2, green-science-2, mall-2 and circuits-2 are all commissioning with zero output (35-64 checkpoints each); commissioning is never judged.
- Direction after this session (the user): restart on a fresh map following Nilaus's city-block playbook (the book's Nauvis Base Phase 1/2/3 layouts), templates strongly encouraged but not mandatory.

**Harness issues:**

- fac_plan_status reports no foreign entities inside a template's footprint (the extra belt join that broke NN83's pack lanes).
- Commissioning areas have no deadline and no limit per product.

## sa-2 session 1

2026-11-26 12:53 to 13:38. FIRST PLAYBOOK SESSION, fresh world sa-2 (seed 1331634487, anchor NN23, kit in NN42, steam block NM48). Both leads took their brief step and built from the kit. lead-a (GLM Flash, 3 bodies with agent_5 from the pool) built p1-smelting-iron-a in NN34 to 1157/1158 parts (one medium pole missing at (-97.5,-47.5)), nothing foreign; its ore/coal feeds from the east were started (belt routes along y=-10.5/-8.5 blocked or short of items) and 6 iron drills placed, unpowered. lead-b (local Qwen Flash-Next) placed the steam block to 89/332 (10 boilers, 20 engines), an offshore pump and 33 pipe pieces, 11 coal drills on the NE patch and 4 big poles; the boilers report no_input_fluid (the water run doesn't reach the water port) and no engine ever ran. It hand-fed boilers with coal and wood early on (pressed by the 'Power: OUT' line and the reviewer). Nothing runs at the end; P1a 0/4.

**Setup:** Commit 7f3fded at start; mid-session gateway restart with d54be3b (plan block fix); operator note to the reviewer at ~13:12. Cost lead-a $0.41, lead-b $0 (local), reviewer $0.48.

**Harness:** commit `7f3fdeda4e`; 84 lead tools (52319 chars, `1ab346f22d1d`); prompts lead-a `5c8f00f`, lead-b `59e183b`, reviewer `a4bef53`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 198 | $0.41 | 80k | 250 | 47 | refused 39 bad_args 8 | 29 |
| lead-b | otari/m5cave:flashnext-oq6e | high | 194 | $0.00 | 85k | 256 | 12 | refused 8 bad_args 4 | 26 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 11 | $0.48 | 39k | 14 | 0 |  | 0 |

**Model judgement:**

- Building to plan from a generated brief and a kit works: 1157 parts of a 160-furnace block in one session with nothing foreign, the first time a lead built a whole template without improvising inside it.
- Bodies were busy 23-57% of the session: every fetch/build/retry costs a lead turn (20-60 s), and fast failures (missing items, blocked belt tiles) idle a body after one second.
- The reviewer and the right-now line treated a steam block under construction as 'power out' and asked for hand-fuelling of boilers without water.
- The outside feeds are the hard part, as expected: long belts across the base's east side, routes blocked by the leads' own pieces, undergrounds over 5 tiles, pipes into tiles that already hold pipe.

**Harness issues:**

- Fixed mid-session (d54be3b): a block template's top_left can sit on the previous block's street, so the guard and fac_playbook status took NN23 for NN34.
- Fixed after (0f1c6e4): 'Power: not on yet' until a steam engine has run once; reviewer rule: a block being built is progress.
- Fixed after (197e6e7): fac_collect didn't know steel chests, so every collect from the kit failed.
- fac_gather has no patches on a fresh world (state/<world>/world.json fills only as bodies chart).
- Proposed: build jobs fetch missing items from the kit depot themselves; a then:[...] job chain per body.

## sa-2 session 2

2026-11-26 14:21 to 15:06. FIRST POWER. lead-b finished the steam block in one fac_build_plan job (240 parts in 166 s, missing parts fetched from the kit by the job) and replaced the broken water run (29 single pickups, then fac_place_pipe from the pump to the water port): nilaus-steam-power RUNNING, 30 boilers and 60 engines working, P1a's steam criterion met. Fuel is still by hand (keep_fueled duties from both leads; 12 of 13 coal drills unpowered, a pole gap near (-7.5,-346.5)). lead-a placed NN34's last pole (p1-smelting-iron-a 1158/1158, nothing foreign) but the block isn't powered and gets no ore: 'built, not running'. 1 of 14 playbook steps running.

**Setup:** Commit 1db331c (then-chains, kit fetch in build jobs, boxed-in rescue, patch scan) + sa2-session-2 brief. Cost lead-a $0.25, lead-b $0 (local), reviewer $0.40.

**Harness:** commit `cc8877edd7`, uncommitted: agents/shared/LESSONS.md, agents/shared/lessons.json; 84 lead tools (67367 chars, `418cb28c4cca`); prompts lead-a `e8b1abb`, lead-b `685df1b`, reviewer `4947409`

| agent | model | thinking | calls | cost | max ctx | tools | tool errors | error kinds | jobs failed |
|---|---|---|---|---|---|---|---|---|---|
| lead-a | otari/or-glm-flash | high | 68 | $0.25 | 76k | 107 | 4 | refused 3 bad_args 1 | 5 |
| lead-b | otari/m5cave:flashnext-oq6e | high | 110 | $0.00 | 81k | 159 | 6 | refused 5 bad_args 1 | 8 |
| reviewer | anthropic/claude-sonnet-5-5 | low | 8 | $0.40 | 51k | 13 | 0 |  | 0 |

**Model judgement:**

- Building from the kit inside the job removed the fetch/build round trips: a 332-part block in one job.
- Neither lead used then-chains (0 chain wakes) despite the brief and the guide; bodies were busy 7-76% (agent_4 7% after finishing the steam block).
- Clearing a broken run took 29 one-piece pickup jobs: a bulk pickup-in-area job would make that one job.
- Both leads' keep_fueled duties are the hand-fuel pattern of sa-1; the coal belt and the coal drills' power are what is left for unattended power.

**Harness issues:**

- No bulk pickup (area/kind) job.
- then-chains unused: the models don't discover them from the guide and tool schema alone.

## Unlabelled transcripts

Tests and smoke runs outside any session window.

| start | agent | model | calls | cost | file |
|---|---|---|---|---|---|
| 2026-11-23 04:49 | factorio-agents | anthropic/claude-sonnet-5-5 | 1 | $0.00 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents--/2026-11-23T09-49-11-525Z_01a207cf-3be5-7416-a874-03aaae81b4ef.jsonl` |
| 2026-11-23 11:02 | lead-b | otari/or-glm-flash | 8 | $0.03 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-b--/2026-11-23T16-02-42-939Z_01a20925-347b-7dbe-882b-519ddc299b3a.jsonl` |
| 2026-11-23 11:02 | lead-a | anthropic/claude-sonnet-5-5 | 8 | $0.14 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-a--/2026-11-23T16-02-43-071Z_01a20925-34ff-78c9-b19e-983c89e261e2.jsonl` |
| 2026-11-23 15:43 | lead-a | otari/or-glm-flash | 20 | $0.05 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-a--/2026-11-23T20-43-48-156Z_01a20a26-8c3c-7766-8044-e2593804f98e.jsonl` |
| 2026-11-24 20:10 | lead-a | otari/or-glm-flash | 5 | $0.08 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-a--/2026-11-25T01-10-49-384Z_01a21041-5f28-731d-8857-461ee67df1e5.jsonl` |
| 2026-11-24 20:10 | lead-b | otari/or-glm-flash | 4 | $0.09 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-b--/2026-11-25T01-10-51-386Z_01a21041-66fa-7cc3-af8c-f0cf33210a29.jsonl` |
| 2026-11-24 20:10 | reviewer | anthropic/claude-sonnet-5-5 | 1 | $0.09 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-reviewer--/2026-11-25T01-10-53-435Z_01a21041-6efb-73ec-bbe4-87eaedfae773.jsonl` |
| 2026-11-24 21:35 | lead-a | otari/or-glm-flash | 1 | $0.00 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-a--/2026-11-25T02-35-46-418Z_01a2108f-2572-7f7a-8a43-f36328fd0147.jsonl` |
| 2026-11-24 21:35 | reviewer | anthropic/claude-sonnet-5-5 | 4 | $0.12 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-reviewer--/2026-11-25T02-35-50-384Z_01a2108f-34f0-766d-af75-36c560f56d43.jsonl` |
| 2026-11-26 15:37 | lead-a | otari/or-glm-flash | 224 | $0.65 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-a--/2026-11-26T20-37-40-658Z_01a21994-04b2-7c02-82ca-b0f69f6f0865.jsonl` |
| 2026-11-26 15:37 | lead-b | otari/m5cave:flashnext-oq6e | 119 | $0.00 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-lead-b--/2026-11-26T20-37-42-720Z_01a21994-0cc0-7a26-95d1-44b5181e6b65.jsonl` |
| 2026-11-26 15:37 | reviewer | anthropic/claude-sonnet-5-5 | 5 | $0.36 | `agents/.pi-agent/sessions/--home-ytjohn-projects-factorio-agents-agents-reviewer--/2026-11-26T20-37-44-655Z_01a21994-144f-7efa-bf3b-dce0dc4ecb39.jsonl` |
