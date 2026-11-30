# Puzzbot staging review — 29 November 2026

> **Status: fully remediated and LIVE (main 789f9acb, 2026-11-30).** Every finding, including the
> decided ones (G5, S2, S3, N1), was fixed on staging, smoke-tested on test and shipped. Work log:
> `.ai/archive/2026-11-30-staging-review-remediation/`. This document is now a record, not a to-do list.

Reviewed local `staging` at `1d457aaf`: the 244 commits of the previous 48 hours
(`6cc8ee56~1..1d457aaf`, about 35,000 lines). Line numbers are for that commit. Nothing
was fixed during the review.

This document is written to be worked from. Each finding has an id, the evidence, a fix
direction and the tests it needs. Read "How to work from this" first.

It folds in a second review made the same day from the `bridge-cse` worktree (five
findings, each verified there against the same commit). Those are marked **[second
review]**; where both reviews found the same thing the entries are merged.

## Summary

No Critical findings and one High. Authorisation, CSRF, id scoping on the new web routes,
lock ordering, and migrations 064–071 were inspected and are sound. The 16 fix commits
that followed the 28 November review all hold.

The defects cluster in three places:

- failure and retry paths in the group work (make-target, delete, convert);
- the Matching panel's Undo, and the Meta Matching tab's handling of a damaged tab;
- limits nobody checks (answer length, embed field length).

Two structural problems sit behind several of this weekend's fix commits: the Meta
Matching refresh is triggered by hand from 41 places, and "what kind of meta is this" is
derived four different ways.

## How to work from this

- **Check what has landed first.** Run `git log --oneline 1d457aaf..staging` and re-read
  any file a finding names if it has changed. Match by the quoted function names, not by
  line number; treat a missing anchor as a blocker, not an invitation to guess.
- **How sure each finding is.** "Reproduced" means a script or test showed it.
  "Traced" means it was established by reading the code end to end, and not run. Before
  fixing a traced finding, write the failing test first; if you cannot make it fail, stop
  and say so.
- **Decisions that are not yours.** Findings marked **Needs a decision** change product
  behaviour or rename things. Do not implement those until Russ has chosen. Everything
  else can be fixed as described.
- **Tests.** Each fix needs a test that fails before it and passes after. For any guard
  that matters, break the fix on purpose, see the test go red for the right reason, and
  restore it.
- **Branch and deploy.** Work lands on `staging`. A push to `staging` runs `deploy.sh`
  and restarts the test bot, so push in batches, not per commit. Do not push `main`.
- **Checks before a push.**
  - `timeout 180 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1`
  - `pipenv run ruff check`
  - `pipenv run basedpyright bot/` (CI fails on any error)
  - `npx tsc --noEmit -p .` and `npx vitest run` in `frontend/`
  - `npm test` in `extension/`
- **Schema.** No finding here needs a migration. If one turns out to, the next free
  number is 072, and it must run on both MySQL 8.0 (CI) and MariaDB 10.11 (live).
- **Shared files.** `bot/cogs/puzzles.py` and `bot/core/puzzle_service.py` are touched by
  most batches below. Do the batches one after another, not in parallel worktrees.
- **Not covered by the suite.** Sheets, Discord and the browser extension are mocked.
  Findings in batches 3, 4 and 6 need a smoke test on the test hunt once they are on
  staging; say which ones you could not exercise.

## Suggested fix order

| Batch | Findings | Why together |
|---|---|---|
| 1 | G1, G2 | Same root: make-target's failure handling |
| 2 | M1, A1, P1, F1 | Small, independent, user-visible |
| 3 | M2, M3, M4, M5, M7 | Meta Matching tab robustness; all in `refresh_matching_tab` and `reconcile_table` |
| 4 | G3, G4, L1 | Group locking, all through `run_group_locked` |
| 5 | A2, A3, A4, A5 | Answer placement consistency |
| 6 | X1, X2 | Extension 1.3.1 |
| 7 | S1 | Structural; do after batches 3 and 5 so it moves settled code |
| — | G5, S2, S3, N1 | Wait for a decision |
| — | Low list | As convenient |

---

## High

### G1. Retrying a half-done make-target can delete the group's kept chat

Traced; re-read by the lead reviewer. Irreversible, low likelihood.

- **Where:** `_promote_group_to_target` in `bot/core/puzzle_service.py` (about
  `:1990-2030`), reached after a failure in `make_group_target` step 5 (about
  `:2168-2180`).
- **Cause:** the retry branch added in `54c29c88` picks any member holding a `target`
  edge as "the meta I half-made". The code after it then runs
  `if puzzle.channel_id and puzzle.channel_id != chat.id: await self._safe_delete_channel(guild, chat.id)`,
  which assumes `create_puzzle` has just made a fresh channel. On the reuse branch that
  assumption is false: the reused puzzle is an ordinary member with its own channel.
- **How the state arises:** `make_group_target` writes the new target's `target` edge
  (step 5) before `_attach_target` records `target_puzzle_id`. Step 5 catches only
  `HttpError`. `bot/utils/gsheets.py` re-raises `TimeoutError`, `ConnectionError` and
  `ssl.SSLError` unchanged after its retries, so any of those aborts there. The group is
  now typed, has no target, and has a member with a `target` edge.
- **Trigger:** the organiser retries through the dashboard's change-type, or
  `!convert_to_metapuzzle` / `!make_target` in the group's chat (`_promote_plain_group`).
  The chat is renamed to the target's name and then deleted with its history.
- **Fix:** on the reuse branch, never delete the chat and skip the pre-rename. Only
  retire the chat when this call's own `create_puzzle` made a new channel (track that
  with a local flag set where `create_puzzle` is called).
- **Tests:** in `tests/test_make_group_target.py` or `tests/test_group_chat_targeted.py`:
  a bare Group with a chat and a member that has a `target` edge and its own channel;
  promote; assert `_safe_delete_channel` is not awaited and the chat is not renamed.

## Medium

### G2. make-target can abort mid-swap, and the retry silently retypes the group

Traced.

- **Where:** `make_group_target`, `bot/core/puzzle_service.py` about `:2144-2200`;
  `_clear_target_status` about `:1806`; the bang caller near `bot/cogs/puzzles.py:3380`;
  `frontend/src/components/MakeTargetModal.tsx:43,62`.
