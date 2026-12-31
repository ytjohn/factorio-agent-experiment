# Factorio training set: design (draft, 2026-12-31)

Status: **draft for the user's approval. Nothing here has been run.** No export, generation or training run has been
started. Written for a fresh session to pick up; the results it rests on are in `docs/workshop-tasks.md`,
`docs/spatial-tasks.md` and `docs/lab-notes.md` (entries of 2026-12-25 to 12-31).

## Where the base stands, and what training is for

The prompt and harness ladder is finished. Base Qwen4-35B-A3B Q8_0, effort low, kept thinking (`--memory keep`):

| task | base | attempt length |
|---|---|---|
| spatial, twelve ordinary tasks | 69/72 | median about 6k tokens |
| spatial, hard seven (splitters, sideload) | 60/63 | median about 13k |
| spatial miners-cover | 9/12 on the current prompt | 60k to 150k |
| workshop W5-2 (two bodies, circuits) | 3/4 keep, 5/6 notes | 30k to 90k |
| **workshop W6-2 (two bodies, green science)** | **8/18** | 60k to 85k |
| **spatial green-science** | **2/18** | about 90k |
| **workshop W6-3 (three bodies)** | **2/30** | about 95k |

The bar is green science by a local model. Training has one job: move the three bold rows without breaking the rows
above them. The remaining failures are build failures (a line that works but is too slow, the last machine started
too late, a layout not finished in 30 turns), not harness faults.

## What the earlier Factorio runs taught (training/README.md)

Two LoRA runs in December did not beat the base, and the first made it worse. The causes, all of which this design
has to avoid:

1. **Turns with no thinking taught the model to skip thinking.** Fixed in `sft.py` (`--empty-think skip-turn`), keep it.
2. **The data was in a format the model is not served in.** It was `notes` memory and other models' attempts; the
   recovery census of 2026-12-24 found zero trainable kept-thinking examples. Now there are 376 (below).
3. **The length cap kept only the easy tasks.** At 4k and 8k the set was the early spatial tasks and W0 to W2. The
   same thing would happen today: see "The length problem".
4. **Other models' passes** (GLM, Flash-Next) carried their habits in. Use the base's own passes only.

## What exists today

The base's own passing attempts with kept thinking, on the current prompts, training layouts only (base, mx, my;
never `shift`). Lengths are estimates from the transcripts at 3.6 characters a token.

| group | passes | median length | fit in 16k | fit in 32k |
|---|---|---|---|---|
| spatial ordinary twelve | 136 | 6k | 102 | 126 |
| spatial hard seven | 216 | 13k | 130 | 185 |
| spatial miners-cover | 12 | 89k | 0 | 0 |
| spatial green-science | 2 | 89k | 0 | 0 |
| workshop W5-2 | 3 | 34k | 0 | 1 |
| workshop W6-2 | 8 | 66k | 0 | 0 |
| workshop W6-3 | 2 | 96k | 0 | 0 |

Spatial prompts `82d91cd366d7` and `f18571e3d7cf` (they differ by a few sentences; the 49 passes on `b00b735d6523`
are older and can be left out). Workshop prompt `af82bfbf9e32`, plus `c48dd05e5fab` for the two W6-2 passes made
with the pacing paragraph, which is dropped: leave those two out or re-render their head without it.

## The two problems

**Length.** The 352 short passes are on tasks the base already passes 95% of the time. The 27 passes that matter
are 30k to 150k tokens, and the trainer on flo is practical to 16k (160 s a step; 32k is 20 minutes a step, see the
probe table in `training/README.md`). Train whole attempts under a 16k cap and the set is, again, only the easy
tasks.

**Volume.** 27 long passes is not a training set, and they are slow to make: a W6-2 pass costs about 1.7 hours of
one lane (45 minutes an attempt at 44%), a miners-cover pass about 1.3 hours, a spatial green-science pass about
11 hours (75 minutes at 11%).

## Proposal

### 1. One example per turn, with the context the trimmed harness sends

Split each passing attempt into one example per model turn. The context is everything before that turn with the
model's thinking kept on its previous two turns only; the loss is on that one turn (its thinking, text and tool
calls). This is exactly what `--keep-last 3` sends, so what is trained is what is served.

Per-turn lengths measured on the long passes: median about 20k tokens, 90th centile 33k to 47k. So:

- about a third of the turns fit a 16k cap and about 60% fit 24k. **A 24k cap is the working assumption; probe it
  first** (`sft.py --probe 20000,24000`, server stopped). If a 24k step is much over 5 minutes, fall back to 16k and
  `--keep-last 2`.
- Early turns (the plan, the first placements) fit easily; late turns of long attempts do not. That bias is
  acceptable for a first round: the failure reads put most of the damage in the plan and the pacing, which are early.

Costs and the risk to state plainly:

- `--keep-last 3` itself measured W6-2 0/6 against 8/18 with all thinking kept (1 of 12 against 2 of 12 over both
  levels in the direct comparison). Six attempts do not settle it, but the trained model is committed to that
  format. The round's first evaluation is therefore the adapter **and the base** under `--keep-last 3`, so the
  adapter is compared like for like.
