# Sokoban: Training Transferable Spatial Reasoning

**Status:** Proposed experiment / implementation brief  
**Target model:** Qwen4-35B-A3B (original, unadapted checkpoint)  
**Training host:** Flo, using the existing Unsloth training environment  
**Evaluation:** Text-based Sokoban and the existing Factorio agent benchmark

## 1. Objective

Determine whether a language model can acquire spatial reasoning skills in a simple, deterministic environment and transfer those skills to a more complex environment it was not fine-tuned on.

The immediate experiment is to train Qwen4 on Sokoban, establish whether it improves at solving previously unseen Sokoban puzzles, and then evaluate that same Sokoban-trained model against Factorio.

The desired outcome is not merely a model that is good at Sokoban. It is evidence that skills such as coordinate tracking, route planning, anticipating future states, respecting constraints, and avoiding irreversible mistakes can be developed independently of a particular game's domain knowledge.

**Factorio is the independent examination, not the classroom.** No Factorio trajectories should be included in the primary Sokoban training experiment. Existing Factorio adapters are useful comparison models, but should not be the starting point for the primary training run.

### Research questions

1. Can solver-generated supervised fine-tuning (SFT) data improve Qwen4's performance on unseen Sokoban puzzles?
2. Does that improvement transfer to existing Factorio spatial and workshop tasks, particularly splitter and belt-routing tasks?
3. Does teaching state transitions and counterfactual consequences work better than simply demonstrating successful actions?
4. Can we improve spatial reasoning without sacrificing tool use, reasoning continuity, or other existing capabilities?

## 2. Motivation and existing results

The existing Factorio experiment has already produced hundreds of successful trajectories and two initial Qwen4 LoRA adapters on Flo. The initial fine-tuning results have not established a performance improvement. A change to the inference harness's memory behavior has shown a more promising association with success than the adapters themselves.

Reported overnight results:

| Setup | Early tasks | Splitters | Not counted | Turns without thinking |
| --- | ---: | ---: | ---: | ---: |
| Base, `notes` | 19/21 | 8/18 (44.4%) | 0 | 33–39% |
| Base, `keep` | 17/20 | 12/17 (70.6%) | 2 | 6–15% |
| 4k adapter, `notes` | 13/21 | 1/18 (5.6%) | 0 | 67–77% |
| 8k adapter, `notes` | 19/21 | 4/17 (23.5%) | 1 | 35–60% |
| 8k adapter, `keep` | 18/19 | 6/14 (42.9%) | 6 | 0% |

The `keep` harness preserves previous turns' thinking; `notes` substitutes a more compact memory representation. These are reported results, not a controlled significance test. Sample sizes are small, excluded attempts vary by run, and training, reasoning behavior, and harness configuration may interact. More thinking by itself is clearly not sufficient to guarantee a better outcome.

Sokoban provides a complementary training environment with important advantages:

- No game server, vision model, RCON, crafting recipes, or external world state is needed.
- A compact state can be represented entirely in text.
- The rules and transition function are deterministic.
- A classical solver can establish solvability, generate successful demonstrations, and sometimes prove that a particular move makes success impossible.
- The training data does not depend on another LLM's reasoning or stylistic habits.
- Thousands of novel examples can be generated at low environment-compute cost, even though LLM training and evaluation still have real costs.

## 3. Environment design

Implement a small standalone, deterministic Sokoban engine. Use Python (decided 2026-12-13): the spatial harness, `training/sft.py` and `training/wandb_evals.py` are Python, and the engine and solver feed the exporter directly. Keep the engine independent of model providers and inference frameworks.

### 3.1 Rules

- The environment is a rectangular grid of walls and traversable tiles.
- The player can move one tile north, south, east, or west per action, written `N`, `S`, `E`, `W` (the compass words the Factorio harness uses, rather than U/D/L/R).
- A player may push one adjacent box if the tile beyond it is empty and traversable.
- Boxes cannot be pulled, pushed diagonally, or pushed into walls or other boxes.
- Goals are traversable floor tiles.
- The puzzle is solved when every box occupies a goal. Use equal numbers of boxes and goals for this experiment.
- Invalid actions do not change the board.
- Legal actions can produce an unsolvable state. The runtime must not prevent a move merely because it is a bad idea.

Use `(x, y)` coordinates, with `(0, 0)` at the upper-left, `x` increasing rightward and `y` increasing downward. Make this convention explicit in prompts and APIs.

### 3.2 Text observation

The initial implementation should be entirely text-based. The following board is a deliberately small example of indirect routing:

```text
   0123456
0  #######
1  # .   #
2  # #   #
3  # $   #
4  # @   #
5  #######

# wall       (space) floor
@ player     $ box
. goal       * box on goal
+ player on goal

Player: (2,4)
Boxes: [(2,3)]
Goals: [(2,1)]
Moves: 0
Pushes: 0
```

The player cannot simply push north because the wall at `(2,2)` blocks the box. A valid solution is `WNESENNENW` (10 moves, 4 pushes): push the box east, route around it, push it north twice, then push it west onto the goal. The agent must move the box away from its target before reaching it.

Represent floor internally as a tile type, not ambiguous whitespace. Serialize ASCII boards consistently, preserve row widths, sort coordinate arrays deterministically, and retain goal tiles underneath players and boxes. An optional coordinate-only observation variant can be used in later ablations; the first benchmark should expose both the grid and explicit coordinates.

### 3.3 Agent interface

Expose only the primitives needed to interact with the environment:

| Tool | Input | Output |
| --- | --- | --- |
| `observe` | None | Board, coordinates, counters, solved flag |
| `move` | Direction string, e.g. `WNE` | Resulting observation and execution details |
| `status` | None | Moves, pushes, invalid action count, solved flag |

`move` accepts `N`, `S`, `E`, `W`. Support bounded batches (configurable; initially up to 8 primitive moves per call). Execute sequentially, stop on the first invalid move or solved state, and report the executed prefix, failed direction if any, and remaining unexecuted actions. Do not silently retry or correct the model's sequence. An invalid action consumes an attempt budget even if the board does not change.

