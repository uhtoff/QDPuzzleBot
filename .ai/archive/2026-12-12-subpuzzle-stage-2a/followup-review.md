# Follow-up review: the owner's rulings of 2026-12-12 (3fb42895..78a53c58)

Verdicts:
- A1 ✅ `bot/web/api.py:1191` now reads `select_rollup_members` (`bot/core/puzzle_service.py:1353`). The payload shape is unchanged, and the order is minis first, then the rest, as the sheet uses. No caller of the old public `select_group_members` is left in bot/, tests/, docs/ or frontend/src (the only hit is PLANS.md:1095, which describes the rename). Explicit and subtree modes go through the same function as the sheet render, so the box and the table agree. One exception, for legacy data only: see Minor 1.
- A2 ✅ `bot/core/contribution.py:129`. `collect_subtree_puzzles` already skips `mini_of` at the source (puzzle_service.py around line 2917), so the new rule hides nothing a walk could reach. The only way left to reach it is a legacy mini holding a visible tag. Pre-flight (a) in check 1 catches that case before a push (see Important 1).
- B1 ✅ `puzzle_service.py:5776` and `:5789`. The parent takes the tag under the parent's lock. A parent that is gone gives no tag, and a mini's clue on its own parent gives none either. An ordinary source behaves as before.
- B2 ✅ `puzzle_service.py:5848`. The count covers only evidence assigned to this target. The item being unassigned is already set to its new target or deleted before the task is created (`bot/web/actions.py:3786` and `:3848`), so it is not counted. B4 clues (target = parent) fall outside the count for any other target. An ordinary puzzle that later gains minis picks them up through `get_children` with no special case.
- B3 ✅ `puzzle_service.py:1422-1446`. One lookup per distinct source, and none for a non-mini member. Non-mini evidence passes through unchanged. The stored evidence row is not touched. One weakness: see Important 1.
- B4 ✅ link, unlink, and render (`:1431`).
- B5 ✅ no migration is touched. But "left alone" in the database is not "left alone" on screen: see Important 1.
- Records ✅ `docs/PLANS.md:1034` (both rulings quoted, with examples), differences 4 and 6, the "Known and not fixed" entry, and hand-test checks 6 and 13. Also `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md:361`.

### Strengths
- The change is small and well placed. One helper (`_effective_evidence_source_id`) is shared by link and unlink, and both use the same early-return rule, so the two stay symmetric.
- The lock choice is better than before. A parent's own clue and its minis' clues now take the same lock. Under the old per-source key, a link and an unlink touching the same parent tag could interleave.
- Lock order is unchanged in kind: puzzle_lock, then `tag_with_edge`, then `refresh_targets` -> `rollup_lock`. `tag_with_edge` takes no puzzle lock. Both callers are still bare `create_task`s from lock-free web handlers, so this adds no deadlock.
- The replaced tests assert the new contract exactly:
  - the panel is an exact body equality with three ordered entries;
  - A2 asserts `[]` with no edge and with stray feeds/none/informs edges plus evidence;
  - the render test asserts the full row `informs:5:7`.
- Every new B1, B2 and B4 test fails if its own guard is removed, by inspection. Example: without the B4 early return, unlink on target = Parent finds no remaining evidence and untags, so the test goes red. The mutations named in the report match real assertions.
- Hand-test check 13 is true to the code. The `tags` query columns match check 1. Parent's feeds membership of G2 from check 8 is untouched, because adding `informs` drops only `none` and `target`. The "State now" line is correct for checks 14 and 15.
- The implementer raised the legacy concern and the `!clue` auto-assign gap without being asked, and recorded both.

### Issues

#### Critical (Must Fix)
None.

#### Important (Should Fix)
1. **`bot/core/puzzle_service.py:1422-1446`: a legacy mini's clues drop off the target's table.** The implementer's concern is confirmed.
   - Live code (`main`) gives a mini its own `informs` tag whenever its evidence is assigned (no mini check in `link_informs_for_evidence` there). So this data is realistic on live.
   - The render now remaps that evidence to the parent, because `known` excludes minis.
   - `contribution_rows` hangs it only under a member whose edges include `informs`. The parent has no such tag, and the mini's own row is now skipped (A2). So the clue vanishes from the target's table. Before, it showed under the mini's row.
   - Pre-flight (a) of check 1 would list these minis and says "stop and report", so a careful push is gated. But the expected-result text at check 1 does not say what goes wrong: clues disappear from tables. Only "Known and not fixed" says so.
   - Unlink then also fails to clean up. The effective source is the parent, so the mini's legacy `informs` tag is never removed and stays in the group for good. It is hidden on the table but listed in the answers box (Minor 1).
   - **Smallest fix (render only, no migration):** map a mini's evidence to the parent only when the parent is in `members` with an `informs` edge on `tag_group.id`. Otherwise render the clue as the free row named after the mini (the B4 form: put `sid` in `mini_names`). The clue then stays visible in every case: legacy data, a parent whose tag was removed by hand, or the short window before the link task's own refresh lands.
   - The key changes from `informs:free:<eid>` to `informs:<pid>:<eid>` once the parent is tagged. That costs any note typed beside the row in that window, which is negligible.
   - Alternatively, spell out the consequence at check 1 (a) so the owner rules with it in view.

#### Minor (Nice to Have)
1. **`bot/core/puzzle_service.py:1360` (`select_rollup_members`): the answers box and the table can disagree for legacy data.** In "round" mode `_select_group_members` includes any visible-tagged puzzle, and that includes a legacy mini with `informs` or `feeds` into another group. So the A1 box lists the mini while the sheet table hides it (A2). That goes against ruling A ("never assigned elsewhere") and against the docstring's "no minis".
   - Smallest fix: filter `not p.mini_of` from `rest`. The minis of this group are already added from `get_subpuzzle_members`.
   - Reached only through pre-flight (a) data.
2. **`bot/core/puzzle_service.py:1433` (B3): a mini whose parent row cannot be loaded loses its clues.** `as_parent` maps the mini to `src.mini_of` without checking that the parent exists, so a clue from such a mini is lost. Before, it showed as a free row.
   - Probably unreachable: deleting a parent removes its minis.
   - The fix for Important 1 covers this case as well.
3. **`tests/test_hidden_group_upkeep.py`: no test pins the parent's lock.** No test checks that a mini's evidence is handled under `puzzle_lock(<parent id>)`. A mutation back to `puzzle_lock(source_puzzle_id)` stays green.
   - Cheap pin: patch `bot.core.puzzle_service.puzzle_lock` with a recording async context manager and assert it was called with `P_ID` in `test_link_from_a_mini_tags_its_parent_not_the_mini`.
4. **No test pins the "one lookup per distinct source" bound in B3.** Polish only.
5. **`_effective_evidence_source_id` is called before the lock and again inside it.** It reads the source puzzle outside the lock, then the parent again inside. That is fine, as the docstring argues: a mini's parent does not change. Noted only so the one-extra-read-per-link cost is known.

### Assessment
**Quality:** Needs fixes
**Reasoning:** Both rulings are implemented as agreed. Link and unlink are symmetric and safe to lock, the tests are exact, and the records are accurate. Rendering a mini's clue under its parent has no fallback, though. On data live already holds (minis with their own `informs` tag), a clue that solvers see today would disappear from the target's table. A small render-side fallback, plus filtering minis out of the box's non-mini half, closes that without migrating anything.
