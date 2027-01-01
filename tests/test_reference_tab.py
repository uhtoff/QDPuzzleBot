"""The hunt's Reference tab: found once by its title, and linked from every chat reply."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from bot.core.puzzle_service import PuzzleService
from bot.store import HuntData
from tests.conftest import make_cog, make_ctx, make_web_app, start_patches, stop_patches


def _tabs(*pairs):
    return {"sheets": [{"properties": {"sheetId": i, "title": t}} for t, i in pairs]}


def _service(*answers):
    gsheet = MagicMock()
    gsheet.sheet_list = AsyncMock(side_effect=list(answers))
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    return PuzzleService(bot), gsheet


def _hunt(hid=10, sheet="SHEET1", page=None):
    return HuntData(id=hid, name=f"H{hid}", google_sheet_id=sheet, reference_sheet_page_id=page)


@pytest.mark.parametrize("title", ["REFERENCE", " Reference "])
async def test_finds_the_tab_by_title_even_with_id_0(title):
    svc, gsheet = _service(_tabs(("Bad Leads", 5), (title, 0)))
    hunt = _hunt()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        assert await svc.ensure_reference_page(hunt) == 0
    gsheet.sheet_list.assert_awaited_once_with("SHEET1")
    hdb.set_reference_page.assert_called_once_with(10, 0)
    assert hunt.reference_sheet_page_id == 0


@pytest.mark.parametrize("hunt", [_hunt(page=0), _hunt(page=7), _hunt(sheet="")])
async def test_no_sheets_call_when_known_or_no_spreadsheet(hunt):
    svc, gsheet = _service()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        assert await svc.ensure_reference_page(hunt) == hunt.reference_sheet_page_id
    gsheet.sheet_list.assert_not_awaited()
    hdb.set_reference_page.assert_not_called()


async def test_no_such_tab_stores_nothing():
    svc, _gsheet = _service(_tabs(("Reference notes", 5)))
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        assert await svc.ensure_reference_page(_hunt()) is None
    hdb.set_reference_page.assert_not_called()


async def test_start_up_visits_only_hunts_that_need_it_and_survives_a_failure():
    svc, gsheet = _service(RuntimeError("quota"), _tabs(("REFERENCE", 3)))
    hunts = [_hunt(1, "A"), _hunt(2, "B", page=0), _hunt(3, ""), _hunt(4, "D")]
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_all_active_with_guild.return_value = [(h, 1) for h in hunts]   # unarchived only
        assert await svc.record_reference_pages() == 1
    assert [c.args[0] for c in gsheet.sheet_list.await_args_list] == ["A", "D"]
    hdb.set_reference_page.assert_called_once_with(4, 3)


async def test_start_up_never_raises():
    svc, _gsheet = _service()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_all_active_with_guild.side_effect = RuntimeError("db gone")
        assert await svc.record_reference_pages() == 0


async def _set_sheet(ensure):
    cog = make_cog()
    hunt = _hunt(sheet="OLD", page=7)
    cog.get_settings = lambda ctx: hunt
    cog.save_settings = MagicMock()
    cog.get_channel_type = lambda ctx: "Hunt"
    cog.info = AsyncMock()
    cog.get_hunt = lambda ctx: hunt
    cog.service.notifier.board_changed = AsyncMock()
    seen = []

    async def look(h):
        seen.append((h.google_sheet_id, h.reference_sheet_page_id))
        if ensure:
            raise ensure
    cog.service.ensure_reference_page = look
    ctx = make_ctx()
    ctx.send = AsyncMock()
    ctx.invoked_with = "update_settings"
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb:
        await Puzzles.update_settings.callback(cog, ctx, "google_sheet_id", "NEW")
    return hdb, seen, ctx


@pytest.mark.parametrize("error", [None, RuntimeError("no such file")])
async def test_a_hand_set_spreadsheet_forgets_the_old_tab_and_looks_again(error):
    hdb, seen, ctx = await _set_sheet(error)
    hdb.set_reference_page.assert_called_once_with(10, None)
    assert seen == [("NEW", None)]
    assert ctx.send.await_args.args[0].startswith(":white_check_mark: Updated `google_sheet_id=NEW`")


# --- the replies -----------------------------------------------------------------

def _row(page):
    return {"id": 4, "uid": "U", "name": "Big Hunt", "guild_id": 7, "archived": 0,
            "channel_id": 321, "google_sheet_id": "HSHEET", "solved_sheet_id": "",
            "sheet_mode": "files", "reference_sheet_page_id": page}


PUZ = {"id": 9, "name": "Meta", "url": None, "channel_id": 444, "solved": 0, "mini_of": None,
       "hunt_id": 4, "google_sheet_id": "PS", "google_page_id": "1", "on_solved_sheet": 0}
GROUP = {"id": 1, "name": "Plum", "url": None, "target_puzzle_id": 9}


@pytest.mark.parametrize("page, ends", [(0, "/d/HSHEET/edit#gid=0"), (None, None)])
@pytest.mark.parametrize("path, chat", [
    ("/api/puzzles/9/chat", 1), ("/api/hunts/U/chat", 1),
    ("/api/puzzles/by-sheet?spreadsheet=PS", 1),
    ("/api/puzzles/by-sheet?spreadsheet=HSHEET&hunt_sheets=1", 1),
    ("/api/groups/1/chat", 555), ("/api/groups/1/chat", None)])
async def test_every_chat_reply_links_the_reference_tab(path, chat, page, ends):
    hunt = _row(page)
    found = {"puzzle": PUZ, "hunt": hunt, "file_kind": "own"}
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda *a: True),
        patch("bot.web.api._maybe_schedule_hunt_share", AsyncMock()),
        *[patch(f"bot.web.api.data.{name}", AsyncMock(return_value=value)) for name, value in {
            "get_guilds_map": {7: {"guild_snowflake": 777}},
            "get_hunt_by_uid": hunt, "find_puzzle_by_id": found,
            "find_puzzle_by_sheet": found if "=PS" in path else None,
            "find_hunts_by_sheet": [hunt],
            "find_group_by_id": {"group": {**GROUP, "chat_channel_id": chat}, "hunt": hunt},
        }.items()]]
    start_patches(patches)
    try:
        resp = await make_web_app("api").test_client().get(path)
        puzzle = (await resp.get_json())["puzzle"]
    finally:
        stop_patches(patches)
    assert "hunt_sheet_url" in puzzle
    assert puzzle["hunt_sheet_url"] == (ends and "https://docs.google.com/spreadsheets" + ends)

