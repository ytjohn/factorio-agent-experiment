# Training data from graded attempts

Every spatial and workshop attempt is graded from a fresh rebuild, so the results are objectively scored multi-turn
tool-use conversations. `export.py` turns them into files for supervised fine-tuning (SFT) and reinforcement
learning (RL).

| file | what |
|---|---|
| `export.py` | the export; writes `training/data/<name>/` (kept out of git, like the transcripts it is made from) |
| `render_heads.py` | rebuilds the start of a conversation with the harness code that made it (export.py runs it) |
| `sft.py` | LoRA fine-tuning of Qwen4 on the SFT files with Unsloth, reporting to W&B; `--check` encodes only |
| `serve.sh` | on flo: switches the llama-server between the base and a run's adapter (`base`, `<run>`, `status`, `stop`, `logs`) |
| `wandb_evals.py` | logs graded runs to W&B Weave as evaluations (project `factorio`) |
| `models.toml` | what each model alias in the results is (model, quant, where it ran); names models in W&B |

```
.venv/bin/python training/export.py --name all --tokenizer http://axel:8000
.venv/bin/python training/export.py --name qwen4 --models qwen4 --test-tasks w6-green-science
uv run --with transformers --with tiktoken --with xgrammar training/sft.py --check --tokenizer <Qwen4 checkpoint dir>
uv run training/wandb_evals.py --since 20261212                  # dry run; add --push under doppler to send
```

The W&B key is `WANB_API_KEY` in Doppler (ytnoc/prd); the scripts take it or `WANDB_API_KEY`:
`doppler run -p ytnoc -c prd --only-secrets WANB_API_KEY -- uv run training/wandb_evals.py --push`.

## The files

- **`sft-train.jsonl`, `sft-test.jsonl`**: the passing attempts, one chat example per line:
  `{"messages": [...], "tools": [...], "meta": {...}}`. `messages` is the OpenAI chat format (system, user,
  assistant with `tool_calls`, tool) that Unsloth's and most trainers' chat templates take. Each assistant message
  has its own thinking as `reasoning_content`; Qwen4's template renders it in `<think>` on every turn, so every
  turn's thinking is trained. An example ends on the model's last turn. `reasoning_effort` is the level to render
  it under (pass it as the template's `reasoning_effort`): Qwen4's template opens with "Reasoning effort is set to
  ...", and says high when none is given. `--effort` sets one level for all examples (default low, how
  axel-qwen4 is played), or `row` for the level each attempt was sent. `tools` is the tool list as sent; it is `null`
  for one-shot spatial attempts, which had none.
- **`trajectories.jsonl`**: every graded attempt, passed or not, in the same form plus `reward` (1 passed, 0 not).
  `meta.checks_ok` / `meta.checks` give a partial score if wanted. Use it for RL baselines, rejection sampling and
  preference pairs (a pass and a fail on the same task).
- **`tasks.jsonl`**: the tasks and variants with their split: what an RL run rolls out on. The reward for a new
  rollout is the harness's own grade (`spatial/run.py`, `workshop/run.py`).
- **`report.md`**: counts by model and split, what was left out and why, and token lengths.

`meta` on each example: harness, task, base, variant, split, model, passed, checks_ok/checks, arm, mode, memory,
effort sent, turns, prompt hash, commit, run, repeat, how the head was got (`recorded`, `rebuilt (working tree)` or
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

## Fine-tuning (`sft.py`)

Each example is encoded with Qwen4's own chat encoder (`encoding_qwen4.py` in the checkpoint, loaded with
`trust_remote_code`), which returns the token ids and the loss labels together. Only the model's turns are trained:
its thinking, text and tool calls, not the system prompt, the views or the tool results (about 53% of the tokens).
Every turn's thinking is kept in the history (`preserve_thinking`). In play only `--memory keep` (spatial) sends
it back; the none and notes modes drop it, so the model saw its earlier turns with an empty `<think></think>`. For
those attempts the training history shows thinking the model didn't see when it played. Examples longer than `--max-len`
are left out rather than cut, since a cut attempt no longer ends where it passed; so are examples the encoder
can't render (a tool call cut off at the token cap and retried).

With the 2026-12-12 export at `--max-len 16384`: 796 train and 71 test examples, 5.3M tokens, 2.8M trained.
Mostly Flash-Next (362) and GLM (189); Qwen4's own passes are 147, most of them workshop (its spatial passes run
long). `--models` narrows the sources; `--harness` one harness.

The defaults follow Unsloth's Qwen4 guide: LoRA rank 16 on attention (`--experts` adds the routed experts), NF4
experts (`--quant nf4`, about 42 GB at 1k tokens on Unsloth's numbers; memory grows with length, so measure on the
box before a long run), lr 2e-4, batch 1 with 4-step accumulation. The adapter goes to `training/runs/<name>/`;
`--gguf` also saves it as a GGUF LoRA for llama.cpp's `--lora`, so the base GGUF plus the adapter can be played
through the harness and compared with the base alone on the same server.

