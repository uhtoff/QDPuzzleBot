# Task 4 report — a mini takes several answers

Commit: e0ccddd9 `feat: a mini takes several answers`

## Implemented
- `set_expected_answers`: mini refusal and docstring sentence removed.
- `solve_mini_by_number`: refuses a complete mini with `ALREADY_SOLVED` ("This puzzle appears to already be solved", new constant in `bot/core/refusals.py`), the exact sentence `!solve` gives in a solved puzzle's channel (`!solve` refuses at the cog before the service; the service now does the same for the mini path). Otherwise calls `service.solve` as `!solve` does, so `AnswerCountShort` is raised for a short solve.
- `!solve_mini`: catches `AnswerCountShort` and reuses `_solve_cut_short` (Solve / Just add / Cancel) with a new `parent=` keyword so the PARENT's pin is refreshed afterwards (relock points env at the mini). Not in the brief, but newly reachable (a mini expecting 3), otherwise a traceback.
- Pinned info: mini's Commands line is now "`!info` re-post this · `!p name` add a mini or a puzzle (it asks which)". Its Solving field already contained `!answers N` and `!ps ANSWER` (shared lines) so that half of test 4 was green before. Ordinary pin asserted byte-for-byte.
- `!p` (step 2a): `puzzle` now only decides; body moved to `_create_puzzle_in_group` (unchanged code), prompt in `_ask_mini_or_puzzle`, and `!add_mini`'s body extracted to `_add_mini_to(ctx, parent, name, refresh_pin=)`. "New mini" takes `puzzle_lock(parent.id)`, re-reads the parent, calls `_add_mini_to`, refreshes the parent's pin via `web_refresh_info(parent)`. Prompt runs through `after_puzzle_unlock` (outside the mini's lock), as `!solve`'s prompt does.
- Test 7 dropped: `!p` takes one name (`arg` is the whole rest); there is no several-names form.
- Real case for the group: in a mini's thread `cog_before_invoke` sets `tag_group` to the first group in the mini's `tags`, i.e. the group its subpuzzle tag points into: the visible group targeting the parent, else the parent's hidden Minimeta group (named for the parent, no category). So "Puzzle in the group" can name the hidden group (parent's name) rather than the parent's round. The "ordinary puzzle" variant (no group) is implemented and tested but only happens if the mini has no group tag. CONCERN: "a puzzle in <hidden group name>" may read oddly; creation is "exactly today's call" as the brief required. Decide whether to resolve to the parent's own group instead.
- Dashboard (step 3): evidence: `PuzzleEditCells.tsx` hid the Expected-answers editor for a mini (`{!mini && (` and `(!mini || !isSolved)` around the Advanced collapse), passed from `PuzzleDrawer.tsx:553` (`mini={parent !== null}`) and `MiniPuzzlePanel.tsx` (`mini`). Removed the prop and conditions; added `frontend/src/components/SolveModal.test.tsx` (mocks Mantine Modal inline since there is no DOM env). "Add answer" was already shown. Web route `set_expected_answers` (`bot/web/actions.py`) and `_answer_write_route` have no mini refusal (grep of `mini_of` in actions.py: only the delete-mini route), so nothing to change; its `ValueError -> bad_count` mapping is still valid for the count.

## TDD evidence
RED (before step 2, `pytest tests/test_minimeta_commands.py tests/test_welcome_embeds.py tests/test_service_answer_transitions.py tests/test_answer_commands.py tests/test_web_answers.py`): 5 failed, 162 passed:
- test_minimeta_commands::TestSolveMiniOnACompleteMini::test_same_reply_as_solve_and_alpha_is_kept: `assert ':white_check...#1: **BETA**' == ':x: This puzzle appears to already be solved'`
- TestSolveMiniCutShort::test_short_solve_prompts_like_solve: `bot.core.answers.AnswerCountShort: 1 of 3 answers` (uncaught)
- test_welcome_embeds::test_a_minis_pin_offers_several_answers_and_says_p_asks_which: Commands line still "add another puzzle alongside this one"
- test_service_answer_transitions::test_a_mini_takes_an_expected_answer_count: `ValueError: Mini puzzles have one answer`
- test_service_answer_transitions::test_solve_mini_by_number_refuses_a_complete_mini_as_solve_does: `DID NOT RAISE ValueError`
(Test 2, second answer solves the mini, and the ordinary-pin test were already green: service.solve already worked.)
RED step 2a (`-k TestPInAMiniThread`): 7 failed, 2 passed (IndexError: no prompt sent; `create_mini` not awaited / `create_puzzle` awaited 1 times for cancel). Frontend RED: SolveModal.test.tsx failed "Expected answers" missing for the mini.
Mutation: changing the "mini" branch condition turned 2 tests red; restored.
GREEN: focused files 208 passed; full suite `5616 passed, 0 skipped` (2 pre-existing warnings); `ruff check bot tests` clean; `basedpyright bot/` 0 errors; frontend `npm test` 856 passed, `npm run build` ok.

## Tests changed (listed in commit message)
Three pre-existing mini-refusal tests replaced (service, cog `!answers`, web route); each now asserts the success path (count 3 stored / passed to service / 200); the refusal they asserted no longer exists.

## Files
bot/core/refusals.py, bot/core/puzzle_service.py, bot/cogs/puzzles.py, frontend/src/components/{PuzzleEditCells,PuzzleDrawer,MiniPuzzlePanel}.tsx, new frontend/src/components/SolveModal.test.tsx, tests/{test_minimeta_commands,test_welcome_embeds,test_service_answer_transitions,test_answer_commands,test_web_answers}.py.

## Self-review notes
- `!solve` still hardcodes the "already solved" text (and 3 other cog sites); I did not touch them.
- `!solve_mini`'s cut-short path uses the mini's own lock (via `_relock_puzzle`) rather than the parent's; the command holds the parent's lock until it hands over.
- `ops/subpuzzle/check-2a.sh` not run (no migration, no data change).

## Fix report (group for `!p` in a mini's thread)
Supersedes Concern 1 above. Commit: see HEAD (`fix: !p in a mini's thread offers the group !p gives in the parent's channel`).
- Extracted `Puzzles._group_for_puzzle_channel(puzzle, channel)` (target group of the puzzle, else `_tag_group_for_channel(channel)`); `cog_before_invoke`'s Puzzle-channel path now calls it (same behaviour: channel_type upgraded when the group's target is the puzzle).
- `puzzle`: in a mini's thread the group is `_group_for_puzzle_channel(parent, ctx.guild.get_channel(parent.channel_id))`; a result of type Minimeta falls back to the channel's category group, and a Minimeta there too gives None. The thread's own `env["tag_group"]` is no longer used on that path.
- Tests (TestPInAMiniThread; env tag_group is now None for the mini, group comes only from the parent's channel): category group named and used (arg is Round One); promoted parent: destination `is` what the helper returns for the parent's channel; no group: "ordinary puzzle" wording and create_puzzle group None; hidden Minimeta group (parametrised: category group present / absent) never the destination.
- RED (new tests against the previous commit's puzzles.py): 5 failed, 9 passed, e.g. `assert 'Did you mean...inary puzzle?' == 'Did you mean...*Round One**?'` and `At index 1 diff: None != TagGroupData(name='Round One' ...)` (create_puzzle got None), also promoted-parent and Minimeta [Round One] cases.
- GREEN: focused (minimeta_commands, name clash, bang_create_lock, create_equivalence, files_mode_create) 96 passed; `ruff check bot tests` clean; basedpyright 0 errors; full suite `5621 passed` (0 skipped).