- **Cause:** the docstring promises a raise "only once every DB step has run". That holds
  only for `HttpError` and `SheetRefreshError`. Two things escape: transport errors from
  the Sheets steps (as in G1), and `discord.HTTPException` / `Forbidden` from
  `_refresh_channel_glyph` → `safe_rename` in step 3, which catches only timeouts and
  `RateLimited`.
- **State left:** `target_puzzle_id = 0` is committed and the old target is demoted, but
  the new one is not attached. With a Discord error, steps 8–10 are also skipped, so a
  chosen "delete the old target" silently does not happen.
- **Retry behaviour:** the group now looks bare, so the bang passes `"Metapuzzle"` and
  the modal defaults its type select to Metapuzzle. Because `re_edge = old is None`, a
  Capstone group becomes a Metapuzzle and every member is re-tagged to `feeds`. Hand-set
  `informs`/`none` tags are lost. This contradicts "a swap keeps the other members' tags".
- **Fix:** wrap the Sheets and Discord steps in `except Exception` and defer the error to
  the end, as is already done for `HttpError`, so every DB step always runs. On a group
  that is typed but has no target, default to the stored type and do not re-edge unless
  the type really changes.
- **Tests:** a `TimeoutError` from `_make_target_in_place` still records the target; a
  `discord.HTTPException` from the glyph rename still runs the delete step; a retry on a
  typed, targetless Capstone keeps the type and the members' tags.

### G3. `delete_round` acts on a group read before the lock

Traced.

- **Where:** `bot/cogs/puzzles.py` about `:6063-6070`; `bot/web/actions.py` about
  `:2140-2157`; `PuzzleService.delete_round`, `bot/core/puzzle_service.py` about `:3065`.
- **Cause:** member ids are re-read, but the `tag_group` handed to `service.delete_round`
  was read before the prompt (bang) or before the lock wait (web), and `delete_round`
  trusts its `target_puzzle_id`. Neither path takes `group_lock`, and an empty bare Group
  takes no lock at all (`puzzles_lock([])`).
- **Scenario A:** a delete queues behind a make-target swap, which holds the same member
  locks for seconds. It runs with the old target id: the old target is deleted, the new
  target (which has `is_target=True`) is "kept" and relocated, and the group row is
  deleted. Result: a puzzle with `is_target=True` and no group, which `delete_puzzle`
  refuses.
- **Scenario B:** a delete behind a Group→Meta promote sees target 0, so "keep" deletes
  nothing and orphans the new meta the same way.
- **Fix:** route both edges through `run_group_locked` (`bot/core/locks.py`), re-read the
  group under the lock, and refuse with a "group changed" reply if the target differs
  from the one confirmed. `run_group_locked` already has four callers to copy.
- **Tests:** extend `tests/test_group_locked.py`; assert `group_lock` is taken (the
  current file spies `puzzles_lock` only) and that a changed target is refused on both
  edges.

### G4. Bang converts check state before waiting for the lock

Traced.

- **Where:** `_run_convert_to_type` and `_convert_to_type_locked`, `bot/cogs/puzzles.py`
  about `:3004-3055`; `convert_to_type`, `bot/core/puzzle_service.py` about `:1856`.
- **Cause:** `is_target` is checked before the wait. After it, the puzzle is re-read but
  nothing is re-checked (only `require_target`, used by the make-target retype).
  `convert_to_type` on a puzzle that targets nothing promotes it in place into a new
  group of `new_type`, with no guard against `"Group"`.
- **Scenario A:** two `!convert_to_group` in an adopted target's channel. The first
  demotes it. The second passed the check earlier, so it creates a TagGroup of type
  "Group" with a target, which the model forbids.
- **Scenario B:** on the bot-made branch the first run deletes the target. The second
  falls back to the stale object (`get_by_attr(...) or puzzle`) and commits a `tag_group`
  row pointing at a deleted puzzle before failing.
- **Fix:** move the state check under the lock, treat a missing row as "gone", and have
  `convert_to_type` refuse `new_type == "Group"` for an ungrouped puzzle. The web handler
  `_convert_to_type_handler` (`bot/web/actions.py` about `:1937`) already re-checks under
  the lock and is the pattern to copy.

### G5. "Provably bot-made" is a name match — Needs a decision

Confirmed by reading.

- **Where:** `bot/core/puzzle_service.py` about `:2400-2421`, used about `:2354-2398`.
- **How it decides:** a guild is present, no chat is found by name in the primary
  category, and the target is the only puzzle named like the group.
- **Scenario:** a hand-made puzzle "Foo" with solver work is promoted in place by
  `!convert_to_meta`. The group is named "Foo" and has no primary category, so there is
  no chat. `!convert_to_group`, or the dashboard's change-type to Group, then deletes
  Foo's sheet and row. The bang has no confirmation.
- **Status:** the make-target spec's "Decided" list keeps delete-and-repurpose for
  in-place converts, but its anti-goals include "deleting a real puzzle's sheet".
- **Proposed fix:** `tag_group.category_id == target.channel_id` is positive evidence of
  an in-place promote, so demote there and keep the sheet. Add a confirm to
  `!convert_to_group` whenever the teardown will delete.
- **Related (Low, moderate confidence):** the delete branch calls
  `PuzzleJsonDb.delete(target.id)` directly and skips the minis sweep that
  `delete_puzzle` and `delete_round` do.
- **Docs to fix either way:** the `!convert_to_group` docstring and `docs/commands.md`
  (the convert row, about line 121) do not say the command may delete the meta's sheet.

### M1. Matching panel Undo and "Back to unassigned" remove whole memberships

Reproduced (`frontend/src/lib/matching.ts` bundled and run).

- **Where:** `inverseOps` and `opFor` in `frontend/src/lib/matching.ts` (about
  `:379-411`), `applyPending` (about `:240`); `sendOp` in
  `frontend/src/components/MatchingPanel.tsx:46-49`; the retag route in
  `bot/web/actions.py` about `:1790`; `untag_from` in `bot/core/puzzle_service.py` about
  `:1504` (no edge given means the whole tag is deleted).
