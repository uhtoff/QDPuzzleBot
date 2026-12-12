"""Deleting a puzzle takes its extra sheets' tabs with it.

Seen on the test site 2026-12-12: a mini with an extra sheet ("Scratch") was
deleted from its drawer and the Scratch tab stayed in the parent's file.
delete_puzzle removed only the puzzle's own sheet. That is enough when the
puzzle owns a whole file (a files hunt's ordinary puzzle: the extras' tabs are
in the file that goes), and not otherwise: a mini's tabs sit in its parent's
file, and a tabs hunt's puzzle has its extras on the hunt spreadsheet.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle


def _extra(sid, page, file_id=None, solver_tab=False):
    s = AdditionalSheetData()
    s.id, s.google_page_id, s.google_sheet_id, s.solver_tab = sid, page, file_id, solver_tab
    return s


async def _delete(puzzle):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock(); bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    removed = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch.object(svc, "_gsheet_cog", return_value=None), \
         patch.object(svc, "_delete_additional_sheet", new=removed), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_safe_delete_channel", new=AsyncMock(return_value=True)):
        pdb.get_children.return_value = []
        await svc.delete_puzzle(None, make_hunt(), puzzle)
    return [c.args[2].id for c in removed.await_args_list]


@pytest.mark.asyncio
async def test_a_minis_extra_sheets_are_removed_from_its_parents_file():
    mini = make_puzzle(id=2, tags=[], channel_id=None)
    mini.parent_puzzle_id = 1
    mini.google_sheet_id = "PARENTFILE"
    mini.additional_sheets = [_extra(10, 111, "PARENTFILE"), _extra(11, 222, "PARENTFILE")]
    assert await _delete(mini) == [10, 11]


@pytest.mark.asyncio
async def test_a_tabs_hunt_puzzles_extra_sheets_are_removed():
    puzzle = make_puzzle(id=1, tags=[], channel_id=None)
    puzzle.google_sheet_id = None
    puzzle.additional_sheets = [_extra(10, 111), _extra(11, 222)]
    assert await _delete(puzzle) == [10, 11]


@pytest.mark.asyncio
async def test_a_puzzle_with_its_own_file_leaves_its_extras_to_the_file_delete():
    """One Drive call deletes the file and every tab in it; an extra kept in a
    DIFFERENT spreadsheet is still removed one by one."""
    puzzle = make_puzzle(id=1, tags=[], channel_id=None)
    puzzle.google_sheet_id = "OWNFILE"
    puzzle.additional_sheets = [_extra(10, 111, "OWNFILE"), _extra(11, 222, "ELSEWHERE")]
    assert await _delete(puzzle) == [11]
