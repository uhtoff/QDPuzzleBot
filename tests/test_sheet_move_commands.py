"""!move_sheet_to, !own_file and !collect_sheets (sheet engine stage 4).

The commands hold no lock themselves and carry no with_puzzle_mutex: the locked
runs are bot/core/sheet_ops.py, shared with the dashboard routes. These tests
pin what each command asks for and what it says back.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs import puzzles as cog_module
from tests.conftest import make_cog, make_hunt, make_puzzle, make_round

URL = "https://docs.google.com/spreadsheets/d/PLUMFILE/edit#gid=1011"


def _setup(group=None):
    hall = make_puzzle(id=1, name="Hall")
    hunt = make_hunt()
    plum = make_round(id=7, name="Plum", target_puzzle_id=100)
    cog = make_cog(puzzle=hall, hunt=hunt)
    cog.resolve_target_group = AsyncMock(return_value=plum)
    cog.get_tag_group = MagicMock(return_value=group)
    cog._confirm_destructive = AsyncMock(return_value=True)
    ctx = MagicMock()
    ctx.send = AsyncMock()
    return cog, ctx, hall, hunt, plum


def _said(ctx):
    return ctx.send.await_args.args[0]


@pytest.mark.parametrize("name", ["move_sheet_to", "own_file", "collect_sheets"])
def test_the_commands_take_no_puzzle_lock_of_their_own(name):
    """sheet_ops takes the puzzle's lock: a decorator holding it would deadlock."""
    command = getattr(cog_module.Puzzles, name)
    assert not getattr(command.callback, "_holds_puzzle_mutex", False)
    import inspect
    assert "with_puzzle_mutex" not in inspect.getsource(command.callback).split("async def")[0]


async def test_move_sheet_to_runs_the_shared_move_and_says_where_it_went():
    cog, ctx, hall, hunt, plum = _setup()
    with patch.object(cog_module.sheet_ops, "move_into_group", AsyncMock(
            return_value={"ok": True, "url": URL, "moved": [1], "group": "Plum"})) as move:
        await cog_module.Puzzles.move_sheet_to.callback(cog, ctx, group="Plum")

    move.assert_awaited_once_with(cog.service, hunt, 1, 7)
    assert URL in _said(ctx) and "Plum" in _said(ctx)
    assert "had no file" not in _said(ctx)


async def test_move_sheet_to_says_when_the_groups_file_was_made():
    cog, ctx, *_ = _setup()
    with patch.object(cog_module.sheet_ops, "move_into_group", AsyncMock(
            return_value={"ok": True, "url": URL, "moved": [1], "file_made": True})):
        await cog_module.Puzzles.move_sheet_to.callback(cog, ctx, group="Plum")
    assert "had no file" in _said(ctx)


@pytest.mark.parametrize("reason, words", [
    ("mini", "parent"), ("solved", "solved"), ("already_there", "already there"),
    ("target_not_in_a_file", "hunt's spreadsheet"), ("mystery", "mystery"),
])
async def test_a_refusal_is_said_in_plain_words(reason, words):
    cog, ctx, *_ = _setup()
    with patch.object(cog_module.sheet_ops, "move_into_group", AsyncMock(
            return_value={"ok": False, "reason": reason})):
        await cog_module.Puzzles.move_sheet_to.callback(cog, ctx, group="Plum")
    assert _said(ctx).startswith(":x:") and words in _said(ctx)


async def test_move_sheet_to_outside_a_puzzle_channel_or_with_no_group_moves_nothing():
    cog, ctx, *_ = _setup()
    with patch.object(cog_module.sheet_ops, "move_into_group", AsyncMock()) as move:
        cog.resolve_target_group = AsyncMock(return_value=None)    # it replied itself
        await cog_module.Puzzles.move_sheet_to.callback(cog, ctx, group="nope")
        cog.get_puzzle = MagicMock(return_value=None)
        await cog_module.Puzzles.move_sheet_to.callback(cog, ctx, group="Plum")
    move.assert_not_awaited()