- **Cause:** a `retag` op sends `edge: "feeds"` only for mode `"add"`. A remove carries
  no edge, so the server deletes every edge to that group.
- **Scenario A:** a solved puzzle has only an `informs` tag on meta Fire. Tap its answer,
  then Fire, then Undo. The puzzle leaves Fire entirely.
- **Scenario B:** an unsolved puzzle has a `feeds` tag on a group with no target, so its
  row shows as unassigned. Tap it onto Fire, then Undo. The inverse reads every feeds
  round in `after` and removes both Fire and the earlier group.
- **Scenario C (traced):** "Back to unassigned" on an unsolved row that both feeds and
  informs a meta removes both.
- A removed tag can also move the Discord channel.
- **Fix:** send `edge: "feeds"` on these removes (the route already honours it) and
  mirror that in `applyPending`. For the puzzle-row inverse, diff `before` against
  `after` as the answer branch already does.
- **Tests:** in `frontend/src/lib/matching.test.ts`, start `inverseOps` from a puzzle
  with an existing `informs` tag, and from one with a feeds tag on a targetless group.
  Add both shapes to `matchingFixture.ts`.

### M2. A missing or renamed Table silently kills the Meta Matching tab **[both reviews]**

Traced by both.

- **Where:** `refresh_matching_tab`, `bot/core/puzzle_service.py:5078` (`needs_create`
  at about `:5122`); `reconcile_table`, `bot/cogs/puzzles_gsheet.py:1777` (the two
  log-and-return branches about `:1846-1856` and `:1870-1873`); `select_table` in
  `bot/core/sheet_tables.py:49-60`; `!rebuild_matching`, `bot/cogs/puzzles.py` about
  `:1179-1195`.
- **Cause:** `needs_create` only checks that the stored ids are set. Tables are found by
  name only; the stored `matching_metas_table_id` / `matching_feeders_table_id` are never
  used to find one. When a Table is missing, `reconcile_table` logs and returns normally.
- **Scenario:** a solver renames or deletes the Feeders table and keeps the tab. The
  Metas table and rows 1–2 still refresh, feeder answers go stale, and
  `!rebuild_matching` replies ":white_check_mark: Meta Matching tab reconciled." The only
  recovery today is deleting the whole tab, which loses the notes.
- **Fix:** in `refresh_matching_tab`, check both named Tables against the snapshot
  (`select_table(tab.get("tables"), MATCHING_*_TABLE_NAME)`). Fall back to the stored
  table id when the name misses, and rename it back. Re-create a Table that is really
  gone. Have `reconcile_table` return whether it wrote, so the command and the web
  reconcile can name what failed; the `_safe` wrapper should at least log it.
- **Tests:** a snapshot with one Table renamed; one with a Table missing; assert what
  `!rebuild_matching` says in each.

### M3. Saving the Matching tab ids writes a stale copy of the whole hunt row **[second review]**

Mechanism confirmed; the worst outcome is not traced end to end.

- **Where:** `refresh_matching_tab`, `bot/core/puzzle_service.py:5078`: it reloads only
  the three matching ids (`:5105-5110`), awaits several Sheets calls, then calls
  `HuntJsonDb.commit(hunt)` (`:5149`), which writes the whole row. `refresh_evidence`
  (`:4714`) does not reload at all and also commits the whole hunt (`:4744`). The two use
  different locks (`("evidence", hunt.id)` and `("matching", hunt.id)`).
- **What cannot be reverted:** `voice_channel_id`, `voice_per_puzzle`, `header_style`,
  `canvas_enabled`. `MySQLHuntJsonDb.SPECIAL_ATTR` (`bot/store/mysqldb.py:233`) excludes
  them from `commit()`.
- **What can:** `name`, `url`, `username`/`password`, `archived`, `role_id` /
  `roster_role_id`, the timestamps, and the Evidence tab ids (`evidence_sheet_page_id`,
  `evidence_table_id`).
- **Realistic case:** on a new hunt both tabs are first created around the same time, and
  each save can blank the other's ids. A blanked matching id is harmless (the next
  refresh adopts the tab by name). A blanked `evidence_table_id` sends the next refresh
  through `ensure_evidence_table`, which begins by clearing the whole tab (see the
  `_ensure_bot_tab` docstring, about `:4694`). **Confirm what is actually lost before
  relying on this.**
- Only on the create path (first creation, tab deleted by hand, cut-over), so the window
  is narrow.
- **Fix:** persist only the ids with targeted UPDATEs, as `set_header_style` and
  `set_voice_channel` already do (`bot/store/mysqldb.py:399-427`): for example
  `set_matching_ids(hunt_id, page_id, metas_id, feeders_id)` and `set_evidence_ids(...)`,
  used in both refreshes. Decide whether the six id fields then join `SPECIAL_ATTR` so no
  full-row commit can clobber them.
- **Tests:** a live-DB test in the style of `tests/test_header_style_store.py`: set the
  ids, commit a stale `HuntData`, assert the ids survive.

### M4. A failed first header write leaves the Matching counts blank **[both reviews]**

Traced by both.

- **Where:** `ensure_matching_tab`, `bot/cogs/puzzles_gsheet.py:1620` (Tables created in
  one `batch_update` at about `:1678`, rows 1–2 written by a separate
  `write_matching_header_rows` call at `:1681`); the adopt path in
  `refresh_matching_tab`, `bot/core/puzzle_service.py` about `:5137-5158`.
- **Cause:** if the second call fails, nothing is saved. On the next refresh the tab and
  both Tables are adopted by name, `ensure_matching_tab` is skipped, and rows 1–2 are
  never written. Only `!rebuild_matching` (`rewrite_header_rows=True`) repairs it.
- **Fix:** on the adopt path, call `gsheet_cog.write_matching_header_rows(page_id)`
  before saving the ids. It is idempotent.

### M5. Every Matching refresh rewrites every row, with no minimum interval

Mechanism traced; rates not measured.

- **Where:** `bot/core/table_reconcile.py:63-65`; `reconcile_table`,
  `bot/cogs/puzzles_gsheet.py` about `:1927-1933` (an `updateCells` per existing row and
  an unconditional `updateTable`); the coalescer in `bot/core/puzzle_service.py` about
  `:5186-5207`.
