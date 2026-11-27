# Archived scripts

Not used by the gateway, the controllers or the tests; kept for the record (docs/experiments.md, docs/origins.md).

- `lead.py`: the first LLM lead (E10-E13), a single Python process driving every body through RCON. Replaced by
  the gateway and the spindle-next controllers (E14).
- `e*_*.py`: the experiment scripts E2-E13; results in docs/experiments.md.
- `snag_repro.py`: a one-off reproduction of a walking snag.

They import modules from `scripts/` by path and were written against the dev world, so they won't run as they
are from here.
