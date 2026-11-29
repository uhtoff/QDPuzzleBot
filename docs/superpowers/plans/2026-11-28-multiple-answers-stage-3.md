# Multiple answers — Stage 3: per-answer placement

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each answer is placed on metas independently. A new answer goes to its puzzle's only feeds target automatically. The existing tag commands take an optional answer. `!feeds_nothing` / `!feeds_something` exclude an answer or a whole puzzle from Unassigned. Meta tables get one row per placed answer, and the dashboard shows answer chips.

**Architecture:** Placements are a new table (`answer_placements`), hydrated onto each `AnswerData` as `placements: list[int]` (tag_group ids) and reconciled by `MySQLPuzzleJsonDb.commit` inside the existing `answers_dirty` block. The pure rules live in a new `bot/core/placements.py`. `PuzzleService` applies them at four existing seams: `_finish_answer_write` (auto-place new answers), `tag_with_edge` (bare = place all), `untag_from`/`_drop_local_edge` (drop placements with the tag), and three new methods for the answer forms. A placement **counts only while the puzzle still has a `feeds` edge to that group** (read-side filter, `effective_placements`). Edge paths that drop a feeds edge without going through `untag_from` (e.g. `bulk_re_edge`) therefore can't leave a live stale placement.

**Tech Stack:** Python 3.12, discord.py, Quart, MySQL 8 (CI) / MariaDB 10.11 (prod), pytest (`asyncio_mode = auto`), basedpyright, ruff; React + Mantine + dnd-kit + TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-11-25-multiple-answers-design.md`: "Placement rules" (amended 2026-11-28 with the command wording), "Unassigned / assigned", "Meta tables", "Dashboard" (board chips), and "Build order" stage 3. Background: `docs/superpowers/plans/2026-11-25-multiple-answers-stage-2.md`.

## Global Constraints

- Migration `migrations/070_answer_placements.sql`. Latest on staging is `069_google_account_links.sql`. Re-check every worktree for a clashing 070 before merging.
- No MariaDB-only syntax. Full-line `--` comments only (`migrate.py` splits on them).
- **Eligible target** for a placement: a group the puzzle has a `feeds` edge to, whose `target_puzzle_id > 0`. A self-feed (target == the puzzle) is eligible, because today the self-feed row shows the answer. Mini → minimeta feeding is out of scope: minis get no placements, and their tables stay as they are.
- **Effective placements** = `answer.placements ∩ eligible targets`. Every reader (contribution rows, Unassigned, board payload, announcements) uses the effective set, never the raw list.
- An answer is **assigned** if it has ≥1 effective placement, **excluded** if `answer.no_meta`, otherwise **unassigned**.
- Puzzle-level flag column is `puzzles.no_meta`. It matches the existing `puzzle_answers.no_meta` (064). The user-facing word is "feeds nothing".
- Bare command forms behave exactly as today, plus the answer effects. Common case unchanged: a one-target puzzle that gets `!solve X` produces the same messages, the same meta-table cell values and the same channel moves as today.
- Both entrypoints go through `PuzzleService`. Every new mutating service method has `@pushes_board(...)`, and every placement change schedules `refresh_unassigned_safe(hunt)`.
- Find code by the quoted text in each task, not by line number. A missing quoted anchor is a blocker to report.
- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Full suite: `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1`. Frontend: `cd frontend && timeout 180 npx vitest run > /tmp/vitest.log 2>&1` and `npx tsc --noEmit`. Before pushing: `pipenv run basedpyright bot/` (0 errors) and `pipenv run ruff check`.
- Out of scope: Meta Matching tab, `expected_feeders`, "Assigned 3 / Expected 5" meta headers, and re-keying the old Unassigned Feeders tab per answer (all stage 4); pencilled placements (stage 5).

## Decisions taken in this plan (confirm at review)

1. `answer_placements` gets `confirmed TINYINT(1) NOT NULL DEFAULT 1` now (the spec leaves it to the builder). Nothing reads it in stage 3.
2. `!feeds_only CODE ANSWER` never moves the channel and never removes tags. Only the bare form moves the channel.
3. The bare forms also clear "feeds nothing": `!feeds CODE` and `!feeds_only CODE` clear the puzzle flag and every answer's `no_meta`. Placing one answer clears that answer's `no_meta` and the puzzle flag.
4. `!feeds_something` (whole puzzle) clears the puzzle flag and every answer's `no_meta`. It places nothing.
5. **Meta-table placeholder:** a feeds-tagged puzzle with no answer placed on this group keeps one `feeds:<pid>` row, whether it is unsolved or its answers went elsewhere. The content is blank, except a completed puzzle (no answers, expected 0), which shows `✅` as today. Keeping it means notes written against the row never lose their row.
6. **Old Unassigned Feeders tab:** rows stay keyed per puzzle (stage 4 replaces the tab). Only its membership becomes answer-aware (Task 4). Completed puzzles leave it, as the spec says.
7. **Announcements:** `solved`/`added`/`partial` go to the targets the *new* answer is effectively placed on (none if it landed unplaced). `changed`/`removed`/`reopened` keep today's puzzle-level `feeds_targets`. A manual placement announces `placed` to the newly placed meta only.
8. **Dashboard chips:** shown only on cards with ≥2 answers. A one-answer card is unchanged, because dragging the card already moves its single answer. In the Unassigned column, a multi-answer card shows only its unassigned chips.
9. `!feeds_nothing` and `!feeds_something`, both forms, are refused on a target puzzle (user, 2026-11-28): metapuzzles never appear in Unassigned, so the flag has no meaning there.

## Review Focus

1. **Common case is byte-identical in the sheet.** A one-target feeder solved after deploy keeps its meta-table row: `feeds:<pid>` is re-keyed in place to `feeds:<pid>:a<aid>`, notes are kept, and the content is the same. Owned by Task 5 (`test_single_answer_row_rekeys_in_place`).
2. **Feeds edge dropped by a path other than `untag_from`** (`tag_with_edge(..., "none")`, `bulk_re_edge` feeds→informs). The answer stops counting as assigned and stops showing on that meta. Owned by Task 2 (`test_effective_placements_ignore_lost_feeds_edge`).
3. **Placement on a brand-new answer.** Its id is 0 until commit, so the store must write placements after the INSERT sets `lastrowid`. Owned by Task 1 (`test_commit_writes_placements_for_new_answer`).
4. **`!feeds CODE 2` where an answer literally is `2`.** Text matches before position (`find_answer`). Owned by Task 6 (`test_feeds_answer_text_beats_position`).
5. **Puzzle flag survives new answers.** `!feeds_nothing` on an unsolved puzzle, then `!partial X`: X arrives excluded and the puzzle is not unassigned. A later bare `!feeds CODE` clears the flag and places X. Owned by Task 3 (`test_puzzle_no_meta_applies_to_later_answers`).

---

### Task 0: Bootstrap and baseline

- [ ] **Step 1:** Create the worktree off local `staging` (see memory "worktree base stale origin"): `git worktree add .claude/worktrees/multiple-answers-3 -b multiple-answers-3 staging`. Copy `config.json` and `google_secrets.json` from the main checkout. Confirm `ls migrations | tail -1` → `069_google_account_links.sql`.
- [ ] **Step 2:** Baseline: the full pytest suite and vitest, as in Global Constraints. Record both pass counts and the skipped count.

### Task 1: Migration 070 and store

**Files:**
- Create: `migrations/070_answer_placements.sql`
- Modify: `bot/store/answer_data.py` (`AnswerData`), `bot/store/puzzle_data.py` (`PuzzleData`), `bot/store/mysqldb.py` (`_hydrate_answers`, `commit`)
- Test: `tests/test_answer_placements_store.py` (LIVE `puzzlebot_test`, the helpers pattern of `tests/test_puzzle_answers_store.py`, file-local `_ap_` prefixes)

**Interfaces:**
- Produces: `AnswerData.placements: list[int]` (default `[]`, tag_group ids, sorted on hydrate). `PuzzleData.no_meta: bool = False` (an ordinary scalar column, persisted by the generic UPDATE). Placement changes persist only on a commit with `answers_dirty = True`.

- [ ] **Step 1: Write the migration.**

```sql
CREATE TABLE IF NOT EXISTS `answer_placements` (
  `answer_id` INT NOT NULL,
  `tag_group_id` INT NOT NULL,
  `confirmed` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`answer_id`, `tag_group_id`),
  KEY `answer_placements_group` (`tag_group_id`),
  CONSTRAINT `answer_placements_answer_fk` FOREIGN KEY (`answer_id`) REFERENCES `puzzle_answers` (`id`) ON DELETE CASCADE,
  CONSTRAINT `answer_placements_group_fk` FOREIGN KEY (`tag_group_id`) REFERENCES `tag_group` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