- **Cost:** one refresh is one sheet list, two value reads and two batch writes, even
  when nothing changed.
- **Quota:** the spec's "a burst costs two refreshes" holds only for a burst shorter than
  one refresh. The panel queue sends one op at a time, each waiting on its own sheet
  work, so N taps arrive over N seconds and refreshes run back to back. All teams share
  one service account's per-minute Sheets quota, which has been hit before.
- **Notes:** each refresh reads rows, then writes the bot's columns by position. If a
  solver sorts the Feeders table or inserts a row between the read and the write, the
  bot's columns land beside another row's notes. Later refreshes match by key and cannot
  detect it. Rewriting every row makes the whole table the blast radius.
- **Fix:** skip rows whose bot cells already equal the wanted values, skip the batch when
  it is empty, and add a trailing delay of a few seconds before the queued re-run.
- **Tests:** an unchanged table produces no write request; two triggers inside the delay
  produce one refresh.

### M6. Python and TypeScript disagree on a self-feeding meta

Reproduced on the TypeScript side; Python by reading. Fold into S2 if that is decided
first.

- **Where:** `metaKind` / `feedsRound` / `isMetameta` in `frontend/src/lib/matching.ts`
  (about `:45-61`, members include the target); `meta_kind` in `bot/core/matching.py`
  (about `:40-56`, target excluded by id); `derive_meta_kind` in `bot/web/data.py` (about
  `:710-733`).
- **Scenario:** meta Fire, type Metapuzzle, target switched to self-feed, no other feeds
  member yet. Python says "meta": it is listed on the sheet, `!feeders` works, the web
  route accepts a count. TypeScript says "metameta": the panel hides it, its need is
  missing from the "Still needed" badge, and board drops get no over-fill prompt.
- **Fix:** exclude the group's own target in `feedsRound` / `isMetameta`, and add the
  case to the shared fixture on both sides.

### M7. A cut-over retry overwrites notes typed on the new tab

Traced. Low impact, but it is in the same code as M2–M5.

- **Where:** `bot/core/puzzle_service.py` about `:5037-5076` and `:5180`.
- **Cause:** the old tab's rename is the "done" marker and its failure is swallowed.
  Until it succeeds, every refresh re-reads the old notes and rewrites the Notes cell of
  each puzzle's first Feeders row unconditionally.
- **Fix:** write a carried-over note only where the target cell is empty.

### A1. An answer over 250 characters leaves the puzzle solved with no answer row

Confirmed in code; the SQL error (1406) is inferred from strict mode and the column
width, not triggered.

- **Where:** `normalize_answer`, `bot/core/answers.py:63` (no length check); the commit
  in `bot/store/mysqldb.py` (puzzles UPDATE about `:1181`, answer INSERT about `:1234`);
  `migrations/064_puzzle_answers.sql` (`answer VARCHAR(250)`); `puzzles.solution` is
  TEXT.
- **Scenario:** `!solve` with 251 or more characters (Discord allows 2,000), or the web
  solve or answer edit. The puzzle row is updated first and autocommits (solution,
  solved, status, solve time). The answer insert then fails and the exception leaves
  `service.solve` before the announcement and `_enter_solved`. The channel is not moved
  and the sheet is not archived. `!solve` then says "already solved"; the web route
  returns 500. On the next load `_heal_count` lowers the expected count to 0, and a later
  write re-derives the solution from no rows, losing the text.
- **Fix:** reject over-length text in the seam with a `ValueError` before any mutation,
  mapped to a reply on the bang side and a 400 on the web side. Put the limit in one
  constant. Optionally write the answer rows before the puzzle row.
- **Tests:** the seam refuses 251 characters and mutates nothing; both edges report it.

### A2. The "complete puzzle drops unused feeds tags" rule is not applied everywhere

Reproduced.

- **Where:** `_untag_unused_feeds` is called from `_finish_answer_write` (about
  `bot/core/puzzle_service.py:3313`), `place_answer` (`:1632`) and the answer form of
  `set_feeds_nothing` (`:1698`). It is not called from `solve()` (about `:2733-2773`),
  `unplace_answer` (`:1644`), or the no-transition branch of `_finish_answer_write`
  (`:3342`).
- **Scenario A:** a puzzle feeds G1 and G2, with a partial placed by hand on G1.
  `!solve` (blank) or `!mark_as_complete` completes it and the G2 tag stays. Completing
  the same state with `!answers 1` drops G2.
- **Scenario B:** a complete puzzle with X placed on G1 and G2. `!remove_from G2 X`
  leaves the G2 feeds tag.
- **Fix:** call `_untag_unused_feeds` at the end of `solve()` and `unplace_answer`, or
  from one shared post-write hook (see S1). Add those two tests.

### A3. A stale placement comes back after a bulk re-edge

Reproduced.

- **Where:** `bulk_re_edge`, `bot/core/puzzle_service.py` about `:1754` (flips edges and
  leaves `answer_placements` rows); `place_answer` about `:1625`.
- **Scenario:** X and Y are both placed on G. G is converted to Capstone (edges become
  `informs`, rows kept). Someone places only X on G. The feeds edge returns and Y's old
  row is live again: it shows on G's table and chips and counts as assigned.
- **Fix:** delete the group's placements in `bulk_re_edge` when edges leave `feeds`.

### A4. Answers stay unassigned when a group they already feed gains a target

Traced.

- **Where:** `bot/core/puzzle_service.py` about `:1770-1780` (`newly_feeding` skips
  members that already hold a feeds edge) and `:1376` (`tag_with_edge` places only when
  the group has a target).
- **Scenario:** `!feeds GRP` on a targetless Group gives a feeds edge and no placements.
  The group later gains a target, and `bulk_re_edge("feeds")` skips that member. The
  solved puzzle feeds a meta but its answer is unassigned and has no row on the meta's
  table until someone runs `!feeds` again.
- **Fix:** in the make-target and promote paths, place answers for feeds members that
  have no stored placement on the group.

### A5. `!feeds`, `!feeds_only` and `!remove_from` swallow extra words as an answer

