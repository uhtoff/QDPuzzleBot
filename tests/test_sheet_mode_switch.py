"""Switching a hunt between tabs and files sheet mode (service), plus the
solved-sheet refusals and the cog's reference-spreadsheet trim."""
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt


def _cog():
    cog = MagicMock()
    cog.create_folder = AsyncMock(side_effect=["FOLDER", "SOLVEDF"])
    cog.move_file = AsyncMock(return_value=["P1"])
    cog.rename_file = AsyncMock()
    cog.delete_file = AsyncMock()
    cog.share_anyone_reader = AsyncMock()
    return cog


def _svc(cog):
    bot = MagicMock()
    bot.get_cog.return_value = cog
    return PuzzleService(bot)


def _hunt(mode="tabs"):
    h = make_hunt()
    h.name = "H"
    h.google_sheet_id = "SS"
    h.solved_sheet_id = ""
    h.sheet_mode = mode
    h.drive_folder_id = "FOLDER" if mode == "files" else ""
    h.solved_folder_id = "SOLVEDF" if mode == "files" else ""
    return h



async def _switch(hunt, mode, cog, parent="PARENT", puzzles=(), groups=()):
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = list(puzzles)
        gdb.get_all.return_value = list(groups)
        await _svc(cog).set_sheet_mode(hunt, mode, guild_parent_id=parent)
    return hdb


ALLOW_URLS = call({"requests": [{"updateSpreadsheetProperties": {
    "properties": {"importFunctionsExternalUrlAccessAllowed": True},
    "fields": "importFunctionsExternalUrlAccessAllowed"}}]}, spreadsheet_id="NEW")


@pytest.mark.asyncio
async def test_tabs_to_files_moves_and_renames_existing_spreadsheet():
    hunt, cog = _hunt("tabs"), _cog()
    hdb = await _switch(hunt, "files", cog)
    assert cog.create_folder.await_args_list == [call("H", "PARENT"), call("Solved", "FOLDER")]
    cog.move_file.assert_awaited_once_with("SS", "FOLDER")
    cog.rename_file.assert_awaited_once_with("SS", "H Reference")
    cog.delete_file.assert_not_awaited()
    assert (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id, hunt.google_sheet_id) \
        == ("files", "FOLDER", "SOLVEDF", "SS")
    hdb.commit.assert_called_once_with(hunt)


@pytest.mark.asyncio
async def test_tabs_to_files_deletes_the_empty_solved_spreadsheet():
    hunt, cog = _hunt("tabs"), _cog()
    hunt.solved_sheet_id = "ARCH"
    await _switch(hunt, "files", cog)
    cog.delete_file.assert_awaited_once_with("ARCH")
    assert hunt.solved_sheet_id == ""


@pytest.mark.asyncio
async def test_files_to_tabs_reverses_it():
    hunt, cog = _hunt("files"), _cog()
    hdb = await _switch(hunt, "tabs", cog)
    cog.move_file.assert_awaited_once_with("SS", "PARENT", "FOLDER")
    cog.rename_file.assert_awaited_once_with("SS", "H")
    assert cog.delete_file.await_args_list == [call("SOLVEDF"), call("FOLDER")]
    assert (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id) == ("tabs", "", "")
    hdb.commit.assert_called_once_with(hunt)


@pytest.mark.asyncio
async def test_files_to_tabs_with_no_parent_moves_to_root():
    hunt, cog = _hunt("files"), _cog()
    await _switch(hunt, "tabs", cog, parent=None)
    cog.move_file.assert_awaited_once_with("SS", "root", "FOLDER")


@pytest.mark.asyncio
async def test_same_mode_is_a_noop():
    hunt, cog = _hunt("tabs"), _cog()
    hdb = await _switch(hunt, "tabs", cog, puzzles=[object()])  # even with a puzzle
    cog.create_folder.assert_not_awaited()
    hdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_bad_mode_refused():
    with pytest.raises(RuntimeError, match="bad_sheet_mode"):
        await _switch(_hunt(), "folders", _cog())


# --- the mid-hunt switch (sheet engine stage 6) --------------------------------
#
# This replaces test_switch_refused_with_puzzle_or_group. The rule it pinned
# ("sheet_mode_locked": no switch once the hunt has a puzzle or a group) was
# overturned by the user on 2026-12-24: the mode can change at any time, and
# with puzzles in the hunt nothing that exists moves.

