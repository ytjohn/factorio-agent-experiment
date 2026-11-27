# spatial/: short building tasks graded by Factorio

Design: [docs/spatial-tasks.md](../docs/spatial-tasks.md).

| File | What |
|---|---|
| `instance.py` | A grader Factorio of its own (base game, no mods, ports 34297/27315, write-data in `.runtime/`), driven over RCON; the game stays paused between steps |
| `task.py` | Load a task, set it up on a fresh surface, apply placements (errors as the game would refuse them), run, grade |
| `views.py` | What the model sees: JSON or a text grid with a legend and an entity list |
| `tasks/*.toml` | The tasks, each with a reference solution and wrong ones |
| `check_tasks.py` | The grader's own test: every reference passes, every wrong solution fails (all 8 tasks in ~13 s) |

    .venv/bin/python spatial/check_tasks.py [task ...]
