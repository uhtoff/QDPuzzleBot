# Make an existing puzzle a group's target — design

Date: 2026-11-28. Roadmap row: `docs/PLANS.md`, "Make an existing puzzle a group's target
('round-concluding' puzzle)".

## Intent

A round or Group sometimes turns out to have one puzzle that concludes it: the meta, capstone,
or runaround. Organisers need a way to say "this puzzle, already in the group, is its target".
Today the only route, promoting a plain Group, always CREATES a new meta with a fresh sheet.
The workarounds for a round whose real meta came in as an ordinary puzzle lose data:
`!convert_to_puzzle` deletes the round and orphans every feeder, and going via
`!convert_to_group` throws the old meta away.

(Idea from Lexi, 2026-11-21: rounds need no default meta, and you mark the concluding puzzle
once it is known.)

## Goals

- **Promote:** in a group with no target (a bare Group), make a chosen member its target as a
  Metapuzzle, Capstone or Runaround.
- **Swap:** in a group that already has a target, move the target to a chosen member. The old
  target is fully demoted to an ordinary puzzle, and the organiser chooses whether it stays in
  the group as a member or leaves it.
- Bang command and dashboard action. Both call one service seam (command parity, see
  `docs/PLANS.md`).

## Non-goals

- `!r` still creates a meta automatically, since a round is for the traditional structure.
- The type-change paths stay as they are: "Group → Metapuzzle" on a bare Group still creates a
  fresh meta.
- No merging of groups, and no moving a target between groups.

## Anti-goals

These would make it a failure even if it technically worked:
- Losing the group's general chat history.
- Losing feeders' edges, or orphaning feeders.
- Deleting a real puzzle's sheet.
- Destroying a solver grid on a tab the bot never promoted.

## Decided (user)

- Keep the group's general chat channel as it is (2026-11-21).
- Refuse a puzzle that is already ANOTHER group's target (2026-11-21).
- Swap: the old target is FULLY demoted with `demote_tab_to_puzzle`, deleting the four leftmost
  columns. Those columns are already greyed as the bot's own, so solver notes there are not a
  concern (2026-11-28). The existing licence check still applies: demote only when the bot's own
  contribution Table is present (`_has_contribution_table`).
- Swap: the old target stays in the group or leaves it, as the organiser chooses (2026-11-25).
- Approach A: a new service action, separate from type change (2026-11-28).
- Consolidation first: one behaviour-neutral commit before the feature (2026-11-28), see below.
- The kept general chat stays a LIVE group chat once the group has a target (2026-11-28, option
  1a): its pinned group welcome is kept and refreshed, and it is still found by name, so a group
  rename renames it too. No migration.
- `!convert_to_group` on a group whose target is NOT its chat channel (the group still has its
  own general chat) DEMOTES the target to an ordinary member instead of deleting it. A target
  whose channel is the group's chat (made by `!r`, by promoting a Group, or in place by
  `!convert_to_meta`) keeps today's delete-and-repurpose teardown (2026-11-28, option b). The
  reasoning: this feature exists to rescue game state after a mistake, or when it is realised
  late that a puzzle is the meta, so it must never delete a real puzzle, and the demoted puzzle
  stays inside its group rather than left loose in the hunt.
- Group names are left alone by promote and swap. Solved puzzles are allowed as either the new or
  the old target. The bang command locks the same way as b711275. (Claude's calls, shown to the
  user 2026-11-28 and not overridden.)

## Approaches considered

- **A. New `PuzzleService` action "make this member the target" (chosen).** One seam for promote
  and swap, a bang command and a dashboard route on top. Its own action because a swap is not a
  type change.
- **B. Extend `convert_tag_group_type` with an optional target puzzle.** Reuses the route and its
  lock loop, but gives a type-change function a second job, and the dashboard type picker is the
  wrong place to look for "this card is the meta". Rejected.
- **C. Combine the existing converts** (convert the puzzle to a meta, then merge the groups).
  Makes a second group and undoes it, which is the lossy pattern this replaces. Rejected.

## Stage 0 — consolidation (its own commit, behaviour-neutral except one ordering)

Four pieces of target bookkeeping are written inline today, and the new action needs all of
them. Extract them as private `PuzzleService` helpers, moving the existing code unchanged where
possible. (Counts corrected after the builder check: an earlier draft wrongly listed
`remove_minimeta` as a full copy of 1b.)

1a. **The guarded tab demote:** `_has_contribution_table` → `demote_tab_to_puzzle` with header
    links. Written twice, in `convert_to_puzzle` (`bot/core/puzzle_service.py` ~2101–2110) and
    `remove_minimeta` (~2796–2800). The swap and the new teardown branch make four. Each caller
    keeps its own ordering: `remove_minimeta` demotes BEFORE its commit on purpose, so the
    operation stays retryable (see its docstring), and that must not change.
