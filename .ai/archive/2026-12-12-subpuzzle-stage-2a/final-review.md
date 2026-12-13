# Final whole-branch review: subpuzzle tag, stage 2a

Range 66a08f41..0a1086d7 (15 commits), branch `subpuzzle-stage-2a`. Reviewer: final (whole branch).

**Verdict: not ready to merge as it stands. One Critical (F1), fixable in a small, contained change.**

## How this was reviewed, and what was not read

- Pass 1, read in full from the diff: every hunk under `bot/`, `migrations/078` and `079`, `frontend/src/api.ts`.
  Cross-checked against the checkout where the diff's context was not enough: `refresh_target`,
  `select_group_members`, `convert_to_type`, `convert_to_puzzle`, `make_group_target`,
  `_demote_group_target`, `_teardown_group_target`, `delete_round`, `delete_puzzle`, `!rebuild`, the tag-group
  DAO, `render_contribution` / `_ensure_contribution_table`, `table_reconcile.plan_rows`, `migrate.py`, `deploy.sh`.
- Pass 2, tests: read the harness of `tests/test_subpuzzle_rollups_migration.py`, the mocks of
  `tests/test_subpuzzle_promotion.py`, and the test lists of the seven new files. Not read line by line.
- Pass 3, the sweep: scanned mechanically (14 removed `assert` lines, 6 removed test names, all renames or
  deleted-path tests with a replacement; no skip/xfail added) and read three hunks. Not read hunk by hunk.
- Not read: the hand-test script in `docs/PLANS.md` (except where F3 touches it), `docs/commands.md`,
  the `AGENTS.md` prose, `frontend/src/api.test.ts` beyond the diff.
- Not run: the suite, any migration, any writing SQL. Two read-only queries on the local database
  (`SHOW INDEX FROM tags`, `SHOW CREATE TABLE rollups`, one `EXPLAIN`).
- F1 is established by reading the SQL and the call order, and by reading the mocked test that hides it.
  It was not executed (that needs writes).
- MySQL 8.0 behaviour of 079 is not verified by anyone yet.

## Strengths

- The read switch itself is complete. `grep -rn parent_puzzle_id bot/` leaves only the dataclass field, the
  one write in `create_mini`, the payload key and its alias, and comments. No raw SQL reads the column;
  `ops/` and `migrate.py` do not touch it. `frontend/src` and `extension/src` never read the key.
- One place builds a mini in memory (`create_mini`); it sets `mini_of` before the sheet code runs and
  `mini_group_id` after the tag exists. Every other `PuzzleData` comes through `construct_puzzles`. No cache
  of puzzle objects exists.
- 079 runs in one transaction (`migrate.py` commits once per file), is re-runnable, and every statement
  was checked against the live-data facts: nothing visible is deleted or re-pointed, and no unique key can
  clash (`rollups.target_puzzle_id` is unique and a foreign key, so at most one puzzle-keyed row per puzzle,
  never 0).
- Performance is fine. `tags` has `KEY PuzzleID (puzzle_id)` (the foreign key's index, in
  `000_base_schema.sql:116`, confirmed on the local database). Each `EXISTS` / scalar subquery is an index
  probe returning about one row: roughly 200 to 300 probes per board fetch for a 200-puzzle hunt, well under
  a millisecond in total. Hydration costs one more query per load (7, not 6). No index is needed.
- Locks: `refresh_parent_rollup` takes only `rollup_lock(group.id)` through `refresh_target`, never nested;
  the old `("minimeta", id)` key space is gone, so a promoted parent's table now has one writer, which is
  the fault stage 1 noted.
- Both entry points reach the changed service code for solve, unsolve, delete, rename, add mini, delete
  mini, convert and make target; the web tag route and `create_mini` route map the new refusals to a 409.
- The answers-panel split (R8) and the mini-evidence row (R10) each keep a screen as it was without bending
  the model.

## Issues

### Critical (Must Fix)

**F1. A parent that stops being a visible group's target loses its minis, or hands them to another puzzle.**
`bot/core/puzzle_service.py:4729` (`_rehome_minis`), called from `:3227` (`convert_to_puzzle`) and `:2829`
(`_demote_group_target`); also `:3398` (`delete_puzzle`) on the swap-and-delete path.

