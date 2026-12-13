# A hand-set Expect follows every change to a mini's count: report

Branch `subpuzzle-stage-2b`. Commits:
- `09f22644` fix(matching): a hand-set Expect follows every change to a mini's count
- `3597f3ab` docs(plans): a hand-set Expect follows every mini count change; hand-test 8a

## Commit point of each of the eight service methods

Line numbers are after the change, in `bot/core/puzzle_service.py`.

| Method | record call | Where the mini's new count is committed |
|---|---|---|
| `solve` | `record_solve` (3193) | its own `PuzzleJsonDb.commit(puzzle)` at 3197, then again in `_enter_solved` at 3033 (after the sheet move) |
| `unsolve` | `record_unsolve` (3230) | only inside `_leave_solved`, at 3110, after the sheet restore. Before it, `gsheet_cog.mini_insert_index` (files hunts) runs outside any try, so a failure there leaves nothing committed |
| `add_partial` | `record_partial` | `_finish_answer_write`: 3818 when it solves (then `_enter_solved` 3033), 3110 via `_leave_solved` when it reopens, else 3853 |
| `change_solution` | `record_change` | same three branches of `_finish_answer_write` |
| `add_solution` | `record_add` | same |
| `set_expected_answers` | `record_set_expected` | same |
| `remove_answer` | `record_remove` | same (usually the `_leave_solved` branch: a remove reopens a solved puzzle) |
| `edit_answer` | `record_edit` | same (the 3853 branch) |

So there are five distinct commit sites (3033, 3110, 3197, 3818, 3853), some reached twice in one
write, two of them inside helpers also used for the state transitions.

## The seam, and why it holds by construction

`PuzzleService._mini_count_follows(puzzle)` (`contextlib.contextmanager`, 3955), wrapping each
method from its `record_*` call through its last commit (`with self._mini_count_follows(puzzle):`
in all eight methods). For a mini (`puzzle.mini_group_id` set) it reads the COMMITTED count from
the store before the block and again on leaving it (a `finally`), and calls
`_shift_hand_set_expected(group, (after or 1) - (before or 1))` once. For a non-mini it does no
reads and nothing else. New narrow store read: `MySQLPuzzleJsonDb.stored_expected_answers(id)`
(`bot/store/mysqldb.py`, beside `is_solved`).

Why a context manager reading the store, not a helper called after a commit: with five commit
sites, two inside shared helpers and some hit twice per write, a "call me after the commit" helper
holds only as long as every site remembers to call it, and would have to de-duplicate. Comparing
the stored count before and after the block makes the claims true whatever the method does inside:
- *after the commit*: the shift is computed from what is in the database when the block is left;
- *exactly once*: the `finally` runs once per write, whatever number of commits happened;
- *even on SheetRefreshError*: the `finally` runs as the error propagates, and the error is not
  caught (it still surfaces; `pushes_board` still pushes);
- *not when nothing was committed*: a refusal (ValueError, LookupError, AnswerCountShort) or any
  failure before the commit leaves the stored count as it was, so the delta is 0, even though
  `record_*` has already changed the in-memory object (test
  `test_an_unsolve_failing_before_its_commit_leaves_the_value_alone` pins exactly this);
- *no-op when unchanged / not a mini*: delta 0, or no reads at all.

`before` is read from the store, not from the object as the brief suggested (`expected_answers or 1`
before the record call). Reason: if the object were stale and the write failed before its commit,
an object-based `before` against a store-based `after` would shift by the staleness. Both from the
store keeps "not committed means no move" true. Cost: two one-column SELECTs per answer write on a
mini; none on any other puzzle.

The shift lands before the decorators' Meta Matching refresh and board push (both wrap the method
from outside), so neither shows a stale Expect. The sheet roll-ups do not show Expect.

`set_expected_answers` lost its try/except and `_shift_for_new_count` is deleted; it uses the same
`with` block. The deferred minor in PLANS "A non-`SheetRefreshError` raised after the count commit
still skips the hand-set Expect shift" is no longer true (the `finally` shifts on any exception
once the count is stored) and was removed in the docs commit.

## Other writers of a mini's expected_answers (grep `expected_answers` in `bot/`)

- `bot/core/answers.py`: the eight assignments, plus `_heal_count` (via `ensure_loaded`, called only
  from the `record_*` functions). All now behind the seam; a heal is caught too (test
  `test_a_remove_that_heals_a_stored_count_moves_the_value_by_the_heal`).
- `create_mini` (inserts with the default 1) and `delete_puzzle`/`delete_mini`, `delete_minis`, the
  minis moving between groups (`_retag_minis`-style loop ~4899), `convert_to_puzzle`: membership
  changes, already shifting by the mini's count with their own `_shift_hand_set_expected` calls. Not
  count changes; unchanged.
