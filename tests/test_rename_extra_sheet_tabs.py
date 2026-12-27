"""Renaming a puzzle renames its extra sheets' tabs.

A bot-made extra's tab is titled "<sheet name> (<puzzle name>)" (or "Extra Sheet
for <puzzle name>"). Seen on the test site 2026-12-12: a mini renamed "Child
Two" -> "Enfant Deux" kept its extra as "Scratch (Child Two)". A tab a solver
has retitled no longer follows the pattern and is left alone.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle


def _extra(sid, page, tab_title=None, solver_tab=False, file_id=""):
    s = AdditionalSheetData()
    s.id, s.google_page_id, s.tab_title, s.solver_tab = sid, page, tab_title, solver_tab
    s.google_sheet_id = file_id
    return s


@pytest.mark.parametrize("title, expected", [
    ("Scratch (Child Two)", "Scratch (Enfant Deux)"),
    ("Extra Sheet for Child Two", "Extra Sheet for Enfant Deux"),
    ("Grid (v2) (Child Two)", "Grid (v2) (Enfant Deux)"),
    ("My own name", None),                 # a solver retitled it
    ("Scratch (Child Twosome)", None),     # another puzzle's
    ("Scratch (Child Two) (2)", None),     # a uniqueness suffix: not ours to guess
])
def test_retitled_extra_tab(title, expected):
    assert GoogleSheets.retitled_extra_tab(title, "Child Two", "Enfant Deux") == expected


def _cog(titles):
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.get_spreadsheet_id = lambda: "LIVE"
    cog.get_solved_sheet_id = lambda: "SOLVED"
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": sid, "title": t}} for sid, t in titles.items()]})
    cog.batch_update = AsyncMock()
    return cog


@pytest.mark.asyncio
async def test_cog_renames_only_the_tabs_that_follow_the_pattern():
    cog = _cog({111: "Scratch (Child Two)", 222: "My own name", 333: "Notes (Child Two)",
                444: "Solver tab (Child Two)", 900: "Enfant Deux"})
    puzzle = make_puzzle(id=2, name="Enfant Deux")
    a, b, c = _extra(10, 111), _extra(11, 222), _extra(12, 333)
    solver = _extra(13, 444, solver_tab=True)
    puzzle.additional_sheets = [a, b, c, solver]

    changed = await cog.rename_extra_tabs(puzzle, "Child Two")

    assert changed == [(a, "Scratch (Enfant Deux)"), (c, "Notes (Enfant Deux)")]
    cog.batch_update.assert_awaited_once()
    body = cog.batch_update.await_args.args[0]
    assert [(r["updateSheetProperties"]["properties"]["sheetId"],
             r["updateSheetProperties"]["properties"]["title"]) for r in body["requests"]] == [
        (111, "Scratch (Enfant Deux)"), (333, "Notes (Enfant Deux)")]


@pytest.mark.asyncio
async def test_cog_renames_a_registered_tab_but_not_one_the_poller_listed():
    """!register_sheet put the puzzle's name on the tab, so it follows the puzzle.
    A tab the poller listed is named by its own title, whatever that looks like."""
    cog = _cog({111: "Grid (Child Two)", 222: "Solver tab (Child Two)"})
    puzzle = make_puzzle(id=2, name="Enfant Deux")
    registered = _extra(10, 111, "Grid (Child Two)", solver_tab=True)
    registered.puzzle_name = "Grid"
    listed = _extra(11, 222, "Solver tab (Child Two)", solver_tab=True)
    listed.puzzle_name = "Solver tab (Child Two)"
    puzzle.additional_sheets = [registered, listed]
    assert await cog.rename_extra_tabs(puzzle, "Child Two") == [(registered, "Grid (Enfant Deux)")]


@pytest.mark.asyncio
async def test_cog_avoids_a_title_already_taken_and_does_nothing_without_extras():
    cog = _cog({111: "Scratch (Child Two)", 555: "Scratch (Enfant Deux)"})
    puzzle = make_puzzle(id=2, name="Enfant Deux")
    a = _extra(10, 111)
    puzzle.additional_sheets = [a]
    assert await cog.rename_extra_tabs(puzzle, "Child Two") == [(a, "Scratch (Enfant Deux) (2)")]

    bare = _cog({})
    plain = make_puzzle(id=3, name="New")
    plain.additional_sheets = []
    assert await bare.rename_extra_tabs(plain, "Old") == []
    bare.sheet_list.assert_not_awaited()
    bare.batch_update.assert_not_awaited()


def _svc(gsheet):
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc._gsheet_cog = MagicMock(return_value=gsheet)
    svc.notifier = AsyncMock()
    svc.refresh_header_links = AsyncMock()
    svc._feeders_of = MagicMock(return_value=[])
    return svc


@pytest.mark.asyncio
async def test_rename_puzzle_renames_the_tabs_and_records_a_tracked_title():
    """tab_title is what the files-mode tab poller compares against: left stale,
    it would read the bot's own rename as a solver renaming the sheet."""
    tracked, untracked = _extra(10, 111, tab_title="Scratch (Old)"), _extra(11, 222)
    puzzle = make_puzzle(id=2, name="Old", tags=[], channel_id=None)
    puzzle.additional_sheets = [tracked, untracked]
    gsheet = MagicMock()
    gsheet.update_puzzle = AsyncMock()
    gsheet.rename_extra_tabs = AsyncMock(return_value=[
        (tracked, "Scratch (New)"), (untracked, "Notes (New)")])
    svc = _svc(gsheet)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.SheetsJsonDb") as sdb:
        await svc.rename_puzzle(None, make_hunt(), puzzle, "New")

    gsheet.rename_extra_tabs.assert_awaited_once_with(puzzle, "Old")
    assert tracked.tab_title == "Scratch (New)" and untracked.tab_title is None
    sdb.commit.assert_called_once_with(tracked)


@pytest.mark.asyncio
async def test_a_failed_tab_rename_does_not_fail_the_rename():
    puzzle = make_puzzle(id=2, name="Old", tags=[], channel_id=None)
    puzzle.additional_sheets = [_extra(10, 111)]
    gsheet = MagicMock()
    gsheet.update_puzzle = AsyncMock()
    gsheet.rename_extra_tabs = AsyncMock(side_effect=RuntimeError("sheets down"))
    svc = _svc(gsheet)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.SheetsJsonDb"):
        await svc.rename_puzzle(None, make_hunt(), puzzle, "New")
    assert puzzle.name == "New"
    svc.refresh_header_links.assert_awaited_once()
