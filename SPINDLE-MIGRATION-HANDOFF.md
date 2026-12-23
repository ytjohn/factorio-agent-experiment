# Handoff: move the controllers off spindle-next, onto a spindle release

Written 2026-12-23 from a factotum session on fran, for whoever sets up the play-session stack on flo. Nothing in
this repo was changed except this file.

## Why

The controllers (`agents/lead-a`, `agents/lead-b`, `agents/reviewer`) and `spindle-plugin/` are built against
**`~/projects/spindle-next`**. That checkout is going away and **does not exist on flo**:

- spindle-next was a worktree of the old **private** spindle repo, on a `public-release` branch.
- Since 2026-11-24 spindle is public: **https://github.com/ytjohn/spindle** (MIT). Since 2026-12-20 the public repo
  is canonical. Development happens in a clone at `~/projects/spindle`.
- Services no longer run from a checkout. A release is a tag `vX.Y.Z`, installed read-only at
  `~/.local/share/spindle/releases/vX.Y.Z`. Each agent directory pins one release in a `.spindle-version` file and
  is started with `spindle-run <agent-dir>`. The spindle repo's `docs/releases.md` has the details.
- On fran all 16 spindle bots moved to **v1.1.0** this way on 2026-12-23. This repo is the last thing that still
  names spindle-next, so fran's spindle-next can't be removed until this switch is done.

v1.1.0 includes everything spindle-next had. On top of that it adds threaded inbox replies, the release tooling,
`spindle --version`, and a plugin API version check.

## Already checked (on fran, against a scratch copy of `spindle-plugin/`)

- With `tsconfig.json`'s `spindle/api` path pointing at `../../spindle/src/api.ts` and `node_modules` linked to the
  v1.1.0 release, `bun run typecheck` is clean and `bun run test` passes: 5 files, 30 tests.
- With `requiresApi: "1.0"` added to the plugin object, the v1.1.0 plugin loader loads it with no warning:
  `Plugin loaded: factorio (channels: factorio)`.
- A controller has not been run end to end against v1.1.0. That needs the gateway and the game on flo.

## What flo has today (looked over ssh, 2026-12-23)

- It has git and doppler (`~/.local/bin/doppler`). It can reach the public spindle repo over https.
- **No bun.** fran and spindle's CI use **bun 1.3.9**.
- No `~/projects/spindle`, no `~/.local/share/spindle`, no `spindle-run`.

## Steps

### 1. bun and spindle on flo

```bash
curl -fsSL https://bun.sh/install | bash -s "bun-v1.3.9"     # puts bun in ~/.bun/bin
git clone https://github.com/ytjohn/spindle.git ~/projects/spindle
cd ~/projects/spindle && ~/.bun/bin/bun install --frozen-lockfile   # a dev checkout, for types and tests
scripts/install-release.sh v1.1.0      # -> ~/.local/share/spindle/releases/v1.1.0 (read-only)
install -m 755 bin/spindle-run ~/.local/bin/spindle-run      # copy it; don't symlink it into a checkout
```

`install-release.sh` clones the tag from the checkout's `origin`. It installs from the lockfile, checks that
spindle's one dependency patch (`patches/`, a pi-ai retry fix) was applied, and makes the tree read-only.

### 2. Pin the controllers and the plugin

```bash
cd ~/projects/factorio-agents
for d in agents/lead-a agents/lead-b agents/reviewer spindle-plugin; do echo v1.1.0 > $d/.spindle-version; done
```

### 3. `spindle-plugin/`: four edits

- **`plugin.ts`**: declare the plugin API version:
  `const plugin: SpindlePlugin = { name: "factorio", requiresApi: "1.0", channels: [factorio] };`
  The plugin's types already come from `SpindlePlugin`, so this typechecks once `tsconfig.json` points at public spindle.
- **`tsconfig.json`**: `"spindle/api": ["../../spindle/src/api.ts"]` (was `../../spindle-next/...`).
- **`package.json`**: `setup` links `node_modules` to the pinned release, not to a checkout. This matches the gothmud
  and Den plugins:
  ```json
  "setup": "ln -sfn \"${SPINDLE_RELEASES:-$HOME/.local/share/spindle/releases}/$(tr -d '[:space:]' < .spindle-version)/node_modules\" node_modules",
  ```
  `node_modules` matters at run time too: the extension imports `@earendil-works/pi-coding-agent` and
  `@earendil-works/pi-ai` as bare imports, and they resolve through this link. Then run `bun run setup`.
  The link is created on each machine and is not tracked.
- **`spindle-api.ts`**: only comments and one error message say "spindle-next"; change them to "spindle". The code
  reads spindle's API from the `Symbol.for("@spindle/api")` slot at run time and needs no change.

Then check: `bun run typecheck && bun run test` in `spindle-plugin/`. Expect it clean, with 30 tests.

### 4. `scripts/run_controller.sh`: start through `spindle-run`

Replace the last line, keeping the doppler wrapper and everything above it as it is:

```bash
exec doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY --only-secrets OTARI_FLEET_API_KEY -- \
  "$HOME/.local/bin/spindle-run" "$ROOT/agents/$NAME"
```

and drop the `SPINDLE="${SPINDLE_DIR:-$HOME/projects/spindle-next}"` line. `spindle-run` reads
`agents/$NAME/.spindle-version`. Setting `SPINDLE_DIR=~/projects/spindle` (inherited through doppler) runs a checkout
instead, for trying an unreleased spindle change by hand. Update the header comment ("under spindle-next").

### 5. Docs

These name spindle-next as the runtime:
- `CLAUDE.md` line 14
- `DEVELOPMENT-HANDOFF.md` lines 33, 38 and 96. Line 33 says the play stack is "on fran only".
- `docs/gateway.md` lines 4, 11, 120, 153, 167, 177 and 186. Line 120 points at `src/agent/stop-after-turn.ts`,
  which is also in public spindle.
- `docs/origins.md` line 190.

The dated history (`docs/experiments.md`, `docs/model-history.md`, `docs/timeline.md`, `docs/sessions.toml`,
`docs/site/`, `scripts/archive/README.md`) records what ran then and can stay as written. Snapshots under
`training/.snapshots/` are frozen copies; leave them.

### 6. Verify

`scripts/run_controller.sh lead-a` with the gateway up. In its output, look for:

```
[spindle-run] .../agents/lead-a on spindle v1.1.0
[spindle] Plugin loaded: factorio (channels: factorio)
```

and no `does not say which plugin API it needs` warning. Then check that the controller reaches the gateway the way
it did on spindle-next.

## Later spindle updates

Install the new tag with `scripts/install-release.sh vX.Y.Z` in `~/projects/spindle`, after `git pull`. Then bump
`.spindle-version` for one controller first, and for the plugin, then rerun `bun run setup`. Installed releases are
never changed; to roll back, change the pin back.

## When it's done

Tell Tech, so fran's `~/projects/spindle-next` worktree and its `public-release` branch can be removed. The spindle
tracker (`bd -C ~/projects/agent-harness` on fran, bead `spindle-ifv.10.6`) holds that last step; flo can't reach it.
Also: fran's copy of this repo still has `spindle-plugin/node_modules -> ../../spindle-next/node_modules`. Re-run
`bun run setup` there after pulling.

Spindle core needs found along the way go to the spindle tracker on fran or to an issue on the public repo. Don't
patch spindle from here.