Traced; signature confirmed by the lead reviewer.

- **Where:** `bot/cogs/puzzles.py` about `:2510`, `:2544`, `:2578`: the signature changed
  from `(ctx, meta_code)` to `(ctx, meta_code, *, answer="")`, while
  `resolve_target_group` still accepts names and unique substrings.
- **Scenario:** with a group named "Act 2" and a puzzle holding two answers,
  `!remove_from Act 2` unplaces answer 2 where it used to remove the puzzle from the
  group. `!feeds Ocarina Temple` (unquoted) now replies "No answer matches TEMPLE".
- **Fix:** try the whole argument string as a group reference first, and only then split
  off an answer.

### P1. Three pinned-info fields have no length guard

Reproduced at the builder (script in the review scratchpad); the Discord 400 follows from
the documented 1,024-character field limit and was not triggered live.

- **Where:** in `bot/cogs/puzzles.py`: the "Extra sheets" field (about `:4352`, built by
  `create_additional_sheet_list` about `:2370-2382`), the "Solution" field (about
  `:4465`), the "Links" field (about `:4294`) and the "Hunt" field (about `:4253`);
  `_refresh_pinned_info` (about `:4143-4168`).
- **Evidence:** ten extra sheets with short names give a 1,251-character value. Sixty
  19-character answers give 1,199. A hunt with no sheet, URL, voice channel or absolute
  website URL gives an empty "Links" value, which Discord also rejects; that case is a
  regression from `704e0ed6`, which removed the "?" placeholders.
- **Failure:** `_refresh_pinned_info` catches only `discord.Forbidden`, so the
  `HTTPException` propagates. In `_present_solved` and `_present_answer_write` the
  command dies after the solved embed and the channel move; the follow-up message is
  never sent. Every later refresh of that pin fails the same way. Web paths swallow it,
  so the pin silently goes stale.
- **Fix:** cap these the way minis and images already are (`split_lines_for_embed`, or
  truncate with "+N more"); truncate Solution with an ellipsis; skip an empty field;
  catch `discord.HTTPException` in `_refresh_pinned_info`.
- **Tests:** `test_every_welcome_fits_discords_embed_limits` in
  `tests/test_welcome_embeds.py` renders only `embeds[0]` from fixed fixtures; extend it
  to every embed and every field, with ten extra sheets and a long solution.

### X1. Extension sheet-tab reuse can close a long-open tab

Mechanism traced; not run in a browser. This is in the signed Firefox 1.3.0.

- **Where:** `extension/src/background.js` about `:837-848` (`onUpdated`) and `:750-778`
  (`maybeReuse`); `isNewArrival` in `extension/src/lib/actions.js:70`;
  `extension/src/lib/tabRefresh.js:10-20`.
- **Cause:** "new arrival" is `!!after && before !== after`, with `before` read from the
  registry per event. Any path that leaves a tab without a registry entry makes the next
  successful lookup look like an arrival:
  - two `onUpdated` events for one navigation, the second landing while the first
    lookup's fetch is in flight;
  - a tab whose earlier lookup failed (signed out, the server restarting during a deploy,
    network).
- **Scenario:** a tabs-mode hunt with Reference in one tab and Meta Matching in another.
  After a failed lookup, clicking a different sheet tab inside the second closes it,
  focuses the first and navigates that one. No data is lost, but the working tab is gone.
- **Fix:** gate `queueReuse` on the arrivals tracker the board path already uses
  (`createArrivals`: only a tab created in the last 30 seconds, on its first real page).
  The first-page claim is consumed only for board URLs (about `:839`); it must cover
  sheet URLs too.
- **Tests:** `extension/test/foldTab.test.js` and the background tests: a registered-then
  -dropped tab is not folded.

### X2. The fold never re-checks either tab before closing **[both reviews]**

Traced by both. The window is tens of milliseconds; realistically Low.

- **Where:** `maybeReuse` (`extension/src/background.js:750`), `stillTarget` (about
  `:772`), `foldDuplicate` in `extension/src/lib/foldTab.js`, `gidSwitchUrl` in
  `extension/src/lib/sheetUrl.js`.
- **Cause:** `switchTo` is worked out from the new tab's URL before awaiting the group
  move and focus. `stillTarget` only checks that some registry entry exists and the tab
  exists; the doc comment says "still registered as this sheet" but the code does not
  compare `spreadsheetId`. The new tab is never re-read, although the board path's
  `handOverBoardLink` does exactly that.
- **Scenario:** if the kept tab now holds another puzzle, the duplicate is closed anyway
  and, for a hunt sheet, the kept tab is navigated back to the hunt spreadsheet. If the
  user navigated the new tab elsewhere, it is still closed.
- **Fix:** immediately before `remove` / `update`, re-read the new tab and require its
  parsed `spreadsheetId` to match the entry; have `stillTarget` take the expected
  `spreadsheetId` and confirm `registry.get(targetId)?.spreadsheetId` matches and that
  `registry.reuseTarget(newTabId, …)` still returns `targetId`.

### F1. A failed board reload makes a saved placement look undone **[second review]**

Confirmed; softened by retries, so realistically Low. The first review saw the same
behaviour and rated it cosmetic.

- **Where:** `PendingQueue.run`, `frontend/src/lib/pendingQueue.ts:66-79`
  (`refetched.catch(() => undefined).then(retire)`);
  `frontend/src/components/MatchingPanel.tsx:79`.
- **Cause:** the change is retired whether the reload worked or not, and
  `qc.refetchQueries` does not reject on a failed fetch (TanStack v5 default), so the
  queue cannot tell the two apart. The overlay drops and the old cached assignment shows
  until the next good fetch.
- **Softening:** React Query retries three times with backoff, and `useHunt` polls every
  30 seconds (`frontend/src/api.ts:316`). Nothing tells the user the reload failed.
- **Fix:** after `refetchQueries`, check `qc.getQueryState(["hunt", uid])` (status
  `"error"`, or `dataUpdatedAt` not advanced). Retire the covered changes only on fresh
  data; on failure keep the overlay and tell the user.
- **Tests:** `pendingQueue.test.ts`: "retires only after fresh data" and "keeps the
  overlay on a failed refetch".