`_rehome_minis` finds the minis with `PuzzleJsonDb.get_children(parent.id)`. Task 1 re-based `get_children`
on tags: "puzzles `subpuzzle`-tagged into a group whose `target_puzzle_id` is the parent"
(`bot/store/mysqldb.py:1121-1130`). Both callers break that relationship before they call it:

- `convert_to_puzzle` (`!convert_to_puzzle`, web twin `actions.py:2079`): `TagGroupJsonDb.delete(group)` at
  `:3216` deletes the group and its `tags` rows (the DAO does so explicitly). `get_children` then returns
  nothing, `_rehome_minis` returns early. The minis have no tag: they load with `mini_of = None`, show on the
  board as top-level puzzles, and the parent is no longer a parent. Its tab is demoted and no table comes back.
- `_demote_group_target` (target swap with keep or remove via `!make_target` / web; `!convert_to_group` on a
  hand-made target): `target_puzzle_id = 0` is committed at `:2825-2826`, then `_rehome_minis` finds nothing.
  The minis stay tagged into the group. With no new target they have `mini_of = 0` and vanish from the board
  (not top-level, parent 0 not found). After a swap, `_attach_target` sets the new target and they become
  **the new target's minis** everywhere: board, `!list_minis`, roll-up table, chat lookup.
- Swap with `old_target="delete"`: `delete_puzzle(old)` sweeps `get_children(old.id)`, finds nothing, deletes
  the old target alone. Its minis survive as the new target's minis, their threads gone with the old channel,
  and the column is set NULL by its foreign key. The design says they are deleted with it.

Why the suite is green: `tests/test_subpuzzle_promotion.py:90` and `:144/:217` set
`pdb.get_children.return_value = minis` unconditionally, although the same helper models the group delete
for `get_by_attr`. In stage 1 `get_children` read the column, so the order did not matter.

Why it matters: it is a guaranteed, not a racing, corruption of which puzzle a mini belongs to, on three
supported actions, two of which the plan lists as changed behaviour (call 7) and the hand-test script
exercises (check 8). In the keep cases the column still holds the right parent, so 078's CHECK reports it
and SQL can repair it; a re-run of 078 repairs only the convert-back case (minis with no tag), not the swap.

Fix: read the minis before the relationship is broken and pass them in.
- `convert_to_puzzle`: `minis = PuzzleJsonDb.get_children(puzzle.id)` before `TagGroupJsonDb.delete`, then
  `_rehome_minis(hunt, puzzle, minis)`.
- `_demote_group_target`: capture before `target_puzzle_id = 0`, and rehome even when `deleting=True`, so
  `delete_puzzle` finds and deletes them through the new hidden group and then drops it.
- Add live-DB tests with the real store for all three (convert back; swap keep; swap delete): mini's
  `mini_of` and group afterwards, `get_children(old)`, `get_children(new)`. A mocked `get_children` cannot
  see this.
- While there: a mini whose group has `target_puzzle_id` 0 or NULL loads as `mini_of = 0` / `None` while the
  SQL fragment still calls it a mini, and the code tests both `mini_of is None` and `if mini_of`. After the
  fix nothing should reach that state; a line in the 079 CHECK (a `subpuzzle` tag into a group with no
  target) would report it if something does.

### Important (Should Fix)

**F2. The post-check reports healthy rows as soon as a parent is solved under the new code.**
`migrations/079_subpuzzle_rollups.sql:45` (the `g.solve_time <=> IF(p.solved, p.solve_time, NULL)` clause)
against `bot/core/puzzle_service.py:2956` and `:3741`.
`_enter_solved` stamps the hidden group with a fresh `now()`, taken after the puzzle's commit and the Discord
announcement, so it usually differs from `puzzles.solve_time` by a second or more. A later answer added to a
solved parent restamps the puzzle's `solve_time` and leaves the group's. The header says the CHECK returns no
rows "at any later time until the column is dropped", and the documented response to a row is to run 079
again. So the owner's safety check turns noisy during the hunt, exactly when it is wanted for a back-out or
before 2b. Fix, either one: set `hidden.solve_time = puzzle.solve_time` in `_enter_solved` and in the restamp
branch; or compare only whether each is NULL in the CHECK. Rated Important only because the CHECK is the
instrument this deploy and stage 3 rest on; nothing is damaged.

