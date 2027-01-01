# QDPuzzleBot — Project Agent Instructions

Project-specific guidance for AI agents working in this repo. Global working-style
rules still apply (see your global `CLAUDE.md` / `AGENTS.md`); this file adds the
project specifics and pins the commands/seams. When the two conflict, the user's
explicit instructions win, then this file, then global defaults.

Generic Python house rules (pytest runner discipline, mock gotchas, ruff F401) live in
**`docs/agents/python.md`** — read it alongside this file. It is generated from the global
instruction layers; do not hand-edit it.

## Integration branch

Integration branch: `staging` (not `main` — main is intentionally behind).

## What this is

A Discord puzzle-hunt manager: **Python / discord.py 2.7.1 + MySQL + Google Sheets**,
plus a **React/Mantine SPA over an embedded Quart API** (`bot/web/`, `frontend/`).
Core data model: `hunts → tag_group → puzzles`, with the feeder→meta link expressed via
the many-to-many `tags(puzzle_id, tag_group_id)` table.

## Domain vocabulary (canonical)

Use these terms; this is the agreed model. (The `tag_group` *table* is not the same as a
"round" the *label* — see below.)

- **TagGroup** — a named, typed group of *puzzles*, identified by a tag; puzzles are
  *tagged into* it (it is **not** "a group of tags"). Stored as a row in the `tag_group`
  table.
- **Target puzzle** — every TagGroup is built around one target puzzle
  (`tag_group.target_puzzle_id`).
  A **TagGroup is solved when its target puzzle is solved** — that derived status is the
  only thing that happens automatically; the target itself is an ordinary puzzle a human
  solves like any other. A TagGroup with **no target** (a *plain group*) is a view /
  holding-pen: its members contribute to nothing, but being in one is enough not to be
  *unassigned* anywhere (board bucket, Matching panel, Meta Matching sheet; user,
  2026-12-27; `placements.plain_group_ids`, `isPlainGroup`).
- **Two edge types** — how a member contributes to its TagGroup's target (carried on
  `tags.edge_type`):
  - **`feeds`** — the member contributes *its own answer*; available only once that
    member is **solved**.
  - **`informs`** — the member contributes *other information*; can arrive **before /
    without** the member being solved.
  A target may take a mix of both. What the target's sheet shows — an answer list vs a
  dossier of facts — follows from which edge feeds it; it is not a separate mechanism.
- **meta vs capstone** — *follows from the incoming edge, and is stored as `tag_group.type`
  (`"Metapuzzle"` / `"Capstone"`, see `TYPE_DEFAULTS`/`GROUP_TYPES` in
  `bot/core/puzzle_service.py`).* A **meta** is a target puzzle that is **fed** (receives
  `feeds` edges — feeders' answers); a **capstone** is a target puzzle that is **informed**
  (receives `informs` edges — information). Same group machinery, solved the same way —
  changing a group's edge type (`convert_to_type`) is what flips its stored `type` between
  the two. The asymmetry: `feeds` carries one answer, shared with every group it feeds,
  whereas `informs` carries **distinct information per target**, so one puzzle can inform
  several capstones differently.

These are **not** types — do not model them as kinds of TagGroup:

- **round / metapuzzle / runaround** — presentation labels and *scope* (one zone vs the
  whole hunt), not distinct structures. The only thing that differs by label today is the
  welcome message. A *runaround* is just a TagGroup whose membership is "everything" —
  either tag the answers in directly, or nest rounds under it and let the rollup walk the
  subtree.
- **creation order** — *group-first* (make the group + target, tag members as they
  arrive) vs *feeders-first* (create members unassigned, tag them into a group later, via
  the Unassigned workflow). Same end state; only *when* tagging happens.
- **metameta** — a TagGroup whose members are themselves the targets of other groups; a
  rollup/nesting detail, not a kind.

Keep **feeder** reserved for *a feeding puzzle* ("the feeders feed the meta"); use the
verbs **feeds / informs** for the edges so the noun doesn't collide.

## Roadmap & planning

- **`docs/PLANS.md` is the authoritative roadmap** (milestones M0–M11 + improvement
  catalogue). Re-verify its file:line refs against the code before acting — it warns
  they drift. Delivered so far: M0–M10, M3.5, M7.5 (all done). **M9b (capstones/reveal)
  is next on the critical path.** M11 (feeder-as-thread) is deferred.
- Don't redo already-shipped hardening listed in PLANS.md Part 3 (Sheets retry/backoff,
  deferred renames, FK cascades, etc.).
- For substantial tasks, durable handoff state lives under `.ai/active/` (see global
  instructions); treat `.ai/active/current-spec.md` as authoritative when present.