- **Keep:** the rest of the queue was checked and is right: one request at a time, an op
  retires only after a refetch that started after its own response, the generation guard
  holds, and a failed op is removed at once.

### L1. The puzzle lock is held across a 30-second button prompt

Confirmed.

- **Where:** `!remove_answer` (`bot/cogs/puzzles.py` about `:5366-5376`) and the `!solve`
  cut-short prompt (`_solve_cut_short`, about `:5089-5099`) await `view.wait()` inside
  `with_puzzle_mutex`.
- **Effect:** the web `puzzle_lock` has no timeout, so a dashboard write to that puzzle
  hangs for up to 30 seconds.
- **Siblings:** make-target and `delete_round` prompt before locking and re-check under
  the lock; the web twin of remove uses a 409 round trip. `!delete_puzzle` (older) holds
  the lock the same way.
- **Fix:** prompt first, then lock and re-check that the state the user confirmed still
  holds.

## Structural findings

### S1. The Meta Matching refresh is triggered by hand from 41 places

Counted.

- **Sites:** 12 inside service seams, 14 in `bot/web/actions.py`, 15 in
  `bot/cogs/puzzles.py` (including `_schedule_unassigned_refresh` and its callers). Each
  is `asyncio.create_task(service.refresh_matching_tab_safe(hunt))` or a wrapper.
- **Evidence it costs something:** three commits this weekend patched a caller that
  forgot it (`984965f5`, `092a240b`, `27b3690f`). Solve, unsolve, convert and change-type
  fire it twice, once in the seam and once in the caller; the coalescer turns the second
  into a full reconcile of unchanged data. The comment near `bot/cogs/puzzles.py:4931`
  ("exactly one refresh per write") is false for transitions.
- **Seams that do not trigger it themselves:** `tag_with_edge`, `tag_edge_only`,
  `untag_from`, `place_answer`, `unplace_answer`, `set_feeds_nothing`, the non-transition
  branch of `_finish_answer_write`, `make_group_target` without a type change,
  `create_puzzle`.
- **The dispatch point already exists:** `@pushes_board` (`bot/core/puzzle_service.py`
  about `:72`) wraps exactly the methods that can change the tab, fires once at the
  outermost depth, and still fires on `SheetRefreshError`. A `matching=True` flag there,
  or a sibling decorator, collapses all 41 sites; callers then fire nothing.
- **How to do it:** as its own commit, separate from behaviour changes. Move the triggers
  behind the seam unchanged, then delete the caller lines. `tests/test_matching_tab_triggers.py`
  must still assert every operation it asserts today; re-point, do not weaken. The web
  routes that trigger a refresh for changes the tab does not read (`set_puzzle_link`,
  make/remove minimeta) can drop theirs.
- **Does not cover:** the pin-refresh fan-out (see S3).

### S2. "What kind of meta is this" has four derivations, and two disagree — Needs a decision

Confirmed.

- `puzzle_service.is_metameta` (about `:192`): a metameta if **any** feeds member is
  another group's target. Drives the Discord channel glyphs through `_target_kind`, which
  otherwise uses the stored type.
- `matching.meta_kind` (`bot/core/matching.py` about `:40`) and
  `data.derive_meta_kind` (`bot/web/data.py` about `:710`): a metameta only if **all**
  feeds members are targets; otherwise derived from the edges. Drives the board badge,
  the Metas table, `!feeders` and `set_expected_feeding_answers`.
- `matching.is_metameta` (about `:32`): the "all" rule under the same name as the "any"
  function; used only by tests.
- `metaKind` in `frontend/src/lib/matching.ts`: the TypeScript mirror (see M6).
- **Effect:** a meta with ordinary feeders plus one sub-meta gets a metameta glyph in
  Discord but is a "meta" on the board and accepts `!feeders N`. A Metapuzzle-typed group
  with only `informs` members has a meta glyph and a capstone badge.
- **Also gated on stored type:** the Discord over-fill warning on `!feeds` /
  `!feeds_only` (`bot/cogs/puzzles.py` about `:2620`) uses `group.type != "Metapuzzle"`
  where everything else uses the derived kind.
- **Decision needed:** which rule is right ("any" or "all"), and whether glyphs should
  follow the derived kind. Then one function in `bot/core` used everywhere.
- **Same shape, smaller:** the "unassigned" rule exists three times
  (`placements.is_unassigned_puzzle`, `data._is_unassigned_payload`,
  `frontend/src/lib/placements.ts`); "eligible targets" three times
  (`service._eligible`, `matching._eligible`, `data._eligible_group_ids`). `service._eligible`
  runs one query per tag and is called from outside the service
  (`bot/cogs/puzzles.py:5328`, `bot/web/actions.py:847`).

### S3. Answer-write presentation exists twice, with new `web_*` twins — Needs a decision

Confirmed.

- `web_post_reopened`, `web_present_answer_write` and `_web_move_unsolved`
  (`bot/cogs/puzzles.py` about `:1592-1637`) were added this weekend. They mirror
  `_present_answer_write` and `_present_solved` (about `:4920-5010`). AGENTS.md says not
  to add new `web_*` twins.
- Pin refresh: `Notifier.refresh_info` is used five times in the service, against twelve
  `cog.web_refresh_info` calls in `bot/web/actions.py` and 26 pin-refresh sites in the
  cog.
- **Drift already present:** the web path refreshes the parent minimeta's pin
  (`_refresh_parent_minimeta_pin`, three sites) and the bang path does not; the bang
  `!make_target` refreshes the pin twice.
- **Direction:** a Notifier method for "answer written" (embed, move and pin, with a hint
  for the follow-up text), alongside `feeder_answer_changed`. This is a larger change
  than S1; decide whether it happens now.

## Low

Grouped by area. Each is small enough to fix from the one line.

**Dashboard**

- `frontend/src/api.ts:221`: a second `case "mini"` never runs (the build warns), so a
  placement refused for a mini says "Minis share their minimeta's voice channel." Split
  the message function, or give the placement refusal its own slug.
- Matching panel rows are `<Table.Tr onClick>` with no `tabIndex`, role or key handler
  (`MatchingPanel.tsx:310-320, 419-423`), so a keyboard user can reach only the "⋯" menu
  and the Expect button. Touch is fine.
