# Workshop tasks

Hand-fed machines run by bodies: can a model keep a workshop working? Design and decisions in
[docs/workshop-tasks.md](../docs/workshop-tasks.md).

| file | what it is |
|---|---|
| `shop.py` | An attempt: lays out a task on the grader's first surface (the embodied mod works there only), at its own origin with lab tiles; creates the bodies (`agent_1`, ...); queues and runs their steps (walk, take, put, set_recipe, wait) on a paused clock; the text view; the grade (`items_in`, `made` with partial credit). |
| `tasks/*.toml` | The tasks: given machines and chests (with ids the model uses), bodies' start positions, the goal, the game-time budget, checks, and solutions as steps (a reference that passes, wrong ones with `fails_on` and `errors`). |
| `check_tasks.py` | Every reference passes and every wrong solution fails as stated, in the game. Also run by `tests/test_workshop.py` (`uv run --with pytest pytest -q tests`). |
| `run.py` | The hand arm: each step is a tool call, the game runs after each turn until a body finishes or fails. Same model clients as `spatial/run.py`. Not yet run on a model. |

The grader loads the embodied mod from `mod-source/factorio-embodied/dist` (`Instance(mods=("fv_embodied_agent",))`).
Built so far: W0 (furnace) and W1 (operate an assembler). Not yet: the jobs arm, multiple bodies at once in a task,
the rest of the ladder, replays.