1b. **Clear a puzzle's target status:** `is_target=False` and commit, `_refresh_channel_glyph`,
    `notifier.refresh_info`, and `_refresh_host_target_glyphs`. Written once, in
    `convert_to_puzzle` (~2088–2096); the swap and the new teardown branch reuse it.
    `convert_to_puzzle` keeps its own extras (the group delete, split-category teardown, the
    feeders' Feeds lines).
2.  **Make a puzzle a target tab in place.** Written once, inline in `convert_to_type`'s
    promote-in-place branch (~1520–1536): `is_target=True`, the `target` self-edge, and
    `promote_tab_to_group` with header links. The glyph and pin refresh stay with the callers,
    because `convert_to_type` does them later, after teardown.
3.  **Attach a target to a group.** In `_promote_group_to_target` (~1689–1697): set
    `target_puzzle_id`, then the type default source mode and edge. **One deliberate change:**
    today it calls `set_source_mode` BEFORE `bulk_re_edge`. The helper uses `convert_to_type`'s
    order: `bulk_re_edge(refresh=False)` first, `set_source_mode` last (it ends in the one sheet
    render), so a `SheetRefreshError` leaves the edges saved.

Gate: the existing tests pass unchanged. The helper 3 ordering change gets a test of its own: a
Sheets failure in the final render of a Group promote leaves the members re-edged.

Not covered by the extraction, and left alone:
- `_teardown_group_target`, which deletes the meta rather than demoting it.
- `create_round`, which sets the target at creation.
- The minimeta render's own promote.

## The action

Seam: `PuzzleService.make_group_target(guild, hunt, tag_group, puzzle, *, new_type=None,
old_target="keep" | "remove")`, decorated `@pushes_board()`.

Refusals are `RuntimeError("<code>")`, which the edges map to messages:
- `not_member`: the puzzle is not a member of `tag_group`.
- `already_target`: it is already this group's target. A no-op, reported as such.
- `target_elsewhere`: it is another group's target (the user's rule).
- `is_mini` / `is_minimeta`: the puzzle is a minimeta child or a minimeta. These sit outside the
  tag-group target model. **(my call, Claude)**
- `type_needed`: the group is a bare Group and `new_type` is missing or `Group`.

Promote steps (bare Group), in durability order (DB first, Sheets/Discord after, best-effort
where today's code is):
1. Set the group type to `new_type`. The default from the bang command is Metapuzzle.
2. Make the puzzle a target (helper 2), replacing its member edge to this group with `target`.
3. Attach the target (helper 3): source mode and re-edge the other members to the type default.
4. Refresh the glyph and pinned welcome for the new target, plus host glyphs (the new target may
   feed other groups and turn them into metametas).
5. Leave the general chat channel in place with its history, and re-render its pinned group
   welcome so it names the target (see "The general chat of a targeted group" below).

Swap steps (group already targeted; the type is kept unless `new_type` is given):
1. Clear the group's target; demote the old target (helper 1).
2. Old target: `keep` gives it the group's default member edge (feeds for a meta, informs for a
   capstone); `remove` drops its tag to this group (it may end up unassigned).
3. The new target: helper 2, then helper 3 as for promote.
4. Refresh glyphs and pins for both puzzles, and the old and new hosts' target glyphs.
5. Both channels stay where they are, and the action then tidies the affected category or
   categories itself, so the new target is pinned and the old one drops among the puzzles,
   honouring solved state (`tidy_order` puts a solved target at the head of the solved block).
   The builder finds the existing tidy entry point that `tidy_order` serves.

Locking: the same as the web `change_group_type` handler and the recent bang path (b711275):
`puzzles_lock(convert_lock_ids(tag_group=...))` plus `group_lock` in one acquisition, a re-read
under the locks, and a re-take up to `TYPE_CHANGE_LOCK_TRIES` if the membership changed while
waiting. The lock set must also include the old target and the chosen puzzle (both are members
or the target; `convert_lock_ids` covers the target through its self-edge, `locks.py:100-102`).
The bang edge runs in the chosen puzzle's channel. Do NOT nest this under that puzzle's
per-command mutex (that breaks the single-acquisition rule, `locks.py:90-92`): take the locks
the way b711275's bang Group-promote does. Remember
`bulk_re_edge`'s internal-locking caveat: the caller holds the member locks.

Errors: `SheetRefreshError` means saved with a stale-sheet warning; `RuntimeError` is shown as
the refusal, as the convert paths already do.

## Edges (user-facing)