@pytest.mark.asyncio
@pytest.mark.parametrize("kw", [{"puzzles": [object()]}, {"groups": [object()]}])
@pytest.mark.parametrize("mode", ["files", "groups"])
async def test_a_tabs_hunt_with_puzzles_changes_mode_and_nothing_is_renamed_or_deleted(kw, mode):
    hunt, cog = _hunt("tabs"), _cog()
    hunt.solved_sheet_id = "SOLVEDSS"
    hdb = await _switch(hunt, mode, cog, **kw)

    assert hunt.sheet_mode == mode
    # The hunt's spreadsheet keeps its name (it holds the puzzles), and the
    # solved spreadsheet is kept: solved tabs still go to it.
    cog.rename_file.assert_not_awaited()
    cog.delete_file.assert_not_awaited()
    assert hunt.solved_sheet_id == "SOLVEDSS"
    # Its first need of a folder: made now, with Solved in it, and the hunt's
    # two spreadsheets moved into it (a move keeps a file's link).
    assert cog.create_folder.await_args_list == [call("H", "PARENT"), call("Solved", "FOLDER")]
    assert cog.move_file.await_args_list == [call("SS", "FOLDER"), call("SOLVEDSS", "FOLDER")]
    assert (hunt.drive_folder_id, hunt.solved_folder_id) == ("FOLDER", "SOLVEDF")
    hdb.commit.assert_called_once_with(hunt)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["tabs", "groups"])
async def test_a_files_hunt_with_puzzles_changes_mode_and_touches_nothing_in_drive(mode):
    hunt, cog = _hunt("files"), _cog()
    hdb = await _switch(hunt, mode, cog, puzzles=[object()])

    assert hunt.sheet_mode == mode
    assert cog.mock_calls == []                 # no folder made, moved, renamed or deleted
    # Back to tabs: the folder and the files in it stay.
    assert (hunt.drive_folder_id, hunt.solved_folder_id) == ("FOLDER", "SOLVEDF")
    hdb.commit.assert_called_once_with(hunt)


@pytest.mark.asyncio
async def test_files_and_groups_swap_without_touching_drive_even_in_an_empty_hunt():
    hunt, cog = _hunt("files"), _cog()
    await _switch(hunt, "groups", cog)
    assert hunt.sheet_mode == "groups" and cog.mock_calls == []
    await _switch(hunt, "files", cog)
    assert hunt.sheet_mode == "files" and cog.mock_calls == []


@pytest.mark.asyncio
async def test_an_empty_tabs_hunt_switched_to_groups_is_tidied_as_for_files():
    hunt, cog = _hunt("tabs"), _cog()
    await _switch(hunt, "groups", cog)
    assert hunt.sheet_mode == "groups"
    cog.rename_file.assert_awaited_once_with("SS", "H Reference")
    assert (hunt.drive_folder_id, hunt.solved_folder_id) == ("FOLDER", "SOLVEDF")


@pytest.mark.asyncio
async def test_a_mid_hunt_switch_that_cannot_move_the_spreadsheet_changes_nothing():
    hunt, cog = _hunt("tabs"), _cog()
    cog.move_file = AsyncMock(side_effect=RuntimeError("Drive 500"))
    with pytest.raises(RuntimeError, match="Drive 500"):
        await _switch(hunt, "files", cog, puzzles=[object()])

    assert (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id) == ("tabs", "", "")
    # The move's outcome is unknown, so the folder that may hold the
    # spreadsheet is NOT deleted.
    cog.delete_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_mid_hunt_switch_whose_save_fails_puts_the_spreadsheet_back():
    hunt, cog = _hunt("tabs"), _cog()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = [object()]
        gdb.get_all.return_value = []
        hdb.commit.side_effect = RuntimeError("db down")
        with pytest.raises(RuntimeError, match="db down"):
            await _svc(cog).set_sheet_mode(hunt, "files", guild_parent_id="PARENT")

    assert (hunt.sheet_mode, hunt.drive_folder_id) == ("tabs", "")
    # Moved in, then moved back to where it was, and only then is the folder deleted.
    assert cog.move_file.await_args_list == [call("SS", "FOLDER"), call("SS", "P1", "FOLDER")]
    cog.delete_file.assert_awaited_once_with("FOLDER")


@pytest.mark.asyncio
async def test_create_solved_sheet_refused_on_files_hunt():
    hunt, cog = _hunt("files"), MagicMock()
    cog.create_solved_sheet = AsyncMock()
    with pytest.raises(RuntimeError, match="files_mode_no_solved_sheet"):
        await _svc(cog).create_hunt_solved_sheet(hunt)
    cog.create_solved_sheet.assert_not_awaited()


