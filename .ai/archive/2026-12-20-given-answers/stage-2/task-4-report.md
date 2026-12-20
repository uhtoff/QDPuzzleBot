# Task 4 report: Discord commands (commit 20aa6d40, branch given-answers-2)

Built (bot/cogs/puzzles.py): `_given_split` (ruling 3), `_given_under_lock` (rulings 1-2: relock parent+minis in one
acquisition, re-read parent, mini by id, answer by id; else GONE line), `_place_given_cmd` / `_unplace_given_cmd`
(feeds, feeds_only, remove_from; over-fill line, ruling 4; "already on", ruling 5), `_feeds_nothing_cmd` split into
given / own / both (`_is_own_answer`, `_feeds_nothing_which` with ChoiceView after unlock, `_feeds_nothing_own` = the
old body, extracted unchanged; ruling 6), `!given` arrows + "(feeds nothing)" (ruling 7), `_feeders_given` (ruling 8).
Docstrings gained a mini-form line on feeds, feeds_only, remove_from, feeds_nothing, feeds_something, given, feeders (9).

Tests: tests/test_given_placement_commands.py (27). RED (code reverted): 20 failed, 7 passed (the 7 are "unchanged path" tests).
GREEN: 27 passed. Related files (placement, given, prompt_outside_lock, feeders, command_gating): 246 passed.
Full suite: 6010 passed, 0 skipped. ruff clean; basedpyright 0 errors.

Mutation (a): pass the pre-lock `split.mini` to place_given_answer -> test_feeds_mini_given_places_on_that_mini,
test_feeds_by_mini_number, test_slash_feeds_takes_whole_fields go red (identity checks; dataclass equality alone did not
catch it, so identity asserts were added).
Mutation (b): "both" case picks own without asking -> test_feeds_nothing_given_only_marks_the_given_answer,
test_feeds_nothing_text_in_both_asks_and_never_picks, test_feeds_nothing_both_own_choice_and_given_choice,
test_feeds_nothing_timeout_changes_nothing go red.

Invented copy: `:x: `X` matches more than one given answer. Nothing changed.` (feeds_nothing, two given rows share text);
`:x: {mini}'s puzzle has no given answers. Nothing changed.` (feeders race on set_given_expected);
`:x: {mini} isn't a mini of its puzzle any more.` (feeders report, mini missing from given_counts).
Own-choice path in "both" re-takes only the puzzle's lock (`_relock_puzzle(ctx, id)`), as ruled.

Concerns: parse_expected caps at 50, so `!feeders` in a mini parses its own 1..200 (digits + optional ?). No census test needed registration.
