# Make an existing member a group's target — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an organiser make an existing member of a group its target (promote on a bare Group,
or swap out an existing target), from Discord and the dashboard. Do it without creating a new
meta, deleting a real puzzle, or losing the group's general chat.

**Architecture:** Four small private helpers are extracted from the existing convert code first
(Tasks 1–2). An optional lock-loop helper comes next (Task 3). The rest builds on those. A
targeted group may now keep a live general chat (Task 4). `!convert_to_group` demotes rather than
deletes a target that is not the chat (Task 5). One service seam, `make_group_target`, covers
promote and swap (Task 6), with a bang command (Task 7) and a web route plus card-menu item
(Task 8) on top.

**Tech Stack:** Python 3.12, discord.py, Quart, pytest + unittest.mock; React + Mantine +
TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-11-28-make-member-the-target-design.md` (read it first; it
is authoritative).

## Global Constraints

- Branch: work on `staging` (this repo's default; there is no `main`-first flow). Do not push:
  a push is a deploy to test.
- Tests: `timeout 300 pipenv run python -m pytest tests/<file> -q > /tmp/t.log 2>&1`. Full suite
  at the end: `timeout 900 pipenv run python -m pytest tests/ -q -n auto > /tmp/t.log 2>&1`.
- Lint: `pipenv run ruff check bot tests`. Types: `pipenv run basedpyright bot/` (CI gates on it).
- Frontend: `cd frontend && npx tsc --noEmit && npx vitest run`.
- Patch where names are looked up: `bot.core.puzzle_service.PuzzleJsonDb`,
  `bot.core.puzzle_service.TagGroupJsonDb`, `bot.core.puzzle_service.category_layout`.
- Helpers are moved unchanged wherever possible. A test may change only with a stated reason.
- `TYPE_DEFAULTS` (`bot/core/puzzle_service.py:199`): Metapuzzle feeds/round, Capstone
  informs/round, Runaround feeds/subtree, Group none/round.
- User copy says "tag", never "edge" (dashboard and bang replies).
- No migration.

## Review Focus

1. **A `!r` round whose meta has the same name as the round, then a swap.** The by-name chat
   lookup must never return the target's own channel. Pinned by
   `test_group_chat_channel_never_returns_target_channel` (Task 4).
2. **Double-submit of the same swap.** The second request, re-read under the locks, must report
   "already the target", not demote the new target. Pinned by
   `test_make_target_already_target_is_noop` (Task 6) and the web
   `test_make_target_route_rereads_under_lock` (Task 8).
3. **`!convert_to_group` straight after a promote.** It must demote the adopted puzzle, keep its
   sheet, and not rename its channel onto the chat. Pinned by
   `test_teardown_with_kept_chat_demotes_not_deletes` (Task 5).
4. **Sheets failure mid-swap.** The DB swap must be committed, reported as saved with a stale-sheet
   warning. Pinned by `test_make_target_sheet_failure_leaves_swap_saved` (Task 6).
5. **The chosen puzzle also feeds another group.** Its host group's target must gain the metameta
   glyph, and its feeds edge to that other group must be kept. Pinned by
   `test_make_target_keeps_other_group_edges_and_reglyphs_hosts` (Task 6).

---

### Task 1: Extract demote/promote-tab helpers (behaviour-neutral)

**Files:**
- Modify: `bot/core/puzzle_service.py`: `convert_to_type` (~1513–1536), `convert_to_puzzle`
  (~2088–2110), `remove_minimeta` (~2790–2800)
- Test: `tests/test_target_helpers.py` (new)

**Interfaces:**
- Produces, on `PuzzleService`:
  - `async def _demote_tab_if_promoted(self, hunt, puzzle) -> None`: the
    `_gsheet_cog` / `google_page_id` / `_has_contribution_table` → `demote_tab_to_puzzle(**header
    links)` block. It raises whatever `demote_tab_to_puzzle` raises.
  - `async def _clear_target_status(self, guild, hunt, puzzle, host_group_ids) -> None`: sets
    `is_target=False`, commits, then `_refresh_channel_glyph`, `notifier.refresh_info`,
    `_refresh_host_target_glyphs(guild, hunt, host_group_ids)`. The caller filters
    `host_group_ids`.
  - `async def _make_target_in_place(self, hunt, puzzle, tag_group) -> None`: sets
    `is_target=True`, commits, adds the `target` self-edge (DB and in memory), then
    `promote_tab_to_group(**header links)` when there is a gsheet cog. It does NOT touch
    `tag_group.target_puzzle_id`, the glyph or the pin.

- [ ] **Step 1:** Write `tests/test_target_helpers.py` with three tests, one per helper, using
  the `_make_cog_convert` pattern from `tests/test_convert_service.py`.
  - `test_demote_tab_skips_without_own_table`: `_has_contribution_table` False →
    `demote_tab_to_puzzle` not awaited.
  - `test_clear_target_status_commits_then_refreshes`: `is_target` False; `PuzzleJsonDb.commit`
    called before `notifier.refresh_info` (record call order with a shared `MagicMock` parent).
  - `test_make_target_in_place_adds_target_edge_and_promotes_tab`:
    `tag_puzzle_with_edge(puzzle.id, group.id, "target")` called; `promote_tab_to_group` awaited
    once.
- [ ] **Step 2:** Run it. Expected: FAIL (AttributeError, no such method).
- [ ] **Step 3:** Move the three blocks into the helpers and call them from the original sites,
  keeping each caller's ordering exactly: `remove_minimeta` still demotes BEFORE its commit, and
  `convert_to_puzzle` keeps its DB-first order.
- [ ] **Step 4:** Run `tests/test_target_helpers.py`, `tests/test_convert_service.py`, and
  `tests/test_minimeta*.py`. Expected: all pass, with no existing test edited.
- [ ] **Step 5:** Commit: `refactor(convert): extract target demote/promote helpers`.

### Task 2: Extract `_attach_target` with the safer ordering

**Files:**
- Modify: `bot/core/puzzle_service.py`: `_promote_group_to_target` (~1689–1697)
- Test: `tests/test_target_helpers.py`

**Interfaces:**
- Produces: `async def _attach_target(self, hunt, tag_group, puzzle, new_type) -> str`. Sets
  `tag_group.target_puzzle_id = puzzle.id` and commits. Then
  `summary = await self.bulk_re_edge(tag_group, TYPE_DEFAULTS[new_type]["default_edge"], hunt,
  refresh=False)` (skipped for Runaround, as in `convert_to_type`: summary
  `"no edge change (runaround)"`). Then `await self.set_source_mode(hunt, tag_group,
  TYPE_DEFAULTS[new_type]["default_source_mode"])` LAST. Returns the summary.

- [ ] **Step 1:** Add the test `test_attach_target_re_edges_before_render`. `set_source_mode`
  raises `SheetRefreshError`; assert `bulk_re_edge` was awaited with `refresh=False` and
  `group.target_puzzle_id == puzzle.id` before the raise propagates.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement it; `_promote_group_to_target` calls it. This is the stated ordering
  change from the spec. Note in the commit message that today's order ran `set_source_mode`
  first.
- [ ] **Step 4:** Run `tests/test_target_helpers.py tests/test_convert_service.py
  tests/test_change_group_type_web.py tests/test_convert_group_from_chat.py`. Expected: pass.
  If an existing test asserted the old call order, change it and state the reason in the
  commit.
- [ ] **Step 5:** Commit: `refactor(convert): _attach_target re-edges before the render`.

### Task 3: Extract the group lock loop — PENDING USER APPROVAL

The same loop appears in `change_group_type` (`bot/web/actions.py:2087–2109`) and
`Puzzles._promote_plain_group` (`bot/cogs/puzzles.py`, b711275). Tasks 7–8 would add two more
copies. **If the user declines, skip this task:** Tasks 7–8 then copy the loop from
`_promote_plain_group`, adding `extra_ids` to `held`.

**Files:**
- Modify: `bot/core/locks.py`, `bot/web/actions.py`, `bot/cogs/puzzles.py`
- Test: `tests/test_group_locked.py` (new)

**Interfaces:**
- Produces, in `bot/core/locks.py`:
  ```python
  GROUP_MISSING = object(); GROUP_BUSY = object()
  async def run_group_locked(tag_group_id: int, body, *, extra_ids=frozenset()):
      """Take puzzles_lock(convert_lock_ids(tag_group=...) | extra_ids) + group_lock once,
      re-read the group under them, re-take (up to TYPE_CHANGE_LOCK_TRIES) when the
      membership grew while waiting, then `return await body(fresh_group)`.
      Returns GROUP_MISSING if the group is gone, GROUP_BUSY when the tries run out."""
  ```
  The DAO is imported locally, as `convert_lock_ids` does.

- [ ] **Step 1:** Write the tests: body gets the re-read group;
  `test_retakes_when_members_grow` (the first `convert_lock_ids` read is smaller than the
  second, so the body runs on the second pass); `test_busy_after_tries`; `test_missing_group`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement it, and move both existing callers onto it (the done-check moves into
  their `body`).
- [ ] **Step 4:** Run `tests/test_group_locked.py tests/test_change_group_type_web.py
  tests/test_convert_group_from_chat.py tests/test_lock_ordering.py`. Expected: pass unchanged.
- [ ] **Step 5:** Commit: `refactor(locks): one run_group_locked for group-keyed converts`.

### Task 4: A targeted group may keep a live general chat

**Files:**
- Modify: `bot/core/category_layout.py`: `group_chat_channel` (~110–124), `group_rename_plan`
  (~828–845)
- Modify: `bot/core/puzzle_service.py`: `_reserved_channel_ids` (~960–976)
- Modify: `bot/core/notifier.py`: `refresh_group_info` (~236–255)
- Modify: `bot/cogs/puzzles.py`: `send_initial_group_channel_messages` (~3827), and
  `tidy_category` (~1639; no change expected, verify)
- Test: `tests/test_group_chat_targeted.py` (new)

**Interfaces:**
- Changes: `group_chat_channel(guild, tag_group, target_channel_id=None)` drops the
  `has_target` early return. It returns the primary category's text channel named
  `clean_channel_name(tag_group.name)` whose id is not `target_channel_id`. The callers that
  hold a targeted group pass the target's `channel_id`. When the arg is None and the group has a
  target, look the target up (`PuzzleJsonDb`, local import) and exclude its channel.

Reader by reader:
- `_reserved_channel_ids`: reserve the chat for targeted groups too (drop the
  `has_target is False` guard).
- `group_rename_plan`: also rename the kept chat of a targeted group. Never the target's channel.
- `refresh_group_info`: use the chat; fall back to `category_id` ONLY for a target-less group (a
  channel-home group).
- `delete_round` (~2416) and `delete_hunt` (~4734): no code change. They now delete the kept
  chat too, which is correct.
- `_promote_group_to_target` (~1656) and `cogs/puzzles.py:1674`: bare groups only; unchanged.
- `tidy_category`: the target stays pinned and the chat falls among the non-puzzle channels
  (the spec's accepted order). No change.
- Welcome copy: when `tag_group.target_puzzle_id` is set, the Overview field reads
  `This channel is for general discussion of the round. Its {kind} is {target.channel_mention}.`
  Here kind is "meta" / "capstone" / "runaround" from `tag_group.type`.

- [ ] **Step 1:** Write the tests:
  - `test_group_chat_channel_found_for_targeted_group`
  - `test_group_chat_channel_never_returns_target_channel`: a target channel and a chat both named
    `clean_channel_name(group.name)` → returns the chat; with only the target's channel → None.
  - `test_reserved_ids_include_targeted_groups_chat`
  - `test_rename_plan_renames_kept_chat_not_target`
  - `test_refresh_group_info_targeted_without_chat_does_nothing`: the `category_id` fallback is
    not used.
  - `test_group_welcome_names_target`
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the changes above.
- [ ] **Step 4:** Run `tests/test_group_chat_targeted.py tests/test_category_layout.py
  tests/test_convert_service.py`, plus any `tests/test_reconcile*.py`, `tests/test_rename*.py`
  and `tests/test_delete*.py`. Expected: pass.
- [ ] **Step 5:** Commit: `feat(groups): a targeted group can keep its general chat`.

### Task 5: `!convert_to_group` demotes a target that is not the chat

**Files:**
- Modify: `bot/core/puzzle_service.py`: `_teardown_group_target` (~1702–1736), and
  `convert_to_type`'s `torn_down` handling (~1551–1580)
- Test: `tests/test_convert_service.py` (new class `TestTeardownWithKeptChat`)

**Interfaces:**
- Consumes: `_demote_tab_if_promoted`, `_clear_target_status` (Task 1), and
  `group_chat_channel(..., target_channel_id=)` (Task 4).
- Behaviour: if `group_chat_channel(guild, tag_group, target.channel_id)` is not None, take
  the demote branch:
  1. Set `tag_group.target_puzzle_id = 0` and commit.
  2. Replace the `target` self-edge with `none`.
  3. `_clear_target_status`, then `_demote_tab_if_promoted`.
  4. `notifier.refresh_group_info`.

  There is no sheet delete, no `PuzzleJsonDb.delete` and no rename. Otherwise, today's code runs.
  `_teardown_group_target` returns `True` when it deleted the target, so `convert_to_type` skips
  its glyph/pin refresh only in that case (today `torn_down` alone gates it).

- [ ] **Step 1:** Write the tests:
  - `test_teardown_with_kept_chat_demotes_not_deletes`: `delete_puzzle_spreadsheet` not awaited,
    `mpdb.delete` not called, `safe_rename` not awaited, `is_target` False, the `none` edge
    tagged, `group.target_puzzle_id == 0`.
  - `test_teardown_without_chat_unchanged`: the existing `TestConvertToGroupTeardown` stays
    green as the regression.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement it.
- [ ] **Step 4:** Run `tests/test_convert_service.py tests/test_change_group_type_web.py`.
  Expected: pass.
- [ ] **Step 5:** Commit: `fix(convert): convert-to-group demotes an adopted target, never deletes it`.

### Task 6: Service seam `make_group_target`

**Files:**
- Modify: `bot/core/puzzle_service.py` (new method after `_promote_group_to_target`)
- Test: `tests/test_make_group_target.py` (new)

**Interfaces:**
- Consumes: Tasks 1, 2 and 4 helpers; `untag_from`.
- Produces:
  ```python
  @pushes_board()
  async def make_group_target(self, guild, hunt, tag_group, puzzle, *, new_type=None,
                              old_target="keep") -> tuple[TagGroupData, str]
  ```
  `old_target` is in `{"keep", "remove"}`. Returns `(tag_group, summary)`. Raises
  `RuntimeError(code)` with codes `not_member`, `already_target`, `target_elsewhere`, `is_mini`
  (has `parent_puzzle_id`), `is_minimeta` (`puzzle_type == "Minimeta"` or has minis),
  `type_needed`, `bad_type`, and `SheetRefreshError` after a committed change.
- Order:
  1. Validate.
  2. Capture the host group ids of the chosen puzzle and the old target.
  3. Swap only: clear `target_puzzle_id` and commit. Replace the old target's `target` edge with
     the type default edge (`keep`) or `untag_from(old, group)` (`remove`). Then
     `_clear_target_status(old)` and `_demote_tab_if_promoted(old)`.
  4. Set the type (when `new_type` is given, or a bare Group) and commit.
  5. Remove the chosen puzzle's member edges to the group, then
     `_make_target_in_place(new, group)`.
  6. `summary = _attach_target(...)`.
  7. `_refresh_channel_glyph(new)`, `notifier.refresh_info(new)`, `_refresh_host_target_glyphs`
     for both puzzles' other hosts, and `notifier.refresh_group_info` (the chat's welcome now
     names the target).
  8. Tidy the primary category: `category_layout.tidy_category(guild, primary, puzzle_ids,
     solved_ids, new.channel_id)`, with the ids from
     `PuzzleJsonDb.get_solved_by_channel_ids(...)` as `!tidy_category` does. Best-effort, logged.
  9. Collect any `SheetRefreshError` from steps 3 and 5–6 and re-raise one at the end, after
     every DB step.

- [ ] **Step 1:** Write the tests:
  - The refusals, one each: `not_member`, `already_target`, `target_elsewhere`, `is_mini`,
    `is_minimeta`, `type_needed`.
  - `test_promote_bare_group_sets_target_and_type`: no `create_puzzle`, no channel
    delete/rename of the chat; `target_puzzle_id` set; the type set.
  - `test_swap_keep_demotes_old_and_gives_default_edge` (Capstone group → old gets `informs`).
  - `test_swap_remove_untags_old`.
  - `test_make_target_already_target_is_noop`.
  - `test_make_target_sheet_failure_leaves_swap_saved`.
  - `test_make_target_keeps_other_group_edges_and_reglyphs_hosts`.
  - `test_swap_tidies_with_new_target_pinned`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement it.
- [ ] **Step 4:** Run `tests/test_make_group_target.py tests/test_lock_ordering.py`. Expected:
  pass.
- [ ] **Step 5:** Commit: `feat(groups): make_group_target promotes or swaps a member in`.

### Task 7: Bang command `!make_target`

**Files:**
- Modify: `bot/cogs/puzzles.py` (next to the convert commands, ~2789)
- Modify: `docs/commands.md` ("Converting a puzzle's role"), `docs/user-guide.md`
- Test: `tests/test_make_target_cmd_command.py` (new)

**Interfaces:**
- Consumes: `make_group_target` (Task 6); `run_group_locked` (Task 3, or the copied loop) with
  `extra_ids={puzzle.id}`.
- Command: `!make_target [meta|capstone|runaround] [group_code]`, `@is_organiser()`, with no
  per-puzzle mutex decorator. Run in the chosen puzzle's channel.
  - The group is the puzzle's single host group; with several, `group_code` is required. The
    error lists `name (code)` for each.
  - A type word maps to Metapuzzle / Capstone / Runaround. On a bare Group with no word, use
    Metapuzzle. On a targeted group, a given word also retypes.
  - Swap: `ChoiceView` with three buttons, `Keep <old> as a feeder` (label "as informing" for a
    Capstone) / `Remove <old> from <group>` / `Cancel`, BEFORE taking locks. Then the locked
    call. The service re-checks, so a stale choice is safe.
  - Replies:
    - Success: `:white_check_mark: <puzzle> is now the {kind} of <group>.` plus the summary.
    - `RuntimeError`: map each code to a sentence, e.g. `already_target` → "This puzzle is
      already the {kind} of <group>."
    - `SheetRefreshError`: success plus `_warn_stale_sheets`.
  - Ends with `self.info(ctx, update=True)`, so this channel's pin becomes the meta welcome.

- [ ] **Step 1:** Write the tests, using the local-helper pattern of
  `tests/test_convert_group_from_chat.py`:
  - `test_make_target_cmd_promotes_bare_group`
  - `test_make_target_cmd_needs_code_with_two_groups`
  - `test_make_target_cmd_swap_prompts_and_passes_choice`
  - `test_make_target_cmd_cancel_does_nothing`
  - `test_make_target_cmd_maps_refusal_codes`
  - `test_make_target_cmd_sheet_warning_still_succeeds`
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the command, and add it to `docs/commands.md` and the user guide's
  round section.
- [ ] **Step 4:** Run `tests/test_make_target_cmd_command.py tests/test_command_gating.py`, and
  `tests/test_commands_doc*.py` if a doc-parity test exists. Expected: pass.
- [ ] **Step 5:** Commit: `feat(groups): !make_target makes this puzzle its group's target`.