@pytest.mark.asyncio
async def test_reference_spreadsheet_trims_every_non_reference_tab_once():
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.copy_template = AsyncMock(return_value="NEW")
    cog.template_tabs = AsyncMock(return_value=[
        {"sheetId": 1, "title": "REFERENCE", "hidden": False},
        {"sheetId": 2, "title": "Old visible", "hidden": False},
        {"sheetId": 3, "title": "Another", "hidden": False},
        {"sheetId": 4, "title": "Tab template", "hidden": True},
    ])
    cog.batch_update = AsyncMock()
    assert await cog.create_reference_spreadsheet("H", "F") == "NEW"
    cog.copy_template.assert_awaited_once_with("H Reference", "F")
    assert cog.batch_update.await_args_list == [
        # Hidden tabs too: nothing the bot makes needs "Tab template" now.
        call({"requests": [{"deleteSheet": {"sheetId": 2}}, {"deleteSheet": {"sheetId": 3}},
                           {"deleteSheet": {"sheetId": 4}}]},
             spreadsheet_id="NEW"),
        ALLOW_URLS]


@pytest.mark.asyncio
async def test_reference_spreadsheet_sends_no_empty_batch():
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.copy_template = AsyncMock(return_value="NEW")
    cog.template_tabs = AsyncMock(return_value=[
        {"sheetId": 1, "title": "REFERENCE", "hidden": False}])
    cog.batch_update = AsyncMock()
    await cog.create_reference_spreadsheet("H", "F")
    # No trim batch: only the external URL access, which a Drive copy drops.
    assert cog.batch_update.await_args_list == [ALLOW_URLS]


@pytest.mark.asyncio
async def test_a_hunt_is_still_made_when_external_urls_cannot_be_allowed():
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.copy_template = AsyncMock(return_value="NEW")
    cog.template_tabs = AsyncMock(return_value=[
        {"sheetId": 1, "title": "REFERENCE", "hidden": False}])
    cog.batch_update = AsyncMock(side_effect=RuntimeError("Sheets 500"))
    assert await cog.create_reference_spreadsheet("H", "F") == "NEW"
    cog.batch_update.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_tab_hunts_spreadsheet_allows_external_urls_too():
    cog = GoogleSheets.__new__(GoogleSheets)
    cog._notify_retry = MagicMock()
    cog.batch_update = AsyncMock()
    with patch("bot.cogs.puzzles_gsheet.get_drive", MagicMock()), \
         patch("bot.cogs.puzzles_gsheet.execute_with_retry",
               AsyncMock(side_effect=[{"id": "NEW"}, {}])):
        assert await cog.create_hunt_spreadsheet("H") == "NEW"
    assert cog.batch_update.await_args_list == [ALLOW_URLS]


@pytest.mark.asyncio
async def test_tabs_to_files_failure_before_commit_undoes_everything():
    hunt, cog = _hunt("tabs"), _cog()
    hunt.solved_sheet_id = "ARCH"
    cog.rename_file = AsyncMock(side_effect=[RuntimeError("boom"), None])
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = []
        gdb.get_all.return_value = []
        with pytest.raises(RuntimeError, match="boom"):
            await _svc(cog).set_sheet_mode(hunt, "files", guild_parent_id="PARENT")
    hdb.commit.assert_not_called()
    assert (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_sheet_id) == ("tabs", "", "ARCH")
    # moved back to its looked-up parent, and both created folders deleted
    cog.move_file.assert_any_await("SS", "P1", "FOLDER")
    deleted = [c.args[0] for c in cog.delete_file.await_args_list]
    assert sorted(deleted) == ["FOLDER", "SOLVEDF"]
    assert "ARCH" not in deleted


@pytest.mark.asyncio
async def test_tabs_to_files_commit_failure_renames_back():
    hunt, cog = _hunt("tabs"), _cog()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = []
        gdb.get_all.return_value = []
        hdb.commit.side_effect = RuntimeError("db")
        with pytest.raises(RuntimeError, match="db"):
            await _svc(cog).set_sheet_mode(hunt, "files", guild_parent_id=None)
    cog.rename_file.assert_any_await("SS", "H")
    assert hunt.sheet_mode == "tabs" and hunt.drive_folder_id == ""


@pytest.mark.asyncio
async def test_tabs_to_files_solved_delete_failure_after_commit_keeps_files():
    hunt, cog = _hunt("tabs"), _cog()
    hunt.solved_sheet_id = "ARCH"
    cog.delete_file = AsyncMock(side_effect=RuntimeError("drive"))
    hdb = await _switch(hunt, "files", cog)
    hdb.commit.assert_called_once_with(hunt)
    assert hunt.sheet_mode == "files" and hunt.solved_sheet_id == ""