- Undo toasts overlap for six seconds; pressing an older toast's Undo after a newer move
  of the same answer applies the older inverse.
- `deleteRound.ts` always says "and its Discord category"; a channel-home group has none.
  Neither dialog mentions that minis of deleted puzzles go too.
- The overlay's 1× fallback (`frontend/src/lib/overlay/output.ts:134-145`) fires on any
  upload error and says "too large". `ApiError.status` is available: fall back only on
  413 or the size slug.

**Web routes**

- `solve_puzzle` (`bot/web/actions.py:544-545`) and `retag_puzzle` (`:1727`) call
  `.strip()` on `body.get(...) or ""`, so a number or list returns 500. The newer routes
  check types.
- `bot/core/markup_shape.py:55,64`: `float(value)` on a JSON integer of several hundred
  digits raises `OverflowError`, which the routes do not catch (500). `_COLOUR` uses `$`,
  so a trailing newline passes; use `fullmatch`.
- The make-target route checks `target_changed` only when the body carries
  `expected_target_id` (`bot/web/actions.py:2371-2395`). The dashboard always sends it;
  make it required.
- `tests/test_web_route_gating.py:22` inventories only `actions.py` and `api.py`. Glob
  `bot/web/*.py` so `google_auth.py` and future modules are covered, and assert
  `@login_required`.

**Discord**

- `_refresh_pinned_info` finds the info pin as the oldest bot-authored pin among the
  newest 50 (`channel.pins()` defaults to 50). Past 50 pins every refresh posts a new
  copy; if the info pin was removed, another pinned bot message gets overwritten. Store
  the message id, or call `pins(limit=None, oldest_first=True)`.
- `group_info_channel` (`bot/core/notifier.py:73-82`) falls back to
  `get_channel_or_thread(category_id)`, which for a chatless bare Group is the category.
  Every group pin refresh then logs a traceback and `!refresh_pins` reports it as failed.
  Add a type check.
- `!refresh_pins` holds each puzzle's lock across two Discord calls, so `!partial` in
  that channel can get "I'm busy" during a hunt-wide run.
- Feeder announcements (`bot/core/notifier.py:120-136`) include the full old and new
  solutions with no cap; over 2,000 characters the send fails and is only logged.
- `!make_target` as a slash command has no `ctx.defer()`, and its options are named
  `first` / `second`.
- With `old_target="delete"` and a failed sheet delete, the surviving old target is
  called "a loose puzzle" but keeps its target tab, glyph and pin. "X was deleted" can be
  untrue for the channel, because `_safe_delete_channel` swallows failures.
- `!feeds` on a Metapuzzle runs `feeding_counts` twice (`bot/cogs/puzzles.py:2617-2632`),
  two full-hunt reads on the event loop per command.

**Multi-team and Google**

- A hub failure during archive-to-hub (`bot/core/multi_team.py:269-280, 357-369`) takes
  the finish back and only logs it, so an archived team is left not complete. Regression
  from `3583f4e7`. Skip the take-back when `hunt.archived`.
- Blanking the `google_oauth_*` settings stops the routes but not the background sharing
  (member join, role events, `preshare_hunt`, the startup reconcile), so existing links
  keep being shared onto new hunts while the menu to unlink is hidden. Gate the
  schedulers on the flag, or document that "off" means clearing the tables.
- After unlinking, `GoogleAccountModal` offers only "Link", so the "unlink again to
  retry a failed revoke" fix (`457912bb`) is reachable only through the startup
  reconcile.
- `28952d02` uses `GROUP_CONCAT`, which truncates at 1,024 bytes (about 170 images on one
  mini).

**Operations and tests**

- `deploy.sh` ends with `exec $RESTART_CMD`, so the EXIT trap never runs and `deploy.log`
  gets no exit line on the systemd path. Run the command and exit with its status.
- `tests/test_puzzle_answers_repair_migration.py:46-51` re-runs migration 066 over every
  puzzle in `puzzlebot_test` on each suite run. Since 070, rebuilding a puzzle's answer
  rows cascade-deletes its placements. Scope the repair to the test's own puzzle ids.
  The 066 header's "safe to re-run" needs "not after 070".
- AGENTS.md's live-DB list omits `test_puzzle_answers_repair_migration.py`,
  `test_answer_placements_store.py` and `test_puzzle_answers_store.py`.
- Migrations 070 and 071 have no header or pre-flight and are not safe to re-run after a
  partial failure. Both are applied; add headers only.
- All five `MySQLReconnector` instances are now per-thread (`bot/store/__init__.py:62-82`),
  so the worst case is five connections per worker thread. The four dedicated ones are
  redundant since `8d6a9b5a`. Production `max_connections` was not checked.
- `git diff --check` reports a new blank line at the end of `bot/core/drive_sharing.py`,
  `bot/utils/config.py`, `tests/test_drive_requests.py`, `tests/test_google_oauth_web.py`
  and `tests/test_matching_tab_requests.py`.

## Naming — Needs a decision (N1)

Nothing was renamed. Counts are evidence, not a verdict.

- `_schedule_unassigned_refresh` (`bot/cogs/puzzles.py:3118`) now refreshes the Meta
  Matching tab, so its name is false. One definition and seven or eight call sites, all
  in that file; no tests, schema or API reach. It disappears entirely if S1 is done.
- Stale comments: "Unassigned Puzzles tab" seven times in `bot/web/actions.py` (`:613,
  919, 1009, 1051, 1100, 1815, 3319`); three more in `bot/cogs/puzzles.py` (`:3119, 4925,
  4989`); the `reconcile_table` docstring (`bot/cogs/puzzles_gsheet.py:1794-1800`);
  `get_unassigned` named at `bot/core/puzzle_service.py:3000`, `tests/conftest.py:100`
  and `tests/test_minimeta_parent_deletion.py:5` though the function is gone.
- Test files still named for the old tab: `test_unassigned_service.py`,
  `test_unassigned_evidence_lock.py`, `test_delete_puzzle_refreshes_unassigned.py`,
  `test_rename_puzzle_refreshes_unassigned.py`.