For the one-shot benchmark, allow a longer complete sequence to be submitted in a single response and executed using the same transition engine. Define primitive-action budgets separately from tool-call and token budgets.

**Do not expose a solver, shortest-path finder, legal-push enumerator, goal-assignment algorithm, deadlock detector, undo, or reset to the model in the primary benchmark.** Those belong to the evaluator or data generator. A future assisted benchmark may expose them, but must be reported separately.

A deadlocked board should not be announced to the model in the standard environment. The evaluator can record deadlock information independently; otherwise the runtime becomes an oracle unavailable in Factorio. Unless the puzzle is solved, finish the run when the agent stops, the configured budget is exhausted, or a harness failure occurs.

## 4. Evaluation modes

Implement two complementary modes using the same underlying puzzles.

### Mode A — One-shot planning

The model receives the initial board, rules, and a request to produce a complete move sequence. It may reason before answering, but receives no intermediate observations or feedback. The harness executes the sequence and scores the resulting state.

This measures internal state simulation, anticipation, and multi-step planning. It is useful as a diagnostic, but not the closest match to Factorio.

### Mode B — Embodied agent (primary)

```text
Observe current board
    -> model reasons and selects action(s)
    -> engine executes action(s)
    -> engine returns resulting observation
    -> repeat until solved or budget exhausted
```

The agent can observe intermediate states and revise its plan. The evaluator retains the full action and observation history. This measures grounded spatial reasoning, persistent state management, tool use, and recovery from nonfatal mistakes.

Use the same reasoning-history policy for baseline and trained models. Start with a `keep`-style policy consistent with the Factorio harness, where supported by the model's chat template. Run `notes` as a separate ablation only after establishing the primary results. Record exactly how reasoning is serialized and replayed.

Optional later diagnostic: distinguish player navigation from box-level planning by providing a proposed-push interface that performs walking automatically. This changes the task and must not be mixed with the primary benchmark.

## 5. Progressive workshop curriculum

Build a family of tasks rather than a single puzzle collection. Each level introduces or stresses a particular capability. Use the solver to validate the actual difficulty; the numbers below are starting design targets, not hard definitions or established difficulty ratings.

| Stage | Capability | Example task structure | Indicative optimal pushes |
| --- | --- | --- | ---: |
| S0 — State tracking | Coordinate and rule comprehension | No-box navigation diagnostics; predict individual move outcomes and identify invalid actions | N/A |
| S1 — Basic manipulation | Correct movement and pushing | One box, one goal, simple unobstructed room | 1–3 |
| S2 — Indirect routing | Repositioning and planning detours | Wall or obstacle forces a box to move away from its goal | 3–8 |
| S3 — Deadlock avoidance | Future consequence prediction | Plausible but fatal pushes into corners, constrained wall segments, or blocked corridors | 4–12 |
| S4 — Multiple objectives | Assignment and sequencing | Two or three interchangeable boxes and goals; distinguish good assignments from inefficient ones | 6–20 |
| S5 — Dependencies | Ordering and staging | Boxes obstruct one another, shared corridors, intermediate staging areas, temporarily vacated goals | 10–30 |
| S6 — Long-horizon planning | Maintaining a coherent plan across many actions | Larger warehouse with several boxes, bottlenecks, and interacting subproblems | 20+ |

S0 is a diagnostic suite rather than a normal completion-scored Sokoban puzzle. Score its navigation and transition-prediction tasks independently.

Maintain a few hand-authored, solver-validated smoke-test boards per stage and many generated boards per stage. Start training with small S1–S3 instances and expand toward S4–S6 as held-out performance improves. Keep training difficulty balanced: do not let thousands of trivial one-push examples swamp the harder tasks.

Difficulty is not synonymous with board size or number of pushes. Also record necessary walking, number of plausible alternative pushes, forced detours, goal assignment ambiguity, and dependencies between boxes. Some of these are heuristics, not exact measures of reasoning difficulty.

## 6. Procedural generation and ground truth

### 6.1 Generate solvable, novel puzzles

Avoid relying exclusively on public Sokoban level packs, which may have appeared in model pretraining.

1. Generate a seeded floor plan with rooms, walls, corridors, and goal locations.
2. Place boxes on goals to construct a solved board.
3. Starting from a valid player location, scramble the puzzle using legal reverse transitions (reverse pushes / pulls) and reverse-compatible player walks.
4. Preserve the reverse action trace as a candidate forward solution. Re-execute its inverse from the scrambled board using the normal engine to verify solvability.
5. Run the reference solver to establish solution quality and difficulty.
6. Reject malformed, trivial, duplicate, or out-of-budget puzzles; assign accepted puzzles to appropriate stages.

Reverse-push generation ensures a solution exists only if each reverse transition is genuinely the inverse of a legal forward transition and the reconstructed path verifies. Do not treat an arbitrary box shuffle as a solvability guarantee.

Random reverse play mostly produces easy puzzles: boards where boxes obstruct one another (S4–S5) rarely appear by chance. Generate many candidates per stage and keep them by solver measures (minimum pushes, forced detours, goal-assignment ambiguity, box interactions), or start from hand-made room templates with corridors and staging areas.

Use a versioned generator and reproducible seeds. Record geometry, goals, starting state, solver version, and generation parameters. Deduplicate by canonical state and, where practical, board symmetries (rotations, reflections, and equivalent box orderings).

### 6.2 Reference solver

Start with exact search on small boards. A push-state BFS or A* solver can search over box placements and player reachability, while shortest-path search reconstructs the player's walks between pushes. For minimum-push scoring, equivalent player positions within a reachable region may be canonicalized. For minimum-total-move scoring, retain enough positional information to optimize walking as well.

The solver should return:

- `solved`, `proven_unsolvable`, or `unknown_budget_exhausted`;
- a verified legal primitive-action solution when one exists;
- push count and total movement count for that solution;
- an explicit optimality flag for the objective actually proved;
- optional state annotations and alternative actions for training data generation.