### Task 8: Web route and card-menu item

**Files:**
- Modify: `bot/web/actions.py` (new route next to `change_group_type`, ~2063)
- Modify: `frontend/src/api.ts` (a `useMakeGroupTarget(uid)` hook, modelled on
  `useConvertToMeta`)
- Modify: `frontend/src/components/DragBoard.tsx` (card menu ~255–320, and the lifted
  ConfirmModal ~704)
- Test: `tests/test_make_target_web.py` (new); a frontend test only if an existing DragBoard menu
  test pattern exists

**Interfaces:**
- Route: `POST /api/tag_groups/<int:tag_group_id>/make-target`, body
  `{"puzzle_id": int, "type"?: label, "old_target"?: "keep"|"remove"}`. Organiser tier via
  `_route_ctx(_visible_hunt_for_tag_group(...), tier="organiser")`; aliases through
  `GROUP_TYPE_INPUT_ALIASES`.
  - Locked call with `extra_ids={puzzle_id}`.
  - Responses: 200 `{"ok": true, "summary": ...}` (with `sheet_warning` on
    `SheetRefreshError`, and the same `HttpError` warning as `change_group_type`); 400
    `{"error": code}` for `RuntimeError`; 409 `group_busy`; 404 `round_not_found`.
  - Audit `make_group_target` with `tag_group_id`, `puzzle_id`, `old_target`. Then
    `refresh_unassigned_safe`.
