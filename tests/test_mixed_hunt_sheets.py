"""A hunt that holds both kinds of sheet (sheet engine stage 2): tabs of the
hunt's spreadsheet AND puzzles with files of their own. No hunt is like that
until the mode can be changed mid-hunt, or a group's sheets are collected, but
from this stage on nothing decides one puzzle's behaviour from the hunt's mode.

Each test builds the mixed hunt directly: mode "files" (what a NEW puzzle gets)
with a solved spreadsheet kept from its tabs days, holding Tab (a tab of the
hunt's spreadsheet, page "111") and Filed (its own file "FILEDFILE").
"""
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt, make_puzzle

SERVICE = "bot.core.puzzle_service"


def _hunt():
    return make_hunt(sheet_mode="files", solved_sheet_id="ARCHIVE1",
                     drive_folder_id="FOLDER", solved_folder_id="SOLVEDFOLDER")


def _tab(**kw):
    p = make_puzzle(id=1, name="Tab", **kw)
    p.google_sheet_id, p.google_page_id, p.on_solved_sheet = "", "111", False
    p.additional_sheets = []
    return p


def _filed(**kw):
    p = make_puzzle(id=2, name="Filed", **kw)
    p.google_sheet_id, p.google_page_id, p.on_solved_sheet = "FILEDFILE", "222", False
    p.additional_sheets = []
    return p


def _service():
    cog = MagicMock()
    cog.move_puzzle_to_solved_sheet = AsyncMock()
    cog.restore_puzzle_from_solved_sheet = AsyncMock()
    cog.mark_solved_in_place = AsyncMock()
    cog.compute_insert_index = AsyncMock(return_value=3)
    bot = MagicMock()
    bot.get_cog.return_value = cog
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock())
    svc.refresh_target = AsyncMock()
    svc.refresh_parent_rollup = AsyncMock()
    return svc, cog


def _daos():
    patchers = [patch(f"{SERVICE}.{n}") for n in ("PuzzleJsonDb", "TagGroupJsonDb", "SheetsJsonDb")]
    pdb, gdb, _ = [p.start() for p in patchers]
    pdb.get_all_from_hunt.return_value = []
    pdb.get_by_attr.return_value = None
    gdb.get_by_attr.return_value = None
    gdb.get_minimeta_group.return_value = None
    return patchers


async def test_solving_the_tab_takes_the_tab_route_and_waits_to_cross():
    svc, cog = _service()
    hunt, tab = _hunt(), _tab()
    patchers = _daos()
    try:
        await svc.solve(None, hunt, tab, "ANSWER")
    finally:
        for p in patchers:
            p.stop()
    # No hunt passed (that is the own-file route), and the crossing is deferred.
    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(tab, defer_move=True)


async def test_solving_the_filed_puzzle_takes_the_file_route():
    svc, cog = _service()
    hunt, filed = _hunt(), _filed()
    patchers = _daos()
    try:
        await svc.solve(None, hunt, filed, "ANSWER")
    finally:
        for p in patchers:
            p.stop()
    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(filed, hunt=hunt)


async def test_unsolving_each_takes_its_own_route():
    svc, cog = _service()
    hunt = _hunt()
    tab, filed = _tab(solved=True, solution="A"), _filed(solved=True, solution="A")
    patchers = _daos()
    try:
        await svc.unsolve(None, hunt, tab)
        await svc.unsolve(None, hunt, filed)
    finally:
        for p in patchers:
            p.stop()
    first, second = cog.restore_puzzle_from_solved_sheet.await_args_list
    assert first.args == (tab,) and first.kwargs == {"restore_index": 3}
    assert second.args == (filed,) and second.kwargs == {"restore_index": None, "hunt": hunt}


def test_the_rules_are_read_from_the_puzzle_not_the_hunt():
    svc, _ = _service()
    hunt = _hunt()
    assert svc._defers_solve_move(hunt, _tab()) is True
    assert svc._defers_solve_move(hunt, _filed()) is False
    assert svc._own_file_kw(hunt, _tab()) == {}
    assert svc._own_file_kw(hunt, _filed()) == {"hunt": hunt}
    mini_tab, mini_filed = _tab(mini_of=9), _filed(mini_of=9)
    assert svc._mini_marks_in_place(hunt, mini_tab) is True       # beside its parent's tab
    assert svc._mini_marks_in_place(hunt, mini_filed) is False    # in its parent's file


def test_a_tabs_hunt_that_has_gained_a_filed_puzzle():
    """The other mixed hunt: mode still "tabs", one puzzle moved out to a file."""
    svc, _ = _service()
    hunt = make_hunt()                                            # tabs, solved spreadsheet
    assert svc._own_file_kw(hunt, _filed()) == {"hunt": hunt}
    assert svc._defers_solve_move(hunt, _filed()) is False
    assert svc._defers_solve_move(hunt, _tab()) is True


async def test_reconcile_checks_each_puzzle_by_where_its_sheet_is():
    svc, cog = _service()
    hunt, tab, filed = _hunt(), _tab(), _filed()
    svc._reconcile_channel = AsyncMock(return_value=[])
    svc._reconcile_tabs = AsyncMock(return_value=[])
    svc._reconcile_own_file = AsyncMock(return_value=[])
    svc._folder_snapshot = AsyncMock(return_value={"found": {}, "present": {}, "missing": set()})
    svc._fetch_present_tab_ids = AsyncMock(return_value={"SHEET1": frozenset({"111"})})
    svc._collect_orphan_channels = MagicMock()
    svc._collect_orphan_tabs = AsyncMock()
    guild = MagicMock()
    guild.categories = []
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = [tab, filed]
        gdb.get_all.return_value = []
        await svc.reconcile(guild, hunt, apply=False)

    assert [c.args[1] for c in svc._reconcile_tabs.await_args_list] == [tab]
    assert [c.args[1] for c in svc._reconcile_own_file.await_args_list] == [filed]
    svc._folder_snapshot.assert_awaited_once()
    svc._fetch_present_tab_ids.assert_awaited_once()
