"""The questions asked of a puzzle's FILE (sheet engine stage 2; docs/superpowers/
specs/2026-12-24-sheet-engine-design.md, "What a file's kind decides").

Nothing below asks the hunt what mode it is in order to decide how one puzzle's
sheet behaves: the mode is only the default for where a NEW sheet goes."""
from types import SimpleNamespace

import pytest

from bot.core import sheet_location as loc


def _hunt(mode="files", solved="ARCHIVE"):
    return SimpleNamespace(sheet_mode=mode, google_sheet_id="MAIN", solved_sheet_id=solved)


def _puzzle(sheet="", page="111", on_solved=False):
    return SimpleNamespace(google_sheet_id=sheet, google_page_id=page, on_solved_sheet=on_solved)


@pytest.mark.parametrize("mode", ["tabs", "files", "groups"])
def test_a_puzzle_with_a_file_id_is_in_a_file_of_its_own_in_any_mode(mode):
    assert loc.in_own_file(_hunt(mode), _puzzle(sheet="KIDFILE")) is True


@pytest.mark.parametrize("mode", ["tabs", "files"])
def test_a_tab_of_the_hunts_spreadsheet_is_not_in_any_mode(mode):
    """The mixed hunt: a files hunt that still holds a tab from before."""
    assert loc.in_own_file(_hunt(mode), _puzzle(sheet="", page="111")) is False


def test_a_puzzle_with_no_sheet_at_all_follows_the_hunts_default():
    """Its file copy failed (files) or its tab is missing (tabs): what it SHOULD
    have is what a new puzzle would get."""
    assert loc.in_own_file(_hunt("files"), _puzzle(sheet="", page="")) is True
    assert loc.in_own_file(_hunt("tabs"), _puzzle(sheet="", page="")) is False


def test_no_hunt_in_hand_goes_by_the_puzzle_alone():
    assert loc.in_own_file(None, _puzzle(sheet="KIDFILE")) is True
    assert loc.in_own_file(None, _puzzle(sheet="", page="")) is False


def test_new_sheets_get_a_file_of_their_own_only_in_a_files_hunt():
    assert loc.new_sheets_get_own_file(_hunt("files")) is True
    assert loc.new_sheets_get_own_file(_hunt("tabs")) is False
    assert loc.new_sheets_get_own_file(None) is False


def test_file_kind():
    hunt = _hunt()
    assert loc.file_kind(hunt, _puzzle()) == "hunt"
    assert loc.file_kind(hunt, _puzzle(on_solved=True)) == "solved"
    assert loc.file_kind(_hunt(solved=""), _puzzle(on_solved=True)) == "hunt"   # no solved sheet: M15
    assert loc.file_kind(hunt, _puzzle(sheet="KIDFILE")) == "own"
    assert loc.file_kind(hunt, _puzzle(sheet="KIDFILE"), recorded="own") == "own"
    assert loc.file_kind(hunt, _puzzle(sheet="PLUMFILE"), recorded="group") == "group"
    # A record is only ever consulted for a puzzle that names a file.
    assert loc.file_kind(hunt, _puzzle(), recorded="group") == "hunt"


def test_only_a_file_of_its_own_names_its_puzzle_by_spreadsheet_alone():
    """What the extension is told: 'files' = match the spreadsheet, 'tabs' =
    match the spreadsheet and the tab."""
    assert loc.lookup_sheet_mode("own") == "files"
    for shared in ("hunt", "solved", "group"):
        assert loc.lookup_sheet_mode(shared) == "tabs"