**F3. `!rebuild` does not re-render an unpromoted parent's table, and the record says it does.**
`bot/cogs/puzzles.py:1262-1264` builds its list from `TagGroupJsonDb.get_all`, which never returns a hidden
group. `docs/PLANS.md:1322-1323` (hand-test check 7, the do-first check on hunt 187) says `!rebuild` "rebuilds
every meta, and now the parent's table too"; the plan's Task 7 said the same. If puzzle 5532 is unpromoted
(likely: 078 gave it a hidden group), the check as written changes nothing and the one live verification of
Review Focus 3 (26 rows to about 78, solver columns kept) does not happen. Only `!reconcile apply`, or any
mini solve / add / rename / delete, reaches that table. Fix, either: correct the script (pass to the parallel
script review), or add the parents to `!rebuild` (after the loop: each puzzle with `is_minimeta and not
is_target`, `refresh_parent_rollup`), which also gives an organiser a remedy for a stale badge on a parent.
The gap in `!rebuild` itself predates this branch; the false statement does not.

### Minor (Nice to Have)

**F4. Statement 1 of 079 would match target id 0.** `migrations/079_subpuzzle_rollups.sql:49-54`.
A hidden group with `target_puzzle_id = 0` and a `subpuzzle` tag would have its minis moved into the
lowest-id visible group with no target. No code path makes such a group, and pre-flight (d) would list it.
One clause closes it: `AND h.target_puzzle_id > 0`.

**F5. A back-out has two costs the plan does not name.** No code change.
(a) The old code renders one `feeds:<id>` row per mini; `plan_rows` re-keys one `subpuzzle:<id>:a…` row and
deletes that mini's other answer rows, with anything typed beside them. (b) Evidence routed from a mini under
the new code has no `informs` tag, so the old code drops its row from the table (the evidence stays stored).
Otherwise the back-out holds: the column is written on the only path that creates a mini, nothing in the new
code changes a mini's parent (F1 aside), the old code recreates its puzzle-keyed `rollups` rows, and 078's
CHECK passes. After a back-out and a second forward deploy 079 is not re-run automatically; the hand re-run
in the script covers it.

**F6. PLANS "Stage 2a: built" is out of step in two places.** `docs/PLANS.md:1039` says 13 commits (15 now);
`:1045-1047` says the table stays after a convert back or a target swap, which is false until F1 is fixed.

## The nine whole-branch questions, in brief

1. **Deploy order.** (a) Old code on the post-079 database: finds no puzzle-keyed row, creates a fresh one
   (reported by the CHECK, moved by a re-run); reads the column as before; hidden groups stay hidden; its
   group-badge map gains hidden group ids that no screen looks up. Nothing errors, nothing is lost. One
   theoretical race: old `create_mini` makes a hidden group and statement 2 deletes it before the mini's tag
   is written; the tag insert then fails. Window of milliseconds; 078's CHECK (in the script) reports it and a
   078 re-run repairs it. (b) New code on what the old code wrote: a fresh hidden group for a solved parent is
   `active` (CHECK reports, re-run fixes); a fresh puzzle-keyed row is ignored by every read. The bot starts:
   079 changes no schema.
2. **Back-out.** Holds, with F5's two costs. F1 is the one path that changes a mini's parent without the column.
3. **Remaining readers.** None missed.
4. **Built in memory.** One site, handled. No cache.
5. **Performance.** Index exists; no fix needed. Worth one `SHOW INDEX FROM tags` on live before the push.
6. **Mixed state.** No other source found: `check_group_target` refuses a puzzle with minis, `convert_to_type`
   retypes the hidden group in place, `create_round` makes a new puzzle, web twins share the service. If it
   did arise, the roll-up drops the hidden group's minis and new minis go to the visible group; the CHECK
   reports it. F1 produces a different and worse state.
7. **Locks.** No new nesting.
8. **Two entry points.** Both reach the service for every listed action.
9. **079 on real data.** Safe statement by statement; F4 is the only hardening. The pre-flight is enough,
   given the script tells the owner to read the rows.