- **Handoff model tiers** (used by the `handoff` skill's phase/model split): Phase 1
  (write all failing tests — test *design*) runs on **Opus 4.8**; Phase 2+ (mechanical
  implementation) runs on **Sonnet 4.6**. Use this split unless a handoff says otherwise.
- **Source plans / brainstorm outputs live outside the repo** under
  `~/.claude/plans/*.md` (e.g. the M7 source plan
  `can-we-plan-m7-sparkling-newell.md`). They are *background only* — the in-repo
  `docs/PLANS.md` and `.ai/active/` files win when they conflict.

## Verification for Codex

Codex must not run tests or `basedpyright` unless the user explicitly asks for
that check in the current task. The user runs these checks with other tools.
This overrides test and `basedpyright` requirements in the sections below and
in other agent guidance for this repository. Use code inspection and existing
results to verify work, and report the coverage those results provide.

## Running tests

```bash
timeout 180 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1
```

- Use **`pipenv run python -m pytest`** — plain `python`/`pytest` aren't on PATH, and the
  bare `pytest` entrypoint doesn't put the repo root on `sys.path` (so `import bot` fails).
- Always wrap in `timeout` and write to a file (a killed run exits 124; read the log).
- `bot/store/__init__.py` connects to MySQL on first use, so tests need a reachable DB; a
  gitignored `config.json` (local `puzzlebot_test`) provides creds. **Most** tests patch the
  DAOs (below) and never touch it — but a family of store-layer files deliberately does run
  real queries against `puzzlebot_test`. See "Live-DB tests" below.

### Test harness

The suite is fast and **mocked by default — no Discord, and no live DB queries in the
great majority of tests.** The exception is a deliberate family of store-layer tests that
talk to the real `puzzlebot_test` (see "Live-DB tests" below); assume mocked unless a file
says otherwise. Pin these exact shapes (config in `pytest.ini`); don't invent harness
machinery.

- **Async:** `pytest.ini` sets `asyncio_mode = auto`, so `async def test_*` runs without a
  decorator. Await the service call directly; assert with `AsyncMock` methods
  (`assert_awaited_once()`, `assert_awaited_once_with(...)`, `assert_not_awaited()`).
- **Factories, not fixtures:** `tests/conftest.py` exports plain helper functions —
  `make_hunt()`, `make_round()` (a `TagGroupData`), `make_puzzle()`, `make_ctx()`,
  `make_cog()`. Import and call them; they are **not** pytest fixtures.
- **Mock Discord by hand** (general mock rules — MagicMock vs AsyncMock, the
  `MagicMock().name` trap — are in `docs/agents/python.md`): a guild is `MagicMock()` with
  `.categories = [...]`; `category.clone`, `channel.edit`, `channel.create_thread`,
  `guild.create_text_channel` are all `AsyncMock()`. Set `.name`/`.position`/`.id` explicitly.
- **Patch DAOs at the *service* import site, not `bot.store`:** e.g.
  `patch("bot.core.puzzle_service.PuzzleJsonDb")`, `...TagGroupJsonDb`, `...HuntJsonDb`,
  `...RollupsJsonDb`, `...TagGroupCategoryDb` — because `puzzle_service` imports the names
  into its own namespace (`bot/store/__init__.py` re-exports them).
- **Simulate INSERT id assignment:** the real `commit()` sets `obj.id = cursor.lastrowid`;
  mirror it with `pdb.commit.side_effect = lambda o: setattr(o, "id", 1)`.
- **Adding a dataclass field** (e.g. `layout_mode`) needs only the field + a SQL migration;
  the generic `commit()` in `mysqldb.py` serialises every `__dict__` field by name — no
  DAO code change. (Per the migration→deploy→code rule below, ship the migration first.)
- Canonical end-to-end examples to mirror: `tests/test_create_service.py` (create/delete via
  `puzzle_service`) and `tests/test_category_layout.py` (mocked split/move/clone).

### Live-DB tests

Some store-layer behaviour is not mockable — FK cascades, `ON DELETE` behaviour, UNIQUE
indexes, and what the driver actually raises — so these files insert real rows into
`puzzlebot_test` and tear them down in a `finally` block:

```
test_access_log_live_db.py               test_activity_slots_live_db.py
test_answer_placements_store.py          test_backfill_consistency.py
test_bang_create_lock.py                 test_bang_edge_atomicity.py
test_bang_group_lock_atomicity.py        test_bulk_edge_atomicity.py
test_canvas_toggle_store.py              test_channel_activity_live_db.py
test_convert_feeder_lock.py              test_expected_feeding_answers_store.py
test_given_answers_store.py              test_given_hunt_matching_unchanged.py
test_given_matching_sheet_store.py       test_given_mini_group_lifecycle.py
test_given_placements_store.py           test_google_link_store.py
test_header_style_store.py               test_hunt_category_cascade.py
test_hunt_guild_scoping.py               test_hunt_tab_ids_store.py
test_is_target_derivation.py             test_media_caption_live_db.py
test_leaving_roles_live_db.py
test_media_gc.py                         test_message_delete_cascade.py
test_mini_of_hydration_live_db.py        test_minis_follow_parent_live_db.py
test_missing_row_update_logs.py          test_multi_team_category_live_db.py
test_multi_team_live_db.py               test_page_key_rows_live_db.py
test_parent_rollup_live_db.py            test_puzzle_answers_repair_migration.py
test_puzzle_answers_store.py             test_puzzle_image_positions.py
test_puzzle_lookup_live_db.py            test_subpuzzle_rollups_migration.py
test_tag_edges.py                        test_tag_group_target_ids_store.py
test_team_access_live_db.py              test_team_invites_live_db.py
test_template_link_live_db.py            test_unread_counts_live_db.py
test_voice_store.py                      test_web_mini_reads_live_db.py
test_group_chat_store_live_db.py         test_group_link_store_live_db.py
```

The convention: `from bot.store import mydb` for a cursor, and `live_hunt_id()` from
`tests/conftest.py` for a real `hunts.id` to FK against (looked up at runtime, not a seeded
constant). Follow it rather than inventing a second style.

**What this means when you change the schema.** A green suite is not proof a migration is
safe — but a *red* one here is evidence about the schema, not a broken mock. Adding
`UNIQUE` to `tag_group.group_code` turned eight of these red because they insert codeless
rows that all collide on that column's `DEFAULT '0'` sentinel, which is exactly the
production breakage the tests were reporting. So:

- Apply migrations to `puzzlebot_test` (`pipenv run python migrate.py migrate`) and then run
  the suite, before assuming a schema change is good.
- Read a failure in these files as a claim about the schema first, and about the test second.
- `puzzlebot_test` is small (single-digit hunts), so "no duplicates here" says little about
  production. Migration 038's header is the standard to match: verify against prod, or say
  plainly that you could not and ship a pre-flight query in the header (as 040 does).

### Frontend tests

- `cd frontend && npm test` — vitest, in node (no jsdom): pure functions in `src/lib/` and rendered markup.
- `cd frontend && timeout 600 npm run e2e > /tmp/e2e.log 2>&1` — Playwright in a real Chromium (local only, not in
  CI yet). It builds the SPA itself (`vite build` into the gitignored `frontend/.e2e-dist`, from
  `e2e/global-setup.ts`) and serves it by request interception on `https://dashboard.example`, with a stateful fake
  API (`e2e/fakeApi.ts`, built on `ops/guide-screenshots/fixtures.mjs`); no server, port or network. Unmocked `/api`
  calls fail the test. Like the server (`@pushes_board()`), the fake pushes a board event on the activity socket
  after each successful given-answer write. Two projects: `desktop` (1280×900) and `phone` (390×844, tests tagged
  `@phone`; desktop Chromium at phone width, no touch emulation). Type-check the tests with `npx tsc -p e2e`.
- A Mantine Modal or Drawer stays mounted, and "visible" to Playwright, through its ~200 ms exit transition: to
  assert that something is STILL open after a key press, use `expectOpen` / `expectPanelOpen` / `expectDrawerOpen`
  (`e2e/helpers.ts`), which first wait for every running animation to finish; never a bare `toBeVisible()`.
- `@playwright/test` is pinned to **1.61.1** because its `browsers.json` wants chromium revision **1228**, the one
  cached in `~/.cache/ms-playwright`: nothing is downloaded. Bumping it needs `npx playwright install chromium`.
- Name browser tests `*.e2e.ts` (vitest collects only `*.test.*` / `*.spec.*`). Locate by role, label and text.
- The given-answers dialog's interaction (taps, row menu, Escape layering, the over-fill question, failures, live
  updates, the phone sheet) is covered in `frontend/e2e/given-*.e2e.ts`.

### Hand tests

Scripts live in `docs/hand-tests/`; build and read them with the global `hand-test` skill. Pins:

- **The page:** <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z> ("Puzzbot Hand-Test Run"). Reuse it, with a new
  `--run` each time. Runs before 2026-12-27b saved to a flat `results` collection.
- **Agents have no access to the test or live database.** The user runs SQL as root on `dedivps` (`sudo -i`), pasted
  whole; test is `puzzbot_new_test`, live is `puzzbot_new`:

  ```bash
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'expect 0: ...' AS `check`;
  SELECT COUNT(*) AS n FROM ...;
  SQL
  ```

  Run the queries against the local `puzzlebot_test` first, to check that they execute.
- **Most setup can't be SQL here.** Hunts, groups and puzzles need their Discord channels and Google files, and server
  settings are cached by the bot, so make them with bot commands in `discord` blocks (one command per message). SQL suits
  checking that the setup worked.

## Linting

```bash
pipenv run ruff check          # report
pipenv run ruff check --fix    # apply safe auto-fixes
```

- Config in `ruff.toml`, scoped to the pyflakes (`F`) rule set only — the high-signal
  correctness class (undefined names, unused imports/vars, malformed f-strings). Broader
  style rules (`E`/`W`/`UP`/…) are intentionally **not** enabled yet; widen later if wanted.
- **Do not blind-`--fix` `F401` (unused import) on `bot/` modules** (the general rule is in
  `docs/agents/python.md`). The load-bearing cases here: package re-exports
  (`bot/web/auth.py` re-exports `ADMIN_ROLES`) and test patch-targets
  (`patch("bot.core.puzzle_service.GuildSettingsDb")`). Those lines carry `# noqa: F401`
  with a reason; `__init__.py` re-exports are ignored wholesale via `per-file-ignores`.
  Review F401 fixes on production code before applying.

## Type checking

```bash
pipenv run basedpyright bot/    # must report 0 errors; CI enforces it
```

- `bot/` is pyright-clean as of 2026-07-05 (mode `standard`, config in `pyproject.toml`)
  and CI fails on any new error — fix new findings, don't suppress them.