- **Bang:** `!make_target [capstone|runaround|meta] [group code]`, run in the chosen puzzle's
  channel. The group is the puzzle's only host group; if it has several, the group code is
  required and the reply lists the choices. On a swap, a three-button prompt (in the style of
  `!solve`'s cut-short prompt): "Keep <old> as a feeder" / "Remove <old> from the round" /
  Cancel. **(name and argument order: builder's call, check against `docs/commands.md`
  conventions; add to `docs/commands.md` and `docs/user-guide.md`)**
- **Dashboard:** a card-menu item on a member card inside a group column in `DragBoard.tsx`,
  labelled for the group's type ("Make this the meta" / "Make this the capstone"; on a bare Group,
  a type choice). On a swap, a confirm dialog with the keep/remove choice. A new organiser-gated,
  audited route in `bot/web/actions.py` calls the seam with the same lock loop.

## Constraints

- Files-mode hunts (one spreadsheet per puzzle): the sheet helpers already resolve
  `spreadsheet_of(puzzle)`; tests should cover a files-mode promote and demote.
- Split rounds: the group's categories are unchanged; only which channel is the target moves.
- CI runs basedpyright on `bot/`; run it before pushing.
- No migration is expected: `target_puzzle_id`, `is_target` and edge rows exist.

## The general chat of a targeted group (decided: live group chat)

Today `category_layout.group_chat_channel` returns None for any targeted group
(`category_layout.py:119`), because until now a targeted group never had a separate chat: the
plain-Group promote turns the chat into the meta's channel. The new rule is that a targeted group
**may** have a general chat: a text channel in its primary category named
`clean_channel_name(tag_group.name)` that is not the target's own channel. Find it by name, as
for a bare Group. No stored id, no migration.

The builder relaxes the `has_target` guard. Then, for each reader, decide and test that it
behaves correctly both with and without a kept chat. The readers today:
- `notifier.refresh_group_info` (`notifier.py:244`). Its fallback to `tag_group.category_id`
  must not pick the target's channel.
- `puzzle_service.py:972` (the group rename plan): renames the kept chat along with the group.
- `puzzle_service.py:1656`, `_promote_group_to_target`: unchanged, because its group is bare.
- `puzzle_service.py:2416` and `:4734`.
- `cogs/puzzles.py:1674`.

**Watch for:** a `!r` round whose meta shares the round's name. There, the target's channel name
(glyphed) differs from the bare `clean_channel_name`, but make sure the by-name lookup can never
return the target's own channel. Exclude `target.channel_id` explicitly.

The group welcome text for a targeted group with a kept chat should name the target. The builder
checks what `refresh_group_info` renders today and adjusts the copy.

Layout: in a divider category, `tidy_order` pins the target on top (or the general channel when
there is no target). With both present, the target stays pinned and the chat falls among "other
non-puzzle channels". Confirm that the order is acceptable, or pin the chat second.

## `!convert_to_group` on a group with a kept chat (decided: demote, don't delete)

`_teardown_group_target` (`puzzle_service.py` ~1702–1736) branches:
- **The group has a kept general chat** (the target's channel is not the chat): clear
  `target_puzzle_id`, then demote the old target with helpers 1a + 1b and give it the default
  member edge for a Group (`none`; check `TYPE_DEFAULTS["Group"]`). Its channel, sheet tab and
  history stay. No rename and no channel repurpose. Refresh the kept chat's group welcome.
- **Otherwise:** today's behaviour, unchanged (delete the meta's sheet and row, repurpose its
  channel as the chat).

This reaches `convert_to_type`'s Group branch, the web `change_group_type`, and the bang
`!convert_to_group`, all through the one service path. Its own commit, with tests for both
branches.

## Left to the builder

- Helper names and signatures.
- Test layout: follow `tests/` patterns for `convert_to_type` / `_promote_group_to_target`.
- Exact UI copy, within the labels above.

## Amendment (user, 2026-11-29): swaps keep tags; the old target can be deleted

**Why (user's words, paraphrased):** the usual case is a round made with `!r`, where the
latest puzzle to appear turns out, after work has started on it, to be the round's real
meta. The organiser wants the round's tags to target it instead of the now-defunct
placeholder meta. "This puzzle we thought was a meta isn't" is the rarer case.

1. **A swap no longer re-tags the other members.** Their tags already point at the group;
   only the target moves. Members are re-tagged to the type default ONLY when the group's
   type changes in the same action, and on a bare-Group promote (unchanged). A swap with no
   retype also leaves `source_mode` alone; the roll-up is re-rendered for the new target.
   The docs and prompts that warned about the reset are corrected.
2. **Third outcome for the old target: delete it**, offered ALWAYS (not only for a
   placeholder named like the round). It deletes the old target's channel, sheet tab/file
   and DB row through the existing `delete_puzzle` seam, after the old target is no longer
   the target. Behind a clear confirmation in both Discord and the dashboard, naming what is
   deleted. `old_target` becomes `"keep" | "remove" | "delete"`.
