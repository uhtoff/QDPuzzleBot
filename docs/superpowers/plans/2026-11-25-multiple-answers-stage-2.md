# Multiple answers — Stage 2: expected answer count, derived solved, answer commands

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A puzzle is solved when its answer count reaches `expected_answers`. Every answer write, from Discord or the dashboard, can move a puzzle into or out of solved. Every surface can say "1 of 3".

**Architecture:** The pure seam (`bot/core/answers.py`) gains the stage 2 rules and sets `solved` and `status` from the count itself. `PuzzleService` stops hard-coding "solve" and "unsolve" side effects per method. One commit tail, `_finish_answer_write`, compares `solved` before and after the seam call, then runs `_enter_solved` or `_leave_solved`. Both are extracted unchanged from today's `solve()` and `unsolve()`. The edges (cog and web) do the same before/after comparison to pick their presentation (solved embed and channel move, reopened embed and move back, or the update embed). The `!solve` cut-short warning is a typed exception raised by the service before anything is written. Both edges catch it: Discord shows three buttons, and the web returns 409 so the modal can show the same three choices.

**Tech Stack:** Python 3.12, discord.py, Quart, MySQL 8 (CI) / MariaDB 10.11 (prod), pytest (`asyncio_mode = auto`), basedpyright, ruff; React + Mantine + TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-11-25-multiple-answers-design.md` ("Solving rules", "Dashboard" solve modal, "Build order" stage 2). Read it with `docs/superpowers/plans/2026-11-25-multiple-answers-stage-1.md` (its "Carried forward" section is discharged here).

## Global Constraints

- Migration `migrations/066_puzzle_answers_repair.sql`. Latest on staging is `065_puzzle_answers_backfill.sql`. Re-check every worktree for a clashing 066 before merging.
- No MariaDB-only syntax. Full-line `--` comments only (see `migrate.py`).
- **"Declared count"** = `expected_answers_confirmed and expected_answers > 1`. The default 1 is never declared, even though it is stored confirmed. This reconciles two spec lines: "silently when the count is a guess or the default 1", and `!partial` "If the count is confirmed and this answer meets it, the puzzle solves". Without it, `!partial X` on every fresh puzzle would solve it.
- Invariant after every seam call: `puzzle.solved == (len(answers) >= expected_answers)` and `puzzle.solution == derive_solution(puzzle)`.
- `!answers N`: N is an integer from 1 to 50. `!complete` is the only way to reach 0.
- Answer text is upper-cased and stripped, as in stage 1, and never split on `/` (one entry, one answer: see the Amendment at the end, which supersedes any `split_answers` use in the tasks below). `created_by` is the adder's display name on **every** add path (stage 1 filled it only on `solve`).
- Common case unchanged: a fresh puzzle (expected 1) that gets `!solve X` produces the same messages, sheet values and channel moves as today. No "1 of 1" anywhere.
- Both entrypoints go through `PuzzleService`. Every mutating service method keeps `@pushes_board()`.
- Find code by the quoted text in each task, not by line number. A quoted anchor that is missing is a blocker to report, not something to guess around.
- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Full suite: `timeout 600 …tests/ -q`. Frontend: `cd frontend && timeout 180 npx vitest run > /tmp/vitest.log 2>&1` and `npx tsc --noEmit`. Before pushing: `pipenv run basedpyright bot/` (0 errors) and `pipenv run ruff check`.
- Out of scope: placements, answer chips as drag units, `!place`/`!unplace`/`!nometa` (stage 3); Meta Matching tab, `expected_feeders` (stage 4); "k of n" in the sheet header; mini-puzzle `!solve N` (minis stay single-answer, expected 1).

## Decisions taken in this plan (confirm at review)

1. The default count 1 is never declared (see Global Constraints).
2. `!remove_answer` is the **partial unsolve**: it removes that answer and **never changes the count** (user decision, 2026-11-26). On a solved puzzle the answers drop below the count, so it reopens through the leave-solved path: the sheet is restored and the channel moves back. Removing the last answer is allowed and reopens it with no answers, unlike `!unsolve`, which also resets the count to 1.
3. `!mark_as_complete` on a puzzle that already has answers keeps them, with expected = their count (stage 1 behaviour). Expected becomes 0 only when there are no answers, so "2 of 0" can't happen.
4. `!add_solution` on an unsolved puzzle now *adds* (`!add_answer` semantics) instead of falling back to `!partial`. On a fresh puzzle that solves it, as the spec's `!add_answer` rule says.
5. ~~Replacing one of several answers from Discord stays `!change_solution A/FIXED` (whole list, ids kept by position).~~ Superseded by the Amendment (2026-11-26): `!change_solution` works on a one-answer puzzle only; with several, `!remove_answer` + `!add_answer`. Per-answer edit is a dashboard chip action (`PATCH` by answer id).
6. Leaving solved (via `!answers`, or removing below a declared count) keeps the answers. The status becomes `partially solved`, `solve_time` and `solved_by` are cleared, and the sheet is restored as `unsolve` does.

## Review Focus

1. **Default count is not declared.** `!partial X` on a fresh puzzle stays unsolved at "1 of 2?". `!solve X` on a fresh puzzle never warns. Owned by Task 2 (`test_partial_on_default_count_does_not_solve`) and Task 4 (`test_solve_default_count_never_raises_short`).
2. **Reopening keeps the answers and undoes everything a solve did.** `!answers 3` on a puzzle solved with two answers restores the sheet, clears the round's `solve_time` (if it is the round meta) and moves the channel back, with both answers kept. Owned by Task 4 (`test_raise_count_reopens_keeping_answers`).
3. **Drifted counts from old code in the deploy window** (solved=0, one answer, expected 1). The next write must not flip solved state on its own. The seam heals the count from the stored `solved` flag first. Owned by Task 2 (`test_ensure_loaded_heals_count_from_solved_flag`).
4. **Cut-short confirmation writes nothing until chosen.** A timeout or Cancel leaves rows, count and status untouched. A 409 from the web writes nothing. Owned by Task 4 (`test_solve_short_raises_before_writing`) and Task 6 (`test_solve_cut_short_timeout_writes_nothing`).
5. **`!answers` parsing.** `3`, `3?`, ` 3 ? `, `0`, `-1`, `abc`, `51`. Only 1–50 is accepted, with an optional trailing `?` meaning a guess. Everything else gets a usage reply and no write. Owned by Task 2 (`parse_expected`) and Task 6.

---

### Task 0: Bootstrap and baseline

- [ ] **Step 1:** The branch `multiple-answers` equals local `staging` @ ff58a08. Confirm with `git log --oneline staging..HEAD | wc -l` → `0` and `ls migrations | tail -1` → `065_puzzle_answers_backfill.sql`. The venv and config files already exist (stage 1 summary).
- [ ] **Step 2:** Baseline: `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` and `cd frontend && timeout 180 npx vitest run > /tmp/vitest.log 2>&1`. Record both pass counts.

### Task 1: Migration 066 — repair drifted rows and counts; retire the 065 test

This discharges "Carried forward" items 1 and 4. Task 2's seam heal covers writes made in the deploy window. This migration fixes the puzzles that drifted and have not been written since, so that readers of the stored columns (the dashboard's "k of n") are right.

**Files:**
- Create: `migrations/066_puzzle_answers_repair.sql`
- Create: `tests/test_puzzle_answers_repair_migration.py` (LIVE `puzzlebot_test`, same harness as the 065 test: `split_statements` on the file text)
- Delete: `tests/test_puzzle_answers_migration.py`. Stated reason: it re-runs 065's table-wide count UPDATEs, which overwrite counts that stage 2 lets people set. 065 is applied in every environment and `migrate.py` never re-runs it.

- [ ] **Step 1: Write the failing tests**, each its own test:
  - `test_repair_uppercases_legacy_rows`: a row `"fig "` → `"FIG"`.
  - `test_repair_rebuilds_drifted_rows_from_string`: rows `["FIG"]`, solution `"FIG/LEMON"`, solved → rows `["FIG","LEMON"]` at positions 1 and 2.
  - `test_repair_inserts_missing_rows`: solved, `"KIWI"`, no rows → one row `"KIWI"`.
  - `test_repair_lowers_count_on_solved`: solved, one row, expected 3 → expected 1.
  - `test_repair_raises_count_on_unsolved`: `solved=0`, one row, expected 1 → expected 2, confirmed 0.
  - `test_repair_leaves_consistent_puzzles`: unsolved, one row, expected 3 confirmed → unchanged; solved ✅-only, expected 0 → unchanged.
  - `test_repair_is_rerunnable`: run twice → same state.
- [ ] **Step 2:** Run → FAIL (file missing).
- [ ] **Step 3: Write `066_puzzle_answers_repair.sql`.** The header carries the PRE-FLIGHT query (065's second POST-CHECK, noting its count) and states the file is safe to re-run: every statement only touches rows that are inconsistent. Statements, in order:
  1. `UPDATE puzzle_answers SET answer = UPPER(TRIM(answer)) WHERE BINARY answer <> BINARY UPPER(TRIM(answer))`.
  2. `CREATE TEMPORARY TABLE IF NOT EXISTS repair_066 (puzzle_id INT PRIMARY KEY)`, then fill it with the ids listed by 065's second POST-CHECK query. A temporary table avoids MySQL error 1093 (deleting from a table the statement also reads).
  3. `DELETE a FROM puzzle_answers a JOIN repair_066 r ON r.puzzle_id = a.puzzle_id`.
  4. Re-run 065's INSERT (numbers table, `NOT EXISTS` guard), adding `UPPER(...)` around the fragment.
  5. Solved and `expected_answers` > row count → expected = row count.
  6. `solved = 0` and row count ≥ `expected_answers` and row count > 0 → expected = row count + 1, confirmed 0.
  7. `DROP TEMPORARY TABLE repair_066`.

  If `migrate.py` doesn't run all statements on one connection, the temporary table breaks. Check this first, and report it as a blocker if so; do not work around it.
- [ ] **Step 4:** `pipenv run python migrate.py migrate`, then run the test → PASS.
- [ ] **Step 5: Commit.** `git add migrations/066_puzzle_answers_repair.sql tests/test_puzzle_answers_repair_migration.py && git rm tests/test_puzzle_answers_migration.py && git commit -m "feat(answers): migration 066 repairs drifted answer rows and counts; retire the 065 test"`

### Task 2: Seam — stage 2 rules (pure)

**Files:**
- Modify: `bot/core/answers.py`
- Test: `tests/test_answers_seam.py` (extend). Two stage 1 tests change. State the reason in the commit body:
  - `test_partial_empty_adds_nothing` now expects `(…, 1, True, False)`, because the new partial rule leaves an unmet count alone.
  - `test_add_to_solved` is unchanged, but `record_add` now also runs on unsolved puzzles (new tests below).

**Interfaces** (all pure; `record_*` mutate in place, call `ensure_loaded`, set `answers_dirty`, re-derive `solution`, and call `sync_status`):
- `class AnswerCountShort(Exception)` with `have: int` and `expected: int` attributes.
- `is_declared(puzzle) -> bool`: the Global Constraints definition.
- `parse_expected(text: str) -> tuple[int, bool]`: returns `(count, confirmed)`. `"3"` → `(3, True)`, `"3?"` and `" 3 ? "` → `(3, False)`. Raises `ValueError` outside 1–50 and on anything that isn't a number.
- `ensure_loaded` additionally heals the **count** after the row heal, with the stored `solved` flag winning: solved and len < expected → expected = len; not solved and len ≥ expected and len > 0 → expected = len + 1, confirmed False. It logs a warning and sets dirty, as the row heal does.
- `solve_shortfall(puzzle, text) -> tuple[int, int] | None`: `(have_after, expected)` when `is_declared` and the answer count after appending `split_answers(text)` would be < expected; otherwise `None`. Pure read: it does not call `ensure_loaded`'s mutating path, so it works from `split_answers(puzzle.solution)` plus the new text.
- `record_solve`: unchanged.
- `record_partial`: append. If len ≥ expected: when `is_declared`, set solved True; otherwise expected = len + 1, confirmed False, solved False. If len < expected: leave the count alone, solved False.
- `record_add`: append. If the puzzle was solved: expected = len, still solved. Otherwise solved = len ≥ expected.
- `record_set_expected(puzzle, count: int, *, confirmed: bool) -> None`: sets both, then solved = len ≥ count.
- `record_remove(puzzle, answer_id: int) -> None`: raises `LookupError` for an unknown id. Removes the row; `expected_answers` and `expected_answers_confirmed` are untouched; solved = len ≥ expected. Positions are not renumbered.
- `record_edit(puzzle, answer_id: int, text: str) -> None`: `split_answers(text)` must give exactly one answer, else `ValueError`. Sets that row's text; id and position are kept.
- `find_answer(puzzle, ref: str) -> AnswerData`: matches the text case-insensitively first. If `ref` is all digits and no text matches, it is a 1-based index into position order. Raises `LookupError` for no match and `ValueError` when the text matches more than one row.
- `sync_status(puzzle, *, was_solved: bool) -> None`, called by every `record_*`:
  - entering solved → `"solved"`;
  - staying solved → status unchanged (keeps `backsolved`);
  - leaving solved, or unsolved with answers → `PARTIAL_STATUS` when there are answers, else `UNSOLVED_STATUS`;
  - unsolved with no answers and status `PARTIAL_STATUS` → `UNSOLVED_STATUS`;
  - otherwise unchanged.
- `answer_progress(puzzle) -> str | None`: `None` when `expected_answers <= 1` and len ≤ 1; else `f"{len} of {expected}"`, plus `"?"` when not confirmed.

- [ ] **Step 1: Write the failing tests.** Assert `(solution, [answers], expected, confirmed, solved, status)` exactly:
  - `test_partial_on_default_count_does_not_solve` (Review Focus 1): fresh, partial `"fig"` → `("FIG", ["FIG"], 2, False, False, "partially solved")`.
  - `test_partial_meeting_declared_count_solves`: `record_set_expected(p, 2, confirmed=True)`, partial `"a"`, partial `"b"` → `(… 2, True, True, "solved")`.
  - `test_partial_below_declared_count_leaves_it`: declared 3, partial `"a"` → expected 3, confirmed True.
  - `test_add_on_unsolved_solves_at_count`: fresh, add `"kiwi"` → solved, expected 1. Declared 2, add `"a"` → unsolved, `"partially solved"`.
  - `test_set_expected_lower_solves_raise_reopens`: two answers, unsolved, expected 3 → set 2 → solved `"solved"`; set 3 → unsolved `"partially solved"`, answers kept.
  - `test_remove_on_solved_keeps_count_and_reopens`: solved with `A`, `B` (expected 2, confirmed), remove B → `("A", ["A"], 2, True, False, "partially solved")`.
  - `test_remove_last_answer_of_solved_reopens_empty`: solved with `KIWI` (expected 1), remove it → `("", [], 1, True, False, "unsolved")`.
  - `test_remove_on_unsolved_keeps_count_and_status_falls_back`: declared 3 with `A`; remove A → expected 3, status `"unsolved"`.
  - `test_edit_one_keeps_id`: rows A (id 11), B (id 12); edit 12 → `"c"` → texts `["A","C"]`, ids `[11,12]`. Edit to `"x/y"` → `ValueError`.
  - `test_find_answer_text_then_position`: rows `["2","PEAR"]`: `"2"` → the row with text `"2"`; `"pear"` → PEAR; rows `["A","B"]`, `"2"` → B; duplicate texts → `ValueError`; `"zzz"` → `LookupError`.
  - `test_solve_shortfall`: fresh → `None`; declared 3 with one answer, text `"b"` → `(2, 3)`; guess 3? → `None`.
  - `test_parse_expected` (Review Focus 5): the seven inputs in Review Focus 5.
  - `test_ensure_loaded_heals_count_from_solved_flag` (Review Focus 3): `solved=False`, rows `["X"]`, solution `"X"`, expected 1 → after `ensure_loaded`, expected 2, confirmed False, still unsolved, warning logged. The mirror case: solved, one row, expected 3 → expected 1, still solved.
  - `test_answer_progress`: fresh → None; solved single → None; ✅ → None; partial → `"1 of 2?"`; declared 3, none in → `"0 of 3"`.
  - Extend `test_invariant_holds_after_every_operation` with set_expected, remove and edit steps.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement to the interfaces above.
- [ ] **Step 4:** Run `tests/test_answers_seam.py` → PASS. Also run `tests/test_service_answer_seam.py` and the six stage 1 gate files (stage 1 plan, Task 4) → PASS. If one fails, it is a behaviour change. Report it, don't edit it.
- [ ] **Step 5: Commit.** `git commit -m "feat(answers): seam derives solved and status from the expected count"`

### Task 3: Service — extract the solved transitions (mechanical)

This is a restructure only. Move the code unchanged so the next task can reach it from every answer write.

**Files:**
- Modify: `bot/core/puzzle_service.py`

**Interfaces:**
- Produces: `async def _enter_solved(self, guild, hunt, puzzle) -> tuple[list, list]`. It holds everything in `solve()` after the first `PuzzleJsonDb.commit(puzzle)` and its announcement, from `# M8: archive the mini-puzzle thread on solve.` through `await self._refresh_minis_header_links(hunt, puzzle)`. It returns `(failed_group_ids, failed_puzzle_ids)` instead of raising.
- Produces: `async def _leave_solved(self, guild, hunt, puzzle) -> tuple[list, list]`. It holds everything in `unsolve()` from `failed_puzzle_ids = []` through the round-solve undo loop, except the `if was_solved:` announcement, which stays in `unsolve()` at the same point. It returns the same tuple.
- `solve()` and `unsolve()` call these and raise `SheetRefreshError` exactly where they do today.