- House patterns: business invariants the checker can't see are narrowed with
  `assert x is not None` right after acquisition (with the invariant named in a short
  comment); runtime-stapled attributes are declared on subclasses (`PuzzleBot`,
  `bot/web/typed_app.py`'s `BotQuart`); web handlers reach the bot/cogs through the
  typed `bot_app()` / `puzzles_cog()` / `gsheet_cog()` helpers, not `current_app`.
- `# pyright: ignore[...]` needs a one-line justification and should be a last resort
  (there are currently none in `bot/`).

## Database & migrations

- **Rule: migration → deploy → code.** The generic `commit()` writes every dataclass
  field by name, so adding a column in code before the migration runs crashes existing
  writes (`mysqldb.py`).
- Tracked DDL + runner: `migrations/NNN_*.sql` applied by `migrate.py`
  (`migrate` / `status` / `baseline`). See the README "Database setup" section.
- Don't change schema, enum backing values, or migration history unless the task requires it.
- A mini's parent is `PuzzleData.mini_of`, read from the mini's hidden `subpuzzle` tag. The column
  `puzzles.parent_puzzle_id` is only written (by `create_mini`) until stage 3 drops it; read
  `mini_of`, never the column.
- A puzzle's given answers (`puzzle_answers.given = 1`) load into `PuzzleData.given_answers`, never
  `answers`. Any SQL on `puzzle_answers` must say which it wants. Code from before migration 081
  reads them as the puzzle's own answers: once a site holds given answers, fix forward, never roll back.
- A mini can be the target puzzle of a hidden `Minimeta` group that holds its parent's given answers
  and nothing else: no members other than its own `target` row, no `subpuzzle` tag, so `check-2a.sh` allows a `Minimeta` group with no
  `subpuzzle` tag only when its target is itself a mini. It is made on the first placement or expected
  count (`_hidden_group_for`) and deleted with its mini (`_drop_given_group`, from every route that
  deletes a mini: `tag_group.target_puzzle_id` has no foreign key). A placement is an
  `answer_placements` row onto it. Placing adds no tag and announces nothing; it only schedules the puzzle's matching tab (below). The
  group is made under that mini's lock (or under its parent's and all its minis', as a placement
  does) and deleted under that mini's lock or its parent's (`delete_round` holds the group
  members' and target's locks; a change of type or of target that deletes the old target also holds
  its minis', `run_group_locked(target_minis=True)`); a placement holds the parent's lock and all
  its minis' in one acquisition (`_given_under_lock`, `with_minis=True`). A given answer is placed on a
  parent's minis only, never on any other group.
- A puzzle's given answers get a **matching tab** (stage 3, migration 082), the one tab for both
  tables: `GIVEN_LAYOUT` in `bot/core/matching.py` (rows rendered by `given_minis_rows` /
  `given_answers_rows`). It is an `additional_sheets` row with `given_matching = 1`; nothing else is
  stored. Its Tables are `given_minis_table_name(page)` / `given_answers_table_name(page)`
  (`bot/core/sheet_tables.py`), named from the tab's page id and found by name, never by position.
  `page_table_renames(old, new)` is the one list of page-derived Table names a move to or from the
  solved spreadsheet must rename (`_moved_table_renames`); add any new page-named Table there.
  `MatchingLayout` is how the hunt's tab and a puzzle's share `ensure_matching_tab` /
  `write_matching_header_rows` (`puzzles_gsheet.py`); the solve/unsolve/update header writers skip
  a `given_matching` extra (`_extra_takes_header`), as they skip a solver's tab, because its rows
  1-2 are formulas. It follows the puzzle (rename: `rename_extra_tabs`; solve: moves with the
  puzzle's tabs, so its page id changes) and is deleted with it. Never removable:
  `remove_sheet` and `unlink_sheet` raise `RuntimeError("matching_sheet")` (bang refusal line, web 400
  `matching_sheet`, no remove control in the drawer: `sheets[].matching` in the payload).
- **Refresh** (`refresh_given_matching_tab`): scheduled, never awaited, by `schedule_given_matching`
  from the given seams (`add_given_answers`, `edit_`/`remove_given_answer`, place / unplace /
  clear / `set_given_feeds_nothing`, `set_given_expected`), `refresh_parent_rollup`,
  `_after_minis_removed` and `rename_puzzle`. It runs through `refresh_given_matching_safe`:
  debounced per puzzle, at most one running and one trailing run (after `MATCHING_RERUN_DELAY`).
  A failed background refresh is logged (`logger.error` for a Table it could not update,
  `logger.exception` for a raise) and **not retried**: the tab catches up on the next change, or
  `!rebuild_matching` in the puzzle's channel repairs it (`rewrite_header_rows=True`).
- **Lock rule.** `refresh_given_matching_tab` holds `rollup_lock(("given_matching", parent.id))` and,
  only while it has to MAKE the tab (`_make_given_matching_tab`), takes `puzzle_lock(parent.id)`
  inside it: the reverse of the usual order. So nothing may ever await that refresh while holding
  that puzzle's lock (or a `puzzles_lock` that includes it): schedule it, as every trigger does.
  `!rebuild_matching` is the one awaiting caller and therefore has no `with_puzzle_mutex`. Making
  the tab blocks other commands on that puzzle for a few seconds, once per puzzle. It is listed
  among the deliberate lock-order exceptions in the `bot/core/locks.py` docstring.
- **Registered tabs** (`!register_sheet`, Manage → Unregistered tabs; spec 2026-12-27). A hand-added tab
  in a SHARED spreadsheet, matched to a puzzle or the hunt by a person: an `additional_sheets` row with
  `solver_tab = 1`, told from one the poller listed by `register_tabs.is_registered` (its title carries
  the puzzle's name, its own name does not), so it follows a rename and can be unlisted. Both edges go
  through `sheet_ops.register_tab` (`register_lock(hunt)` first, then the puzzle's lock). **An extra sheet
  is always in its puzzle's spreadsheet, a hunt working sheet always in the hunt's main one**: a solve
  writes a puzzle's tab and its extras in one request, so a tab from elsewhere is copied there and the
  original deleted last. Tab ids repeat between spreadsheets: compare them per spreadsheet.
- **Puzzle templates** (`!add_template`, the drawer's **Add a template**; spec 2026-12-28) are the visible
  tabs of the workbook `config.template_spreadsheet` names: no table, hide a tab to stop offering it. Both
  edges go through `sheet_ops.add_template`; the row looks like a registered tab's, so it behaves as one.
  **A template may use no custom named function**: Google's `copyTo` turns the name into `#REF!`, even
  where the destination has the same function. Run `ops/sheet-template/check_templates.py` after any change
  to the workbook.
- **Ask the puzzle's file, not the hunt's mode** (sheet engine stage 2, 2026-12-24). `hunt.sheet_mode` is
  only the default for where a NEW sheet goes; a hunt can hold tabs of its own spreadsheet and puzzles with
  files. How one puzzle's sheet behaves is asked through `bot/core/sheet_location.py`: `in_own_file(hunt,
  puzzle)` (its tab is in a file that is not the hunt's spreadsheet: it names one, or it has no sheet at all
  in a hunt whose new puzzles get files), `file_kind(...)` (`hunt` / `solved` / `own` / `group`),
  `lookup_sheet_mode(kind)` (what the extension is told for that one puzzle) and `new_sheets_get_own_file(hunt)`
  (the mode's default, for creation only). Do not add a `hunt.sheet_mode == "files"` test outside hunt
  creation, `set_sheet_mode` and `delete_hunt`. A test that wants "a files-hunt puzzle with no file" gives it
  no file id AND no tab id; with a tab id it is a tab of the hunt's spreadsheet. `tests/test_mixed_hunt_sheets.py`
  pins the mixed hunt.
- **`sheet_files`** (sheet engine stage 1, migration 087): one row per spreadsheet a hunt has, with its
  kind. Three kinds are DERIVED from existing columns and must not be written by hand: `hunt`
  (`hunts.google_sheet_id`), `solved` (`hunts.solved_sheet_id`), `own` (a puzzle's own file,
  `puzzles.google_sheet_id`; minis share their parent's). `SheetFilesDb.sync_hunt` makes the rows match,
  and `@syncs_sheet_files()` runs it after `create_puzzle`, `delete_puzzle`, `set_sheet_mode`, `reconcile`
  and `create_hunt_solved_sheet` (`create_hunt` calls `_sync_sheet_files` itself); `sync_all_sheet_files`
  runs once at start-up. A new service method that makes or removes a spreadsheet takes the decorator.
  A `group` row (a group's file, from stage 4) is authoritative: the sync never touches one. Nothing reads
  the table for behaviour until stage 2. The same `tests/conftest.py` guard covers `SheetFilesDb`.
- **The solve delay** (user, 2026-12-24; sheet engine stage 0, `docs/superpowers/specs/2026-12-24-sheet-engine-design.md`).
  A solve that would change the sheet's link waits 15 minutes: a puzzle whose tab is in the hunt's spreadsheet,
  in a hunt with a solved spreadsheet (`_defers_solve_move`). The solve writes the tab where it is
  (`move_puzzle_to_solved_sheet(..., defer_move=True)`) and records a `sheet_moves` row (migration 086,
  `SheetMovesDb`); the worker `bot/cogs/sheet_moves.py` ticks once a minute, and under the puzzle's lock calls
  `apply_due_solve_move`, then `after_solve_move` outside it (roll-ups, feeders' links, minis, board, pin).
  Unsolve cancels the row. Rows are saved because every push restarts the bot. A file moving to the Solved
  folder keeps its link and is not delayed. `solve_move_delay_minutes` in `config.json` shortens the wait on
  the test site. `tests/conftest.py` keeps the service's `SheetMovesDb` off the real database in every test
  (`make_hunt()` is a hunt that defers); patch `bot.core.puzzle_service.SheetMovesDb` to assert on it.
- **One spreadsheet often holds several groups** (user, 2026-12-24). Once groups have files, a file shared by
  two or more groups is the ordinary case, not an edge. Do not name a file by one group in copy or in code,
  and do not assume every tab in a file belongs to the same group. A shared file is named after all its groups
  (user, 2026-12-24): two in full ("Sideshow Alley and Big Top's file"); with more, the narrow places (the
  puzzle drawer) show the first two and a count ("Sideshow Alley, Big Top and 3 more's file") and the file's own
  panel lists them all. **The spreadsheet itself** (user, 2027-01-01) has the group's name, and when the
  target puzzle has the same name "Plum's Meta Sheet" (the board's kind: Meta, Metameta, Capstone, Runaround); shared,
  "Plum and Big Top" (`sheet_location.group_file_title`). `_settle_group_file_names` keeps it right after any change,
  with the Meta Matching refresh; it remembers each name, so Drive is called only when one changes.
- **Moving a tab** (sheet engine stage 3, migrations 088 and 089). `PuzzleService.move_block(hunt, puzzle, to_kind,
  to_sheet_id)` moves a puzzle's tab with its block (extras, subpuzzles' tabs, and every other tab when leaving
  a file of its own) to the hunt's spreadsheet, a file of its own, or (stage 4) a group's file. The order is the
  point: copy every tab (`PuzzlesGsheet.copy_tab`), save the `stub` row (if that fails the move
  is refused), save the new ids, record, then stub and delete the originals. An original typed in since the copy
  began is copied across again as "<tab> (edited during move)" before it goes (user, 2026-12-27);
  a copy or a save that fails removes the copies and changes nothing. **Clearing the old place is a job the
  worker finishes** (user, 2026-12-24): the `stub` row lists the original tabs still to remove (`old_pages`,
  with `clear_at` for when to try), `_clear_old_place` is the one routine that writes the stub and deletes
  them, `move_block` runs it and the worker runs it again within a minute if it did not finish (a failure, a
  restart). The stub goes in before the originals come out, and **a file is deleted only by a row whose
  `old_pages` is empty**. Do not add a second way to remove originals. The caller holds the puzzle's and its subpuzzles'
  locks (`puzzles_lock(with_minis_lock_ids(id))`) and runs `after_block_move` after releasing them. Each move
  writes a done `sheet_moves` row per puzzle (kind `move`; `from_kind` says how the old address is matched) and
  a pending `stub` row; the worker's `apply_due_stub` removes the stub after an hour (`stub_minutes` in
  `config.json` shortens it), deleting an old own file whole unless a puzzle names it again (then only the stub
  tab goes). Moving back inside the hour reuses the old own file, once it is clear, and removes the stub at
  once. A `sheet_moves` row outlives its puzzle (`puzzle_id` goes NULL, migration 089), so a stub is still
  removed when its puzzle is deleted; the worker reads a stub row again under the lock before working it. `data.find_moved_sheet` answers an old address with the puzzle's current
  place (`/api/puzzles/by-sheet?moved=1`, opt-in so older extensions are unchanged), and the `sheet_moved` push
  (`Notifier.sheet_moved`) makes extension 1.8+ look its open tabs up again and navigate them. Unsolve records
  an `unsolve` row when it brings a tab back. Reconcile expects a standing stub (`_pending_stub_places`): it is
  neither a stray file nor an orphan tab. Its callers are the three deliberate moves (below). A solved puzzle
  moves only when its group is collected (out of a file of its own, into the group's).
- **A group's file** (sheet engine stage 4, migration 090). A group records its file
  (`tag_group.google_sheet_id`, written only by `TagGroupJsonDb.set_file`); the file's `sheet_files` row is kind
  `group`, with the group that formed it and whether it is in the Solved folder. **A group's file is the
  spreadsheet its target puzzle's tab is in** (`PuzzleService.ensure_group_file`): the target's own file becomes
  it, link unchanged, or the group joins a group's file its target is already in. One file often holds several
  groups. **A puzzle in one does not own the file.** `PuzzleData.shared_file` is read at load, and anything that
  would delete, rename or move a whole file asks `sheet_location.has_own_file(puzzle)`, never
  `puzzle.google_sheet_id and not puzzle.mini_of` (that test takes a group's file with one puzzle). In a group's
  file: a solve sends the puzzle's tab, extras and subpuzzles' tabs to the end together, a subpuzzle's solve
  greens its tab in place (`_solve_in_group_file`); an unsolved block sits before the solved puzzles' tabs
  (`_group_file_open_index`); the file goes to the Solved folder once EVERY group naming it has a solved target
  (`_settle_group_file_folder`); a new puzzle made in a group that has a file is a tab there, in every mode;
  reconcile checks the puzzle's tab and never renames, moves or recreates the file for it (the file is checked once,
  by its groups: `_reconcile_group_file_folders`); the Drive edit poll
  marks the file (`SheetFilesDb.mark_edited`), not its puzzles, and does not adopt its tabs as extra sheets.
  Becoming a group's file re-kinds its recorded old addresses (`SheetMovesDb.rekind_from`), so they are matched
  on spreadsheet and tab and no stub row can delete the file.
- **The deliberate moves** (stage 4): `!move_sheet_to <group>`, `!own_file`, `!collect_sheets [group]`, and
  their dashboard controls (drawer, group menu). Both edges call **`bot/core/sheet_ops.py`**, which TAKES the
  locks, so call it holding none and put no `with_puzzle_mutex` on a command that uses it: the group's file is
  made under its target's lock, then each puzzle moves under its own and its subpuzzles', one at a time, and
  `after_block_move` runs after release. **One tab at a time into a shared spreadsheet** (review 2026-12-25):
  a move into a group's file or the hunt's own holds `locks.sheet_file_lock(<that spreadsheet>)`, taken BEFORE
  the puzzle's lock (`_move_one(..., into=)`), because the automatic moves are separate background runs and a
  few feed tags in quick succession started several at once, landing in each other's blocks. Only `sheet_ops`
  takes it, never under a puzzle lock; retiring or taking back a group's file holds it too. A move into a
  group's file reads the group again under the locks (`_into_group`) and is refused (`no_group`) when the
  group has gone or names another file: a Collect or fold works for minutes on a group it read at the start.
  A new puzzle's tab made in a group's file (`create_puzzle`) does not take this lock. A deliberate move sets `puzzles.sheet_moved_once`
  (`PuzzleJsonDb.mark_sheet_moved_once`). Collecting from the dashboard, and the sheet half of a fold, run in the
  background and post their summary in the hunt's general channel (a group of thirty takes minutes). A fold
  (`!consolidate_to`, the Fold dialog) carries the folded group's own-file puzzles into the destination's file
  when it has one, never makes a file, and moves already-placed tabs only when asked. Refusal sentences are
  `refusals.SHEET_MOVE_REFUSALS`. `tests/conftest.py` keeps `sheet_ops`' stores off the real database.
- **A mode is a set of defaults; `groups` is the third** (sheet engine stage 5). The modes are
  `sheet_location.SHEET_MODES`, and what a mode decides is asked there and nowhere else: `mode_uses_folder`,
  `new_sheets_get_own_file` (files and groups) and `groups_get_files` (groups only). **Do not write
  `mode == "groups"` anywhere else**: a third branch beside the other two is the thing this design exists to
  avoid. In a `groups` hunt three things happen by themselves (13 December rules): a group gets its file when it
  gains its target (`_group_gained_target`, called at each of the four places a target is set; add it to a
  fifth); a puzzle's **sheet follows its channel** into its target's file, once (`_schedule_sheet_follow`, from
  the "move" kind of tag and from a first feed tag that moves the channel; an add-only tag, an informs tag, a
  target puzzle and a puzzle that has moved before do not move; likewise the **channel** of a meta whose own group
  has a category stays there on its first feed, only `!feeds_only` or a drag moves it: user, 2027-01-01); and it returns to a file of its own when its
  last feed tag is removed (`_schedule_sheet_return`, from `untag_from`) or its group is deleted keeping its
  puzzles (`sheet_ops.after_group_deleted`, then `retire_group_file`). These moves need the puzzle's and its
  subpuzzles' locks, which no tagging edge holds, so they are **scheduled** background runs of `sheet_ops` that
  decide again from the puzzle once the locks are held: never await one under a puzzle lock. A puzzle made in a
  group's file is marked as moved once. Rule 1's offer (a file of its own for a group that shares one) is
  `sheet_ops.group_own_file`, asked after `!extract_target_to_category` and by a tick box in the Extract dialog;
  it is never automatic. Deleting a group with all its puzzles removes its file in one call
  (`_delete_whole_group_file`). **A group's file is never deleted for good: it goes to Drive's bin**
  (`GoogleSheets.trash_file`; user, 2026-12-25), from all three places that remove one
  (`_delete_whole_group_file`, `retire_group_file`, the worker), because the group's notes tab and tabs added by
  hand are in it. A puzzle's own old file is still deleted (`delete_file`): every tab left with the puzzle. A
  retired file's `sheet_moves` rows say `from_kind = "retired"` (`sheet_location.FILE_RETIRED`, a row's kind
  only, never a file's): the worker takes the whole file when the last note's hour is up, a deleted puzzle's
  row does not take it early, its old addresses are still matched on spreadsheet AND tab
  (`data.find_moved_sheet` matches only `own` on the spreadsheet alone), and `move_block` never reuses it as a
  puzzle's own file. Do not re-kind such rows `own`. Two rulings (user, 2026-12-25): **a puzzle stays in a group's file while it
  still has ANY tag into a group of that file** (`_still_in_a_group_of_its_file`; so losing a feed tag onto
  another group, or a group's feeders being flipped to informs, moves nothing), and only an untag that removes
  a feed tag can send a sheet back at all; and **converting a group's target back to a puzzle is deleting the
  group**: `convert_to_puzzle` schedules the same `after_group_deleted`, and a file with one puzzle left in it
  is that puzzle's own again (`retire_group_file` returns `own_again`). Another group's target never leaves
  that group's file by a move, a collect or a fold (`_anchors_its_file`).
- **Where an ungrouped puzzle lives in a groups hunt** (user, 2026-12-25; migration 091):
  `hunts.shared_unassigned_sheet`, on by default, written only by `HuntJsonDb.set_shared_unassigned_sheet`
  (Manage switch, `!update_settings shared_unassigned_sheet on|off`). On: a puzzle with no group's file to go
  to is a TAB in the hunt's own (Reference) spreadsheet; off: a file of its own. Ask
  `sheet_location.ungrouped_share_hunt_sheet(hunt)` / `ungrouped_kind(hunt)`, which also check the mode: the
  column is read only in a groups hunt. A new TARGET always gets a file of its own (it is its group's). A tab
  promoted to a target has its file formed in the background (`sheet_ops.form_group_file`: the tab moves to a
  file of its own, which becomes the group's; its link changes once). Rules 8 and 9 send a sheet back to
  `ungrouped_kind(hunt)` (`return_sheet_to_ungrouped`, scheduled as `sheet_ops.return_to_ungrouped`).
- **No channel is moved with `channel.edit(position=...)`** (user, 2027-01-01; `tests/test_channel_moves_guard.py`
  fails on one): one channel goes through `category_layout.place_channel` (TOP, ABOVE_LINE, BELOW_LINE, END), several
  through one `apply_category_order`. Both are called with `layout_lock` held and return once the cache shows the new
  order, so the next move, by anyone, is worked out from the channels as they are. Test a loop of moves over
  `tests/fake_guild.py` with `lag` set: a mock cannot show the fault.
- **Reconcile places channels in one request per category** (user, 2026-12-25): the whole-hunt reconcile
  records what needs placing and `_apply_channel_placements` applies one bulk order per category
  (`category_layout.apply_category_order`). Never a loop of `channel.edit(position=...)`: each one makes
  discord.py renumber every text channel in the server from a stale cache, and channels land either side of
  the solved line at random. A fold does the same when everything fits in the destination's one category
  (`_place_channels_together`, then `_wait_until_in_category` before reading the cache). **Discord changes one
  channel's parent per request** (400, code 40009; found on the test server 2026-12-25, when a fold of several
  channels was refused whole), so `apply_category_order` sends one bulk request per INCOMING channel, each with
  the final positions worked out once before anything moves; do not put two `parent_id`s in one payload. If a
  request fails the fold raises `discord_error` with the earlier channels already moved; a second try moves
  the rest. A fold into a split or about-to-split destination still places channels one
  at a time, but waits for the cache to show each move before the next (`_wait_until_left`).
- **Finished categories go last in their hunt's block** (user, 2026-12-27; `bot/core/category_order.py`): a group's
  category whose target puzzles are all solved moves to the end of the places THAT hunt holds, never to the end
  of the server, so hunts sharing a server stay in blocks and voice stays last. The main category and a
  targetless group never count as finished. Anything new that changes a target or whether it is solved calls
  `category_order.schedule(guild, hunt)`.
  **Each hunt on a shared server is one block, its voice categories last** (user, 2026-12-27): a new hunt goes below
  every hunt there and above hand-made categories under those (`place_new_hunt`), a new voice category at the end of
  its own hunt (`place_new_voice`), and `!reconcile` brings home one that another hunt has come between
  (`settle_voice`). Archived hunts still in the server count as blocks.
- **A promoted tab stays in the file it is in** (user, 2026-12-25): making a puzzle a target never moves its
  sheet. In a group's file the new group joins that file; a tab of the hunt's spreadsheet stays there and its
  group has no file (a file of its own is an OFFER: `sheet_ops.group_own_file`, after an extract).
  **Target puzzles sit together at the far left of their spreadsheet** (`_group_file_target_index`,
  `_targets_to_the_left` on promotion, and wherever a target's block is placed). On promotion that holds for
  a tab of the hunt's own spreadsheet too, in every mode (`_hunt_tab_target_to_the_left`); other unsolved puzzles go
  before the solved ones, as before.
- **The sheet choice for a new target** (user, 2026-12-25): `create_tag_group(..., sheet_group=)` makes the new
  target's sheet a tab in that group's spreadsheet (`!mp Name sheet=<group>`, split off by
  `split_sheet_option`; `sheet_tag_group_id` on `POST /hunts/<uid>/metas`; a select in the new-group dialog).
  Default: a sheet of its own. **Sharing a sheet says nothing about Discord**: the new group always gets its
  own category.
- **A plain group has a file too** (user, 2026-12-25; migration 092): a group with no target gets a new
  spreadsheet with one tab, a notes tab named after the group, recorded in `sheet_files.notes_page_id`, which
  stays first (`_make_plain_group_file`, reached through `ensure_group_file`). Made when the group is made in
  a groups hunt, and on demand by collect or a move anywhere with a Drive folder. Its members have no feed
  tag, so taking a puzzle out of a group altogether also asks the return question (`untag_from`).
  Deleting the puzzle that holds a group file's last tab leaves a new notes tab in it
  (`_leave_a_notes_tab`, from `delete_puzzle`): the group lives on, so the file stays.
- **A group's file made only for a move that then fails is taken back** (`undo_group_file`, from
  `sheet_ops.move_into_group`), unless something else has arrived in it. The worker reads a SOLVE row again
  under the puzzle's lock, as it does a stub row. Reconcile reports pending `sheet_moves` rows more than ten
  minutes overdue (`_report_overdue_sheet_moves`); it never acts on them.
- **The mode can be changed at any time, and nothing moves when it is** (user, 2026-12-24; stage 6).
  `set_sheet_mode` takes any of the three modes whatever the hunt holds; the old `sheet_mode_locked` refusal is
  gone. With a puzzle or a group in the hunt it is `_set_mode_in_place`: only the defaults change, nothing is
  renamed or deleted, and a solved spreadsheet the hunt has keeps taking the hunt spreadsheet's tabs. A hunt
  that has never had a Drive folder gets one on its first switch away from tabs, and its own two spreadsheets
  are moved INTO it (a move keeps a link), which keeps true what sharing and `delete_hunt` rely on: **a hunt
  with a folder has everything in it**. Both go by `hunt.drive_folder_id`, not by the mode. An empty hunt is
  still tidied (renamed to "<hunt> Reference", folders deleted on the way back). So after a switch a hunt holds
  both kinds of sheet, which is what stage 2's file questions are for: never decide how an EXISTING sheet
  behaves from `hunt.sheet_mode`. The dashboard offers the mode as `SheetModeSelect` (create form, team-server
  setup, Manage); `lib/sheetMode.ts` has the three options.
- **A puzzle and its minis stay together** (user, 2026-12-20), in a tabs hunt as in a files hunt's one
  file. A mini's tab lives in whichever spreadsheet its parent's tab is in. So in a tabs hunt a mini's solve
  or unsolve is written on its tab where it is (`mark_solved_in_place` / `mark_unsolved_in_place`, chosen
  by `_mini_marks_in_place`); it is the PARENT's solve or unsolve that carries every mini's tab across
  (`sync_minis_side`, scheduled after the commit by `_schedule_minis_side_after`, one mini's lock at a time,
  never awaited under a puzzle lock). The rule is the state, not the event: a mini moves whenever its side
  differs from its parent's, which also heals minis that crossed alone before this rule (at the next solve
  or unsolve in that family). When the bot starts, `sync_stranded_minis` (scheduled once from the Puzzles cog's `on_ready`) carries
  home any mini left on the other side, because a restart mid-carry, which every push causes, would
  otherwise strand it (`PuzzleJsonDb.get_stranded_mini_parents`). **A block is never split, and its order is: main tab, matching tab, unsolved
  minis, solved minis.** A new mini's tab is made by `mini_insert_index` in both kinds of hunt; a solved
  mini's goes to `mini_block_end_index`; and `compute_insert_index` anchors a new puzzle's tab after whole
  blocks (`_zone_tabs`: a mini's tabs and a matching tab count in their owner's zone, a solved mini still
  counts, a tab on the other spreadsheet does not). A solver's own tab in a file is not part of the block.
  An extra sheet is recorded on its puzzle's side (`add_sheet`), since an unsolved mini can now be on the
  solved spreadsheet.
- **A mini's own table** (stage 5, migration 083 `puzzles.given_ready`): each mini of a puzzle that has
  given answers carries a Table of the given answers placed on it (`matching.given_mini_rows`, written by
  `GoogleSheets.render_given_table`). It is the tab's own Table, under `contribution_table_name(page)` and in
  the four-column band a target's tab has, which it fills (`GIVEN_TABLE_HEADER`: key, Answer, Length,
  Notes; the bot writes the first three, Notes is the solvers'). New rows go in at their place in the given
  list by `reconcile_table(in_order=True)`: an `insertRange` across the Table's width per new row
  (`table_reconcile.place_in_order`), never a write over the cells below, because solvers work in this tab.
  The header is chosen per puzzle by `_own_table_header` / `_own_table_kw` (a mini's own Table is only ever
  this one), so promote, find, rename-on-move and archive are the target code, unforked. `given_ready` is
  the stored truth that the mini's tab is laid out that way: `_header_shift` reads it, it is set as soon
  as the tab has been laid out (before any row is written), and it is never cleared. `commit()` does not
  write it (`SPECIAL_ATTR`): only `PuzzleJsonDb.mark_given_ready` does, so a stale copy saved whole cannot
  put it back. The minis' tables are done even when the matching tab itself fails or has lost its Tables. A mini is made ready by `create_mini` when its parent
  already has given answers (the tab is generated in the target layout), or by the first refresh after the
  parent gets some (`_refresh_given_mini_tables`, the last step of `refresh_given_matching_tab`: a promote
  under the MINI's lock, then the flag, then the Feeds line written back). So the lock rule above extends
  to the minis: nothing that holds a mini's lock may await that refresh.
- **Cost.** A steady refresh is 3 Sheets reads and up to 2 writes; making the tab about a dozen
  calls, once. A tab deleted by hand is made again by the next refresh (its row updated; notes
  gone). A Table renamed by hand is reported, not guessed at (`_heal_given_table_names`), unless its
  name is the same pattern for another page id: then it is renamed back.
- **Dashboard panel** (stage 4, no migration): `GivenAnswersSection` shows **Sort onto minis** (drawer, puzzles
  with given answers and minis, not archived) and `PuzzleDrawer` opens it in a modal around
  `GivenMatchingPanel`. Every decision is a tested pure function in `frontend/src/lib/givenMatching.ts`
  (`givenRows`, `givenTotals`, `givenTap`, `reconcileGivenSelection`, `applyGivenOps`, `givenOverfill`,
  `givenOverfillPrompt`, `checkGivenExpectedInput`, `givenHint`, `confirmedOps`, `reconcileGivenPanel`,
  `givenPanelBusy`, `givenCanUnplace`, `givenAlsoOnMinis`, `givenExpectUnchanged`); a confirmed over-fill
  re-derives its ops on the current data (`confirmedOps`) and only ever places, never takes off; the component only forwards them. Its clicks, Escape handling, row menu, phone sheet and dialogs are
  covered in a real browser by `frontend/e2e/given-*.e2e.ts` (`npm run e2e`, see "Frontend tests"); a real server,
  Discord, the sheet and a real phone still need the hand-test in `docs/PLANS.md`. Escape layering: Mantine's modals
  listen for Escape on `window` in the CAPTURE phase, so the panel's own Escape listener is a capture listener too
  (a bubble one, added by the re-render a closing menu or question causes mid-event, also ran). Tap-then-tap only, no drag.
- **Optimistic hooks** (`frontend/src/api.ts`): every given-answer write (`useAddGiven`, `useEditGiven`,
  `useRemoveGiven`, `usePlaceGiven`, `useGivenFeedsNothing`, `useSetGivenExpected`) writes its shown state into
  the cached board at once and counts as in flight (`givenInFlight`, `flightStart`/`flightSettled`). The first
  five count per `(hunt, puzzle)`: a response is applied, and a failure rolls back, only when it is the last
  in flight on its puzzle (`givenOptions`, `placementOptions`), so quick taps never overwrite each other.
  Set-expected counts under its own key (`expectedFlight`), so it never changes which of those is "last".
  **The rule, enforced in one place:** while this tab has a given write in flight for a hunt, nothing
  replaces that hunt's board on screen. `fetchHuntBoard` (the hunt query's `queryFn`) drops a response that
  arrives during such a write and keeps the board in hand, whatever asked for it (the 30 s poll, a board
  push, another action's refetch). Do not add per-trigger guards for this: three were needed before the rule
  was put there (2026-12-18).
  The board is refetched once, when the hunt's last write settles. While `givenWritesInFlight(uid)` is true,
  `HuntBoard`'s board-event handler skips its hunt refetch (the server's push after each write, below, would
  otherwise replace the cached board and take the later taps' shown state off the screen until their own
  replies landed: `frontend/e2e/given-live.e2e.ts`, tests M and M2). So a teammate's change arriving mid-write
  is shown when the write settles, and a request that hangs holds off that tab's board refreshes for the hunt
  until it ends. The handler's other refetches (evidence, canvases, puzzle images) are not skipped. A test
  that starts one of these writes must settle it: the count is module state and outlives the test.
- **Rebuild route** `POST /api/puzzles/<id>/given_matching/rebuild` (organisers; `rebuild_given_matching` in
  `bot/web/actions.py`) AWAITS `refresh_given_matching_tab` and takes NO puzzle lock, as `!rebuild_matching`
  does: the refresh holds the roll-up lock and takes the puzzle's own inside it (`bot/core/locks.py`). It
  returns 200 `{ok, problems}`; an exception is 200 `{ok: false}`.
- **Load.** Each placement call (`place_given_answer`, `unplace_given_answer`, `clear_given_placements`,
  `set_given_feeds_nothing` in `bot/core/puzzle_service.py`, each `@pushes_board()`) makes the decorator call
  `WebNotifier.board_changed` (`bot/web/notifier.py`), which publishes one `{"type": "board"}` event via
  `events.publish`; it fires once per call even when nothing changed, nothing coalesces the events, and every
  open dashboard tab refetches the whole board on each (the activity-feed handler in
  `frontend/src/pages/HuntBoard.tsx`). Sorting a long list quickly is the heaviest thing a solver can do to the server.
  The sheet's matching tab follows a few seconds later (debounced); the panel does not wait for it.

## Architecture notes

- **`bot/core/`** is the ctx-free service layer (introduced in M3). New business logic
  belongs there, called by both the Discord bang-commands and the web dashboard — not
  duplicated. The legacy `web_*` twins in `bot/cogs/puzzles.py` are being collapsed onto
  it; don't add new `web_*` twins.
- Shared role/status/priority constants live once in `bot/core/constants.py` — import
  them, don't redefine.
- `bot/cogs/puzzles.py` is a ~2,700-line god-cog and a contention magnet; keep edits
  focused and prefer moving logic into `bot/core/`.
- **A stored picture's bytes never change** once its media row exists: every upload, crop or
  re-encode makes a new media row/path. `/api/media/<id>` relies on this and is served
  `Cache-Control: private, max-age=31536000, immutable` (tiles `max-age=86400, immutable`). If
  bytes for an id ever had to change, the id must change too, or browsers keep the old picture for a year.
- **A team server's emoji come from its hub** (user, 2026-12-26; migration 093,
  `bot/core/setup_emoji.py`, whose docstring has the rule). Templates carry no emoji and a new
  server has 50 slots, so the hub keeps a pinned list of names (`guilds.setup_emoji`; NULL = the
  default list, `''` = cleared) and a fill number (`guilds.setup_emoji_fill`, default 40): pinned
  first and whatever the number, then the hub's newest STILL emoji until the server has that many
  still emoji counting the team's own. Animated emoji are copied only when pinned. Names match
  exactly, capitals included. Nothing is ever deleted or replaced. One at a time, never in
  parallel. Setup starts the copy in the background AFTER its reply (`schedule_copy`: discord.py
  waits out a rate limit however long, so nothing may await the copy on the way to a reply; one
  create is given `CREATE_TIMEOUT` and then the copy stops) and `!copy_emoji` repeats it.
  `tests/conftest.py` stops a mocked setup from starting a real copy.
- **Jigsaw boards grow, but only as drawn** (user, 2026-12-23: the board grows by itself and
  shrinks back). The board's picture is never replaced. Where a piece reaches past the picture's
  edge the editor, the thumbnail and exports draw the board bigger on that side, in the board's
  own flat colour, and nothing about the size is stored: it follows from where the pieces are
  (`frontend/src/lib/boardExtent.ts`). So any mark's coordinates may sit up to `MARK_REACH` (4)
  board sizes outside the picture (`bot/core/markup_shape.py`, kept equal in `boardExtent.ts`).
  Only pieces grow the board; ink, text and stamps may go anywhere on it and in its band, and
  the board stays big enough to keep them in that band (user, 2026-12-23: marks go wherever
  pieces can). `MARGIN` (0.25) is now only the width of the band. In `MarkupCanvas` the grown
  area is painted outside the layout box on purpose, so growth never moves the view; `toNorm`
  holds a point to the board's current limits, so a hit test must use the unclamped point.
- **A mark-up selection holds any kind of mark** (pieces, ink, text, stamps): Shift+click or a
  box, moved by one delta (`frontend/src/lib/pieceSelect.ts`, `usePieceEditor`). Only pieces
  lock; handles and stacking are single-piece.
- **The master sheet template** (`config.master_spreadsheet`) holds only the REFERENCE tab
  and the spreadsheet's named functions. Every tab the bot makes (puzzle, meta, extra,
  Meta Matching, Evidence) is built in code, and new spreadsheets are Drive copies of the
  master only so they carry the named functions, which the Sheets API cannot create.
  Don't reintroduce a dependency on a template tab. A record of the master lives in
  `ops/sheet-template/`; re-run its `export_master.py` after editing the master.
  Keep COPYING the live master rather than importing that record (decided 2026-12-03):
  a copy keeps the named functions' descriptions and argument help, which solvers use,
  and an Excel export/import loses them (`restore_master.py` is disaster recovery only).
  Others edit a shared copy; export it with `--id`/`--out`, diff against the record,
  and put a reviewed copy live by pointing `master_spreadsheet` at it.

## Group general chats

**Every group with its own Discord category has a general chat**, `<group>-general` (user,
2026-12-31; spec `docs/superpowers/specs/2026-12-31-general-chat-every-group-design.md`). What was
said in a deleted channel can't be got back, so that is the mistake to guard against; a spare
channel costs almost nothing.

- **`tag_group.chat_channel_id` (migration 095) is the only way to find a chat.** Ask
  `group_chat.channel(guild, group)` (`bot/core/group_chat.py`); write it only through
  `TagGroupJsonDb.set_chat_channel` (`commit()` does not). Never find a chat by name: the old name
  rules live only in `group_chat.find_existing`, which adopts the chats of older groups (at
  start-up, `Settings._adopt_group_chats`, and in `!reconcile`). A channel is never both a puzzle's
  and a group's chat.
- **A chat is deleted only when its group ends** (delete group, convert the target to a puzzle), or
  by a fold when nobody but the bot has posted (`group_chat.has_posts`; unreadable counts as
  posted). The archive commands copy it into a thread first.
- **Every category teardown must rescue other groups' chats** (a used chat stays in the category it
  was folded into). `delete_round` and `convert_to_puzzle` move them (`_move_out_other_chats`),
  `consolidate_to` carries them. And at delete time no teardown deletes a channel the database
  still gives to something that is staying, puzzle or chat: that is checked in the shared teardown
  in `bot/core/category_layout.py` (`delete_group_categories`, `delete_single_category`). Put a new
  teardown through those.
- **Commands: a chat answers for its own group** (`_tag_group_for_channel`), wherever it sits.
  `_category_group` / `_owner_for_channel` answer whose category a channel is in; ask them for
  layout. `!sync`, `!archive_group` and `!archive_category` refuse in a chat outside its own group's
  categories (`_refuse_displaced_chat`).
- **`!reconcile` adopts, makes, renames and moves home** (`_reconcile_group_chats`, not on an
  archived hunt). A new kind of action for a chat goes there, and one that changes nothing goes in
  `NEEDS_A_PERSON` (`bot/core/reconcile.py` and `ReconcilePanel.tsx`). A stored chat is "gone"
  only when Discord says NotFound (`_channel_exists`), never because the cache misses it.
- **Going back to Metapuzzle, Capstone or Runaround offers the kept puzzle.** `kept_target_for`
  is the one place that decides which.
- The bridge mirrors stored chats from their first message (`bot/cogs/bridge.py`), and the unread
  route lists them as `kind: "group"`.

## Group links and the Reference tab

A group can have its own page on the hunt site (`tag_group.url`, migration 096), apart from its
target's link. Puzzle Chat 1.9 shows the group's general chat there, even when the page is also a
puzzle's link (user, 2026-12-31; spec `docs/superpowers/specs/2026-12-31-extension-1-9-design.md`).

- **Every rule is in `bot/core/group_link.py`**; go through it, never `TagGroupJsonDb.set_url` or
  `move_url` (`commit()` skips the column). A group and a puzzle may share a page; two groups of one hunt may
  not, so that is a confirmed move (`page_taken`, `move_changed`).
- Set from the extension, the board's heading (`GroupPageLink`; the phone heading only opens it) and
  `!link` in the group's general chat (`PuzzleService.set_group_url`). The general chat's pin links the
  page, so every write ends in `refresh_group_pins`.
- **Nothing in that module is async, and that is its lock.** An `await` between the check and the
  write would let two people give one page to two groups.
- Teams of a shared hunt: a link is copied to the group of the same name that has none, when it is
  set (`share`) and when a group is made (`fill_from_teams`). Any new way of making a visible group
  calls `fill_from_teams` after its first commit. Clearing is never shared.
- `/api/page-keys` lists every group, plain and empty ones too. 1.8.0 skips a group whose target it
  cannot find; `extension/test/pageKeys.test.js` pins that against a frozen copy of 1.8.0's matcher
  (`test/fixtures/pageKeys-1.8.0.js`): do not update that copy.
- `GET /api/groups/<id>/chat` gives the group's chat, or its target's own reply when it has none.
- **`hunts.reference_sheet_page_id` (migration 097) is the REFERENCE tab's id, and 0 is a real one:**
  test for None. The bot finds it once by title (`ensure_reference_page`: when a hunt is made, at
  start-up, and when `google_sheet_id` is set by hand). `hunt_sheet_url` is null without it, because
  a link to the spreadsheet alone could open a puzzle's tab.

## Priority: only what a person chose is stored

**Priority means how much the team needs the answer**, not how hard or how appealing the puzzle is
(user, 2026-12-31). So a puzzle follows what it feeds. Rules with examples:
`docs/superpowers/specs/2027-01-01-priority-follows-design.md`.

- **`puzzles.priority` and `tag_group.priority` hold what somebody set, NULL for nobody** (migration
  098). Never show or compare them. What is shown comes from `work_out` in `bot/core/priority.py`, a
  pure function of the whole hunt: the board calls it in `attach_priorities` (which replaces the stored
  value in the payload), Discord through `priority_facts.shown_priority` / `hunt_priorities`.
- **A new rule goes in `work_out` and nowhere else.** No tag, solve, unsolve or delete writes a priority;
  each used to, and could not be undone. `test_the_board_works_out_the_same` holds the two readers
  together.
- Write through `PuzzleService.update_puzzle_field` / `set_group_priority`; `commit()` skips the columns.
  A group with a target has no priority of its own: it is the target's, under the target's lock.
- `priority_kept` marks one set while all the puzzle feeds was solved. It is cleared by a new feeds tag.
- One change can alter dozens of pins. `PriorityPins` refreshes the ones that differ, a few seconds after
  any board push (`DiscordNotifier`).
- "solved" is shown, never stored or picked. It is not in `PRIORITIES`.

## Dashboard look: what a colour means

Settled with the user from before/after pictures (2026-12-24). The board is read for hours, so a
colour on it has to mean something about a puzzle; the chrome has none of its own.

- **Blue: this still needs doing, or this does something.** A puzzle that is not solved has a light
  blue background, on a board row and on an Arrange card (`tr[data-open]` in `PuzzleTable.css`). A
  light button with no colour of its own is blue, and so is "Work on this puzzle" (`theme.ts`).
- **Solved: no background, a grey name, a bold answer.** The same on a row, an Arrange card and a
  solved group's heading. Not a green background: at full strength that was the loudest thing on
  the board, and with none at all solved and unsolved looked too alike (user).
- **People in voice: the row's own stronger, more violet tint** (`--puzzle-voice-wash`). It has to
  show among the blue rows; the user asked for it to stay.
- **Status, kind and priority keep their colours** (green solved, yellow working, red stuck; grape
  target, orange capstone). A group's side line has its target's kind colour, a plain group's is **green**
  (`groupKind`, user 2027-01-01; the extension's GROUP badge the same), and Unassigned has none. "Unstarted" and "Medium", where every puzzle starts, are plain grey
  text (`lib/badgeStyle.ts`).
- **Capitals:** kind badges (META, CAPSTONE, MINIMETA) keep theirs; status, priority, an
  answer count ("2 of 2"), "2 groups" on an Arrange card and a dialog's count ("5 links will
  change") are written as they are said (user, 2026-12-25). No badge's words are ever cut short to fit, and nor is a choice in a
  closed select: where a label can be long, use `WrapSelect`, whose box is a button that wraps.
  A dialog's bullet list takes `POINTS` (`GroupFile.tsx`): Mantine's plain `List` runs a long
  item past the dialog's edge.
- **Everything else is ink:** links (underlined), filled and subtle buttons, ticks, row icons. A row
  button that solves, unsolves or deletes shows green or red only when pointed at or focused. Row
  buttons are never hidden behind hover or a menu: Mark solved is the board's most used action,
  and a phone has no hover.
- **The hunt list's cards use the same two colours:** a running hunt is light blue, an old one
  plain with a grey name. A card shows the board's own solved count (`data.get_hunt_progress`,
  one grouped query for the visible hunts: the list is re-fetched whenever any board changes,
  so keep whatever it asks for that cheap) and what comes next (`huntCardWhen`). It does not
  repeat the server's name, which heads its section, nor say "Archived" under "Old hunts".
- **Type** is Atkinson Hyperlegible Next, with its Mono for answers, served from
  `frontend/src/fonts/` (no font host, no npm package).
- Ink is a Mantine virtual colour over two ramps tuned by index (`theme.ts` says which places
  Mantine reads). Do not reach for `primaryShade` or `autoContrast` to adjust it: the first moves
  every colour's shade, the second cannot read a virtual colour.

### The board on a phone

The user's own list (2026-12-24), to get the puzzles higher up a phone screen. Below 768px:

- The search box stays in view; Status, Priority, Type, Hide solved and the sort open from one
  **Filter and sort** button, which counts what is set (`PuzzleFilterBar`, `filterCount`).
- No progress bar: "10/21 solved" is text at the end of the clock's line. No voice badge beside the
  hunt's name (so no link to the hunt's voice channel there; people on a phone join from Discord).
- The hunt site's login opens from a **Login** button on the links' row (`HuntInfoPanel` `compact`).
- A group's heading shows its file as an icon, like the heading's other buttons, with no "Group file"
  words and no edit time (`GroupFileLink` `compact`): with them the name wraps and the code is cut.

And wherever the view tabs give way to the view picker (below Mantine's `md`): **New puzzle** and
**New group** are one **New** menu beside the picker (`CreateControls` `merged`).

A laptop has none of these. Do not "tidy" them onto it: it has the room, and each costs a click.

- **In the extension the key table is the one place that says what a page is** (`lib/pageKeys.js`).
  A saved link is written into it at once (`applyLink`), then the table is reloaded. Do not keep a
  linked page anywhere else: a tab's remembered target is only used when the table has no group there.
- A group's page names no puzzle, so Close solved keeps it and the correction log is not told.

## Hunt sites, teams and page matching: what we deliberately do not guard against

Read this before "fixing" a cross-hunt or cross-site case in the extension's page matching
(`extension/src/lib/pageKeys.js`, Close solved in `extension/src/background.js`, key derivation in
`bot/core/page_match.py`). These are settled decisions (user, 2026-12-02), not gaps.

1. **One person works on one team's copy of a hunt at a time.** Someone may be in two hunts at once,
   but then they are two different websites. Two hunts that share a site are two teams' copies of the
   same hunt.
2. **A hunt-site address is the same page for every team.** So folding or closing a puzzle page never
   needs to know whose copy matched; it is the same page whoever stored the link. Only the *chat*
   belongs to a team, and chat must never show another hunt's.
3. **Seeing two teams' copies at once is a tester's situation.** Hunt visibility is "holds the team
   role" (`hunt_visible`), with no admin widening, so it only happens to someone holding both teams'
   roles. Support it as far as it is cheap: the current hunt (ONE for the whole browser: the hunt
   whose board was last looked at in any window, or one chosen in the picker at the moment of
   choosing; a sheet, an opened page or a page shown again selects nothing) decides the chat, and Close
   solved acts for the hunt whose board it was pressed on. When the current hunt lists the page's site, only
   its matches count: a page it does not know shows nothing, never another team's chat. The same
   holds for a tab remembered for another hunt's puzzle and for "Show its chat here" naming one: kept,
   but not shown until that hunt is current again.
   The picker's hunt follows the same hunt (the hint the extension sends; `detect_hunt` lets it win
   on a site it lists). Known cost, accepted: two *different* hunts on one host (two events in
   different folders of the same site) are told apart only by the current hunt (the board last
   looked at, or a picker choice), not by the folder. Do not add per-tab hunt tracking, hunt
   preferences or match re-ordering to make it perfect. An odd result there (a page left open, the
   picker shown) is acceptable.
4. **A puzzle's code identifies it on every site its hunt lists.** A hunt's sites are its own (the
   hunt address and its hand-set links' hosts: often a hunt site plus the host serving its PDFs), and
   a puzzle's page on one and its PDF on the other carry the same code. Do not tie a key to the site it
   was derived from. The three-links-per-site threshold only decides whether a word is trustworthy as a
   code.
5. **The cost of a wrong close is one tab**, which the browser reopens. Weigh a guard against that, not
   against data loss.

What does matter across hunts: nothing a route returns may reveal another hunt's data (ids are
global, so check the hunt before echoing anything about a row), and chat, sheets and links must stay
inside the hunt they belong to.

## Command reference & help text

- **`docs/commands.md` is the canonical command reference** — every chat command (in
  `bot/cogs/puzzles.py` + `bot/cogs/utility.py`) with its arguments, run context and
  permissions. Read it to find the right command or its bang/slash surface.
- Per-command **help text lives in the docstrings** in `bot/cogs/*.py` and is what
  `!help <command>` shows in Discord. House style: a one-line summary, then
  `Usage:` / `Example:` lines, then aliases/permissions. The `!` prefix is hard-coded in
  examples (discord.py's default help does **not** substitute a `{prefix}` placeholder).
- **Keep both in sync with the code.** When you add, remove, rename, or change a command's
  arguments or permissions, update (a) its docstring and (b) the row in `docs/commands.md`;
  for hybrid/slash commands keep the `description=` consistent with the summary (≤100 chars).
- **Bang↔web parity has deliberate exceptions.** The aim is for every model-changing bang
  command to have a web-dashboard equivalent (both surfaces call the shared `bot/core/`
  service layer — see *Architecture notes*). A few are **bang-only by design**, with no web
  equivalent — don't file these as parity gaps: the **channel-archiving family**
  (`!archive_group` / `!archive_category` / `!archive_channel` / `!archive_solved_manually`),
  which is Discord message-history plumbing (copy a channel's history into a thread, then
  delete it) with no model logic to expose, and the **`!sync`** family, a Discord-ergonomics
  bulk-tag shortcut. See the *Archiving* section of `docs/commands.md`. Two organiser
  maintenance commands are bang-only too: **`!refresh_pins`** (re-posts Discord pinned info
  messages after a layout change; it changes no model data) and **`!tidy_category`**
  (re-sorts a Discord category's channel order around the solved divider; Discord layout
  only).

## Team decks

- **`docs/decks/` holds three slide decks** (solvers, organisers, admins) that teach the team the
  bot before a hunt. Its `README.md` is the record: how to build and check them, the rules for
  their wording, and what the **New** markers mean.
- **They are living documents and say what `docs/user-guide.md` says.** When a change alters what
  a person clicks, what a command is called or what happens afterwards, update the guide and then
  the slide that covers it. Edit the source files and run `python3 docs/decks/build.py`; never
  edit a built `.html` deck, and commit sources and built files together.

## Deployment & infrastructure

- **`docs/dashboard.md` is the authoritative deploy/infra reference** for the SPA +
  embedded Quart API (deploy steps, OAuth setup, nginx reverse-proxy config, serving
  model, local dev). Read it before touching deployment.
- **Test-site topology:** nginx on the edge box `souwester` terminates TLS for the
  internal-only hostname `puzzweb.home.meldon.net` and reverse-proxies to the bot box
  `redhat.home.meldon.net`, which runs the bot + embedded Quart on `:8099` (one
  upstream, no CORS — Quart serves both `/api/*` and the built SPA). DB is
  `puzzlebot_test`.
- Quart starts from `setup_hook` only when `web.enabled` is true in `config.json`
  (gitignored; see `config.json.dist` for the `web` block).

## Worktrees

**Convention: reuse a persistent worktree** (`.claude/worktrees/working-1`,
`.claude/worktrees/working-2`, etc.) rather than creating a new one per feature — each
already has its pipenv venv, `config.json`, `google_secrets.json`, and
`frontend/node_modules`, so there's no setup. Work directly on the worktree's own branch
(`working-1`, `working-2`, …); after merging to `staging`, resync with
`git merge --ff-only staging` from inside the worktree.

Only create a fresh worktree for genuinely parallel work. Full setup gotchas and the
from-scratch steps are in **`docs/WORKTREES.md`** (branch from local `main` not stale
`origin`; per-worktree pipenv venv; copy the gitignored `config.json` + `google_secrets.json`;
run tests with `pipenv run python -m pytest`).

## Team-role gating writes every channel

A category edit is not enough to gate a hunt: a role change updated the categories and left `#general`
visible to the whole server (test server, 2026-12-27). `_apply_gating_overwrites` writes each channel
itself, over `_hunt_categories` (overflow and voice included). Keep any new gating path on that seam.
Mock tests cannot show what Discord does, so a change here needs a look at a channel's permissions on test.