- "Unassigned Feeders" as the board bucket is current, not stale.
- One concept has three names: `no_meta` (64 identifier occurrences outside tests, two
  columns, the JSON payload field and the `!no_meta` alias), "feeds nothing" (commands,
  service, route, UI) and "excluded" (answer state). Renaming `no_meta` reaches the
  schema and the API payload.
- `round_not_found` is the error slug for tag groups (12 occurrences, four added this
  weekend); it is part of the contract with the dashboard.

## Dead code

- Used only by tests since this range: `matching.is_metameta`, `matching.hunt_totals`,
  `matching.format_need` (`bot/core/matching.py`), and `UNASSIGNED_TABLE_NAME`
  (`bot/core/sheet_tables.py:32`).
- No callers: `Puzzles.delete_puzzle_data` (`bot/cogs/puzzles.py:5944`). Its only
  reference, `tests/test_delete_safety.py:137-141`, asserts it is not awaited, which
  cannot fail.
- Unused columns: `answer_placements.confirmed` (a recorded decision to keep) and
  `hunts.unassigned_table_id`. `unassigned_sheet_page_id` is still needed for the
  cut-over.
- `_legacy_rows_from_solution` and `_WHOLE_ANSWER_HEX` (`bot/core/answers.py:66-90`) are
  reachable only for objects never loaded from the store.
- Frontend: `matchingFixture.ts` is a test fixture in `src/lib` (`fixturePuzzles` is
  unused); `boardLink` (`lib/deepLink.ts:16`) is test-only; `useConvertToGroup` and
  `useConvertToMetapuzzle` (`api.ts:860, 871`) have no callers.
- The unused `word_type` parameter of `_make_target_refusal`.

## Test gaps

Beyond the tests named under each finding:

- Nothing covers the three-tries-then-409 `group_busy` branch of `change_group_type`.
- `tests/test_multi_team_complete.py:99`
  (`test_repeat_complete_repairs_a_missing_finishers_overwrite`) has the same arrangement
  as the no-op test above it; the overwrite is never removed, so it proves nothing more.
- `tests/test_puzzle_lookup_web.py` `test_hunt_sheet_flag_hidden_hunt_is_404` patches
  `hunt_visible` wholesale, so it would not catch the route passing the wrong hunt.
- The overlay components (`OverlayEditor`, `OverlayModal`) still have no tests; the
  double-save guard, undo-mid-drag and bitmap-freeing fixes are verified by reading only.
- Duplicated but not yet diverged: the solve-mode guards (`bot/cogs/puzzles.py:5157-5176`
  and `bot/web/actions.py:560-575`).

## Documentation

- `docs/commands.md` matches all 108 registered commands and every alias; the user guide
  names no command that does not exist.
- `!convert_to_group`: see G5.
- The reconcile row says apply refreshes the tab "as `!rebuild_matching`", but the web
  path does not pass `rewrite_header_rows=True`, so it does not repair rows 1–2.
- `!refresh_pins` and `!tidy_category` are bang-only and not on AGENTS.md's list of
  deliberate exceptions. Either add them or give them dashboard equivalents.
- Five older hybrid commands lack the *(slash)* marker.

## Inspected and found sound

- **New web routes:** every one is behind `@login_required` and the global CSRF guard;
  the hunt is derived from the puzzle, group or media id and checked with `hunt_visible`;
  cross-hunt ids are refused; organiser-tier routes match their siblings.
- **By-sheet lookup:** visibility is applied server-side per candidate hunt; unknown and
  hidden return the same 404; nothing is exposed beyond what a visible member already
  gets.
- **Google OAuth:** random state and PKCE verifier in the signed session, popped once and
  compared in constant time; no open redirect; scope is `openid email`; no tokens stored;
  `email_verified` enforced; emails are not logged.
- **Drive sharing:** task references are held and exceptions logged; Drive first and
  ledger second on revoke; the startup reconcile cannot mass-revoke on an unchunked or
  unavailable guild; the per-poll memo is keyed by user and hunt, capped and invalidated.
- **Lock ordering:** no pair is taken in opposite orders. `run_group_locked` and its four
  callers are right.
- **Per-thread MySQL connections:** autocommit everywhere, no transactions or cached
  cursors, `lastrowid` read from the executing cursor.
- **Migrations 064–071:** contiguous, each new dataclass field has its column, no
  MariaDB-only or MySQL-only syntax, cascades consistent with sibling tables.
  `deploy.sh` runs the migration before the restart and aborts if it fails.
- **Answers seam:** transitions, `_heal_count`, `/` handling, the reopen path, and the
  hydrate race guard.
- **Extension 1.3.0 packaging:** permissions unchanged from 1.2.2; the signed xpi's hash
  matches the update manifest and its sources match the repo.
- **The 28 November fix batch:** all 16 commits hold, with the caveats listed under Low.

## Not inspected

- Most new test bodies (about 4,000 lines).
- `MarkupCanvas.tsx` and the markup helpers beyond server validation; the overlay panels
  and drawing code beyond the fix commits; `AnswerChip.tsx`, the `PuzzleEditCells.tsx`
  changes and most of `DragBoard.tsx`.
- The extension's content scripts and options page.
- `promote_tab_to_group` / `demote_tab_to_puzzle` in `bot/cogs/puzzles_gsheet.py`.
- Mini paths beyond the placement guards.
- Nothing was run in a browser or against live Discord, Sheets or Drive. No migration was
  rehearsed on MySQL 8.0.
- Whether `drive.permissions.create` on a file that already has a hand-made writer grant
  returns that grant's id (a later revoke would then remove it).

## Verification at the reviewed commit

| Check | Result |
|---|---|
| Backend pytest | 4,563 passed, 0 skipped, 40 seconds |
| Dashboard vitest | 664 passed; one esbuild duplicate-case warning (`api.ts:221`) |
| Extension vitest | 337 passed |
| ruff | clean |
| `basedpyright bot/` | 0 errors |
| Dashboard `tsc --noEmit` | clean |
| `migrate.py status` | 064–071 applied; 043 and 044 "applied, file missing" (known) |
| `git diff --check` | five new blank lines at end of file |
