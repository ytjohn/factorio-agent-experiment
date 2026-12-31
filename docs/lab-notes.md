# Lab notes

A dated record of what was tried, what happened and what it taught, kept as the work goes, for later write-ups.
Newest first. Each entry says where the evidence is (results file, transcript, commit), so a quote or a number
can be checked. Funny failures belong here too, with the transcript that shows them.

Not the place for the state of the project (DEVELOPMENT-HANDOFF.md) or the full results (the brief, the READMEs).

## 2026-12-24

**Show your work, they said.** `sok-B` made up its facts, so B2's training text reads every tile off the board:
"row 3 is `#    # #`, x=5 is ' ', floor, free." The new adapter does exactly that, in the trained form 222 times
out of 230, and solved 6 of 166 on the dev split where the base solves 73. In the row it quotes in that very
sentence, x=5 is a wall.

Every example was a correct solution, so every check in the training data passed. The adapter learned the one
thing all 449 examples agreed on: the tile is floor, and free. 63 times it read a wall as floor. 65 times it read
"x=3 is '$', a box" correctly, and walked into the box in the same breath. (Transcript:
`sokoban/results/20261224T160636-...-sok-B2-devB/S3-3f34594a5ddd-0.json`, which ends with two boxes on one goal.)

- Lesson: a demonstration of checking where the check never fails teaches that checks pass. Verification has to be
  seen failing, and something has to change because it failed.
- Lesson: this is the second time a very low loss (0.021) came with a collapse. On templated text the loss measures
  the template.
- Lesson: both solver-made sets replace the base's slow, clumsy, working procedure (count along the row, try a
  push, back out) with a fast fluent one. The thinking got three times shorter and the score went to zero.
- Evidence: brief 13a, "B2 on the dev split".

**The baseline was a lucky run.** Gate 1 had the base at 78 of 172 one-shot. Asked twice more, the same model on
the same puzzles scored 70 and 68. About 60 puzzles change outcome between any two runs; only 27 of 172 are solved
all three times, 54 never, and the other 91 some of the time. `sok-R`'s 73, which looked like a small loss
against 78, is in the middle of the base's own range.

- Lesson: at temperature 1 a one-shot Sokoban answer is close to a coin toss on half the puzzles. A single run is
  one draw; the first number written down for a baseline is not the baseline.
- Lesson: the earlier guess that a difference under 15 points couldn't be seen was too gloomy. Measured, it is
  about 9 points at one attempt a puzzle and 6.5 at two.
- What changed: adapters are judged against the three-run mean (72) with two attempts a puzzle; better means about
  +11 puzzles.
- Evidence: brief 13a, "The base against itself"; runs `sokoban/results/*base-rep*.jsonl`.

## 2026-12-23

**The adapter that walks through walls, in perfect prose.** `sok-B` was trained on solver solutions with a neat
explanation attached to each push: the box, where to stand, the path there, the state afterwards. Its test loss
went to 0.043, the best of any run so far. It then solved 1 of 172 one-shot puzzles, against the base's 78.

It had learned the explanation and not the puzzle. 166 of its 172 answers are in the training wording to the
letter, and in 163 of those a statement is false by the second push or so: 77 times the path it describes runs
into a wall or a box. It never once stands on the wrong side of a box, so it did learn what a push is. On one
S2 board (`S2-11fb66fd9546`, run `20261214T171632-...-sok-B-oneshot-eval`) it begins by pushing a box east into a
wall and reports, calmly, that the box is now at (5,2).

In agent mode, where the game answers back, it kept to its story: 23 blocked moves an attempt against the base's
1.9, until the move or turn budget ran out.

- Lesson: a low loss on templated text says the template was learned. The parts a solver worked out and the text
  only states (which push, is that tile floor, what is the path) can't be learned from the statement; the model
  fills them with something that reads right.
- Lesson: the training text also replaced what the base did well on its own, reading a row and testing a tile.
- What changed: the B2 export reads every tile it relies on off the board row (`sokoban/export.py --variant B2`).
- Evidence: brief 13a, "Why"; the checker is `tmp/check_sokB_claims.py` (not in git).

**Training a model on what it already does changes nothing.** `sok-R` was trained on the base's own solved
attempts: 169 examples, 43 steps, test loss 0.270 at the start and at the end. Paired with the base on the same 172
puzzles it wins 29 and loses 34 (exact McNemar p 0.62).

- Lesson: 63 of 172 puzzles changed outcome between two runs of nearly the same model. One attempt a puzzle
  can't show a difference under about 15 points; measure the base against itself before any adapter.
- What changed: two more base attempts on the test puzzles (runs `*base-rep*`), and the R2 export keeps solved
  attempts only from puzzles the base solves some of the time.