The preferred first objective is minimum pushes. Do not label a push-optimal solution as move-optimal unless the latter is independently proved. Do not label a solver timeout as an unsolvable state. Use only proved or independently verified assertions as ground truth in training data.

For counterfactuals, classify a legal successor state as solvable or unsolvable only when established by the solver (or a sound deadlock rule). An unknown successor is not a negative label.

### 6.3 Dataset partitioning

Split at the puzzle family / layout level before generating trajectories or augmentations, not at the individual transition level. All states, transformations, alternative solutions, and counterfactuals originating from the same puzzle family belong to the same split.

Suggested initial partitions: 80% training, 10% development, 10% held-out test, by family. Include an additional out-of-distribution test with new generator templates or larger dependency structures. Freeze test manifests before training; use development data for model and hyperparameter selection. Report contamination checks and acknowledge that pretraining overlap with generic Sokoban knowledge cannot be ruled out.

## 7. Training data design

Preserve a canonical, model-independent JSONL representation of episodes, observations, actions, and solver annotations. Derive model-specific conversational SFT examples from that canonical data rather than storing Qwen control tokens as the source of truth.

Generate data using the reference solver rather than relying on successful LLM runs. There should be no need to ask Claude or a hosted model to solve thousands of puzzles.

### Dataset A — Successful actions / imitation

For each verified solution, serialize an episode as a sequence of board observations, assistant actions, and actual engine responses. Use a consistent structured tool-call schema compatible with the agent harness. Optionally derive one-decision examples containing the relevant history and the next optimal action.

Illustrative single-decision export (exact Qwen tool-call rendering belongs in the model-specific exporter):

```json
{"messages":[{"role":"system","content":"Solve the Sokoban puzzle. Use N,S,E,W. Boxes can be pushed, not pulled."},{"role":"user","content":"Board:\n#######\n# .   #\n# #   #\n# $   #\n# @   #\n#######\nPlayer (2,4); box (2,3); goal (2,1). Choose a move sequence."},{"role":"assistant","content":"WNE"}]}
```

The action sequence places the box at `(3,3)` by pushing it east. It is one valid first segment of a solution, not a complete solution. For real embodied examples, prefer structured assistant tool calls and tool responses; the plain action string is also useful for a text-only baseline.

This dataset tests whether imitation of verified decisions is sufficient. With reasoning-capable models, action-only SFT may change the propensity to produce thinking, so evaluate it explicitly rather than assuming it preserves reasoning behavior.

### Dataset B — Grounded spatial reasoning

Attach short, verifiable state descriptions and subgoals to successful actions. Generate these from solver paths and transition geometry using templates or deterministic annotations.

Example annotation for the board above:

```text
The tile (2,2) is a wall, so a northward push is blocked.
To push the box east, stand at (1,3).
The path from (2,4) to that position is W,N.
Pushing east moves the box from (2,3) to (3,3).
Action: WNE
```

Possible annotation types:

- Coordinate and occupancy facts.
- Required player stance and path to that stance.
- Planned box movement and predicted post-action state.
- Short subgoals derived from a verified solution.
- Why an alternative move is blocked or provably unsolvable.
- Remaining optimal push distance, only where proved (prefer omitting this from ordinary agent observations).

Avoid inventing free-form reasoning traces that merely rationalize a solver answer. Every material assertion should be backed by geometry, simulated transitions, or verified solver results. Distinguish local facts from global solvability claims. Use the target model's native reasoning format where supported; do not accidentally train internal reasoning tags as normal visible response text.

### Dataset C — Counterfactual spatial reasoning

Generate questions about alternative actions and their consequences. This may be the most relevant dataset for transfer to Factorio, because it emphasizes predicting effects rather than memorizing a successful route.

For example, in the same board, pushing the box west from `(2,3)` to `(1,3)` is legal if the player stands at `(3,3)`. It places the box against the left boundary. The box cannot subsequently be pushed east because there is no traversable tile on its west side; the only goal is at `x=2`. This successor is therefore unsolvable.

Question families:

- Is this proposed action legal? Why or why not?
- Where will the player and each box be after this action sequence?
- Which stance is required to push this box in the desired direction?
- Which alternative leads to a provable deadlock?
- Can the puzzle still be solved after a proposed action?
- Which of two solvable actions requires fewer remaining pushes, when proven?
- Why must an obstruction be moved before another box can reach its goal?

Include legal-but-bad actions, illegal actions, and multiple equally good actions. Do not classify all moves outside a single solver-selected path as wrong. Verify every counterfactual by simulation and, where relevant, exact search.

### Dataset D — Mixed curriculum (later)

Combine successful actions, grounded annotations, and counterfactual examples. Balance stages and question types. Include verified recovery trajectories starting from nonoptimal but still solvable states. A failed or deadlocked episode may supply labeled diagnostic examples; it should not be exported as a successful demonstration.

For initial experiments, keep separate A/B/C exports so that their effects can be measured independently. Dataset D is a follow-up, not a prerequisite.

### 7.1 Canonical episode metadata

Minimum fields:

```text
schema_version, puzzle_id, family_id, generator_version, seed, stage, split
initial_state, rules_version, solver_version, solver_status
solution_actions, solution_pushes, solution_moves, optimality_objective
transitions[]: observation_before, action, observation_after, execution_status
annotations[]: type, statement, evidence, verification_status
```

Persist the full solver solution and annotations in the source dataset, but never leak them into evaluation observations. Maintain a data manifest with counts by split, stage, example type, token length, and source puzzle family.

### 7.2 Where the reasoning goes (decide before exporting)

Qwen4 is a thinking model, and the Factorio runs showed what training on turns without thinking does: the 4k adapter stopped thinking on 67–77% of turns. This has consequences for each dataset:

- **Dataset A** has actions and no thinking. Under `sft.py`'s default (`--empty-think skip-turn`) its turns are excluded from the loss, so it would train nothing; with any setting that trains them, it teaches the model to skip thinking. Dataset A is therefore only meaningful with thinking supplied from somewhere.
- **Dataset B** annotations can go into the thinking block (template-made thinking) or into visible text with the thinking left as the model's own. Template thinking is very unlike Qwen4's natural thinking; the model may learn to think in those templates, which could hurt Factorio more than any spatial gain helps. Each export records which placement it uses.
- **Dataset R (rejection-sampled own attempts).** Sample the base model on training puzzles and keep only the attempts the engine shows solved (optionally only those within a push-efficiency bound). The data still comes from no other model, it keeps Qwen4's own way of thinking, and it leads directly into RL (§11). A thinking-length cap applies, because the 8k Factorio adapter thought about ten times as much as the base under `keep`.

The primary comparison is S-R against S-B (annotations as thinking).

## 8. Training plan on Flo

Use the existing Unsloth environment and Qwen4 training pipeline as the foundation. Save new adapters independently of the existing Factorio adapters.

The first Sokoban adapter must start from the original Qwen4-35B-A3B checkpoint, not from `qwen4-4k-first`, `qwen4-8k-think`, or a merge containing either adapter. Pin the exact base revision and tokenizer. Preserve an unmodified baseline and the existing Factorio adapter directories.

### Initial runs

| Run | Initialization | Training data | Purpose |
| --- | --- | --- | --- |
| B0 | Original Qwen4 | None | Baseline |
| F4 / F8 | Original Qwen4 + existing adapters | Existing Factorio runs | Optional reverse-transfer diagnostic; no new training |
| S-A | Original Qwen4 | A: verified action demonstrations | Establish basic learnability |
| S-B | Original Qwen4 | B: grounded spatial reasoning + actions | Test explicit spatial structure |
| S-R | Original Qwen4 | R: base's own engine-verified solved attempts | Learn from own thinking; bridge to RL |
| S-C | Original Qwen4 | C: counterfactuals, optionally with matched action examples | Test consequence prediction |
| S-D | Original Qwen4 | Balanced mixed curriculum | Follow-up after initial results |

Do not start with a large hyperparameter sweep. First verify the training-to-export-to-evaluation loop on a small batch of puzzles. A reasonable pilot is 100–300 distinct training puzzles with several held-out families, followed by roughly 1,000–5,000 training puzzles if the pilot demonstrates learnability. These counts are planning targets, not minimum requirements or claims about training capacity on Flo.

Use the successful local Qwen4 LoRA configuration as a starting point. Hold LoRA rank, target modules, optimizer, learning rate, context policy, and base revision constant when comparing data variants where practical. Compare equivalent puzzle sets and report the actual number of supervised tokens and optimizer updates; grounded reasoning examples may naturally contain more tokens than action-only examples.

### 8.1 Reasoning and sequence length

- Measure actual tokenized lengths with Qwen4's tokenizer before training; distinguish training sequence length, per-response generation cap, and inference context window.
- Record the number of rejected, truncated, or split episodes. Never silently truncate an action or tool response in a way that changes its meaning.
- Apply loss to intended assistant outputs only, not to observations or tool results; verify masking with decoded sample batches.
- Preserve multi-turn tool call ordering and IDs. If exporting full episodes, ensure intermediate assistant decisions are supervised rather than only the final success message.
- Log the native reasoning format, reasoning preservation policy, and proportion of turns without thinking during evaluation.
- Fixed inference settings for all compared runs: flo llama.cpp, Q8_0 base, effort `low`, memory `keep`, and the same context per slot (keep runs reached the 131k-token slot limit in the Factorio runs, which is why some attempts were not counted).
- Do not assume that the 4k and 8k Factorio run names fully describe their configurations. Capture the actual settings from run metadata when using them for comparison.

Save adapter weights, `adapter_config.json`, base model and tokenizer revisions, dataset manifest hash, training parameters, training logs, and export commands per run. A full merged model is optional for inference compatibility; the LoRA remains the canonical trained artifact.

If inference uses llama.cpp while training uses Unsloth, validate that adapter export or merging supports the Qwen4 architecture and targeted tensors. Compare against a base model using the same backend and quantization; do not conflate adapter effects with conversion effects.

## 9. Evaluation and transfer protocol

### Gate 1 — Establish baseline

Run original Qwen4 on the frozen Sokoban benchmark in both evaluation modes. Report results by stage and overall. Evaluate the two existing Factorio adapters on the same Sokoban benchmark if inexpensive; this measures reverse transfer before any new training.

Measure time and tokens per attempt by stage in Gate 1, then size the benchmark sets and repeats to fit flo's time.

### Gate 2 — Demonstrate Sokoban learning

Train the first Sokoban adapter, evaluate on development puzzles, and select a configuration without looking at the held-out test. Then evaluate the selected adapter and the original model on identical unseen test puzzles and inference settings.

A useful initial target is a clearly reproducible improvement in completion rate on S2–S5, with no material collapse on S1 or tool protocol reliability. Do not require the model to beat a specific absolute percentage before knowing the baseline. Predeclare a minimum practically interesting improvement after the baseline and before selecting trained models (for example, +10 percentage points on a designated primary suite).

Use enough unseen puzzles to distinguish improvement from noise: initially aim for at least 20–30 puzzles per scored stage, then expand the harder or high-variance stages. Use paired puzzles across models, repeat stochastic trials where feasible, and report uncertainty.

### Gate 3 — Measure Factorio transfer

Once an adapter demonstrates a held-out Sokoban improvement, run it against the existing Factorio benchmark with no additional fine-tuning. Evaluate the original Qwen4 checkpoint under the identical harness configuration.

Primary Factorio comparison:

```text
Qwen4 original         + --memory keep
Qwen4 + Sokoban LoRA   + --memory keep
```

Use identical scenario versions, seeds, tool interfaces, budgets, backend, quantization, and generation settings. Prefer the existing splitter tasks as the first transfer suite, followed by belt routing, other spatial tasks, and workshop tasks. Keep early tasks as regression checks. Reserve fresh Factorio layouts or a frozen transfer holdout if the existing suite has guided previous design decisions.