- [ ] **Step 1:** Do the extraction.
- [ ] **Step 2:** Run the six stage 1 gate files, plus `tests/test_service_answer_seam.py` and every test matching `grep -l "service.unsolve\|service.solve" tests/`, **unchanged** → PASS.
- [ ] **Step 3: Commit.** `git commit -m "refactor(service): extract the enter/leave-solved side effects from solve and unsolve"`

### Task 4: Service — every answer write can cross the solved line

**Files:**
- Modify: `bot/core/puzzle_service.py`
- Test: `tests/test_service_answer_transitions.py` (new; patch block from `tests/test_solve_equivalence.py`)

**Interfaces:**
- Consumes: Task 2's `record_*`, `solve_shortfall` and `AnswerCountShort`; Task 3's `_enter_solved` and `_leave_solved`.
- Produces: `async def _finish_answer_write(self, guild, hunt, puzzle, *, was_solved: bool, old_solution: str, kind: str, by: str | None) -> None`. It commits and announces, then takes one of three branches:
  - entering solved: set `solve_time` and `solved_by = by`, commit, run `_enter_solved`, commit again (the order `solve()` uses);
  - leaving solved: clear `solve_time` and `solved_by`, run `_leave_solved`, commit;
  - otherwise: `refresh_targets` and `gsheet_cog.update_solution` (today's `add_solution` tail).

  It raises `SheetRefreshError` from the collected failures.
- `solve(..., *, solved_by=None, allow_short: bool = False) -> bool`. It raises `AnswerCountShort` **before any write** when `solve_shortfall` is not `None` and `allow_short` is False. Otherwise it keeps its body.
- `add_partial(guild, hunt, puzzle, solution, *, by=None)`, `add_solution(…, *, by=None)` (unsolved allowed now), `change_solution(…)`: each captures `was_solved` and `old_solution`, calls its `record_*`, then `_finish_answer_write`. None of them sets `status` any more; the seam owns it.
- New, each `@pushes_board()`: `set_expected_answers(guild, hunt, puzzle, count: int, *, confirmed: bool, by=None)`, `remove_answer(guild, hunt, puzzle, answer_id: int)`, `edit_answer(guild, hunt, puzzle, answer_id: int, text: str)`. All route through `_finish_answer_write`. Seam `LookupError`/`ValueError` propagate before any commit.
- Announcement kinds: entering solved → `"solved"`; text changed while staying solved → `"added"` or `"changed"`; leaving solved → `"unsolved"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_solve_default_count_never_raises_short` (Review Focus 1): fresh, `solve "kiwi"` → returns True.
  - `test_solve_short_raises_before_writing` (Review Focus 4): declared 3 with one answer; `solve "b"` raises `AnswerCountShort(have=2, expected=3)`; `PuzzleJsonDb.commit` not called; answers unchanged. With `allow_short=True` it solves with expected 2.
  - `test_add_solution_on_fresh_puzzle_runs_full_solve`: `move_puzzle_to_solved_sheet` awaited once, `solve_time` set, `solved_by` set.
  - `test_partial_completing_declared_count_runs_full_solve`: same assertions.
  - `test_raise_count_reopens_keeping_answers` (Review Focus 2): solved with two answers, the round meta of a group; `set_expected_answers(3, confirmed=True)` → `restore_puzzle_from_solved_sheet` awaited, the group's `solve_time` is None, `puzzle.solved_by` is None, answers kept, status `"partially solved"`.
  - `test_lower_count_solves`: unsolved, two answers, declared 3 → set 2 → full solve ran.
  - `test_remove_answer_on_solved_reopens`: solved with two answers, expected 2; remove one → `restore_puzzle_from_solved_sheet` awaited, `solved_by` None, the remaining answer kept, expected still 2.
  - `test_remove_answer_on_unsolved_refreshes_without_transition`: declared 3 with two answers; remove one → neither sheet move awaited, `update_solution` awaited, expected still 3.
  - `test_add_records_created_by_on_every_path`: partial, add and set_expected-then-add with `by="Ann"` → each new row's `created_by == "Ann"`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the new file, the stage 1 gate files and the full suite. Every pre-existing test that changes needs its reason stated in the commit body. The expected one: tests asserting `!add_solution` on unsolved behaves as partial (Decision 4).
- [ ] **Step 5:** Run basedpyright and ruff.
- [ ] **Step 6: Commit.** `git commit -m "feat(answers): answer writes solve or reopen through one commit tail"`

### Task 5: Close the `!update_settings` hole

**Files:**
- Modify: `bot/cogs/puzzles.py`: add these keys to `_UNSTORED_SETTING_KEYS[PuzzleData]`:
  - `solution`, `solved`: "Use `!solve` / `!partial` / `!add_answer` / `!unsolve`."
  - `expected_answers`, `expected_answers_confirmed`: "Use `!answers N` (or `N?` for a guess)."

  Reword the dict's comment to "Fields the generic commit never writes, or that only their own commands may write".
- Test: `tests/test_update_settings_voice.py` (extend): `test_update_settings_refuses_answer_fields`, parametrised over the four keys → refusal text sent, `PuzzleJsonDb.commit` not called.

- [ ] **Step 1:** Write the test → FAIL. **Step 2:** Implement → PASS. **Step 3: Commit.** `git commit -m "fix(settings): refuse solution, solved and expected-answer fields in !update_settings"`

### Task 6: Discord commands and "k of n"

**Files:**
- Modify: `bot/cogs/ui.py`: add `class ChoiceView(discord.ui.View)`, built as `ChoiceView(author_id, choices: list[tuple[str, str, discord.ButtonStyle]], *, timeout=30.0)`. It has `value: Optional[str]` (the clicked key; None on timeout) and the same author check and timeout disable as `ConfirmView`.
- Modify: `bot/core/notifier.py`: `_SOLUTION_UPDATE_WORDING` gains
  - `"answers"`: `("ANSWER COUNT UPDATED", "{emoji} This puzzle now expects {solution}.")`, where the caller passes the progress text;
  - `"removed"`: `("ANSWER REMOVED", "{emoji} The answers are now `{solution}`")`;
  - `"reopened"`: `("PUZZLE REOPENED", "{emoji} More answers to come: {solution}.")`, where the caller passes e.g. `"2 of 3"`.

  `build_solved_embed` appends `f" ({progress})"` after the solution when `answer_progress` is not None.
- Modify: `bot/cogs/puzzles.py`:
  - `_add_puzzle_status_fields` adds an `Answers` field with `answer_progress(puzzle)` when it is not None.
  - New helper `async def _present_answer_write(self, ctx, puzzle, *, was_solved: bool, mode: str)`:
    - entering solved: `_solve_impl`'s presentation (solved embed, `move_to_solved`, `info`, `refresh_unassigned_safe`);
    - leaving solved: the `"reopened"` embed, `move_to_bottom`, `info`;
    - otherwise: `build_solution_update_embed(mode, …)` and `info`.

    `_partial_impl` and `_change_or_add_solution_impl` use it.
  - `_solve_impl` catches `AnswerCountShort`. It sends "This puzzle has {expected} answers and only {have} would be in." with a `ChoiceView` offering `solve` "Solve with {have} answers" (success), `add` "Just add the answer" (primary) and `cancel` "Cancel". `solve` → `service.solve(…, allow_short=True)`. `add` → `service.add_solution`, presented through `_present_answer_write`. Cancel or timeout → `:x: Cancelled — nothing recorded.`
  - When `!solve` lowered a guessed count (expected before > answers after, not declared), the reply adds "Answer count set to {n}."
  - Rename the command `add_solution` to `add_answer`, with aliases `add_solution`, `add_to_solution`. Remove the unsolved → partial fallback for `mode="add"`; keep the `change` → solve fallback.
  - New `!answers <N|N?>` (`aliases=["expected_answers"]`): `parse_expected`, then `service.set_expected_answers(…, by=ctx.author.display_name)`, then `_present_answer_write(mode="answers")`. A `ValueError` gets the usage reply.
  - New `!remove_answer <answer|position>`: `find_answer`, then `service.remove_answer`. `LookupError`/`ValueError` get a reply that lists the answers with their positions. Its docstring and the help embed describe it as a **partial unsolve**: "take back one answer; the count stays, so a solved puzzle reopens". `!unsolve` stays the way to clear everything.
  - `partial`'s `answer` and `add_answer` pass `by=ctx.author.display_name`.
  - Update the `!ps` help line near `"`!ps SOLUTION` will mark this puzzle as partially solved"` and the command docstrings to the new rules.
- Test: `tests/test_answer_commands.py` (new; follow the cog-test patterns in `tests/test_change_add_solution_impl.py`):
  - `test_solve_cut_short_timeout_writes_nothing` (Review Focus 4): `ChoiceView.value` stays None → `service.solve` awaited once (the raising call) and never with `allow_short=True`; `add_solution` not awaited; cancellation message sent.
  - `test_solve_cut_short_choose_solve`, `test_solve_cut_short_choose_add`.
  - `test_answers_command_parses_and_rejects` (Review Focus 5): `"3?"` → `set_expected_answers(…, 3, confirmed=False, …)`; `"0"`, `"abc"`, `"51"` → usage reply, service not awaited.
  - `test_add_answer_on_unsolved_presents_solve` (Decision 4): after `!add_answer kiwi` solves → `move_to_solved` awaited.
  - `test_remove_answer_ambiguous_lists_positions`.
  - `test_info_shows_answers_field_only_when_progress`: fresh puzzle → no `Answers` field; partial → `Answers: 1 of 2?`.
  - `test_choice_view_rejects_other_user` in `tests/test_ui_views.py` (create if absent).
- [ ] **Step 1:** Write the tests → FAIL. **Step 2:** Implement. **Step 3:** Run the new files, `tests/test_change_add_solution_impl.py`, `tests/test_solve_equivalence.py` and the full suite → PASS. Pre-existing test changes need stated reasons. **Step 4:** basedpyright and ruff. **Step 5: Commit.** `git commit -m "feat(answers): !answers, !add_answer, !remove_answer and the cut-short warning"`

### Task 7: Web API — payload and routes

**Files:**
- Modify: `bot/web/data.py`, `get_hunt_puzzles`:
  - both SELECTs (top-level and minis) add `expected_answers` and `expected_answers_confirmed`;
  - one more query, `SELECT a.id, a.puzzle_id, a.answer, a.position FROM puzzle_answers a JOIN puzzles p ON p.id = a.puzzle_id WHERE p.hunt_id = %s ORDER BY a.puzzle_id, a.position, a.id`, fills `"answers": [{"id", "answer", "position"}]` on puzzles and minis (`[]` when none);
  - add `"expected_answers"` and `"expected_answers_confirmed"` to each.

  If a test pins this function's query count, bump it and state the reason.
- Modify: `bot/web/actions.py`:
  - `solve_puzzle`:
    - `mode="add"` no longer falls back to partial on unsolved;
    - body gains `allow_short: bool`, and `AnswerCountShort` → `409 {"error": "answers_short", "have": n, "expected": m}`, written before anything;
    - the response adds `"solved": puzzle.solved`;
    - presentation compares `was_solved` with `puzzle.solved` through a new cog helper, `web_present_answer_write(guild, hunt, puzzle, *, was_solved, mode, prev_solution)`, which picks `web_post_solved_embed`, `web_post_unsolved`-style reopen (embed `"reopened"`) or `web_post_solution_update_embed`;
    - pass `by=_display_name(...)` on the partial and add paths.
  - `POST /puzzles/<id>/answers/expected`, body `{"count": int, "guess": bool}` → 400 `bad_count` outside 1–50.
  - `PATCH /puzzles/<id>/answers/<answer_id>`, body `{"answer": str}` → 400 `bad_answer` on the seam's `ValueError`, 404 `answer_not_found` on `LookupError`.
  - `DELETE /puzzles/<id>/answers/<answer_id>` → 404 `answer_not_found`; response carries `"solved"`.
  - Each new route uses `_route_ctx`, `puzzle_lock`, `_audit`, `refresh_unassigned_safe` and `web_present_answer_write`, exactly as `solve_puzzle` does.
- Modify: `frontend/src/api.ts` error copy for `answers_short`, `bad_count`, `bad_answer`, `answer_not_found`.
- Test: `tests/test_web_answers.py` (new; follow `tests/test_solve_puzzle_web_invariants.py`):
  - `test_solve_short_returns_409_and_writes_nothing`;
  - `test_solve_allow_short_solves`;
  - `test_expected_route_validates_count`;
  - `test_patch_and_delete_answer_routes`;
  - `test_add_on_unsolved_no_longer_partial`;
  - `test_hunt_puzzles_payload_carries_answers`. This one is LIVE, or follows the existing `get_hunt_puzzles` test: two answers at positions 2 and 1 come back in position order, and a mini gets `answers: []`.
- [ ] **Step 1:** Tests → FAIL. **Step 2:** Implement. **Step 3:** Run them with `tests/test_solve_puzzle_web_invariants.py`, `tests/test_unsolve_web_warning.py` and `tests/test_web_solution_update_message.py` → PASS. **Step 4: Commit.** `git commit -m "feat(web): answers in the hunt payload; expected-count, edit and remove answer routes"`

### Task 8: Dashboard — solve modal, card progress

**Files:**
- Modify: `frontend/src/types.ts`:
  - `Puzzle` gains `answers: PuzzleAnswer[]`, `expected_answers: number` and `expected_answers_confirmed: boolean`;
  - new `interface PuzzleAnswer { id: number; answer: string; position: number }`;
  - the mini type gains the same three fields.
- Create: `frontend/src/lib/answers.ts`, with `answerProgress(p) => string | null`. It follows the Task 2 rule exactly, and the docblock says so.
- Create: `frontend/src/lib/answers.test.ts`, with the five cases from `test_answer_progress`.
- Modify: `frontend/src/api.ts`:
  - `useSolvePuzzle` accepts `allowShort?: boolean` and surfaces the 409 body to the caller. Its optimistic update sets `solved` only for `mode === "full"` (unchanged), because partial and add may solve, and the invalidation settles it.
  - New hooks `useSetExpectedAnswers`, `useEditAnswer` and `useRemoveAnswer`, invalidating as `useSolvePuzzle` does.
- Modify: `frontend/src/components/PuzzleEditCells.tsx`: `SolveTarget` becomes `Pick<Puzzle, "id" | "name" | "solved" | "solution" | "answers" | "expected_answers" | "expected_answers_confirmed">`. `SolveModal` per the spec's Dashboard section:
  - the heading reads "Answers (k of n)" when `answerProgress` is not null;
  - each answer is a chip with edit (inline TextInput → PATCH) and remove (DELETE);
  - one Answer box with **Solve** (full), **Partial** and **Add answer** buttons, replacing the four per-action inputs;
  - an "Expected answers" NumberInput (1–50) with a "guess" Switch and a Save button;
  - Unsolve and Mark complete stay under Advanced.

  On a 409 `answers_short`, the modal shows "This puzzle has {expected} answers and only {have} would be in." with **Solve with {have} answers** (resend `allowShort`), **Just add the answer** (`mode: "add"`) and **Cancel**. Keep the existing reset-on-puzzle-change `useEffect` covering every draft field, including the new ones.
- Modify: `frontend/src/components/MiniPuzzlePanel.tsx` so it passes the new fields.
- Modify: `frontend/src/components/DragBoard.tsx`, card: on an unsolved puzzle with `answerProgress` not null, show a `Badge` with the progress next to the status badge. `PuzzleDrawer.tsx`: show the progress after "Solved: {solution}" when not null.
- [ ] **Step 1:** Write `answers.test.ts` → FAIL. **Step 2:** Implement. **Step 3:** `npx vitest run` → PASS; `npx tsc --noEmit` → 0 errors; `npm run build` succeeds. **Step 4: Commit.** `git commit -m "feat(dashboard): solve modal with answer chips, expected count and the cut-short choice"`

The modal's behaviour (chips, the 409 choice and the reset on puzzle change) has no component test harness here; it is **inspection-only** until the user's manual check. Say so in the stage report.

### Task 9: Docs

- [ ] **Step 1:** `docs/PLANS.md`: mark stage 2 done in the rows pointing at the spec. Append a "Carried forward" section to this plan for stage 3:
  - the drift heal in `ensure_loaded` (rows and count) is removed when placements make the rows the authority;
  - `!change_solution` replacing by position becomes unsafe once rows carry placements, so stage 3 needs id-based replace;
  - the sheet header still shows no "k of n".
- [ ] **Step 2: Commit.** `git commit -m "docs(plans): multiple answers stage 2 done"`

## Verification (stage end)

- Full pytest suite green; vitest green; `tsc --noEmit` and `npm run build` clean; basedpyright 0; ruff clean.
- `migrate.py` applied 066 on `puzzlebot_test`. In each environment before pushing, run 066's PRE-FLIGHT, and afterwards 065's POST-CHECKs, which must return 0.
- Manual check on test (puzzbot.com), handed to the user:
  - `!solve X` on a fresh puzzle looks exactly as before;
  - `!answers 3`, then `!partial A`, then `!solve B` → three buttons;
  - `!answers 2` → solves;
  - `!answers 3` → reopens and moves the channel back;
  - `!remove_answer` on a solved puzzle → reopens, count unchanged;
  - the dashboard modal does the same, and the board card shows "1 of 3".

## Rollback

066 only repairs data toward the stage 1 rules, so old code reads it correctly. To roll back, revert the code commits. Counts set with `!answers` while stage 2 ran stay in the column. Stage 1 code ignores them for solving, and its next seam write overwrites them.

## Carried forward

For stage 3 (per-answer placement):

- The count heal in `ensure_loaded` (from the stored `solved` flag) is removed when stage 3's placements make the rows the authority; the rows-from-string heal is already gone (Amendment, 2026-11-26).
- ~~`!change_solution` replaces answers by position~~: since the Amendment it changes only a one-answer puzzle's answer (id kept), so no position-based replace is left for stage 3 to fix.
- The sheet header shows no "k of n". Partial answers do show in it (user, 2026-11-26), written value-only so the cell stays un-green until the puzzle solves; a reopened puzzle's kept answers are written back after the restore.
- `remove_answer` on a puzzle that stays solved restamps `solve_time` and announces "changed"; a dedicated "removed" kind may be wanted.
- Per-placement announcements (`_announce_to_fed` per target) arrive with placements in stage 3.

## Amendment (2026-11-26): one entry, one answer

User decision, recorded in the spec's "One entry, one answer". It supersedes the slash-splitting in
the tasks above (`split_answers` on input, the string winning in `ensure_loaded`, Decision 5).

1. A `/` typed in `!solve`, `!partial`, `!add_solution`/`!add_answer`, `!change_solution` or any
   dashboard answer box is part of that answer (`AC/DC`, `1/2`, `N/A`), never a separator. Several
   answers come only from separate entries (`!partial AC`, then `!solve DC`). Input goes through
   `normalize_answer` (strip + upper-case, no split); `record_solve`/`record_partial`/`record_add`
   append one answer.
2. The answer rows are the truth. `puzzles.solution` is derived from them (joined with `/` in
   position order, or with ` / ` when any answer holds a `/` — user, 2026-11-26 — so
   `FIG/APPLE` + `PEAR` reads `FIG/APPLE / PEAR`; 066's drift check joins the same way) and never split back into answers, apart from the one-time backfill of old data
   (065/066). The backfill's split rules survive only as the private `_legacy_rows_from_solution`,
   for an in-memory puzzle whose rows were never loaded (no store load produces one; it logs a
   warning). `answer_count(puzzle)` is the one pure count used by `solve_shortfall`,
   `would_reopen_on_remove`, the `!remove_answer` prompt and the web `would_reopen` 409.

- **`record_change`:** on a puzzle with 0 or 1 answers that one answer becomes the text (the row's
  id, position and `created_*` kept); with several it raises `ValueError` and changes nothing.
  Discord `!change_solution` then explains `!remove_answer` + `!add_answer`; the web `/solve` mode
  "change" answers 400 `change_needs_one`. `record_edit` no longer splits (`ValueError` only for
  empty text).
- **`ensure_loaded`:** the rows-from-string drift heal is removed (rows win; the solution is
  re-derived on each write). The count heal from the stored `solved` flag stays.
- **Announcements** carry the added or taken-back answer (`answer=`) instead of working it out by
  splitting the strings.
- **Migration 066:** a puzzle has drifted when its rows, joined with `/` in position order, are not
  exactly (`BINARY`) `COALESCE(solution, '')` — no `TRIM`, no `REPLACE` — and its solution is not
  one of the six HEX-listed whole answers. A drifted puzzle is rebuilt by 065's own `INSERT`s (the
  kept-whole rule included, plus `UPPER`). Quirky solutions 065 splits on purpose (trailing `/`,
  spaces, a tick piece) are re-selected and rebuilt to the same texts with new row ids, which is
  harmless before stage 3.