async def test_own_file_runs_the_shared_move():
    cog, ctx, hall, hunt, _ = _setup()
    with patch.object(cog_module.sheet_ops, "own_file_again", AsyncMock(
            return_value={"ok": True, "url": URL, "moved": [1]})) as move:
        await cog_module.Puzzles.own_file.callback(cog, ctx)
    move.assert_awaited_once_with(cog.service, hunt, 1)
    assert URL in _said(ctx)


async def test_collect_asks_first_with_the_number_of_links_that_change():
    cog, ctx, hall, hunt, plum = _setup()
    kid = make_puzzle(id=4, name="Kid")
    cog.service.collect_candidates = MagicMock(return_value=[hall, kid])
    with patch.object(cog_module.sheet_ops, "collect_group", AsyncMock(return_value={
            "ok": True, "group": "Plum", "file_url": "FILEURL", "file_made": False,
            "moved": ["Hall"], "failed": [{"name": "Kid", "reason": "sheets_error"}]})) as run:
        await cog_module.Puzzles.collect_sheets.callback(cog, ctx, group="Plum")

    asked = cog._confirm_destructive.await_args
    assert "2 links will change" in asked.args[1] and "Hall, Kid" in asked.args[1]
    assert asked.kwargs["confirm_label"] == "Collect 2 sheets"
    run.assert_awaited_once_with(cog.service, hunt, 7)
    said = _said(ctx)
    assert "Collected 1 sheet into" in said and "FILEURL" in said
    assert "**Kid** was not moved" in said


async def test_collect_cancelled_moves_nothing():
    cog, ctx, hall, *_ = _setup()
    cog.service.collect_candidates = MagicMock(return_value=[hall])
    cog._confirm_destructive = AsyncMock(return_value=False)
    with patch.object(cog_module.sheet_ops, "collect_group", AsyncMock()) as run:
        await cog_module.Puzzles.collect_sheets.callback(cog, ctx, group="Plum")
    run.assert_not_awaited()
    assert "1 link will change" in cog._confirm_destructive.await_args.args[1]


async def test_collect_with_nothing_to_move_does_not_ask():
    cog, ctx, *_ = _setup()
    cog.service.collect_candidates = MagicMock(return_value=[])
    with patch.object(cog_module.sheet_ops, "collect_group", AsyncMock()) as run:
        await cog_module.Puzzles.collect_sheets.callback(cog, ctx, group="Plum")
    run.assert_not_awaited()
    cog._confirm_destructive.assert_not_awaited()
    assert "already in its file" in _said(ctx)


async def test_collect_with_no_group_named_uses_the_channels_group_or_asks_for_one():
    plum = make_round(id=7, name="Plum")
    cog, ctx, hall, hunt, _ = _setup(group=plum)
    cog.service.collect_candidates = MagicMock(return_value=[])
    await cog_module.Puzzles.collect_sheets.callback(cog, ctx, group="")
    cog.resolve_target_group.assert_not_awaited()
    cog.service.collect_candidates.assert_called_once_with(hunt, plum)

    cog, ctx, *_ = _setup(group=None)
    await cog_module.Puzzles.collect_sheets.callback(cog, ctx, group="")
    assert "Say which group" in _said(ctx)


# --- `!mp Name sheet=<group>` (user, 2026-12-25) ---------------------------------

@pytest.mark.parametrize("arg, expected", [
    ("Big Top", ("Big Top", None)),
    ("Big Top sheet=Plum", ("Big Top", "Plum")),
    ("Big Top SHEET=Plum Round", ("Big Top", "Plum Round")),
    ('A, B, C sheet="The Shell Game"', ("A, B, C", "The Shell Game")),
    ("Spreadsheet=fun", ("Spreadsheet=fun", None)),          # part of a name, not the option
    ("Big Top sheet=", ("Big Top", "")),
    ("sheet=Plum", ("", "Plum")),
])
def test_the_sheet_option_is_split_off_the_end(arg, expected):
    assert cog_module.split_sheet_option(arg) == expected
