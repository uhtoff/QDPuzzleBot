"""Unlink and delete are two separate things, whoever made the tab (2026-12-27):
unlinking takes a sheet off the list and keeps its Google tab; removing deletes
the tab. A sheet the bot made and one somebody registered behave the same."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from bot.core.puzzle_service import PuzzleService
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import (
    make_cog, make_ctx, make_hunt, make_hunt_ctx, make_puzzle, make_web_app, start_patches,
    stop_patches,
)

FILE = "FILE1"


def _made(**kw):
    return AdditionalSheetData(**{"id": 1, "puzzle_name": "anagrams", "google_page_id": "101",
                                  "google_sheet_id": FILE, "tab_title": "anagrams (Stew)", **kw})


def _registered(**kw):
    return AdditionalSheetData(**{"id": 2, "puzzle_name": "scratch", "google_page_id": "102",
                                  "google_sheet_id": FILE, "tab_title": "scratch (Stew)",
                                  "solver_tab": True, **kw})


def _listed(**kw):
    """One the tab poller listed from the puzzle's own file: name == title."""
    return AdditionalSheetData(**{"id": 3, "puzzle_name": "doodle", "google_page_id": "103",
                                  "google_sheet_id": FILE, "tab_title": "doodle",
                                  "solver_tab": True, **kw})


def _matching():
    return AdditionalSheetData(id=4, puzzle_name="Matching", google_page_id="104",
                               google_sheet_id=FILE, given_matching=True)


@pytest.fixture
def world():
    svc = PuzzleService(MagicMock())
    gsheet = MagicMock(delete_sheet=AsyncMock())
    gsheet.spreadsheet_of.side_effect = lambda sheet: sheet.google_sheet_id
    svc._refresh_hunt_pin = AsyncMock()
    svc._archive_hunt_sheet_thread = AsyncMock()
    puzzle = make_puzzle(id=9, name="Stew")
    puzzle.additional_sheets = [_made(), _registered(), _listed(), _matching()]
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
         patch.object(svc, "_gsheet_cog", return_value=gsheet):
        yield SimpleNamespace(svc=svc, gsheet=gsheet, sdb=sdb, puzzle=puzzle, hunt=make_hunt(id=10))


# ------------------------------------------------------------- a puzzle's sheets

@pytest.mark.parametrize("sheet_id, page", [(1, "101"), (2, "102")])
async def test_unlink_keeps_the_tab_whoever_made_it(world, sheet_id, page):
    await world.svc.unlink_sheet(world.hunt, world.puzzle, sheet_id)
    world.gsheet.delete_sheet.assert_not_awaited()
    world.sdb.ignore_file_tab.assert_called_once_with(FILE, page)   # or the poller lists it again
    world.sdb.delete.assert_called_once_with(sheet_id)
    assert sheet_id not in [s.id for s in world.puzzle.additional_sheets]
    assert len(world.puzzle.additional_sheets) == 3


@pytest.mark.parametrize("sheet_id, page", [(1, "101"), (2, "102")])
async def test_remove_deletes_the_tab_whoever_made_it(world, sheet_id, page):
    await world.svc.remove_sheet(world.hunt, world.puzzle, sheet_id)
    world.gsheet.delete_sheet.assert_awaited_once_with(page, FILE)
    world.sdb.ignore_file_tab.assert_not_called()
    world.sdb.delete.assert_called_once_with(sheet_id)


async def test_a_tab_listed_by_itself_can_be_unlinked_but_not_deleted(world):
    with pytest.raises(RuntimeError, match="^solver_tab$"):
        await world.svc.remove_sheet(world.hunt, world.puzzle, 3)
    world.gsheet.delete_sheet.assert_not_awaited()
    world.sdb.delete.assert_not_called()
    await world.svc.unlink_sheet(world.hunt, world.puzzle, 3)
    world.sdb.delete.assert_called_once_with(3)


async def test_unlink_refuses_the_matching_tab_and_an_unknown_sheet(world):
    with pytest.raises(RuntimeError, match="^matching_sheet$"):
        await world.svc.unlink_sheet(world.hunt, world.puzzle, 4)
    with pytest.raises(RuntimeError, match="^sheet_not_found$"):
        await world.svc.unlink_sheet(world.hunt, world.puzzle, 99)
    world.sdb.delete.assert_not_called()


async def test_unlink_by_number_takes_the_one_at_that_number(world):
    await world.svc.unlink_sheet_by_index(world.hunt, world.puzzle, 2)
    world.sdb.delete.assert_called_once_with(2)
    for number in (0, 9):
        with pytest.raises(IndexError):
            await world.svc.unlink_sheet_by_index(world.hunt, world.puzzle, number)


# ------------------------------------------------------- the hunt's working sheets

async def test_the_hunts_sheets_follow_the_same_rule(world):
    world.sdb.get_by_hunt.return_value = [_made(), _registered()]
    for sheet_id in (1, 2):
        await world.svc.unlink_hunt_sheet(world.hunt, sheet_id)
    world.gsheet.delete_sheet.assert_not_awaited()
    assert world.svc._archive_hunt_sheet_thread.await_count == 2
    assert world.svc._refresh_hunt_pin.await_count == 2
    for sheet_id in (1, 2):
        await world.svc.remove_hunt_sheet(world.hunt, sheet_id)
    assert [c.args[0] for c in world.gsheet.delete_sheet.await_args_list] == ["101", "102"]
    await world.svc.unlink_hunt_sheet_by_index(world.hunt, 2)
    assert world.sdb.delete.call_args.args == (2,)
    with pytest.raises(IndexError):
        await world.svc.unlink_hunt_sheet_by_index(world.hunt, 3)
    with pytest.raises(RuntimeError, match="^sheet_not_found$"):
        await world.svc.unlink_hunt_sheet(world.hunt, 99)


