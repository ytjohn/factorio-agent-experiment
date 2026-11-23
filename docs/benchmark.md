# Benchmark plan (not started)

A plan for comparing open-weight models in this environment. It starts after the first rocket launch, once the
harness has settled: almost every session still changes the tools, and a quality comparison needs a
harness that holds still. Recorded 2026-11-23, after session 17.

## Fixed starting point

- A tagged checkout of the harness.
- A clean map from a recorded seed.
- Starter `LESSONS.md` / `lessons.json` files.
- Every pass below starts from this map. Only the lessons carry forward.
- Each run's harness version (commit, changed files, tool and prompt hashes) is recorded in
  `docs/session-runs.jsonl` (`scripts/session_record.py`).

## One day per model

| pass | length | lessons at start | curates new lessons |
|---|---|---|---|
| smoke test | 20 min | starter | no |
| pass 1 | 60 min | starter | yes |
| pass 2 | 60 min | pass 1's | yes |
| pass 3 | 60 min | pass 2's | yes |
| final exam | 6 h | pass 3's | (decide) |
| bonus | (decide) | curated | random map: do the lessons carry over? |

A pass runs only if the one before it looks promising. The smoke test drops models that don't call
tools, drift into other languages, or loop on tool calls.

GLM goes through the same schedule as the reference, so other models are compared against a known
result. Run the lessons-carry-forward schedule separately for each model: lessons that make sense to
GLM may not suit qwen, and the other way round.

## What it measures

- **Starting ability:** pass 1.
- **Learning:** pass 1 to pass 3, from the model's own lessons. Report this apart from starting ability.
- **Endurance:** the final exam.
- **Generalising:** the bonus map. Lessons should apply to any world; notes belong to one world. A model
  whose lessons name coordinates falls apart here.

**How far:** when each mission (M0, M1, …) and each research was reached. Record times, not just the
final state, so runs that stopped at different points can be compared as curves.

**How correct:** a score sheet per run, most of it already in `scripts/model_history.py` and the
gateway logs:

- working production removed (`removals.jsonl`);
- share of jobs spent hand-carrying;
- time with a critical check open (power or fuel);
- tool calls with bad arguments, against refused ones;
- jobs that failed.

## Decisions before the first run

- **Real time.** The game runs while the model thinks, so a slow model loses fuel and time. Accepted:
  a model has to keep up with the game. A slower model may get a longer run to reach milestones,
  but thinking time stays real.
- **Endpoint.** Record provider, quant and measured tokens/s along with the model. Running the same
  weights on OpenRouter (fast, higher quant) and locally separates speed and quant from judgement.
- **Who curates.** Today the reviewer is Sonnet, so a qwen run's lessons would be in Sonnet's words. To
  measure a model learning in its own words, the reviewer must be the model under test, or the leads
  curate their own lessons. Both are worth running.
- **Smoke-test rules,** so the verdict is automatic:
  - a minimum share of valid tool calls;
  - at least N jobs completed;
  - no identical call more than K times in a row;
  - replies in the expected language.
- **Final exam shape:**
  - One continuous session tests compaction over many rounds (the 24/7 permabase case).
  - Six 1-hour sessions linked by notes test notes, which is how sessions run today.
  - Pick one and keep it.
