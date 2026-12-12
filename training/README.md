# Training data from graded attempts

Every spatial and workshop attempt is graded from a fresh rebuild, so the results are objectively scored multi-turn
tool-use conversations. `export.py` turns them into files for supervised fine-tuning (SFT) and reinforcement
learning (RL).

| file | what |
|---|---|
| `export.py` | the export; writes `training/data/<name>/` (kept out of git, like the transcripts it is made from) |
| `render_heads.py` | rebuilds the start of a conversation with the harness code that made it (export.py runs it) |

```
.venv/bin/python training/export.py --name all --tokenizer http://axel:8000
.venv/bin/python training/export.py --name qwen4 --models qwen4 --test-tasks w6-green-science
```

## The files

- **`sft-train.jsonl`, `sft-test.jsonl`**: the passing attempts, one chat example per line:
  `{"messages": [...], "tools": [...], "meta": {...}}`. `messages` is the OpenAI chat format (system, user,
  assistant with `tool_calls`, tool) that Unsloth's and most trainers' chat templates take. Each assistant message
  has its own thinking as `reasoning_content`. A Qwen template shows it for the last turn only, the way the model
  saw its own history. An example ends on the model's last turn. `tools` is the tool list as sent; it is `null`
  for one-shot spatial attempts, which had none.
- **`trajectories.jsonl`**: every graded attempt, passed or not, in the same form plus `reward` (1 passed, 0 not).
  `meta.checks_ok` / `meta.checks` give a partial score if wanted. Use it for RL baselines, rejection sampling and
  preference pairs (a pass and a fail on the same task).
- **`tasks.jsonl`**: the tasks and variants with their split: what an RL run rolls out on. The reward for a new
  rollout is the harness's own grade (`spatial/run.py`, `workshop/run.py`).
- **`report.md`**: counts by model and split, what was left out and why, and token lengths.

`meta` on each example: harness, task, base, variant, split, model, passed, checks_ok/checks, arm, mode, memory,
turns, prompt hash, commit, run, repeat, how the head was got (`recorded`, `rebuilt (working tree)` or
`rebuilt (<commit>)`), and tokens (with `--tokenizer`).

## The split

Spatial attempts on the held-out variants (`--test-variants`, default `shift`) go to test. A model trained on the
base, mx and my layouts is tested on the shifted ones, to tell learning the task from memorising coordinates. The
workshop has no variants yet, so hold out whole tasks there with `--test-tasks`.

## Whose attempts

All models but Claude by default (`--models` narrows it; `--include-claude` adds Claude). Anthropic's terms bar
using Claude's outputs to train a competing model. A model also learns more from its own passing attempts than from
another model's, since they are what it already does (rejection sampling, or expert iteration).

## The start of the conversation

Since 2026-12-11 each attempt record keeps its `head`: the system message, the first user message (the starting
view) and the tools, as sent. Older records kept only the model's side. For those, `render_heads.py` runs a
checkout's own `run_loop` with a stand-in model that keeps what the first call sends and stops. The candidates are
the commits, from the row's own forward, that make the row's prompt hash and have its task, then the working tree
(runs are often made on uncommitted code that is committed just after). The first that passes the check below is
used. Old commits are unpacked under `training/.snapshots/`, code only.

**Checking a rebuilt start.** The prompt hash covers the prompt text, not the task files. A task can change
between commits that make the same hash. One W1 attempt rebuilt with the wrong task's machines this way. So each
rebuilt start is checked against the attempt itself: the fixed entities shown in its later views must match the
rebuilt start's. Those are the given spatial entities, and the workshop machines and chests with their ids, names
and positions. On a mismatch the next code version with that hash is tried.

Some attempts never looked: they placed and submitted. For those, the start is rendered with every candidate version
and counted as checked if they all agree. Starts that can't be checked are left out unless `--unverified`, and the
report counts them.

The export of 2026-12-11 (all models but Claude), from 2,432 graded attempts:

| | attempts |
|---|---|
| start recorded (one-shot, or made since the head was recorded) | 259 |
| start rebuilt and checked against later views | 1,742 |
| start rebuilt, no later view, every candidate version agrees | 138 |
| left out: no commit makes the prompt (Nov 29-30 jobs runs on uncommitted code) | 80 |
| left out: the prompt existed only before its task was committed | 18 |
| left out: rebuilt start can't be checked | 195 |

That gives 1,109 SFT train and 133 test examples, and 2,139 trajectories.

**Lengths** with Qwen4's chat template: of 1,242 passing attempts, 1,015 fit in 32k tokens and 1,161 in 64k.