ALTER TABLE `puzzles` ADD COLUMN `no_meta` TINYINT(1) NOT NULL DEFAULT 0;

-- Today's behaviour preserved: every answer is placed on every eligible feeds target.
INSERT IGNORE INTO `answer_placements` (`answer_id`, `tag_group_id`)
SELECT a.id, t.tag_group_id
FROM puzzle_answers a
JOIN tags t ON t.puzzle_id = a.puzzle_id AND t.edge_type = 'feeds'
JOIN tag_group g ON g.id = t.tag_group_id AND g.target_puzzle_id > 0;
```

- [ ] **Step 2: Write the failing tests.**
  - `test_backfill_places_every_answer_on_every_feeds_target`: a puzzle with 2 answers and feeds edges to 2 target groups, plus an informs edge to a third. Run the migration's INSERT (via `split_statements` on the file, as `tests/test_puzzle_answers_repair_migration.py` does, executing only the INSERT statement). Expect exactly 4 rows, none for the informs group.
  - `test_hydrate_loads_placements`: insert two answers and placements (a1→g2, a1→g1, a2→none). After `get_by_attr(id=…)`: `answers[0].placements == [g1, g2]` (sorted) and `answers[1].placements == []`.
  - `test_commit_writes_placements_for_new_answer`: load, append `AnswerData(answer="NEW", position=2, placements=[g1])`, set `answers_dirty=True`, commit, reload. The new answer has `placements == [g1]`.
  - `test_commit_diffs_placements`: a1 has [g1]. Set it to [g2] and commit dirty. A reload gives [g2].
  - `test_clean_commit_leaves_placements`: mutate `placements` without setting dirty, then commit. A reload is unchanged.
  - `test_puzzle_no_meta_round_trips`.
- [ ] **Step 3: Run them.** Expect FAIL (no table / no attribute). Apply the migration with `pipenv run python migrate.py` (the worktree's `config.json` points at `puzzlebot_test`; confirm with `pipenv run python migrate.py status` first).
- [ ] **Step 4: Implement.** `_hydrate_answers`: add one query, `SELECT ap.answer_id, ap.tag_group_id FROM answer_placements ap JOIN puzzle_answers a ON a.id = ap.answer_id WHERE a.puzzle_id IN (…)`, then attach the ids sorted. `commit`: inside the existing `if puzzle.answers is not None and puzzle.answers_dirty:` block, *after* the INSERT/UPDATE loop (so every `ans.id > 0`), run one SELECT of the current placements for those answer ids, then DELETE/INSERT the diff. Deleted answers lose their placements by cascade.
- [ ] **Step 5: Run the tests (PASS), plus `tests/test_puzzle_answers_store.py`. Commit:** `feat(answers): answer_placements table, puzzles.no_meta, store hydrate + reconcile`.

### Task 2: Pure placement rules

**Files:**
- Create: `bot/core/placements.py`, `tests/test_placements.py` (pure; build puzzles with `tests.conftest.make_puzzle`, setting `tag_edges`/`tags`/`answers` explicitly)

**Interfaces:**
- Consumes: `AnswerData.placements`, `PuzzleData.no_meta`.
- Produces (all mutators set `puzzle.answers_dirty = True` when they change anything, and return whether they did):
  - `eligible_targets(puzzle, target_of: Callable[[int], int]) -> list[int]`: feeds-edge group ids whose `target_of(gid) > 0`, in `puzzle.tags` order. `target_of` maps a group id to its `target_puzzle_id` (0 if unknown).
  - `effective_placements(answer, eligible: Collection[int]) -> list[int]`
  - `answer_state(answer, eligible) -> Literal["assigned", "excluded", "unassigned"]`. Assigned beats excluded: an answer with an effective placement is assigned.
  - `is_unassigned_puzzle(puzzle, eligible) -> bool`: False for `is_target`, a mini (`parent_puzzle_id`), or completed (no answers, `expected_answers == 0`). If it has answers: any answer `"unassigned"`. If not: `not eligible and not puzzle.no_meta`.
  - `auto_place(puzzle, answer, eligible) -> bool`: if `puzzle.no_meta`, set `answer.no_meta = True`; elif `len(eligible) == 1`, `answer.placements = [eligible[0]]`.
  - `place(puzzle, answer, gid, *, only: bool) -> bool`: add gid (`only` replaces the list), clear `answer.no_meta` and `puzzle.no_meta`.
  - `place_all(puzzle, gid, *, only: bool) -> bool`: `place` for every answer.
  - `unplace(puzzle, answer, gid) -> bool`; `unplace_all(puzzle, gid) -> bool`.
  - `set_answer_no_meta(puzzle, answer, on: bool) -> bool`: on clears its placements.
  - `set_puzzle_no_meta(puzzle, on: bool) -> bool`: on sets every answer's `no_meta` and clears every placement. Off clears the flag and every answer's `no_meta`. Tag removal is the service's job.

- [ ] **Step 1: Write the failing tests.** One per rule, each with ≥2 answers or ≥2 groups so a swap or "all" bug disagrees:
  - `test_auto_place_single_target`: one eligible → placed. `test_auto_place_two_targets_unplaced`: two eligible → `[]`. `test_auto_place_zero_targets_unplaced`. `test_auto_place_puzzle_no_meta_excludes`.
  - `test_effective_placements_ignore_lost_feeds_edge`: placements [g1, g2], but only g1 still has a feeds edge (g2's edge is `informs`) → `[g1]`, and `answer_state` stays `"assigned"`. With both edges gone → `"unassigned"`.
  - `test_place_only_replaces_and_clears_no_meta`: a1 [g1], no_meta False; puzzle.no_meta True. `place(a1, g2, only=True)` → a1 [g2], `puzzle.no_meta is False`, a2 untouched.
  - `test_place_all_adds_to_existing`: a1 [g1], a2 [] → `place_all(g2, only=False)` → a1 [g1, g2], a2 [g2].
  - `test_unplace_all_only_that_group`.
  - `test_set_answer_no_meta_clears_placements` and `test_set_puzzle_no_meta_on_then_off`.
  - `test_is_unassigned_puzzle`, a table: unsolved untagged → True; unsolved tagged → False; flagged → False; one placed + one unplaced answer → True; both excluded → False; completed untagged → False; target → False; mini → False.
- [ ] **Step 2: Run (FAIL), implement, run (PASS). Commit:** `feat(answers): pure placement rules`.

### Task 3: Service seams

**Files:**
- Modify: `bot/core/puzzle_service.py`
- Test: `tests/test_service_placements.py` (mocked store, same `patched` fixture shape as `tests/test_service_answer_seam.py`)

**Interfaces:**
- Consumes: Task 2.
- Produces:
  - `PuzzleService._eligible(puzzle) -> list[int]`: `eligible_targets(puzzle, target_of)` where `target_of(gid)` is the group's `target_puzzle_id`, or 0 when `TagGroupJsonDb.get_by_attr(id=gid)` is None.
  - `tag_with_edge(..., *, place_answers: bool = True)`: when `edge == "feeds"` and `place_answers`, run `place_all(puzzle, group.id, only=False)` before its commit, and clear `puzzle.no_meta` via `set_puzzle_no_meta(puzzle, False)`.
  - `tag_edge_only` (feeds): the sweep's `untag_from` calls drop the other placements, then `tag_with_edge` places all. That gives "all answers on CODE only" with no extra code. Assert it in a test.
  - `untag_from`: when the removed edges include `feeds`, `unplace_all(puzzle, group.id)` before its commit. `_drop_local_edge(..., "feeds")` does the same.
  - `@pushes_board(...) async def place_answer(self, puzzle, group, answer_id: int, *, only: bool) -> None`: if the puzzle has no feeds edge to group, call `tag_with_edge(puzzle, group, "feeds", place_answers=False)` first. Then `place`, commit, `refresh_targets(hunt, affected)` where affected = group plus every group the answer left (if `only`), then announce `placed` to group's target. Raises `LookupError` for an unknown answer id.
  - `@pushes_board(...) async def unplace_answer(self, puzzle, group, answer_id: int) -> None`: raises `ValueError("not placed")` if group isn't in its effective placements.
  - `@pushes_board(...) async def set_feeds_nothing(self, puzzle, answer_id: int | None, on: bool) -> None`. `answer_id=None` is the puzzle form. Either form, on or off: `ValueError("target")` for `is_target`, before anything is written. Puzzle form, on: `untag_from(puzzle, g, edge="feeds", refresh_headers=False)` for each feeds group, then `set_puzzle_no_meta(True)`, commit, one `refresh_header_links`. Refresh every group whose placements changed.
  - `_finish_answer_write`: first line, `new_rows = [a for a in puzzle.answers or [] if a.id == 0]`, then `auto_place` each, and mark dirty if anything changed (the record_* call already set dirty). Pass the placed rows' effective targets to the solved/added/partial announcements (Decision 7).
  - `_announce_to_fed(..., *, targets=None)`: when given, announce to those target puzzles instead of `feeds_targets(puzzle)`. A mini keeps its minimeta (unchanged path).
- `bot/core/notifier.py` `build_feeder_announcement`: new kind `"placed"` → `f"📌 {who}'s answer `{answer}` now feeds this meta."`

- [ ] **Step 1: Write the failing tests:**
  - `test_solve_one_target_auto_places`: puzzle feeds g1 only; `solve(…, "X")` → the answer's `placements == [g1]`, and announcement targets == [g1's target].
  - `test_solve_two_targets_lands_unplaced_and_announces_nowhere`.
  - `test_bare_feeds_places_all_answers_and_clears_flags`: two answers, a2 `no_meta`, puzzle.no_meta → `tag_with_edge(g2, "feeds")` → both on g2, flags cleared.
  - `test_feeds_only_bare_moves_all_answers`: a1 [g1], a2 [g1, g3] → `tag_edge_only(g2)` → both exactly [g2].
  - `test_untag_from_drops_placements_on_that_group_only`.
  - `test_place_answer_adds_tag_without_placing_others`: untagged puzzle, two answers → `place_answer(g1, a1.id, only=False)` → the puzzle has a feeds edge to g1, a1 [g1], a2 [].
  - `test_place_answer_only_removes_other_placements_keeps_tags`.
  - `test_unplace_answer_not_placed_raises`.
  - `test_puzzle_no_meta_applies_to_later_answers` (Review Focus 5).
  - `test_feeds_nothing_puzzle_on_target_refused`.
  - `test_build_feeder_announcement_placed` (exact copy).
- [ ] **Step 2: Run (FAIL), implement, run (PASS), plus `tests/test_service_answer_seam.py tests/test_service_answer_transitions.py tests/test_board_push_service.py`. Commit:** `feat(answers): placement seams in PuzzleService`.

### Task 4: Unassigned is answer-aware

**Files:**
- Modify: `bot/store/mysqldb.py` (`get_unassigned`), `bot/web/data.py` (`build_board` Unassigned bucket)
- Test: `tests/test_get_unassigned.py` (extend; LIVE), `tests/test_build_board.py` (extend)

- [ ] **Step 1: Write the failing tests:** `test_get_unassigned_answer_level`, with one puzzle each of: tagged with one placed and one unplaced answer → in; tagged with all answers placed → out; untagged, unsolved, `no_meta=1` → out; untagged with its only answer `no_meta` → out; completed (`expected_answers=0`, no answers) → out; untagged unsolved → in (as today). Mirror them in `test_build_board_unassigned_answer_level` on the payload shape from Task 7 (answers carry `placements` (effective) and `no_meta`; puzzle carries `no_meta`).
- [ ] **Step 2: Implement.** `get_unassigned`: keep the target and mini exclusions, and replace the feeds clause with SQL equivalent to `is_unassigned_puzzle`. A placement counts only through `JOIN tags t ON t.puzzle_id = a.puzzle_id AND t.tag_group_id = ap.tag_group_id AND t.edge_type = 'feeds' JOIN tag_group g ON g.id = t.tag_group_id AND g.target_puzzle_id > 0`. `build_board`: replace `feeds_something = any(...)` with a payload-level mirror of the same predicate (a small helper in `data.py`; it cannot call `placements.py` directly because it works on dicts, so say so in its docstring and point at `is_unassigned_puzzle`).
- [ ] **Step 3: Run (PASS), plus `tests/test_unassigned_service.py`. Commit:** `feat(answers): Unassigned membership is answer-level`.

### Task 5: Per-answer contribution rows

**Files:**
- Modify: `bot/core/contribution.py` (`contribution_rows`)
- Test: `tests/test_contribution.py` (extend); `tests/test_table_reconcile*.py` for the re-key check

**Interfaces:**
- Consumes: `effective_placements`. `contribution_rows` gets the eligible set per member from `p.tag_edges` (the members are hydrated); no new parameter.

- [ ] **Step 1: Write the failing tests:**
  - `test_feeds_row_per_placed_answer`: a1 and a2 both on this group → rows `feeds:<pid>:a<a1>` and `feeds:<pid>:a<a2>`, in position order, each with its answer text.
  - `test_feeds_placeholder_when_answers_elsewhere`: answers placed on another group → a single `feeds:<pid>` row with blank content.
  - `test_feeds_placeholder_unsolved_and_completed`: unsolved → `""`; completed → `"✅"`.
  - `test_subtree_member_rows_per_answer`: no edge to this group, two answers → two `feeds:<pid>:a<id>` rows (placement-agnostic, as today's subtree rows are).
  - `test_single_answer_row_rekeys_in_place`: `plan_rows` with an existing `feeds:<pid>` row at grid row 5 and desired `feeds:<pid>:a<aid>` → one update at row 5, no delete, no append.
- [ ] **Step 2: Run (FAIL), implement, run (PASS), plus `tests/test_contribution_table_requests.py`. Leave `render_minimeta_contribution` alone (minis are out of scope). Commit:** `feat(answers): meta tables get one row per placed answer`.

### Task 6: Discord commands

**Files:**
- Modify: `bot/cogs/puzzles.py` (`feeds`, `feeds_only`, `remove_from`, `_list_answers`; new `feeds_nothing`, `feeds_something`)
- Test: `tests/test_placement_commands.py` (cog-level, mocked service, the pattern of `tests/test_answer_commands.py`)

**Interfaces:**
- Consumes: Task 3 service methods; `find_answer` from `bot/core/answers.py` (its `ValueError` and `LookupError` replies are copied from `remove_answer`).

- [ ] **Step 1: Write the failing tests.** Signatures become `feeds(self, ctx, meta_code, *, answer: str = "")`, likewise for `feeds_only` and `remove_from`. `feeds_nothing(self, ctx, *, answer: str = "")` and `feeds_something(self, ctx, *, answer: str = "")`, both `@with_puzzle_mutex(wait=True)` hybrid commands. Pin each reply exactly:
  - `!feeds CODE` → calls `tag_with_edge` as today; reply unchanged.
  - `!feeds CODE GREY WHALE` → `place_answer(…, only=False)`; reply ``:white_check_mark: `GREY WHALE` now feeds {group}. Meta sheets are being updated.``
  - `!feeds_only CODE GREY WHALE` → `place_answer(…, only=True)`; no channel move; reply ``:white_check_mark: `GREY WHALE` now feeds only {group}. Meta sheets are being updated.``
  - `!remove_from CODE GREY WHALE` → `unplace_answer`; reply ``:white_check_mark: `GREY WHALE` no longer feeds {group}.`` On `ValueError`: ``:x: `GREY WHALE` isn't assigned to {group}.``
  - `!feeds_nothing GREY WHALE` → ``:white_check_mark: `GREY WHALE` feeds nothing, so it's out of Unassigned Feeders.`` `!feeds_nothing` → `:white_check_mark: This puzzle feeds nothing, so it and its answers are out of Unassigned Feeders.` On a target (either form, and for `!feeds_something` too) → `:x: Metapuzzles never appear in Unassigned Feeders, so this doesn't apply to them.`
  - `!feeds_something GREY WHALE` → ``:white_check_mark: `GREY WHALE` is back in Unassigned Feeders.`` `!feeds_something` → `:white_check_mark: This puzzle is back in Unassigned Feeders.`
  - Any answer form on a puzzle with no answers → `:x: This puzzle has no answers yet.`
  - `test_feeds_answer_text_beats_position`: answers `["2", "KIWI"]`, `!feeds CODE 2` → `place_answer` gets the id of `"2"` (position 1), not KIWI.
  - Every placement command schedules `refresh_unassigned_safe` (as `feeds` does today).
