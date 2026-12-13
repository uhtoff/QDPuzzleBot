# Re-review of the whole-branch fix wave (0a1086d7..dca8d9a7)

### Finding Verdicts

- **F1 (Critical), minis lost or handed to another puzzle on convert back / swap / demote: ADDRESSED.**
  The fix reads the minis before the link is broken, in both places that break it:
  `convert_to_puzzle` `bot/core/puzzle_service.py:3243` (before `TagGroupJsonDb.delete` at :3244) and
  `_demote_group_target` :2845 (before `target_puzzle_id = 0` at :2846). `_rehome_minis(hunt, parent, minis=None)`
  :4758 uses the list it is given. The demote rehomes whether or not `deleting` (:2851), and only the
  sheet steps stay under `if not deleting` (:2873-2877). The other writes that break a link
  (`_teardown_group_target` :2732/:2752, `delete_round` :3527/:3673, `delete_hunt` :6822, `create_round`
  rollback :5445) read before they break it or do not need the minis. `get_by_attr` excludes Minimeta groups
  (`mysqldb.py:711`), so `_subpuzzle_group_for` can never return a hidden group as "visible".
  The four traces (G = visible group, P = old target with minis C1, C2, Z = new target, H = new hidden group):
  1. *Convert back.* Before: G targets P; tags (G,P,target), (G,C1,sub), (G,C2,sub). `minis=[C1,C2]`;
     delete G (its tags rows go); `_subpuzzle_group_for(P)`: no visible group, no hidden one, so it creates H
     with (H,P,target); C1 and C2 have no old row and get (H,Cn,sub). After: C1, C2 in H, `mini_of = P`; H has
     minis and a live target; G is gone. `_refresh_parent_rollup_safe(P)` then renders H. The commit of P does
     not touch the hidden rows (the tag diff reads `_VISIBLE_TAG` only, `mysqldb.py:1389`).
  2. *Swap, keep.* `check_group_target` refuses a Z that has minis (`is_minimeta`, :2397), so Z has none.
     Demote: `minis=[C1,C2]` (still through G→P); G target 0 committed; `_subpuzzle_group_for(P)`: G no
     longer targets P (committed 0), so it does not hand them back to G; H is made; each mini: delete (G,Cn,sub),
     insert (H,Cn,sub). P gets its member edge into G, its target edge goes. Then `_attach_target` sets G→Z and
     renders G: `get_subpuzzle_members(G)` is empty, so no mini rows on Z's table. After: C1, C2 in H,
     `mini_of = P`; `get_children(Z) == []`; no `subpuzzle` row into G; H has minis and a live target.
  3. *Swap, delete.* The same demote, with `deleting=True`: H is made and the minis moved (no tab demote, no
     parent refresh, so nothing renders against P). Step 8 `delete_puzzle(old)`: `old.is_target` was cleared
     (edge None branch); `get_children(P)` finds C1, C2 through H; each `delete_puzzle(mini)` deletes its row
     (tags cascade); after the last one `_drop_empty_minimeta_group(P)` deletes H; the parent's own drop is then
     a no-op; P's `target_groups` is only G, which exists and targets Z, so `refresh_targets` renders a live
     group. After: P, C1, C2, H gone; no `subpuzzle` row into G; nothing left.
  4. *Demote to a targetless Group* (`convert_to_type(..., "Group")`, not bot-made). Same as 2 with edge
     `none` and no attach. After: G is a Group with target 0 and P as a `none` member; C1, C2 in H,
     `mini_of = P`; `_refresh_parent_rollup_safe` renders H after the tab demote.
  *A member with minis made the target:* not reachable through `make_group_target` (refused). The one path,
  `_promote_group_to_target` on a bare group (:2357-2361), sets the target first, then reads, then moves the
  minis from Z's H into G and drops H; the old target's minis cannot be there, as a bare group has no target.
  *Half-way failure:* if a tag write in `_rehome_minis` raises, H may exist with some or no minis. Convert
  back: the untagged minis are listed by 078's CHECK (column set, no tag), an empty H by 078's GROUP CHECK. On a
  swap the exception is caught by `make_group_target` as a deferred `step_error` (:2476) and the swap goes on,
  so minis not yet moved become Z's minis: 078's CHECK lists them (column P ≠ the group's target Z); 079's CHECK
  does not. See Out-of-Scope.
  *Live tests* (`tests/test_minis_follow_parent_live_db.py`): they use the real service entry points and the
  real store with no DAO patched (only the notifier, guild None, no Sheets cog). Every assertion targets the F1
  state: the tags rows, `mini_of` reloaded, `get_children(P)` and `(Z)`, and nothing `subpuzzle` into G. The
  fix report shows RED on 0a1086d7 for all four, each for the stated reason (case 1/4 no hidden group,
  case 2 `mini_of` is Z, case 3 C1 survives), then GREEN. The tests are scoped to their own rows (fresh ids,
  unique channel ids) and cleaned up in `finally`, including H (by `target_puzzle_id IN ids`). I re-ran the
  file: 4 passed.
  *Mocked tests:* `_children_as_the_store` (tests/test_subpuzzle_promotion.py:1159 in the diff) returns [] once
  the group is deleted or its target is no longer 3, until the minis are tagged into 71. No assertion is
  weakened. The `deleting=True` half now asserts the same exact call lists as `deleting=False` (a contract
  change by ruling, not a loosening). The `deleting` branch of the table-after-demote test still asserts
  `order == []`.
  *The 079 CHECK part* `'subpuzzle tag without target'` (079:43-44) covers NULL, 0 and a missing puzzle, with a
  test of all three plus a clean case. Its copy in docs/PLANS.md is byte-identical: I checked it by script.
  *Caller table:* I spot-checked `_promote_group_to_target` (it reads after making the link, which is correct)
  and `_teardown_group_target`'s bot-made branch (it reads and deletes the minis before `PuzzleJsonDb.delete`
  and before `target_puzzle_id = 0`). Both are as the report says.