- Card menu: on a card in a group column where `here != null && !here.is_target_of`, show
  `Make this the {kind}`:
  - kind is from the column's group type: "meta" / "capstone" / "runaround"; on a bare Group,
    "Make this the meta…" with a type select in the modal.
  - If the group has a target, the modal adds a radio: `Keep {old} in {group}` /
    `Remove {old} from {group}`, default Keep.
  - Find the column's group type and target in the board data already passed to `DragBoard`.
    If it is not there, add `type` and `target_puzzle_id` to the column payload in
    `bot/web/data.py`.

- [ ] **Step 1:** Write the web tests, using the fixture pattern of
  `tests/test_change_group_type_web.py`:
  - `test_make_target_calls_service_with_choice`
  - `test_make_target_maps_runtime_error_400`
  - `test_make_target_sheet_warning_200`
  - `test_make_target_route_rereads_under_lock` (the second call sees `already_target`)
  - `test_make_target_requires_organiser`
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the route, the hook and the menu item.
- [ ] **Step 4:** Run `tests/test_make_target_web.py`, then `cd frontend && npx tsc --noEmit &&
  npx vitest run`. Expected: pass.
- [ ] **Step 5:** Commit: `feat(dashboard): make a card its group's meta`.

### Final verification

- [ ] Run the full suite (`-n auto`), `ruff`, `basedpyright bot/`, and the frontend tsc + vitest.
  All green, and the skipped count is unchanged.
- [ ] Update the `docs/PLANS.md` roadmap row to "built on staging (<hash>)".
- [ ] Hand over Discord testing to the user (they test from stetson): a promote in a bare Group,
  a swap with keep and with remove, then `!convert_to_group` on the result.