@pytest.mark.asyncio
async def test_files_to_tabs_failure_before_commit_moves_back():
    hunt, cog = _hunt("files"), _cog()
    cog.rename_file = AsyncMock(side_effect=[RuntimeError("boom"), None])
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = []
        gdb.get_all.return_value = []
        with pytest.raises(RuntimeError, match="boom"):
            await _svc(cog).set_sheet_mode(hunt, "tabs", guild_parent_id="PARENT")
    hdb.commit.assert_not_called()
    assert (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id) \
        == ("files", "FOLDER", "SOLVEDF")
    cog.move_file.assert_any_await("SS", "FOLDER", "PARENT")
    cog.delete_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_files_to_tabs_folder_delete_failure_still_committed_as_tabs():
    hunt, cog = _hunt("files"), _cog()
    cog.delete_file = AsyncMock(side_effect=RuntimeError("drive"))
    hdb = await _switch(hunt, "tabs", cog)
    hdb.commit.assert_called_once_with(hunt)
    assert hunt.sheet_mode == "tabs" and hunt.drive_folder_id == ""
    assert cog.delete_file.await_count == 2   # both attempted despite the first failing


@pytest.mark.asyncio
@pytest.mark.parametrize("prev", [["P1"], []])
async def test_tabs_to_files_never_deletes_folder_when_move_back_fails(prev):
    hunt, cog = _hunt("tabs"), _cog()
    cog.rename_file = AsyncMock(side_effect=RuntimeError("boom"))
    if prev:
        cog.move_file = AsyncMock(side_effect=[prev, RuntimeError("move back failed")])
    else:
        cog.move_file = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = []
        gdb.get_all.return_value = []
        with pytest.raises(RuntimeError, match="boom"):
            await _svc(cog).set_sheet_mode(hunt, "files", guild_parent_id="PARENT")
    hdb.commit.assert_not_called()
    cog.delete_file.assert_not_awaited()   # the spreadsheet may still be in FOLDER
    if not prev:
        assert cog.move_file.await_count == 1   # no addParents="" move-back


def _http_error(status):
    from googleapiclient.errors import HttpError
    resp = MagicMock()
    resp.status = status
    resp.reason = "x"
    return HttpError(resp, b"{}")


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 404])
async def test_switch_falls_back_to_drive_root_when_the_parent_is_unusable(status, caplog):
    hunt, cog = _hunt("tabs"), _cog()
    cog.create_folder = AsyncMock(side_effect=[_http_error(status), "FOLDER", "SOLVEDF"])
    with caplog.at_level("WARNING"):
        await _switch(hunt, "files", cog)
    assert cog.create_folder.await_args_list == [
        call("H", "PARENT"), call("H", None), call("Solved", "FOLDER")]
    assert hunt.drive_folder_id == "FOLDER"
    assert "PARENT" in caplog.text


@pytest.mark.asyncio
async def test_switch_propagates_a_500_from_the_parent_folder_create():
    hunt, cog = _hunt("tabs"), _cog()
    cog.create_folder = AsyncMock(side_effect=_http_error(500))
    with pytest.raises(Exception):
        await _switch(hunt, "files", cog)
    assert cog.create_folder.await_count == 1
    assert hunt.sheet_mode == "tabs"


@pytest.mark.asyncio
async def test_tabs_to_files_shares_the_new_folder_view_only():
    hunt, cog = _hunt("tabs"), _cog()
    await _switch(hunt, "files", cog)
    cog.share_anyone_reader.assert_awaited_once_with("FOLDER")


@pytest.mark.asyncio
async def test_files_to_tabs_forgets_share_records_only_for_deleted_folders():
    # SOLVEDF deletes; FOLDER's delete fails, so FOLDER survives in Drive and its
    # Drive share records must stay to be revoked later.
    hunt, cog = _hunt("files"), _cog()
    cog.delete_file = AsyncMock(side_effect=[None, RuntimeError("drive")])
    with patch("bot.core.puzzle_service.drive_sharing.forget_file") as forget, \
         patch("bot.core.puzzle_service.drive_sharing.schedule_preshare_hunt"):
        await _switch(hunt, "tabs", cog)
    forget.assert_called_once_with("SOLVEDF")


@pytest.mark.asyncio
async def test_an_emptied_hunt_going_back_to_tabs_takes_its_solved_sheet_out_of_the_folder():
    """Review 2026-12-25. A mid-hunt switch moves the solved spreadsheet INTO
    the folder; this path then deleted the folder with it inside, leaving the
    hunt naming a spreadsheet that was gone."""
    hunt, cog = _hunt("files"), _cog()
    hunt.solved_sheet_id = "SOLVEDSS"
    await _switch(hunt, "tabs", cog)

    assert cog.move_file.await_args_list == [call("SS", "PARENT", "FOLDER"),
                                             call("SOLVEDSS", "PARENT", "FOLDER")]
    assert hunt.solved_sheet_id == "SOLVEDSS"
    # The folders go only after both spreadsheets are out.
    assert [c.args[0] for c in cog.delete_file.await_args_list] == ["SOLVEDF", "FOLDER"]