# ----------------------------------------------------------------------- Discord

def _command_world(puzzle):
    cog = make_cog(puzzle=puzzle, hunt=make_hunt(id=10))
    cog.environment = {}
    for name in ("unlink_sheet_by_index", "remove_sheet_by_index",
                 "unlink_hunt_sheet_by_index", "remove_hunt_sheet_by_index"):
        setattr(cog.service, name, AsyncMock())
    cog.service.get_hunt_sheets = MagicMock(return_value=[_made(), _registered()])
    cog.info = AsyncMock()
    return cog, make_ctx()


async def test_the_command_unlinks_a_puzzles_sheet_and_says_the_tab_stays():
    puzzle = make_puzzle(id=9)
    puzzle.additional_sheets = [_made(), _registered()]
    cog, ctx = _command_world(puzzle)
    await Puzzles.unlink_sheet(cog, ctx, 2)
    assert cog.service.unlink_sheet_by_index.await_args.args[1:] == (puzzle, 2)
    cog.service.remove_sheet_by_index.assert_not_awaited()
    cog.info.assert_awaited_once_with(ctx, update=True)
    said = ctx.send.await_args.args[0]
    assert "scratch" in said and "tab is still in the spreadsheet" in said
    await Puzzles.unlink_sheet(cog, ctx, 3)
    assert ":x:" in ctx.send.await_args.args[0]
    assert cog.service.unlink_sheet_by_index.await_count == 1


async def test_the_command_unlinks_a_hunt_sheet_outside_a_puzzle():
    cog, ctx = _command_world(None)
    await Puzzles.unlink_sheet(cog, ctx, 1)
    assert cog.service.unlink_hunt_sheet_by_index.await_args.args[1] == 1
    cog.service.remove_hunt_sheet_by_index.assert_not_awaited()
    assert "anagrams" in ctx.send.await_args.args[0]


@pytest.mark.parametrize("command, method, slug, words", [
    ("unlink_sheet", "unlink_sheet_by_index", "matching_sheet", "can't be removed"),
    ("remove_sheet", "remove_sheet_by_index", "solver_tab", "!unlink_sheet"),
])
async def test_a_refusal_is_explained(command, method, slug, words):
    puzzle = make_puzzle(id=9)
    puzzle.additional_sheets = [_listed()]
    cog, ctx = _command_world(puzzle)
    getattr(cog.service, method).side_effect = RuntimeError(slug)
    await getattr(Puzzles, command)(cog, ctx, 1)
    said = ctx.send.await_args.args[0]
    assert said.startswith(":x:") and words in said
    cog.info.assert_not_awaited()


# --------------------------------------------------------------------- dashboard

@pytest.fixture
def web():
    held = []

    def lock(kind):
        @asynccontextmanager
        async def cm(key):
            held.append((kind, key))
            yield
        return cm
    cog = MagicMock()
    for name in ("unlink_sheet", "remove_sheet", "unlink_hunt_sheet", "remove_hunt_sheet"):
        setattr(cog.service, name, AsyncMock())
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)
    ctx = make_hunt_ctx()
    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=9)
    audit = AsyncMock()
    gate = AsyncMock(return_value=None)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", gate),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions.puzzle_lock", lock("puzzle")),
        patch("bot.web.actions.hunt_sheet_lock", lock("hunt")),
        patch("bot.store.HuntJsonDb", MagicMock()),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), service=cog.service, cog=cog, audit=audit,
                              gate=gate, held=held, hunt_id=ctx["hunt"]["id"])
    finally:
        stop_patches(patches)


async def test_the_puzzle_route_unlinks_under_the_puzzles_lock(web):
    res = await web.client.post("/api/puzzles/9/sheets/21/unlink")
    assert res.status_code == 200
    assert web.service.unlink_sheet.await_args.args[2] == 21
    web.service.remove_sheet.assert_not_awaited()
    web.cog.web_refresh_info.assert_awaited_once()
    assert web.held == [("puzzle", 9)]
    assert web.audit.await_args.args[0] == "unlink_sheet"


async def test_the_hunt_route_unlinks_under_the_hunts_sheet_lock(web):
    res = await web.client.post("/api/hunts/U1/sheets/7/unlink")
    assert res.status_code == 200
    assert web.service.unlink_hunt_sheet.await_args.args[1] == 7
    web.service.remove_hunt_sheet.assert_not_awaited()
    assert web.held == [("hunt", web.hunt_id)]
    assert web.audit.await_args.args[0] == "unlink_hunt_sheet"


@pytest.mark.parametrize("slug, status", [
    ("matching_sheet", 400), ("solver_tab", 400), ("sheet_not_found", 404)])
async def test_the_puzzle_routes_name_what_was_refused(web, slug, status):
    web.service.unlink_sheet.side_effect = web.service.remove_sheet.side_effect = RuntimeError(slug)
    for res in (await web.client.post("/api/puzzles/9/sheets/21/unlink"),
                await web.client.delete("/api/puzzles/9/sheets/21")):
        assert (res.status_code, await res.get_json()) == (status, {"error": slug})
    web.audit.assert_not_awaited()


async def test_the_routes_are_for_organisers(web):
    web.gate.return_value = ({"error": "insufficient_role"}, 403)
    for path in ("/api/puzzles/9/sheets/21/unlink", "/api/hunts/U1/sheets/7/unlink"):
        assert (await web.client.post(path)).status_code == 403
    web.service.unlink_sheet.assert_not_awaited()
    web.service.unlink_hunt_sheet.assert_not_awaited()