## Deferred minors: triage

- T1, unneeded `target` tag row in test 4: leave. Harmless fixture noise.
- T1, `subpuzzle_sql` inner aliases `st`/`sg`: leave. No caller uses those aliases; a docstring line if touched.
- T2, `api.py:575` filter tested through a copy of its comprehension: leave. The guard is upstream.
- T2, no tag-only test for the activity-slots filter and the `find_puzzle_by_sheet` ORDER BY: leave. A wrong
  order still resolves a mini to its parent.
- T2, import placement in `data.py`: leave.
- T2, `_norm` id collision and `_cleanup` by fixed path: leave. Test-only.
- T3, `test_a_tag_only_mini_is_treated_as_a_mini_by_solve` passes by two reads: leave. Task 4's test pins it.
- T4 (TELL USER), parent with no `google_page_id` now badged stale: leave, tell the owner. It is more
  honest than silence, but the stored error text is a raw `int()` message.
- T4 (TELL USER), promoted parent's stale flag moves to its group badge: leave, tell the owner. One table,
  one record.
- T4, mixed state drops minis' rows: leave. Confirmed no other source (question 6).
- T4, evidence to an unpromoted parent renders on its table; cascade proved in halves; redundant guard;
  `'Minimeta'` literal: leave.
- T4, `TestAnswersPanel` patches at the source module: leave. It engages (the route reads `bot.store` attributes).
- T5, dead `ORDER BY (… = 'Minimeta')` term: leave. A guard, documented.
- T5, test name `test_rerun_moves_a_late_puzzle_keyed_row` describes a drop: leave.
- T5 (TELL USER), derived-table DELETEs unverified on MySQL 8.0: leave, tell the owner. Test and live are
  MariaDB and the deploy does not wait on CI; watch the first CI run.
- T5, AGENTS.md list ordering: leave (Task 7 tidied it).
- T6, `_MINI_REFUSALS` in both the cog and the web module: leave. Two sentences; merge when 2b touches them.
- T6, hidden group made for a solved parent with no `solve_time` is `solved` with no time: leave. Matches
  079 statement 4.
- T6, evidence from a non-mini source with no `informs` tag shows on no table: leave, tell the owner.
  Predates the branch.

Nothing in the deferred list needs fixing before merge. F1 to F3 are new.

## Rulings I would overturn

None. R1 to R11 stand. R6 (demote the tab on the last mini) and R10 (mini evidence as a named free row) are
the two behaviour calls; both follow the design and both are marked for the owner.
R7 is right in intent, but the refresh it places never runs while F1 stands.

## Declined to judge

- Deleting a mini with `!delete_puzzle` typed in its thread goes through `delete_puzzle`, not `delete_mini`:
  the parent's table keeps the row until the next refresh, and the last mini leaves the tab in target layout.
  Same at base; the dashboard uses the mini route.
- `!remove_minimeta` on a promoted parent demotes the tab of a puzzle that is still a visible group's target.
  From stage 1; 2b replaces the command.
- A parent whose last mini is gone keeps `puzzle_type = 'Minimeta'`, so the board still badges it and
  `check_group_target` still refuses it. Stage 3 removes the type.
- `convert_to_type` has no service-level refusal for a mini (the edges refuse). The design's "a mini cannot
  be promoted" is not in the 2a plan.
- A mini's second and later answer rows land below the table, away from its first row. Plan call 4.
- The answers panel not listing minis. R8, open for 2b.
- Whether a stale parent table should have its own dashboard Rebuild. Not in plan or design; F3 covers the bang side.
- A hunt-level board query scans `puzzles` by `hunt_id` with no index (seen in the EXPLAIN). Predates the branch.
- Commit trailer model name (ledger note). Not a code matter.
- The hand-test script as a whole. Reviewed separately; only F3's line was read.

## Assessment

**Ready to merge?** With fixes.

**Reasoning:** The read switch, the migration and the single roll-up path are sound and the deploy order is
safe, but F1 breaks convert back and target swap for any parent with minis, hidden by a mocked test; fix F1
with live-DB tests, fix F2 and F3 (a few lines each), then it can go to the test site.
