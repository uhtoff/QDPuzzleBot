"""Files mode: a puzzle's extra sheets follow the tabs solvers add, delete and
rename in its own file (user, 2026-12-06). The plan is pure (bot.core.file_tabs);
PuzzleService.sync_file_tabs applies it; the sheet-activity poller drives it."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.file_tabs import plan_tab_sync
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle

FILE = "FILE1"


def _owner(page="100", extras=()):
    p = make_puzzle(id=1, name="Owner")
    p.google_sheet_id, p.google_page_id = FILE, page
    p.additional_sheets = list(extras)
    return p


def _extra(id, page, title=None, name="x", file=FILE, **kw):
    return AdditionalSheetData(id=id, puzzle_id=1, google_page_id=page, google_sheet_id=file,
                               puzzle_name=name, tab_title=title, **kw)


# ------------------------------------------------------------------ the plan

def test_an_unknown_tab_is_added_and_known_ones_are_not():
    owner = _owner(extras=[_extra(5, "200", "Mine (Owner)")])
    plan = plan_tab_sync(FILE, [("100", "Owner"), ("200", "Mine (Owner)"), ("300", "scratch")],
                         owner, [])
    assert plan.add == [("300", "scratch")]
    assert plan.drop == [] and plan.retitle == []
    assert plan.pins_change


def test_a_solver_tab_removed_from_the_list_is_not_added_again():
    owner = _owner()
    plan = plan_tab_sync(FILE, [("100", "Owner"), ("300", "scratch"), ("301", "notes")],
                         owner, [], never_add={"300"})
    assert plan.add == [("301", "notes")]


def test_a_minis_tab_and_its_extras_in_the_minimeta_file_are_known():
    mini = make_puzzle(id=2, name="Mini")
    mini.google_sheet_id, mini.google_page_id = FILE, "110"
    mini.additional_sheets = [_extra(6, "210", "m (Mini)")]
    plan = plan_tab_sync(FILE, [("100", "Owner"), ("110", "Mini"), ("210", "m (Mini)"),
                                ("300", "scratch")], _owner(), [mini])
    assert plan.add == [("300", "scratch")]


def test_an_extra_whose_tab_is_gone_is_dropped():
    gone = _extra(5, "200", "old")
    plan = plan_tab_sync(FILE, [("100", "Owner")], _owner(extras=[gone]), [])
    assert [(p.id, s.id) for p, s in plan.drop] == [(1, 5)]


def test_an_extra_in_another_spreadsheet_is_left_alone():
    # A tab-hunt extra (or one already on a solved sheet) is not in this file.
    elsewhere = _extra(5, "200", file="")
    solved = _extra(6, "201", on_solved_sheet=True)
    plan = plan_tab_sync(FILE, [("100", "Owner")], _owner(extras=[elsewhere, solved]), [])
    assert plan.drop == [] and not plan.pins_change


def test_a_changed_title_is_a_rename_but_a_first_sight_only_records():
    renamed = _extra(5, "200", "anagrams (Owner)")
    unseen = _extra(6, "201", None)
    plan = plan_tab_sync(FILE, [("100", "Owner"), ("200", "anagrams v2"), ("201", "t (Owner)")],
                         _owner(extras=[renamed, unseen]), [])
    assert [(s.id, t, r) for _, s, t, r in plan.retitle] == [
        (5, "anagrams v2", True), (6, "t (Owner)", False)]


def test_only_a_first_sight_does_not_change_the_pin():
    plan = plan_tab_sync(FILE, [("100", "Owner"), ("201", "t")],
                         _owner(extras=[_extra(6, "201", None)]), [])
    assert plan.retitle and not plan.pins_change


# ------------------------------------------------------------------ the service

def _svc():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.notifier = AsyncMock()
    return svc


@pytest.mark.asyncio
async def test_sync_registers_drops_and_renames_then_refreshes_the_pin():
    svc = _svc()
    keep = _extra(5, "200", "anagrams (Owner)", name="anagrams")
    gone = _extra(6, "201", "old")
    owner = _owner(extras=[keep, gone])
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb"):
        changed = await svc.sync_file_tabs(
            None, hunt, owner, FILE, [("100", "Owner"), ("200", "anagrams v2"), ("300", "scratch")])
    assert changed == [owner]
    names = [(s.google_page_id, s.puzzle_name, s.tab_title) for s in owner.additional_sheets]
    assert names == [("200", "anagrams v2", "anagrams v2"), ("300", "scratch", "scratch")]
    added = owner.additional_sheets[1]
    assert (added.puzzle_id, added.google_sheet_id) == (1, FILE)
    assert added.solver_tab is True and keep.solver_tab is False
    sdb.ignored_file_tabs.assert_called_once_with(FILE)
    sdb.delete.assert_called_once_with(6)
    assert [c.args[0] for c in sdb.commit.call_args_list] == [added, keep]
    svc.notifier.refresh_info.assert_awaited_once_with(None, hunt, owner)


@pytest.mark.asyncio
async def test_sync_with_nothing_to_change_refreshes_no_pin_and_pushes_nothing():
    svc = _svc()
    owner = _owner(extras=[_extra(5, "200", "a")])
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb"):
        changed = await svc.sync_file_tabs(None, make_hunt(), owner, FILE,
                                           [("100", "Owner"), ("200", "a")])
    assert changed == []
    sdb.commit.assert_not_called()
    svc.notifier.refresh_info.assert_not_awaited()
    svc.notifier.board_changed.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_dropped_minis_extra_refreshes_the_minis_pin():
    svc = _svc()
    mini = make_puzzle(id=2, name="Mini")
    mini.google_sheet_id, mini.google_page_id = FILE, "110"
    mini.additional_sheets = [_extra(6, "210", "m")]
    owner = _owner()
    owner.is_minimeta = True
    with patch("bot.core.puzzle_service.SheetsJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_children.return_value = [mini]
        changed = await svc.sync_file_tabs(None, make_hunt(), owner, FILE,
                                           [("100", "Owner"), ("110", "Mini")])
    assert changed == [mini] and mini.additional_sheets == []


# ------------------------------------------------------------------ the poller

def _poller_run(owner, tabs, *, hunt_id=10, hidden=()):
    from bot.cogs.sheet_activity import SheetActivity
    puzzles = MagicMock()
    puzzles.service.sync_file_tabs = AsyncMock()
    sheets = MagicMock()
    sheets.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": int(sid), "title": t, **({"hidden": True} if sid in hidden else {})}}
        for sid, t in tabs]})
    cog = SheetActivity(MagicMock())
    with patch("bot.store.PuzzleJsonDb") as pdb, patch("bot.store.HuntJsonDb"):
        pdb.get_file_owner.return_value = owner
        pdb.get_children.return_value = []
        asyncio.run(cog.sync_tabs(puzzles, sheets, hunt_id, None, FILE))
    return puzzles.service.sync_file_tabs, sheets.sheet_list


def test_poller_hands_the_files_tabs_to_the_service():
    owner = _owner()
    sync, listed = _poller_run(owner, [("100", "Owner"), ("300", "scratch")])
    listed.assert_awaited_once_with(FILE)
    assert sync.await_args.args[2:] == (owner, FILE, [("100", "Owner"), ("300", "scratch")])
    assert sync.await_args.kwargs == {"hidden": set()}


def test_poller_says_which_tabs_are_hidden():
    sync, _ = _poller_run(_owner(), [("100", "Owner"), ("300", "scratch"), ("301", "x")],
                          hidden={"301"})
    assert sync.await_args.kwargs == {"hidden": {"301"}}


def test_poller_skips_a_file_no_puzzle_owns():
    sync, listed = _poller_run(None, [])
    listed.assert_not_awaited()
    sync.assert_not_awaited()


def test_poller_skips_a_file_still_being_created():
    sync, listed = _poller_run(_owner(page=""), [("1", "Template")])
    listed.assert_not_awaited()
    sync.assert_not_awaited()


def test_poller_skips_another_hunts_file():
    sync, _ = _poller_run(_owner(), [("100", "Owner")], hunt_id=99)
    sync.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_skips_tabs_removed_from_the_list():
    svc = _svc()
    owner = _owner()
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb"):
        sdb.ignored_file_tabs.return_value = {"300"}
        changed = await svc.sync_file_tabs(None, make_hunt(), owner, FILE,
                                           [("100", "Owner"), ("300", "scratch")])
    assert changed == [] and owner.additional_sheets == []


@pytest.mark.asyncio
async def test_removing_a_solver_tab_unlists_it_and_keeps_the_google_tab():
    svc = _svc()
    solver = _extra(5, "300", "scratch", name="scratch", solver_tab=True)
    bot_made = _extra(6, "200", "anagrams (Owner)", name="anagrams")
    owner = _owner(extras=[solver, bot_made])
    cog = MagicMock()
    cog.delete_sheet = AsyncMock()
    cog.spreadsheet_of.return_value = FILE
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch.object(svc, "_gsheet_cog", return_value=cog):
        await svc._delete_additional_sheet(make_hunt(), owner, solver)
        cog.delete_sheet.assert_not_awaited()
        sdb.ignore_file_tab.assert_called_once_with(FILE, "300")
        sdb.delete.assert_called_once_with(5)
        await svc._delete_additional_sheet(make_hunt(), owner, bot_made)
    cog.delete_sheet.assert_awaited_once_with("200", FILE)
    sdb.ignore_file_tab.assert_called_once()   # not again for the bot-made one
    assert owner.additional_sheets == []


@pytest.mark.asyncio
async def test_sync_never_lists_hidden_or_template_tabs():
    svc = _svc()
    owner = _owner()
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb"):
        sdb.ignored_file_tabs.return_value = set()
        await svc.sync_file_tabs(
            None, make_hunt(), owner, FILE,
            [("100", "Owner"), ("400", "Tab template"), ("401", "secret"), ("402", "scratch")],
            hidden={"401"})
    assert [s.google_page_id for s in owner.additional_sheets] == ["402"]