- `update_puzzle_field` allows only status/priority/puzzle_type; the cog's field-edit refuses
  `expected_answers` ("Use `!answers N`"); `bot/web/actions.py` 641 and `bot/cogs/puzzles.py` 5286
  only read it for messages; `bot/web/data.py` 499/535 build payloads. No web route, cog, reconcile
  or rename writes it directly. Migrations 065/066 wrote it in SQL long ago (out of scope).
- Nothing outside the eight call sites needed fixing.

## Tests (all in `tests/test_expected_feeding_answers_service.py`, real store)

G hand-set to 8 over minis 1+1+1+1+2 = 6.
1. `test_unsolving_the_mini_expecting_two_takes_one_off_the_hand_set_value` (partial ONE, solve TWO, unsolve: count 1, stored 7)
2. `test_a_solve_cut_short_lowers_the_hand_set_value_by_the_answers_given_up` (`solve(allow_short=True)`, the cog's "Solve" after AnswerCountShort: count 1, stored 7)
3. `test_a_partial_past_an_undeclared_count_raises_the_hand_set_value` (record_partial 268: count 2, stored 9); `test_an_answer_added_to_a_solved_mini_raises_the_hand_set_value` (record_add on solved: 9)
4. `test_removing_and_editing_an_answer_keep_the_count_and_the_value` (8 after both); `test_a_remove_that_heals_a_stored_count_moves_the_value_by_the_heal` (old data solved with fewer answers than its count: the remove's heal lowers 2 to 1, 7 -> 6)
5. `test_changing_a_solved_single_answer_minis_answer_keeps_the_value`
6. `test_with_nothing_stored_a_count_change_stores_nothing[...]` and `test_a_hidden_group_stores_nothing_when_a_count_changes[...]`, each over unsolve-after-two, solve-short, partial-raise, add-raise (hidden read by raw SQL: the store's group reads leave hidden groups out)
7. `test_an_unsolve_that_commits_then_raises_sheet_refresh_error_still_moves_the_value` (real `_leave_solved`, then failed groups returned: error surfaces, stored 7); `test_an_unsolve_failing_before_its_commit_leaves_the_value_alone` (`_leave_solved` raises before its commit; the object already says 1; stored count 2, value 8). The two existing set_expected_answers tests pass unchanged.
8. `test_solving_and_unsolving_a_plain_feeder_never_moves_the_value` (Z: solve, add (count 2), unsolve: 8)

No pre-existing test changed.

### RED (before the seam)

```
FAILED ...::test_unsolving_the_mini_expecting_two_takes_one_off_the_hand_set_value        assert 8 == 7
FAILED ...::test_a_solve_cut_short_lowers_the_hand_set_value_by_the_answers_given_up       assert 8 == 7
FAILED ...::test_a_partial_past_an_undeclared_count_raises_the_hand_set_value              assert 8 == 9
FAILED ...::test_an_answer_added_to_a_solved_mini_raises_the_hand_set_value                assert 8 == 9
FAILED ...::test_a_remove_that_heals_a_stored_count_moves_the_value_by_the_heal            assert 8 == 7
FAILED ...::test_an_unsolve_that_commits_then_raises_sheet_refresh_error_still_moves_the_value  assert 8 == 7
6 failed, 23 passed in 1.83s
```
The "no move" tests (4, 5, 6, 7b, 8) pass before and after by design; 7b's power is shown by mutation 2.

### Mutations (restored by editing the line back; nothing committed)

1. Unsolve's `with self._mini_count_follows(puzzle):` -> `with contextlib.nullcontext():`:
   `test_unsolving_the_mini_expecting_two...` and `test_an_unsolve_that_commits_then_raises...`
   red, `assert 8 == 7`. 2 failed, 27 passed.
2. The seam's `after` read from the object (`puzzle.expected_answers`) instead of the store:
   `test_an_unsolve_failing_before_its_commit_leaves_the_value_alone` red, `assert 7 == 8`.
   1 failed, 28 passed.

After restoring: 29 passed.

## Hand-test script walk (PLANS "Stage 2b: to check on test", checks 7 and 8)

Counts: M1..M5, Feeder Y (FY). "Expect" = G's.
- Start of 7: Expect unset. M2 expects 1 (check 5's unsolve); `!answers 2` -> M2 expects 2; unset, so no shift. Minis 1+2+1+1+1 = 6 -> Expect **6**. 
- `!feeds G` for FY -> worked out 6 + 1 = **7**.
- Type 8 -> stored **8**; type 5 refused (floor 6).
- Solve FY: not a mini -> stored **8**; badge 4/6.
- `!add_mini M6` -> +1 -> **9**; badge 4/7.
- Clear -> worked out minis 7 + FY 1 = **8**.
- `!delete_mini 6` (nothing stored) -> **7**.
- Check 8: unset (7). `!unsolve_mini 1`: M1's count 1 -> 1, Expect **7**, Need 0.
No Expect is read in 7 or 8 while a value is hand-set after a mini's count changed (the only
hand-set stretch, 8 -> 9, sees a solve of FY, not a mini, and a mini added, already handled), so
both checks' numbers stand; nothing corrected.

New check 8a (from check 8's state: minis give 6): type 8; M2 `!ps ONE`, `!ps TWO` -> solved, count
stays 2, Expect **8**; `!unsolve_mini 2` -> count 1, minis 5, Expect **7**; `!answers 2` in M2's
thread -> count 2, Expect **8**; clear before check 9 -> worked out 6 + FY 1 = **7**. Check 9 states
no Expect, so it is unaffected. Not run on test (the script as a whole has not been run).

## Gates

- Focused: `tests/test_expected_feeding_answers_service.py tests/test_matching*.py tests/test_minimeta_*.py tests/test_answers*.py tests/test_mini_of_service.py tests/test_solve*.py tests/test_unsolve*.py` -> `464 passed in 5.53s`
- `ruff check bot tests` -> `All checks passed!`
- `basedpyright bot/` -> `0 errors, 0 warnings, 0 notes`
- Full suite `timeout 900 ... pytest tests/ -q` -> `5679 passed, 2 warnings in 52.89s` (0 skipped; was 5661)
- Not run: frontend `npm test` / `npm run build` (backend-only change); `ops/subpuzzle/check-2a.sh` (no schema change).

## Concerns

- Two concurrent writes on the SAME mini overlapping in time would each see the other's committed
  change between their two reads and shift by it too (double count). Answer writes on one puzzle
  are normally serialised at the edges; not verified here.
- If the store read in the `finally` itself fails while a SheetRefreshError is propagating, the
  store error replaces it. A store that cannot read has failed the write anyway.
- `delete_puzzle` (3491) still shifts by the object's `expected_answers`, not the stored one;
  harmless unless the object is stale.

---

# Follow-up: three review items (after bf4e6c54, e33ef461 by another agent)

Commits: `6bdfef02` fix: the Expect seam never hides the write's own error; !delete_minis handles a
puzzle deleted mid-prompt. `9b644a81` docs(plans): two lock notes for minis left for later.

1. **The seam's `finally` never replaces the write's own outcome.** The closing
   `stored_expected_answers` read and the shift sit in `try/except Exception:
   logger.exception("hand-set Expect not shifted for mini %s", ...)`. Test
   `test_a_failing_read_in_the_seam_never_hides_the_writes_own_error`: unsolve commits, then
   `_leave_solved` reports a failed group, and the seam's second read raises RuntimeError ->
   SheetRefreshError surfaces, the message is logged, the count committed (1). Mutation (except
   narrowed to ZeroDivisionError): red, `RuntimeError: store gone`.
2. **No group read when nothing changed.** The delta is computed first; `TagGroupJsonDb.get_by_attr`
   runs only when it is non-zero. Docstring adds: seams must not nest on the same mini (both would
   read the store and the value would move twice). Test
   `test_a_write_leaving_the_count_unchanged_never_reads_the_group` (`set_expected_answers` to the
   same 1, `bot.core.puzzle_service.TagGroupJsonDb` wrapped: no `get_by_attr(id=G)`). Mutation
   (`if delta:` -> `if True:`): red.
3. **`!delete_minis`** uses `async with self._relock_puzzle(ctx, puzzle_id) as fresh:` with the same
   reply as `!delete_puzzle` for a vanished puzzle (":x: This puzzle no longer exists — nothing was
   deleted."); the prompt stays outside the lock, delete + replies + pin refresh under it. The
   pre-existing tests needed setup only: `_delete_minis_setup` patches `bot.cogs.puzzles.PuzzleJsonDb`
   (get_by_attr -> the setup's puzzle), stopped by a module autouse `_stop_patches`; no assertion
   changed (the ten tests using the helper are listed in the commit message). Without the patch four
   failed (real DB read of id 1 -> None -> the vanished reply); none hung. New test
   `test_a_puzzle_deleted_while_the_prompt_is_open_deletes_nothing`: reply as above, service not
   called, pin not refreshed, lock free. Run against the previous cog code (dead branch): red.

Docs: the two "Left for later" bullets (the `!solve_mini`/`!unsolve_mini` parent-lock overlap; the
`!delete_mini` vs `!delete_minis` prompt-lock difference), verbatim as given.

Gates: `tests/test_expected_feeding_answers_service.py tests/test_minimeta_commands.py` 90 passed;
ruff All checks passed!; basedpyright 0 errors, 0 warnings, 0 notes; full suite 5686 passed,
0 skipped.

Concerns: `patch.stopall()` in the module fixture also stops any other `.start()`ed patch in
`test_minimeta_commands.py` (none exist today). The parent-lock overlap noted in docs is unfixed.