**The question behind it.** If training can't move a model on Sokoban, is there hope for Factorio? Neither failure
answers that: one data set taught nothing new and the other taught making things up. And Sokoban leaves less room
than Factorio does: the base solves 92% in agent mode, against 12 of 17 splitter tasks and none of the multi-body
workshop levels.

## 2026-12-24, evening: six readers and two things nobody had looked at

Six subagents read the transcripts while the GPU trained (reports in `tmp/analysis/`, on this disk only). Two
findings changed the plan; both are about the harness, not the model.

**It had the answer and typed it wrong.** In 502 of 816 failed one-shot Sokoban attempts by the base, the thinking
holds a move list that solves the puzzle, and the `Moves:` line differs from it. The plan is written one move a
line; the answer is asked for as one joined string (`WNESENNENW`), and letters go missing or double in the joining.
A cruder independent count (a solving single list anywhere in the thinking) finds 127 of 300 on the test split, a
lower bound. If that holds, the base plans about three puzzles in four and we have spent two training rounds
on a copying error.

- Check queued: the same prompt asking for the moves apart (`sokoban/run.py --answer spaced`), base, dev S2-S4
  twice; the joined reference is 73 of 166.
- Lesson: read what the model wrote before deciding what it can't do. The grader saw only the last line.

**Nobody told it what a splitter looks like.** 66 of 99 failed base attempts on the splitter tasks put belts where
a 2x2 or side-fed splitter would want them. The prompt gave placement rules for 1x1, 2x2 and 3x3 entities and
nothing for a 1x2 one; the view printed "splitter facing east" and no tiles, where an inserter line names both of
its tiles. All 132 attempts that placed a splitter got the first placement wrong, passes included; 49 of 53 passes
still say "2x2" somewhere. Flash-Next and Opus pass these tasks on the same prompt, so it is knowledge the bigger
models bring and Qwen4 doesn't.

- What changed (`d64ac3d`): the conventions state the splitter's shape, where it is placed and which tiles feed it
  and take from it, with one worked example; each splitter line in the view lists its tiles. New prompt hash.
- Measured next on the training layouts (mx, my; `shift` stays the test): the old prompt, the new prompt, then the
  new prompt with effort high, a 48k output cap and `min_p` 0 (runs tagged s0, s1, s2).

## 2026-12-25: asked questions, it forgot how to solve

Adapter C was the careful one: 898 short questions with checked answers (what does this move do, is this box
stuck), with yes and no answers mixed, so it could not learn that checks pass. Test loss 0.010. On the dev
puzzles it solved 0 of 238; the base solves 105.

It answers a puzzle the way it answered the questions: "I'm at (3,4). Try S... I walk to (3,5)", a few traced
moves, then `Moves: NN` for a puzzle needing twenty. Thinking fell from 6,100 characters to 1,177. The tracing is
mostly correct. It just no longer looks for a plan.

- Lesson: three adapters, three ways to learn the form of the data and not the skill (B: write checks that pass;
  B2: quote rows that pass; C: answer briefly). Train on attempts at the task itself, or mix them in.
- Funny part: it is the only adapter whose loss curve looked like success.
- Evidence: `sokoban/results/*sok-C*dev*`, brief 13a.