The current 12/17 base `keep` splitter result is historical context, not a fixed control for a newly configured experiment. Rerun the base when necessary to establish a matched comparison.

**Statistical power.** The splitter suite is about 17–18 attempts, and the base already passes 12 of 17 under `keep`, so there is little headroom; with that many attempts the uncertainty on a pass rate is roughly ±20 points, and a real gain of 10–15 points would read as "no meaningful change". Before training, commit to more repeats (×8–10 per task, cheap on flo) and a new, harder Factorio holdout frozen before any Sokoban adapter exists. The early tasks are near the ceiling and serve only as regression checks.

Do not repeatedly tune Sokoban checkpoints against Factorio test performance. That would make the supposedly independent transfer benchmark part of the optimization loop. If Factorio must be used for model selection later, create a new untouched Factorio test set.

### 9.1 Interpreting outcomes

| Sokoban improvement | Factorio improvement | Interpretation |
| --- | --- | --- |
| Yes | Yes | Evidence consistent with cross-environment capability transfer |
| Yes | No meaningful change | Learning may be specific to Sokoban, or transfer may be too small to detect |
| Yes | Regression | Possible interference, over-specialization, or changed agent behavior |
| No | No | No demonstrated learning or transfer; revise the training method |
| No | Yes | Investigate noise, general tool-use changes, or other confounders |

A Factorio gain is not by itself proof of general spatial reasoning. It could reflect improved action formatting, longer deliberation, or better state tracking. To strengthen the interpretation, compare results on spatial versus nonspatial tasks, measure thinking behavior, and eventually add a matched nonspatial training control with similar supervised-token budget and tool-call structure.

## 10. Metrics and reporting

| Metric | Definition / purpose |
| --- | --- |
| Completion rate | Engine-verified solves / eligible attempts; primary metric |
| Stage completion | Completion rate by curriculum stage and held-out family |
| Primitive moves | Successful one-tile movements; pushes are included |
| Pushes | Successful box movements |
| Push efficiency | Actual pushes / proven minimum pushes, for solved nontrivial puzzles only |
| Move efficiency | Actual moves / proven minimum moves, where available |
| Invalid actions | Rejected primitive actions or malformed calls, reported separately |
| Deadlock rate | Episodes reaching a provably unsolvable state; unknown cases separate |
| Tool calls / turns | Interaction cost |
| Reasoning / output tokens | Report separately where supported, with tokenizer/backend metadata |
| Turns without thinking | Use the same measurement definition as Factorio where possible |
| Wall-clock time | End-to-end duration, plus inference and environment timing if available |
| Excluded runs | Count and reason, including infrastructure errors or interrupted attempts |

Report solved-only efficiency metrics alongside completion rate to avoid survivorship bias. Distinguish task failures (invalid output, model budget exhaustion, premature termination) from infrastructure failures. A timeout attributable to model behavior is not an infrastructure exclusion. Publish attempted, eligible, excluded, passed, and failed counts, and a sensitivity view counting all attempts in the denominator when appropriate.

For primary comparisons, compute paired per-puzzle or per-scenario differences with confidence intervals (e.g. paired bootstrap clustered by puzzle/scenario family). If repeats are used, do not treat every transition or repeated attempt as an independent puzzle. Avoid strong conclusions from a handful of runs.

Keep raw results in versioned JSONL or the existing Factotum benchmark result format. Publish completed evaluations to W&B Weave with the existing exporter (`training/wandb_evals.py`), which reads result JSONL after the fact, so Weave is not a runtime dependency.

## 11. Optional reinforcement learning

SFT is the first experiment because it fits the current local workflow and provides an inexpensive test of learnability. Sokoban also supports objective reinforcement learning if suitable local or rented GPU training is available later.

Start with a terminal reward based on verified completion. Optionally add small penalties for invalid actions, excessive moves, or confirmed deadlocks, and carefully designed progress shaping. Keep successful completion dominant; naive rewards for box-to-goal distance or boxes currently on goals can discourage necessary detours and temporary removal from goals.

The reference solver can be used by the reward function without being exposed to the model at inference. Solver uncertainty must remain distinct from failure. Report shaped training reward and raw benchmark completion separately to detect reward hacking.

Potential comparisons: SFT only, RL only, SFT followed by RL. Use the same frozen held-out benchmarks. RL is a follow-up, not required for the first deliverable.

## 12. Suggested implementation layout

The names below are illustrative; adapt to the existing Factorio/Factotum conventions rather than imposing a second orchestration stack.

Decided 2026-12-13: flat Python modules, matching `spatial/`.

```text
sokoban/
  engine.py           # Rules, transitions, parsing, observations
  solver.py           # Reference search, solution reconstruction, deadlock checks
  generate.py         # Seeded generation, validation, stages, splits
  fixtures.py         # Hand-authored, solver-verified smoke tests
  run.py              # One-shot and embodied evaluation (model adapters from spatial/run.py)
  export.py           # Canonical episodes -> SFT exports
  suites/             # Frozen manifests
  results/            # Run JSONL and transcripts
tests/test_sokoban.py
```

Suggested CLI capabilities (proposed interface, not existing commands):

```bash
sokoban generate --seed 42 --stages S1,S2,S3 --count 300
sokoban validate --manifest datasets/pilot.json
sokoban export-sft --dataset pilot --variant grounded --split train
sokoban eval --model qwen4-base --suite pilot-test --mode agent --memory keep
sokoban eval --model qwen4-sokoban --suite pilot-test --mode agent --memory keep
sokoban compare --baseline <run-id> --candidate <run-id>
```

Support JSONL event logging and deterministic replay of every model action. Reuse the existing model-provider adapters and result conventions where practical. Avoid spending time building a graphical client, web UI, multi-agent version, or separate scheduling framework for the initial experiment.

## 13. Implementation milestones and acceptance criteria

### M0 — Environment and solver

- Engine has unit tests for walking, pushing, collisions, goal overlays, invalid moves, batched moves, and completion.
- The reference solver handles small fixtures and distinguishes verified solutions, proven unsolvability, and search exhaustion.
- Every solver-produced solution can be replayed successfully through the normal engine.

