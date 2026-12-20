# Spinning up a git worktree for this project

Isolated worktrees are handy for big changes (e.g. the M-milestone refactors). This
project has a few non-obvious gotchas — follow these steps or the worktree will look
broken (wrong base commit, missing deps, DB errors at import, tests "not found").

## Preferred: reuse a persistent worktree

Spinning up a fresh worktree per feature is a lot of setup (its own pipenv venv,
copied secrets, npm install). Instead there are **long-lived worktrees** at
`.claude/worktrees/working-1`, `working-2`, … with all of that already in place
(venv + `config.json` + `google_secrets.json` + `frontend/node_modules`). For a new
piece of work, just reuse one — **no setup needed**:

```bash
cd .claude/worktrees/working-2
git merge --ff-only staging   # bring the worktree branch level with staging
# ...work, commit on the worktree's own branch, merge it into staging (see docs handoff)...
```

Each worktree stays parked on its own branch (`working-1`, `working-2`, …) between
tasks — no per-feature branches. After merging work into `staging`, resync with the
same `git merge --ff-only staging` from inside the worktree.

Only follow the from-scratch steps below if you need a **second** worktree for
genuinely parallel work. Note: renaming/moving a worktree changes the pipenv venv
name (it's keyed on the directory), forcing a one-time `pipenv install --dev` — the
copied secrets and `node_modules` move with the directory.

## Creating a new worktree from scratch (only for parallel work)

## 1. Branch from **local `staging`**, not `origin`

`staging` is the integration branch (see AGENTS.md — `main` is intentionally behind,
pulled up from staging for live). `origin` is typically **far behind** the local
branches (they carry many unpushed commits — schema, test seam, plans, etc.). Tooling
that branches from `origin/<default>` by default (e.g. `EnterWorktree` with its default
`baseRef: fresh`) will give you a worktree missing all of that.

Create the worktree explicitly from local `staging` HEAD, on its own persistent branch:

```bash
git worktree add .claude/worktrees/<name> -b <name> staging
```

(If using the `EnterWorktree` tool, create it manually as above first, then enter it by
`path` — don't rely on `name`/`fresh`, which branches from stale `origin`.)

Verify HEAD matches local `staging`:

```bash
git -C .claude/worktrees/<name> log --oneline -1   # should equal `git log --oneline -1 staging`
```

## 2. Each worktree gets its **own pipenv virtualenv** — install deps

`pipenv` keys the virtualenv on the directory name, so a new worktree starts with an
empty env (`pytest`/`pytest could not be found`). Install dev deps once per worktree:

```bash
cd .claude/worktrees/<name>
pipenv install --dev
```

**Frontend:** give `frontend/` its own `npm ci` if you will run the browser tests (`npm run e2e`). A
`frontend/node_modules` symlinked to another checkout only works while that checkout has installed the same
`package-lock.json` (it must already have `@playwright/test` 1.61.1); never `npm install` through the link, which
changes the other checkout. Replace it with `rm frontend/node_modules && (cd frontend && npm ci)` (it is a link,
gitignored).

## 3. Copy the gitignored secrets into the worktree

Two **gitignored** credential files do not come across with a worktree, and each
fails *silently in a different way* if missing:

- **`config.json`** — `bot/store/__init__.py` opens MySQL **at import time**, so
  without it even `pytest` collection fails (`1045 Access denied for user ''@'localhost'`).
- **`google_secrets.json`** — the Google service-account key. Without it the
  `GoogleSheets` cog **fails to load** at startup (`FileNotFoundError: google_secrets.json`),
  so `bot.get_cog("GoogleSheets")` is `None` and every meta-sheet rebuild silently
  no-ops — retag/solve still mutate the DB + Discord, so it *looks* fine but sheets
  never update.

Copy both from the repo root:

```bash
cp /home/russ/projects/puzzbot/config.json         .claude/worktrees/<name>/config.json
cp /home/russ/projects/puzzbot/google_secrets.json .claude/worktrees/<name>/google_secrets.json
```

`config.json` points at the local test DB (`puzzlebot_test`). Both copies stay gitignored.

## 4. Run tests with `pipenv run python -m pytest`

Plain `python` / `pytest` aren't on PATH, and the bare `pytest` entrypoint doesn't put
the repo root on `sys.path` (so `import bot` fails). Use the module form so the project
root is importable:

```bash
timeout 180 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1
```

Read the log file for results (a timeout-killed run exits 124).

## Quick checklist

```bash
git worktree add .claude/worktrees/<name> -b <name> staging
cd .claude/worktrees/<name>
pipenv install --dev
cp /home/russ/projects/puzzbot/config.json ./config.json
cp /home/russ/projects/puzzbot/google_secrets.json ./google_secrets.json
timeout 180 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1   # expect all green
```

## Verifying the bot actually runs from a worktree

Tests prove logic; to confirm the **live bot** works from a worktree (all the bots
here are test bots), run it the normal way:

```bash
./start.sh            # builds the SPA, then `pipenv run python run.py`
```

Prerequisites are exactly the setup above — the worktree's **own** pipenv venv
(`pipenv install --dev`), the frontend deps (`start.sh` runs `npm ci` if
`frontend/node_modules` is absent), and the copied secrets (`config.json` +
`google_secrets.json`). The first run is
**noisy** (pipenv/npm bootstrap output, sometimes pip warnings) — that noise is
non-fatal. Success looks like `discord.log` showing:

```
discord.client: logging in using static token
bot.web: Starting web dashboard on 0.0.0.0:8099
discord.gateway: Shard ID 0 has connected to Gateway
```

`start.sh` guards against double-starts (it won't launch a second instance fighting
over the Discord token / port 8099); use `./start.sh --restart` to replace a running
one. Stop it with Ctrl-C (foreground) or by killing the `python run.py` PID.

## Tearing down

```bash
git worktree remove .claude/worktrees/<name>      # add --force if it has uncommitted junk
git branch -d <name>                               # once merged
```