**R2, and the end of the round.** R2 (the base's own solved attempts, from puzzles it solves only sometimes) scored
112 of 238 on the dev split; the base scores 105 and the bar was 126. Loss flat again. Round two: B2 6, C 0, R2 112.
Nothing beat the base's own noise, so by the rule set beforehand Sokoban training stops.

- Lesson: the dev screen and the bar were set before the runs, so three results cost one night and no argument.
- Evidence: `sokoban/results/*sok-R2*dev*`, brief 13a.

**Ten spaces.** The check on "it had the answer and typed it wrong" came back: asked for `Moves: W N E S` in place
of `Moves: WNES`, the same base model on the same puzzles solves 145 of 166, up from 73. 81 attempts flipped to
solved, 9 the other way. No training, no new model, 89 minutes.

- Lesson: three adapters and two nights went into a planning problem that was a formatting problem. A model that
  reasons in tokens can lose a 30-letter string in the copying; ask for answers in the form it thinks in.
- Lesson for Factorio: look for the same thing there before training. The splitter prompt (next) is one.
- Sokoban is closed as a training ground: nothing left to teach, and it was never the target.
- Evidence: `sokoban/results/*base-spaced-dev*`, brief 13a.

**Five sentences about a splitter.** The hard seven spatial tasks, base model, nothing trained: 42 of 58 on the old
prompt, 58 of 62 with the splitter's shape and tiles stated. merge-4 went from 2 of 9 to 8 of 9. Attempts take half
the time and half the tokens, and the context overflows stopped, because it no longer spends six looks discovering
what a splitter is.

- Lesson: second time in a day that the model's "inability" was something we hadn't told it or a way we made it
  answer. Bigger models hide this: Opus and Flash-Next bring the splitter with them.
- Evidence: `docs/spatial-tasks.md`, last section.

**More thinking bought nothing.** Same prompt with effort high, three times the output cap and the vendor's sampler:
56 of 63, against 58 of 62 on low. A methods report had flagged all three settings as untested and possibly large.
They aren't, here. The prompt was the lever; the knobs were not. (`docs/spatial-tasks.md`, last section.)

## 2026-12-26: where the wall actually is

A day of baselines on the untrained base with the fixed prompt and harness. Spatial: 94% on the hard seven, 70 of
77 on the other fourteen, 17 of 21 on the held-out layout. Workshop with two or three bodies: 1 of 24, the same as
before three harness faults were fixed. Spatial green-science: 0, mostly by running out of context.

- Lesson: the fixes that cost an evening took the single-body spatial work most of the way. They did nothing for
  several bodies working against a clock, which is the bar. That is the first place where training (or a better
  way to hold a plan across turns) has something to do that a sentence in the prompt has not already done.
- Funny part: belt-turn, two corners and a belt, is now the base's worst spatial task after green science. It
  submits after one look and reports plates arriving in a chest that is empty.
- Evidence: `docs/spatial-tasks.md` and `docs/workshop-tasks.md`, last sections.

## 2026-12-28: green science, two bodies, no training

W6-2 by hand, base Qwen4: 4 of 6. It had passed none on any earlier setup. What changed, in order: three
harness faults fixed (nothing), five more fixed after reading what the bodies did with their time (W5-2 went 0 of 3
to 5 of 6, green science still 0 of 6), then the model's own thinking sent back to it each turn with room to finish
a thought (4 of 6). Not one weight was trained.

- Lesson: every step up this week came from reading transcripts and fixing what the model was told or shown. Four
  adapters moved nothing. The bar set for training was met, on one level, by the harness.
- Funny part: the winning run was also quietly throwing away seven hours of GPU. The client hung up on any reply
  that took over 15 minutes and asked for it again; with the bigger output cap some turns could never finish. It
  passed green science anyway.
- Not done: W6-3 (three bodies) keeps filling the context, and 4 of 6 is six attempts.
- Evidence: `docs/workshop-tasks.md`, "The ladder on the new harness".

## Before these notes (to be filled in from the history when writing up)

- Nov: leads in sa-1 hand-feeding machines rather than automating; anything GLM or Sonnet failed, Opus did in one
  shot on the same harness (`docs/experiments.md`, `docs/sessions.toml`).
- Nov 26: the belt route planner that wasn't built, and the graded tests that were, so that the agents reason
  rather than fill in a script's blueprints (`docs/spatial-tasks.md`, `docs/workshop-tasks.md`).
- Dec 12: the first Factorio adapter taught Qwen4 to stop thinking (`training/README.md`, "First evaluation").
- Dec 13: the harness had never sent the model's thinking back; fixing that beat both adapters.

## 2026-12-29: green science passes on the spatial grader, twice

The base built the whole green-science line on a bare grid for the first time: 2 of 6, both on the `my` layout
(`spatial/results/*rest-s3-48k*`). Before the inserter rule and the corrected goal it was 0 of 6, and every attempt
spent its looks trying to keep iron away from the copper inserter. The same run shows the bigger output cap is not a
fix for the context: three attempts wrote about 128,000 tokens of thinking in three replies, never called a tool,
and ended with an empty grid. The ordinary tasks are at 69/72 and the hard seven at 60/63 (`docs/spatial-tasks.md`).

## 2026-12-30: the pacing paragraph was never the story

The untangling run came back (`docs/workshop-tasks.md`, wd and we). With kept thinking at the normal 16k cap W6-2
passes 2 of 6, with or without the paragraph telling the model to start the last machine early. So the "4 of 6"
that looked like a breakthrough and the "0 of 6" that looked like the paragraph backfiring were both mostly the
output cap and six-attempt noise. What holds up across 18 attempts: kept thinking passes two-body green science
8 times, notes memory 0 of 6. Three bodies: 1 of 24.

## 2026-12-31: take away the excuse and it fails on the build

Trimming kept thinking to the last three turns ended every full-context failure (0 of 24 attempts, from about a
third) and passed nothing more: W6-2 0 of 6, W6-3 1 of 6, spatial green-science 0 of 6. The nearest misses are two
green-science lines that were complete and correct and delivered 1 and 2 packs of the 3 needed before the clock ran
out. The prompt-and-harness ladder ends here: two-body green science about 4 in 10 with all thinking kept, three
bodies 2 of 36, bare-grid green science 2 of 18. (`docs/workshop-tasks.md`, `docs/spatial-tasks.md`.)