### M1 — Progressive benchmark

- S0–S5 fixtures and initial generated suites are available; S6 may follow.
- Generation is reproducible by seed and version; accepted puzzles have verified solutions.
- Training, development, and test family manifests are disjoint and frozen.
- Both one-shot and embodied evaluation modes log reproducible episodes, budgets, exclusions, and scores.
- Establish Qwen4 base Sokoban results before training.

### M2 — SFT data and pilot

- Produce separate actions-only, grounded-reasoning, and counterfactual exports.
- Validate all training actions and annotated facts; inspect representative decoded training examples and assistant-loss masks.
- Train at least one independent Sokoban adapter from original Qwen4 on Flo.
- Confirm the saved adapter can be evaluated through a reproducible inference configuration.

### M3 — Held-out evaluation

- Compare original and trained models on identical unseen puzzles.
- Report completion by stage, efficiency, deadlocks, reasoning behavior, and uncertainty.
- If there is no demonstrated gain, diagnose data quality, training behavior, and baseline difficulty before expanding the experiment.

### M4 — Factorio transfer

- Evaluate a Sokoban-improved adapter on the frozen Factorio suite with `--memory keep` and a matched base control.
- Report splitter and other spatial performance separately from early-task regressions.
- Preserve both positive and negative results. A well-controlled null result is a valid experimental outcome.

## 13a. Results so far

### Gate 1 — base Qwen4 (2026-12-13/14)

Base Qwen4-35B-A3B Q8_0, flo llama.cpp (ROCm), effort `low`, memory `keep`, move batches of 8, 16k output tokens
per call. Frozen test splits of `sokoban/suites/pilot.jsonl` (S1–S5) and `pilot-s6.jsonl` (S6). One attempt per
puzzle; no attempt was lost to an error. Results in `sokoban/results/*base*.jsonl`.

| Stage | Agent solved | One-shot solved |
| --- | ---: | ---: |
| S1 | 21/22 | 20/22 |
| S2 | 32/34 | 18/34 |
| S3 | 32/34 | 27/34 |
| S4 | 26/31 | 16/31 |
| S5 | 38/42 | 14/42 |
| S6 | 29/31 | 3/31 |
| **All** | **178/194 (92%)** | **98/194 (51%)** |

- **Agent mode is near the ceiling at every stage.** S1–S5's 14 failures all ended in a proven deadlock; S6's two
  were the model giving up (one dead, one still solvable). Solved puzzles use the minimum number of pushes (median
  push efficiency 1.0). About 35–39% of agent turns have no thinking, as in the Factorio runs.
- **One-shot has the room.** Of S1–S5's 68 failures, 61 left a still-solvable board: 39 plans hit a wall or box
  partway (the state tracked in the head went wrong), 11 were too short, 11 were unparsed (6 hit the output cap).
  On S6, 21 of 28 failures were unparsed, nearly all at the output cap: median thinking ~34k characters.
- Generation: S1 yields few distinct puzzles (one box, open room: 21 families); S6 takes about an hour for 300 puzzles on 32 cores.

