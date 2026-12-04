# Workshop tasks

Hand-fed machines run by bodies: can a model keep a workshop working? Design and decisions in
[docs/workshop-tasks.md](../docs/workshop-tasks.md).

| file | what it is |
|---|---|
| `shop.py` | An attempt: lays out a task on the grader's first surface (the embodied mod works there only), at its own origin with lab tiles; creates the bodies (`agent_1`, ...); queues and runs their steps (walk, take, put, set_recipe, wait) on a paused clock; jobs (`give_job`, `cancel`: steps a body runs by itself, once, N passes or until a stop condition); the text view; the grade (`items_in`, `made` with partial credit). |
| `tasks/*.toml` | The tasks: given machines and chests (with ids the model uses), bodies' start positions, the goal, the game-time budget, checks, and solutions as orders or jobs (a reference that passes, wrong ones with `fails_on` and `errors`). |
| `check_tasks.py` | Every reference passes and every wrong solution fails as stated, in the game. Also run by `tests/test_workshop.py` (`uv run --with pytest pytest -q tests`). |
| `replay.py` | A recorded attempt as a page that steps through it in the browser (`replays/<run>--<task>-<repeat>.html`): run.py's loop re-run with the recorded replies on a grader of its own, a frame every game second while the bodies work (where each body is, what it carries and is doing, what every machine and chest holds), the model's words and thinking, each call and what came back, and the grade. Each result and view is checked against the record. |
| `run.py` | Puts the tasks to a model in one of two arms: `--arm hand` (each step is a tool call) or `--arm jobs` (also job, cancel and pass_time). The game runs after each turn until a body finishes or fails, a job ends, or time is up. Same model clients as `spatial/run.py`. Rows in `results/<run>.jsonl`, transcripts in `results/<run>/` (not committed). |

The grader loads the embodied mod from `mod-source/factorio-embodied/dist` (`Instance(mods=("fv_embodied_agent",))`).
Built so far: W0 to W6, W3-2 (two bodies, coal to keep up), W5-2 (circuits from ore, two bodies), W6-2 (green science, two bodies, one plate chest) W6-3 (green science from ore, three bodies) with x1.25, x1.5 and x2 variants, and W7 (keep it fed: many loads, 12 turns), both arms. Not yet: variants.