- [ ] **Step 2: Implement.** Update the docstrings: add a `Usage: !feeds meta_code [answer]` line, and on the new commands the alias `!no_meta` (for `feeds_nothing`). Slash option description: `answer`: "One answer (text or its number); leave empty for the whole puzzle". `_list_answers` appends ` → {group names}` to each placed answer, so a wrong-guess reply shows where things are.
- [ ] **Step 3: Run (PASS), plus `tests/test_answer_commands.py`. Commit:** `feat(answers): answer forms of !feeds/!feeds_only/!remove_from, !feeds_nothing/!feeds_something`.

### Task 7: Web routes and board payload

**Files:**
- Modify: `bot/web/actions.py` (two routes), `bot/web/data.py` (answer rows + placements + `no_meta`)
- Test: `tests/test_web_placements.py` (the pattern of `tests/test_web_answers.py`), `tests/test_build_board.py`

**Interfaces:**
- Produces:
  - `POST /api/puzzles/<pid>/answers/<aid>/placement`, body `{"group_code": str, "mode": "add" | "only" | "remove" | "clear"}`. `clear` (no group_code) unplaces from every effective placement; it is the chip-onto-Unassigned drop. Errors: `bad_mode` 400, `bad_group_code` 400, `answer_not_found` 404, `not_placed` 400. Response `{"ok": true}`, plus `sheet_warning` on `SheetRefreshError`/`HttpError`.
  - `POST /api/puzzles/<pid>/feeds_nothing`, body `{"on": bool, "answer_id": int | null}`. Errors: `cannot_on_meta` 400, `answer_not_found` 404.
  - Both routes: `_route_ctx(_visible_hunt_for_puzzle(pid))`, `puzzle_lock(pid)`, `refresh_unassigned_safe`, `_audit("answer_placement" | "feeds_nothing", …)`.
  - Board payload: each answer `{"id", "answer", "position", "no_meta": bool, "placements": [tag_group_id, …]}` (effective, via the puzzle's `rounds` edges); each puzzle gains `"no_meta": bool`. Minis get `no_meta`/`placements` fields with their defaults.
- [ ] **Step 1: Write the failing tests:** one per mode and per error slug; `test_payload_answers_carry_effective_placements` (a placement on a group the puzzle only informs is omitted).
- [ ] **Step 2: Run (FAIL), implement, run (PASS), plus `tests/test_web_answers.py tests/test_board_push_routes.py`. Commit:** `feat(answers): placement and feeds-nothing routes; board payload placements`.

### Task 8: Dashboard chips

**Files:**
- Create: `frontend/src/lib/placements.ts`, `frontend/src/lib/placements.test.ts`, `frontend/src/components/AnswerChip.tsx`
- Modify: `frontend/src/types.ts` (`PuzzleAnswer` += `no_meta: boolean; placements: number[]`; `Puzzle` += `no_meta: boolean`), `frontend/src/api.ts` (`usePlaceAnswer(uid)`, `useFeedsNothing(uid)`), `frontend/src/components/DragBoard.tsx`

**Interfaces:**
- `lib/placements.ts`: `answerState(a): "assigned" | "excluded" | "unassigned"` (mirrors `placements.py`; the payload is already effective), `chipsFor(p, inUnassignedColumn: boolean): PuzzleAnswer[]` (`[]` when `p.answers.length < 2`; in Unassigned only the unassigned ones).
- `AnswerChip`: shows the answer text, with the placed group names underneath in small dimmed text. Click opens a Mantine `Menu`: **Move to…** (picker → mode `only`), **Also feeds…** (picker → `add`), **Remove from {name}** for each placement, then **Feeds nothing** or **Feeds something** (omitted on a metapuzzle's chips). Draggable with dnd-kit id `answer:<puzzleId>:<answerId>`. The chip's own `listeners` must call `stopPropagation` on pointer-down so the card's drag doesn't also start.
- `DragBoard.onDragEnd`: an `answer:` id dropped on a group → `usePlaceAnswer` mode `only`; dropped on Unassigned → mode `clear`. Card ids keep today's behaviour. `pickerTarget` gains an optional `answerId`.
- The card menu gains **Feeds nothing** / **Feeds something** (puzzle level, hidden on metas).

- [ ] **Step 1: Write the failing vitest tests** for `answerState` and `chipsFor`. Cases: one answer → `[]`; two answers in a meta column → both; in Unassigned → only the unassigned one; excluded is never in Unassigned.
- [ ] **Step 2: Implement, then run vitest + `npx tsc --noEmit` (PASS).** Components have no runner here, so say so in the hand-over. Commit: `feat(dashboard): answer chips with placement menu and drag`.

### Task 9: Verification and hand-over

- [ ] Full pytest suite, vitest, `pipenv run basedpyright bot/` (0 errors), `pipenv run ruff check`. Compare pass and skip counts with the Task 0 baseline.
- [ ] `ls migrations` in every worktree (`git worktree list`): no other `070_*`.
- [ ] Hand over a Discord + dashboard test script to the user (they test from stetson, not this machine). It needs one puzzle feeding one meta solved with `!solve` (row unchanged, notes kept), and one puzzle with two answers across two metas covering every command and chip action in Tasks 6/8.

---

## Deferred review findings (record, 2026-11-29)

Shipped to staging: 984965f5 (stage 3), f8b1785c + d44f9733 (testing follow-ups), 7c66aa69 (chips
only where placed). Reviews were clean; these minors were left on purpose:

- `!remove_from CODE ANSWER` on a self-feeding meta hits the existing "can't remove the target from
  its own group" guard before the answer branch (dashboard chip works). A meta that self-feeds AND
  feeds a metameta lands its answer unplaced on solve (two targets).
- Web: an unrecognised ValueError from place/unplace maps to `bad_request` without logging;
  `set_feeds_nothing` maps every ValueError to `cannot_on_meta`; clear mode calls the private
  `service._eligible` (as does the cog's `_list_answers`) — consider a public accessor.
- Tests not written: SheetRefreshError aggregation in `place_answer` / `set_feeds_nothing`; ambiguous
  answer text in the cog; the live `get_unassigned` test doesn't cover the targetless-group filter.
- `_is_unassigned_payload` keeps a `group_info` fallback that real payloads never reach.
- Dashboard: a chip stays draggable while its card's retag is pending; no pending indicator for
  placement / feeds-nothing requests; the empty Feeds Nothing column appears mid-drag and shifts
  the other columns right.
- Deploy: answers added between `migrate` and the restart get no placement — after 070 reaches
  main, run the unplaced-answers query and fix with `!feeds CODE`.
- Rulings taken: k-of-n denominator = max(answers, expected), "?" for an unconfirmed guess above
  the answers in; New Group defaults to Metapuzzle; bulk re-edges place answers only for members
  newly feeding the group; chip dnd id `answer:<pid>:<aid>:<columnId>`.
