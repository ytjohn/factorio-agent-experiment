# spatial/: short building tasks graded by Factorio

Design: [docs/spatial-tasks.md](../docs/spatial-tasks.md).

| File | What |
|---|---|
| `instance.py` | A grader Factorio of its own (base game, no mods, ports 34297/27315, write-data in `.runtime/`), driven over RCON; the game stays paused between steps |
| `task.py` | Load a task, set it up on a fresh surface, apply placements (errors as the game would refuse them), run, grade |
| `views.py` | What the model sees: JSON or a text grid with a legend and an entity list |
| `tasks/*.toml` | The tasks, each with a reference solution and wrong ones |
| `run.py` | Put the tasks to a model through otari, one shot or the harness loop; results in `results/` |
| `replay.py` | Replay a recorded attempt: `watch` in Factorio (join on port 34299, base game, no mods), or `export` a page that steps through it (`replays/`) |
| `replay_template.html` | The page `replay.py export` fills in |
| `check_tasks.py` | The grader's own test: every reference passes, every wrong solution fails on the checks it names (`fails_on`), no unstated placement errors, in each task and its variants (`--base`: the tasks as written; all 80 in ~8 min, the 12 miners ones most of it, since their belts take minutes of game time to fill). Also run by `tests/test_spatial.py` (`uv run --with pytest pytest -q tests`) |

    .venv/bin/python spatial/check_tasks.py [--base] [task ...]

Replay a recorded attempt (it re-runs the calls on its own grader and checks each result against the record):

    .venv/bin/python spatial/replay.py watch spatial/results/<run>/<task>-<n>.json [...]   # then join <host>:34299
    .venv/bin/python spatial/replay.py export spatial/results/<run>/<task>-<n>.json        # -> spatial/replays/