### Where it runs (since 2026-12-23)

The repo, the graders' Factorio headless and the transcripts are on flo (`~/projects/factorio-agents`), next to the
training and the llama-server, so a train, serve, evaluate round needs no other host. One model is in memory at a
time: stop the server before a training run, and start it again on the new adapter after.

```
training/serve.sh stop                                  # free the memory for sft.py
training/serve.sh qwen4-sok-R                           # base + that run's GGUF LoRA, alias flo-qwen4-q8-sok-R
training/serve.sh base                                  # the base alone, alias flo-qwen4-q8
OTARI_BASE_URL=http://localhost:8090/v1 .venv/bin/python sokoban/run.py --model flo-qwen4-q8-sok-R ...
```

`serve.sh` takes the alias as a second argument where a results name differs from the default
(`qwen4-8k-think flo-qwen4-q8-sft-8k-think`). It looks for a run under `training/runs/`, then `~/factorio-train/runs/`
(the runs made before the move).

### On flo (2026-12-12)

flo (Strix Halo, gfx1151, 112 GiB for the GPU) trains with the Python of Unsloth Studio's install
(`~/.unsloth/studio/unsloth_studio`: Unsloth 2026.12.8, torch 2.11 ROCm 7.13), with newer packages put ahead of it
on `PYTHONPATH` from `~/factorio-train/pylib`, so Studio itself is untouched: transformers 5.27.1 (Unsloth refuses
Qwen4 below 5.26, though its metadata caps transformers at 5.18), huggingface-hub 2.7, tokenizers 0.23, kernels
0.19, datasets 5.2, plus wandb and xgrammar (Qwen4's tokenizer code imports it). The base is the BF16 checkpoint
Qwen/Qwen4-35B-A3B (114 GB, its 20B n-gram table included), loaded with NF4 experts in about 25 s.

`--probe` (one forward and backward pass per length, NF4, attention LoRA, 32.6M trainable):

| tokens | peak allocated | one step |
|---|---|---|
| 4k | 27.1 GiB | 35 s |
| 8k | 40.2 GiB | 88 s |
| 16k | 47.7 GiB | 160 s |
| 32k | 53.4 GiB | 1,189 s |

About 100 tokens/s up to 16k; past that attention dominates (no Flash Attention on this GPU, xFormers instead).
The process's own footprint is much larger than the peak allocated: about 84 GB of GTT during the 4k run (PyTorch's
cache and the loader's buffers), so check free memory before a long-context run.

First run, `qwen4-4k-first` (4k cap: 255 examples, mostly the early spatial tasks and W0-W2; 1 epoch, 64 steps,
52 min): train loss about 0.47 throughout, test loss (4 examples) 0.393 at step 40 and 0.388 at the end. The
adapter and its GGUF LoRA (`Qwen4-35B-A3B-lora-q8_0.gguf`, 60 MB) are in `~/factorio-train/runs/`.

### First evaluation: `qwen4-4k-first` against its base (2026-12-12)

Both served by flo's llama.cpp (Unsloth's ROCm build, v1.1.1-dev b13146): Qwen4-35B-A3B Q8_0 with its MTP draft
head, 2 slots of 131k, `--jinja`; the adapter as `--lora` (its GGUF, applied: a greedy reply changes with the
adapter's scale). Spatial grid, loop, notes, effort low, the shift variants x3. Models `flo-qwen4-q8` and
`flo-qwen4-q8-sft-4k-first`; rows 20261212T143328/143331/153604/153607 (base) and T181741/181743/195053/195055.

| set | base | with adapter |
|---|---|---|
| early (belt-straight, belt-turn, inserter-feed, underground-obstacle, port-underground, power-drills, sideload-lane) | 19/21 | 13/21 |
| splitters (both-lanes, filter, split, merge, split-4, merge-4) | 8/18 | 1/18 |

The adapter made Qwen4 skip its thinking. Thinking per assistant turn, from the transcripts:

| | turns with none | median chars | first turn median |
|---|---|---|---|
| base, early | 33% | 249 | 1,126 |
| adapter, early | 67% | 0 | 912 |
| base, splitters | 39% | 273 | 7,294 |
| adapter, splitters | 78% | 0 | 6,956 |

It still plans on the first turn, then acts without thinking: median 6 turns per early attempt against 3, 19 resets
against 6, 3 attempts at the 30-turn cap against 1.

Not the serving: Qwen4's reference encoder (training) and llama.cpp's template (serving) render the same training
conversation identically, apart from the generation prompt llama.cpp appends. The data: at low effort Qwen4 often
closes `<think>` at once (its own recorded turns have no thinking 28-46% of the time; GLM's 36%, perhaps partly
thinking OpenRouter didn't return), and the encoder trains the closing `</think>`. So every empty-thinking turn
teaches skipping, the cheapest habit to learn, and the 4k set is mostly short follow-up turns.

For the next run: leave turns without thinking out of the loss (kept as context), drop GLM's passes, and report
thinking per turn and the empty-turn rate for the training set and for evaluations.

### Second run and the thinking the harness drops (2026-12-13)

`qwen4-8k-think`: `--max-len 8192 --exclude-models or-glm-flash`, empty-think turns out of the loss (skip-turn): 377
train / 33 test examples, 1.9M tokens, 95 steps, about 4 h; test loss 0.598 at step 30, 0.589 at 90.

While checking why Qwen4 skips thinking, it turned out the harness never sent a turn's thinking back: in memory none
and notes the model sees each earlier turn of its own as an empty `<think></think>`, and copies it. `--memory keep`
(spatial) sends it back as `reasoning_content`, which is how Qwen4's interleaved thinking is meant to run. Same tasks
as before, shift variants ×3, flo llama.cpp Q8_0, effort low; errors are attempts the grader didn't count (mostly a
history past a slot's 131k context, a couple of llama-server 500s on a cut-off tool call):

| setup | set | passed | errors | turns without thinking | median thinking chars | median turns |
|---|---|---|---|---|---|---|
| base, notes | early | 19/21 | 0 | 33% | 249 | 3 |
| base, notes | splitters | 8/18 | 0 | 39% | 273 | 15.5 |
| **base, keep** | early | 17/20 | 1 | 15% | 485 | 3 |
| **base, keep** | splitters | **12/17** | 1 | 6% | 627 | 11 |
| 4k adapter, notes | early | 13/21 | 0 | 67% | 0 | 6 |
| 4k adapter, notes | splitters | 1/18 | 0 | 77% | 0 | 13 |
| 8k adapter, notes | early | 19/21 | 0 | 35% | 151 | 3 |
| 8k adapter, notes | splitters | 4/17 | 1 | 60% | 0 | 21 |
| 8k adapter, keep | early | 18/19 | 2 | 0% | 2460 | 3 |
| 8k adapter, keep | splitters | 6/14 | 4 | 0% | 2570 | 10.5 |

- The biggest gain is from the harness, not the training: the base with `keep` passes 12/17 splitters against 8/18.
- Leaving the empty-think turns out of the loss repaired the early tasks (19/21, level with the base); the splitters are
  still behind, and under notes memory the adapter falls back into unthought `place` loops in long attempts.
- With `keep` the 8k adapter always thinks, ten times as much as the base; long attempts outgrow the context (4 of
  18 splitter attempts) and run up to 90 minutes. Its training data has thinking on every turn of the history and
  long thoughts from stronger models, so it overshoots once the history shows it.
- Next: collect passes from the base under `keep` (Qwen4's own play, in the format it would be trained on) and train
  on those, with a length budget on thinking or a cap on kept history.

## Evaluations in W&B (`wandb_evals.py`)

One Weave evaluation per results file. The model is named from `models.toml` with the harness settings, e.g.
"Qwen4-35B-A3B FP8 @axel vLLM / jobs-mem-notes"; the alias, quant and host are its metadata. The dataset is the
set of tasks the run attempted (`<harness>-<n>tasks-<hash>`), so runs on the same tasks line up under
Evals -> Compare. Each attempt is a prediction (example id the task, trial index the repeat) with scores `passed`
and `checks` (the fraction of grade checks met); its output is the row's stats (turns, tokens, time, ...), and the
summary has the token and time totals. Weave records no token usage of its own for results logged afterwards.

**Factorio and Sokoban in one project (2026-12-14).** Both go to ytjohn-coreweave/factorio, kept apart by what a
run tested and what its model was trained on, because the transfer test puts Sokoban-trained adapters on Factorio
tasks next to the base:

- Evaluations: attribute `environment` (`factorio` for spatial and workshop, `sokoban`) and `trained_on` (model
  metadata from `models.toml`: `none`, `factorio`, `sokoban`). Sokoban evaluations are one per run and stage,
  named `sokoban/<run>/<stage>`, with datasets `sokoban-<stage>-<n>puzzles-<hash>` (one-shot and agent runs on a
  stage share it) and scores `solved` and `deadlocked`. Train-split Sokoban runs (S-R sampling) aren't logged.
- Training runs (`sft.py`): group and tag `train:<domain>` (`factorio`, `sokoban`, from the data's harness) and
  job type `sft`; the domain is also in the run config as `train_domain`.

Runs already logged are listed in `training/data/wandb-logged.json` and skipped, so after new runs
`wandb_evals.py --push` adds just those.