- One turn of loss per example is inefficient: the context is paid for on every example. About 30 s to 100 s of
  compute per trained turn at these lengths.

Needs writing: a per-turn mode in `training/export.py` (window, trim, loss on the last turn only) and a matching
option in `sft.py`; `training/recovery.py` already marks loss on chosen turns only and is the place to start. Cut
turns (`finish_reason: length`) and turns the harness refused are context, never loss.

### 2. Which attempts go in

- **Source:** flo-qwen4-q8 only, `memory: keep`, passed, current prompt hashes, layouts base/mx/my.
- **Prefer the short passes.** For each task and layout keep the passes at or below that task's median turn count.
  The base's own failures are long thinking and late starts; imitating its quicker passes pushes the right way
  without adding anything the model did not do itself.
- **Cap the easy tasks.** At most 2 attempts per task and layout from the ordinary twelve and the hard seven
  (about 110 attempts, roughly 600 turns). They are there to hold what already works, not to teach.
- **Everything from the hard tasks:** all turns of the W6-2, W6-3, W5-2, miners-cover and green-science passes
  (about 350 turns today, of which roughly 200 fit 24k).
- **Near misses stay out.** Two spatial green-science attempts built the whole line and delivered 1 and 2 packs of
  3. They are tempting and they are examples of the failure (too slow), so they are not trained.
- **No Claude, no other models, no scripted solutions.** Scripted solutions have no thinking, and turns without
  thinking are what broke the first run.

### 3. Make more hard passes before training (the first thing that needs the GPU)

Round one should not train on 27 long passes. A generation run on the base, two lanes, about three days:

| task | setting | attempts | expected passes | lane-hours |
|---|---|---|---|---|
| W6-2 | hand, keep, 16k | 60 | about 26 | 45 |
| W5-2 | hand, keep, 16k | 24 | about 18 | 14 |
| miners-cover (base, mx, my) | keep, 48k | 30 | about 22 | 30 |
| spatial green-science (base, mx, my) | keep, 48k | 36 | about 4 | 45 |
| W6-3 | hand, keep, 16k | 12 | about 1 | 10 |

That roughly triples the hard-task passes (to about 95 attempts, around 1,300 turns). Generate with **all thinking
kept**, the setting with the best measured pass rate; the export trims it. Spatial green-science is poor value per
hour and is in for coverage; cut it first if time is short.

A better source of mid-difficulty data would be **stepping-stone tasks**: pieces of the green-science build the
base passes 30% to 70% of the time (a two-machine inserter line on a bare grid; W6 with one body and a tighter
clock). None exist yet between red-science (6/6) and green-science (2/18). Writing three or four is about a day of
task files and fixtures, and it is the better investment if round one shows any gain at all.

### 4. The training run

- LoRA as before (rank 16 on attention, NF4 experts, lr 2e-4, batch 1, 4-step accumulation), `--empty-think
  skip-turn`, effort low, cap 24k (or 16k after the probe), 2 epochs. With about 1,200 trained turns that is on the
  order of 20 to 30 hours; check the probe before committing.
- Stop the server first (`training/serve.sh stop`): one model in memory at a time.
- Report thinking per turn and the empty-turn rate for the training set, as the second run did.

### 5. How it is judged

Held out and frozen: the `shift` layouts (spatial). The workshop has no layouts, so its test is fresh attempts on
the same levels; a model can memorise a level, so workshop gains count only together with spatial ones. Adding a
mirrored layout to W6-2 would fix that and is not yet done.

In order, stopping at the first failure:

1. **Sanity (1 hour).** Hard seven on mx/my, 21 attempts: at least 17 pass, and the median thinking per turn is not
   below half the base's. This is the check the first adapter would have failed.
2. **The target, on training layouts.** W6-2 by hand, 18 attempts, adapter and base both under `--keep-last 3`.
   Against the base's 8/18 with all thinking kept, **14 of 18** is the bar (one-sided Fisher, p < 0.05).
   Spatial green-science, 18 attempts: **8 of 18** against 2/18. W6-3, 18 attempts: **6 of 18** against 2/30.
3. **The held-out layout, once.** Hard seven and green-science on `shift`. Hard seven must not fall below the
   base's range (17/21); green-science on `shift` is the number that says the model learned the task and not the
   coordinates.

### 6. Stop rule

As with Sokoban. If round one does not reach any bar in step 2, do one more round with the generated set doubled
and the stepping-stone tasks added. If that does not either, fine-tuning this base on its own passes is not the
route, and the next question is a larger local model on the same harness, which is ready for it.

## Order of work for the next session

1. Per-turn export and loss (code and tests; no GPU).
2. `sft.py --probe 20000,24000` (needs the server stopped; ask first).
3. The generation queue in section 3 (base, about three days; ask first).
4. Export, `sft.py --check`, the training run (ask first), then the evaluation in section 5.

## Open questions for the user

- Is three days of generation before any training acceptable, or should a small first run go ahead on today's 27
  long passes to shake out the per-turn format?
- Stepping-stone tasks now, or only if round one shows a gain?
- A mirrored W6-2 layout to hold out, so a workshop gain can be trusted alone?