**Consequence.** An adapter can gain at most a few points in agent mode on these boards. The primary Sokoban
benchmark is one-shot S2–S6 plus agent S4–S6 (decided 2026-12-14), with S1–S3 agent as regression checks. Next: S-R
collection (the base's solved attempts on train puzzles, both modes), then S-R and S-B adapters.

### Gate 2 — the first two adapters (2026-12-14/15)

`qwen4-sok-R` (SFT on the base's own solved attempts) and `qwen4-sok-B` (solver solutions with grounded thinking),
same server, settings and test puzzles as Gate 1, one attempt per puzzle. Results in
`sokoban/results/*sok-R*.jsonl` and `*sok-B*.jsonl`.

| | Base | sok-R | sok-B |
| --- | ---: | ---: | ---: |
| One-shot S2 | 18/34 | 12/34 | 0/34 |
| One-shot S3 | 27/34 | 26/34 | 1/34 |
| One-shot S4 | 16/31 | 13/31 | 0/31 |
| One-shot S5 | 14/42 | 18/42 | 0/42 |
| One-shot S6 | 3/31 | 4/31 | 0/31 |
| **One-shot S2–S6** | **78/172** | **73/172** | **1/172** |
| Agent S4 | 26/31 | 26/31 | 2/31 |
| Agent S5 | 38/42 | 36/42 | 1/42 |
| Agent S6 | 29/31 | 25/31 | 0/31 |
| **Agent S4–S6** | **93/104** | **87/104** | **3/104** |
| Agent S1 (regression) | 21/22 | 22/22 | 15/22 |
| Agent S2 (regression) | 32/34 | 30/34 | 1/34 |
| Agent S3 (regression) | 32/34 | 26/27 | 2/34 |

- **Gate 2 is not passed.** sok-R is level with the base or slightly below it on both primary sets; sok-B solves
  almost nothing in either mode, the regression stages included.
- sok-R's S3 regression file has 27 rows, not 34: seven attempts were not recorded.
- Gate 3 has not been run.

### Why (diagnosis from the transcripts, 2026-12-23)

**sok-B learned the form of the grounded thinking, not how to get its contents.** Its test loss fell to 0.043 and
166 of its 172 one-shot answers are in the training template word for word, with a third as much thinking as the
base (median 1.6k characters against 3.9k). Checking each stated group against the engine, the first false
statement in those 166:

| First false statement | Attempts |
| --- | ---: |
| the walk to the stance runs into a wall or a box | 77 |
| the stance is a wall or a box | 33 |
| the walk pushes a box on the way | 28 |
| the push itself is blocked | 17 |
| the walk ends somewhere else | 7 |
| the box named isn't there | 1 |
| none found (plan true but unfinished) | 3 |

It never puts the stance on the wrong side of the box: the geometry of a push was learned. What the template
states without working out (which push the solver chose, whether the stance is floor, the path there) it makes up.
The training thinking gave those as results with no steps a model could follow to reach them, and it replaced the
base's own checking (reading the row, testing each tile). In agent mode the same habit meets real feedback and
doesn't use it: 23 blocked moves per attempt against the base's 1.9, 32 turns against 8, ending at the turn or
move budget.

**sok-R is not distinguishable from the base.** Paired on the same puzzles (exact McNemar):

| Set | Base only | sok-R only | Both | p |
| --- | ---: | ---: | ---: | ---: |
| One-shot S2-S6 (172) | 34 | 29 | 44 | 0.62 |
| Agent S4-S6 (104) | 13 | 7 | 80 | 0.26 |

No single stage differs either (smallest p 0.18, one-shot S2). 63 of 172 one-shot puzzles changed outcome between
the two runs, so one attempt per puzzle can't see a small difference (measured below: under about 9 points). The run was also small
(169 examples, 43 steps, test loss 0.270 from the start to the end) and trained the model on what it already does.

### The base against itself (2026-12-23/24)

Two more base attempts at every one-shot test puzzle, same server and settings as Gate 1 (runs `*base-rep*`,
no attempt lost to an error). Solved, one-shot:

| Stage | Gate 1 | Repeat 1 | Repeat 2 | sok-R |
| --- | ---: | ---: | ---: | ---: |
| S2 (34) | 18 | 14 | 11 | 12 |
| S3 (34) | 27 | 18 | 21 | 26 |
| S4 (31) | 16 | 12 | 16 | 13 |
| S5 (42) | 14 | 20 | 17 | 18 |
| S6 (31) | 3 | 6 | 3 | 4 |
| **S2-S6 (172)** | **78** | **70** | **68** | **73** |

- **The base's one-shot rate is about 72/172 (42%), not 78.** Gate 1 was its best of three; single stages move by
  up to 9 puzzles between runs (S3: 27, 18, 21).
- **Two base runs disagree as much as the base and sok-R do.** 58 to 64 puzzles change outcome between any two
  base runs; between sok-R and a base run, 63 to 79. sok-R's 73 sits inside the base's own 68 to 78.
- **Most puzzles are a coin toss for the base.** Solved in 0, 1, 2, 3 of 3 attempts: 54, 47, 44, 27 puzzles. Only
  27 are solved every time, and 91 of 172 are solved sometimes. (sok-R solved 14 of the 54 the base never did
  in three tries, which a fourth base attempt would also be expected to pick up some of.)
- **The noise band.** One run's total has a standard deviation of about 5.5 puzzles (3.2 points). For a paired
  comparison of an adapter with the base, two standard deviations of the difference are about 9 points at one
  attempt a puzzle each, 6.5 at two, 5 at three. An adapter is compared with the base's three-run mean (72), with
  at least two attempts a puzzle, and counts as better from about +11 puzzles on S2-S6.
- Unparsed answers (mostly the 16k output cap) vary too: 32, 20, 23 for the base, 25 for sok-R; on S6 14 to 21 of 31.

### The second round: B2, C and R2 (started 2026-12-24)

Three new exports (`sokoban/export.py`), each trained with the settings of the first two runs so that only the
data differs, and screened on the **dev** split (one-shot S2-S5, two attempts a puzzle) before any is run on test:

| Run | Data | Train examples | Trained tokens |
| --- | --- | ---: | ---: |
| `qwen4-sok-B2` | solver solutions, each tile relied on read off its board row | 449 | 917k |
| `qwen4-sok-C` | counterfactual questions: trace a sequence, the first blocked move, the stance for a push, a box pushed into a corner | 898 | 290k |
| `qwen4-sok-R2` | the base's own one-shot solutions to train puzzles it solves only sometimes (up to 5 attempts a puzzle: 95 sometimes, 10 always, 15 never) | 142 | about 470k |

The base on the dev split (runs `*base-dev*`, no attempt lost):

| Stage | Attempt 1 | Attempt 2 |
| --- | ---: | ---: |
| S2 (24) | 14 | 11 |
| S3 (28) | 16 | 11 |
| S4 (31) | 7 | 14 |
| S5 (36) | 16 | 16 |
| **S2-S5 (119)** | **53** | **52** |

105 of 238 attempts (44%), in line with the test split's 42%. 25 puzzles solved twice, 55 once, 39 never. An
adapter's two-attempt total is compared with the base's 105: two standard deviations of that difference are about
21 attempts (9 points), so an adapter passes the screen from about 126 of 238.

**B2 on the dev split (2026-12-24): collapsed, like B.** Runs `*sok-B2*dev*`. S2-S4: 6 of 166 attempts solved
(all six on S3) against the base's 73; S5 had none in its first 64 of 72. Test loss 0.021.

222 of the first 230 answers are in the trained form, and short (median thinking 0.8k to 8.6k characters by stage,
about a third of the base's). Following each answer's own statements through the engine, the first false one:

| First false statement | Attempts |
| --- | ---: |
| a tile read wrongly off the row (63 of 82: a wall read as `' '`, floor) | 82 |
| a box read correctly on the path, and walked into anyway | 65 |
| the quoted row is not the board's row (a row after earlier pushes, rebuilt wrongly) | 56 |
| a wall read correctly, and walked into anyway | 13 |
| other (not behind the box, push blocked, no box there) | 11 |
| none found | 3 |

- **Every check in the training data passes**, because every example is a valid solution: each tile read ends
  "floor, free". The adapter learned that the check passes. It writes the check and the conclusion together, and
  where the board disagrees it either misreads the tile as floor or reads it correctly and goes on regardless.
- The work is shown one level deeper than in B and is made up one level deeper: the row is quoted, and the
  character at x is asserted without being counted out (in 54 of 321 cases it doesn't match the row the adapter
  itself just quoted). The base counts along the row (`x0='#', x1=' ', ...`) when it does this well.
- Nothing in B or B2 shows how a push is chosen, so the plans are fluent and arbitrary (a box "pushed" onto a
  goal that already holds one).
- Consequence: thinking made by a template from a correct solution has no failed checks and no choices in it, and
  that is what both adapters lack. Dataset C does contain checks that fail (blocked moves, wall and box stances,
  dead corners); its screen is the test of whether that matters.

**C on the dev split (2026-12-25): 0 of 238.** Runs `*sok-C*dev*`. Every stage and both attempts: 0 (base 105). Test
loss fell from 0.174 to 0.010. Median thinking 1,177 characters against the base's 6,100; 20 unparsed (base 10); 168
of the 238 answers hit a blocked move (base 91 of its 133 failures). C was trained on 898 short questions about one
move or one position ("what happens if I push E from here?"), never on solving, and on a puzzle it answers in that
form: it states where it stands, traces a handful of moves it has not searched for ("Try S from (3,4)... I walk to
(3,5)"), and gives them as the answer, often two or three moves for a puzzle that needs twenty. The traces themselves
are mostly right; what is gone is the search. The adapter did not add a skill to the base's planning, it replaced
the planning with the format it was trained on. Same lesson as B and B2 from the other side: a LoRA at this size
takes on the shape of the answers in its data, so data for a task must be attempts at that task.

**R2 on the dev split (2026-12-25): 112 of 238, inside the base's noise.** Runs `*sok-R2*dev*`. S2 11,13 (base
14,11); S3 12,14 (16,11); S4 19,18 (7,14); S5 15,10 (16,16). Base 105; the bar was 126. Test loss did not move
(0.2305 to 0.2312). Median thinking 4,962 characters (base 6,100), 16 unparsed (base 10). The
S4 gain (37 against 21) is the only stage that moved and was not predicted; it is not followed up, for the reason below.

**The round against the stop rule.** B2 6, C 0, R2 112 of 238 against the base's 105: no adapter beat the noise band,
so by the rule set before the round Sokoban training stops here. The stronger reason arrived the same night: most
of the base's one-shot failures are a copying error in the answer line, not a planning failure (the `--answer
spaced` run, next entry), so there was little left for training to add.

**The copy check (2026-12-25): asking for the moves apart nearly doubles the base.** Runs `*base-spaced-dev*`
(`sokoban/run.py --answer spaced`, prompt `sokoban-prompt-1-spaced`: the same prompt with the answer line asked for
as `Moves: W N E S ...`). Base, dev S2-S4, two attempts a puzzle: **145 of 166 (87%) against 73 of 166 (44%)** with
the moves joined. S2 20,17 (joined 14,11); S3 24,27 (16,11); S4 29,28 (7,14). Paired by puzzle and attempt: 81
solved only when spaced, 9 only when joined (exact McNemar p < 1e-14). Unparsed 0 against 8. Puzzles solved on both
attempts: 64 of 83 against 18. So the transcript reading was right: the base planned most of these puzzles all
along and lost them writing the letters run together. Every one-shot number above this entry, the base's and the
adapters', measured planning and copying together, and the noise band was mostly copying noise.

**Sokoban as a training ground: closed.** The stop rule already applied (no adapter beat the band). With the
answer format fixed the base solves 87% one-shot on S2-S4 and 92% in agent mode, which leaves too little room for
an adapter to show anything, and nothing here is what blocks green science. Sokoban stays as a cheap regression
check for future adapters (run it with `--answer spaced`). S5, S6 and the test split have not been run spaced.

**The base on the test split with the moves apart (2026-12-26/27): 265 of 344 (77%), against 216 of 516 (42%)
joined.** Runs `*base-spaced-test*`, two attempts a puzzle, the same 172 puzzles as the three joined attempts above.
S2 26,30 of 34 (joined 43 of 102); S3 32,28 of 34 (66 of 102); S4 27,25 of 31 (44 of 93); S5 31,33 of 42 (51 of 126);
S6 19,14 of 31 (12 of 93). No errors. 28 unparsed, 22 of them on S6 and 5 on S5, and 26 answers were cut at the
16,384-token output cap (22 on S6, 4 on S5): what holds S6 at 53% is the cap, not the copying. This is the base
number to quote for one-shot Sokoban; the 42% measured the answer format.

**What follows for the next adapter.**

- The base's own noise is measured (above): judge an adapter against the three-run mean, two attempts a puzzle.
- Thinking written for training has to show the work a model can do token by token: the row read out, each tile
  of a walk checked as floor, each push's target checked, as the base's own passing attempts do. A B2 could be made
  by the engine in that form.
- R as built selects the base's lucky samples, not a better policy. To move it, the examples need to be ones the
  base rarely produces: one-shot solutions to puzzles it solves only sometimes (kept from many samples), or its
  agent-mode solutions rewritten as one-shot plans.

## 14. Longer-term direction

If Sokoban training proves useful, expand beyond Sokoban using other deterministic text-based environments:

| Environment | Candidate capability |
| --- | --- |
| Grid mazes | Navigation and coordinates |
| Sokoban | Sequential planning, staging, irreversible choices |
| Snake | Dynamic state prediction and future reachability |
| Pipe / connection puzzles | Topology and routing |
| Directed circuit puzzles | Orientation, connectivity, dependency structure |
| Resource-flow puzzles | Capacity, throughput, and conservation constraints |

Ultimately, the project could produce a general spatial-reasoning training corpus and a family of small adapters trained on solver-verified synthetic environments. Independent adapters, mixed-data training, and sequential curricula are all worthwhile later comparisons. Do not introduce adapter merging or Factorio-specific training into the first transfer experiment: they would obscure the original question.

## 15. Immediate next step

Build the smallest useful text-only environment, exact solver, and seeded S1–S3 puzzle generator. Benchmark the original Qwen4 and, optionally, the existing Factorio adapters. Export a pilot set of verified action demonstrations and grounded spatial annotations. Train one clean Sokoban adapter on Flo, measure its held-out improvement, and only then test transfer to Factorio.

The engine, solver, and data generator should be reusable regardless of which model ultimately performs best. The enduring asset is the ability to generate, verify, train on, and evaluate novel spatial reasoning problems — not merely the first LoRA checkpoint.