- **F2 (Important), hidden group solve_time: ADDRESSED.** `_enter_solved` :2980 copies `puzzle.solve_time`.
  Both callers set it first (:3161, :3733). The restamp branch :3767-3776 copies it after the puzzle's commit.
  Visible-group stamping (:2972) is unchanged. Both columns are `datetime` (000_base_schema), so the same
  Python value is stored identically. The tests go through `solve`, `add_solution` and `change_solution`, with
  exact equality. The pre-existing test was strengthened, not weakened.
- **F3 (Important), hunt-wide `!rebuild`: ADDRESSED.** `refresh_parent_rollups` :1336 isolates each failure
  per parent and returns the failures. `reconcile` uses it (:1081) with the same report lines. The cog
  (`puzzles.py` rebuild) calls it only when `target is None`. The "No meta sheets" reply is now given only
  when there are no rounds and no parents. The tests cover: the parent refreshed and promoted/plain skipped, a
  failure reported with the groups still run, parents only, and the targeted branch untouched. The docstring,
  docs/commands.md and check 7 are updated. Check 7 is now true for 5532 whether it is promoted or not
  (`is_minimeta` is "has minis", so the count is not padded).
- **F4 (Minor), statement 1 target 0: ADDRESSED.** The clause `h.target_puzzle_id > 0` is in the `h` join and
  the header says why. The test was RED on the old SQL and touched only its own row.
- **F5 (record): ADDRESSED.** Both back-out costs are under "Known and not fixed" in the ruled words.
- **F6 (Minor): ADDRESSED.** The PLANS entry says "20 commits" (`git rev-list --count 66a08f41..HEAD` = 20). The
  fix paragraph is added and the line references were refreshed.
- **Hand-test script fixes: ADDRESSED.** Check 11 now solves Plain Mini, with the badge on Plain. Check 15 says
  "(one mini, now solved)". The setup finds Mini One's and Mini Two's ids; placing that after both `!add_mini`
  commands is correct, since Mini Two does not exist before the second. Check 8 now says what F1 would have
  broken, after both the convert back and the swap: `!list_minis` in Parent's channel, the minis under Parent on
  the board and not under Lone, Lone's table with no mini rows, and the three checks of check 2.

### New Breakage in the Fix Diff
None.

### Out-of-Scope Observations
- **Fixer concern 1, 079 statement 2 on a hidden group with target 0 or a missing target.** On real data the
  risk is low. No current path makes such a hidden group: demotes only touch visible groups (`get_by_attr`
  excludes Minimeta), `delete_puzzle` drops the hidden group after its minis and is not isolated (a failed
  mini delete aborts the parent's delete), and `delete_hunt` drops hidden groups by parent. It would take a
  hand edit. But if it did happen, re-running 079 (the script's documented response to any 079 CHECK row) would
  turn a reported state into an unreported one. Statement 2 deletes the group and the minis' `subpuzzle` tags.
  The column has already been set NULL by the foreign key, so 078's CHECK passes (`parent NULL, 0 tags`) and the
  new part has nothing left to list. The mini ends as a loose top-level puzzle holding a dead thread id.
  Smallest change, doc only: in check 2's re-run paragraph (and the 079 header), say that a
  `'subpuzzle tag without target'` row is not repaired by a re-run, so stop and report it before re-running.
  Non-blocking.
- **A half-way failure in a swap's rehome** is caught by `make_group_target` (:2476, deferred `step_error`) and
  the swap carries on, so minis not yet moved become the new target's. This needs a database error between
  two tag writes. 078's CHECK reports it; 079's does not; re-running 078 does not repair it. It predates the
  wave (it is the deferred-error design) and is non-blocking. If it is ever wanted: re-raise a non-Sheets
  exception from the demote's DB part before the attach.
- `tests/test_subpuzzle_hidden_live_db.py` (from stage 1, 61721ca7) is missing from the AGENTS.md live-DB
  list. It is a one-line doc tidy. The three other files this branch adds that are not listed are mocked, not
  live.
- Commit trailers: all five commits in this wave name Claude Opus 5.5, so they are consistent within the wave.
  Any mismatch with earlier branch commits is a ledger matter, not code.

### Verdict
**Fix wave:** All findings addressed, no new Critical/Important breakage.
