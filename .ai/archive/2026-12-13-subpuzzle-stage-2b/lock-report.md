# !delete_minis lock report

## Lock trace (nothing on the delete path takes the PARENT's puzzle lock)
- Web route holds puzzle_lock(parent) around service.delete_minis + web_refresh_info: bot/web/actions.py:1163-1184.
- service.delete_minis (bot/core/puzzle_service.py:4328) -> delete_puzzle (3432) per mini -> _delete_additional_sheet, gsheet delete_puzzle_spreadsheet, refresh_targets, _safe_delete_channel, voice, _after_minis_removed (-> _demote_tab_if_promoted / refresh_parent_rollup). None of these takes a puzzle lock.
- Only three puzzle-lock takers exist in puzzle_service.py: share_url_with_teams puzzle_lock(sibling.id) :4267; link_informs_for_evidence :5956 and unlink_informs_for_evidence :5989 (source's, or a mini's parent's, lock). grep of all of bot/ shows puzzle locks used only in cogs/puzzles.py, cogs/sheet_activity.py, core/hub_archive_run.py, core/locks.py, core/puzzle_service.py, web/actions.py. delete_puzzle never calls any of the three: link/unlink are only reached from bot/web/actions.py:3785/3788/3849 (bare create_task from lock-free handlers), share_url_with_teams from actions.py:965 and cog puzzles.py:5040 (after_puzzle_unlock). The other locks on the path (rollup_lock, layout_lock) are separate registries.
- Pin refresh under the lock: self.info -> send_initial_puzzle_channel_messages takes no lock; the only lock in the pin code (puzzles.py ~1575, _render_pin_job) is a different path.
- Conclusion: no deadlock.

## Pattern followed
@with_puzzle_mutex(wait=False) (busy reply, as !delete_mini / !delete_puzzle), then after_puzzle_unlock(confirm_then_delete) so the prompt runs after the lock is released, then take puzzle_lock again, _refresh_environment, re-read via get_puzzle (the !rename pattern ~4966). I used puzzle_lock + _refresh_environment rather than _relock_puzzle because _relock_puzzle re-reads PuzzleJsonDb directly, which the existing (unchanged) tests don't patch. The service re-reads the minis itself, so a parent emptied or deleted meanwhile reports no_minis; the count is the service's return / SheetRefreshError.deleted. Lock span = service call + replies + pin refresh (route: service + web_refresh_info).

## RED (before the change)
        error = SheetRefreshError(failed_group_ids=[5])
FAILED tests/test_minimeta_commands.py::TestDeleteMinisLock::test_the_service_runs_under_the_parents_lock_and_frees_it
FAILED tests/test_minimeta_commands.py::TestDeleteMinisLock::test_the_lock_is_freed_when_the_sheet_refresh_fails
FAILED tests/test_minimeta_commands.py::TestDeleteMinisLock::test_a_busy_puzzle_is_refused_without_prompting
3 failed, 10 passed, 45 deselected in 0.23s

## Mutation
Replaced async with puzzle_lock(puzzle_id): by if True: in confirm_then_delete: 2 failed (service-runs-under-lock, lock-freed-on-SheetRefreshError), 2 passed (prompt-not-held, busy). Restored.
Note: the prompt-not-held test is true before and after (the command never held the lock across a prompt); it guards against regressing to a plain mutex around the prompt.

## Gates
- tests/test_minimeta_commands.py tests/test_command_gating.py tests/test_delete_safety.py: 178 passed (existing !delete_minis tests unchanged)
- ruff: All checks passed; basedpyright: 0 errors
- full suite: 5683 passed, 2 warnings in 53.50s
- docs/commands.md and the stage 2b hand-test script: nothing became false; unchanged.

## Note added to docs/PLANS.md (Dashboard / UX table)
| `!p A, B, C` creates each | **User, 2026-12-13. IDEA ONLY, NOTHING BUILT.** Today `!p` takes ONE name (the whole rest of the line, `puzzle(self, ctx, *, arg)`), so a hunt-start list is typed one puzzle at a time. **Cost: M, not a loop over `_create_puzzle_in_group`.** (1) Names can contain commas ("Hello, World"), so a plain split mis-cuts them; needs a rule (split only when asked, an escape, or a confirm that shows the parsed list). (2) Both prompts are per-name today: the duplicate-name refusal and the channel-name-clash Accept/Cancel (`_confirm_channel_suffix`) would become one per name, or one for the batch, and that is a decision. (3) The "new mini or puzzle in the group?" prompt in a mini's thread (`_ask_mini_or_puzzle`) would be asked once for all, and "all minis" vs "all puzzles" is the only answer it can give. (4) What happens when the third of five fails (sheet error, no free channel, a clash declined): stop, or carry on and report which were made? Needs a summary reply; creates are not undoable. (5) Each puzzle makes a sheet: five at once at hunt start meets the Sheets quota (300/min on the current Workspace tier, one service account for all teams), so run them one after another rather than in parallel. (6) Dashboard parity: the dashboard has NO bulk add (`POST /hunts/<uid>/puzzles` takes one `name`), so a bang-only list breaks the every-bang-has-a-dashboard-twin rule; the twin would be a multi-line add box. What is reusable: `hunt_create_lock` per puzzle already serialises check+create, and `check_available_space(ctx, n)` already takes a count. No existing command takes a name list. | M | `bot/cogs/puzzles.py` (`puzzle`, `_create_puzzle_in_group`, `_ask_mini_or_puzzle`), `bot/web/actions.py` (`create_puzzle`), `frontend` add-puzzle dialog |
