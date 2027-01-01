"""GET /api/puzzles/by-sheet: which puzzle does a Google Sheets URL belong to."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches

HUNT = {"id": 4, "uid": "huntuid1", "guild_id": 7, "archived": 0, "sheet_mode": "files",
        "google_sheet_id": "LIVE", "solved_sheet_id": "SOLVED"}
PUZZLE = {"id": 9, "name": "Cube", "url": "https://hunt.example/puzzles/cube", "channel_id": 555, "solved": 0, "mini_of": None,
          "hunt_id": 4, "google_sheet_id": "", "google_page_id": "123", "on_solved_sheet": 0}


@asynccontextmanager
async def _client(*, found=(PUZZLE, HUNT), visible=True, bridge=True, logged_in=True):
    app = make_web_app("api")
    lookup = AsyncMock(return_value=None if found is None else {"puzzle": found[0], "hunt": found[1]})
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}} if logged_in else {}),
        patch("bot.web.api.data.find_puzzle_by_sheet", lookup),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={7: {"guild_snowflake": 777}})),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda *a: visible),
        patch("bot.web.api.config.web_bridge_enabled", bridge),
    ]
    start_patches(patches)
    try:
        client = app.test_client()
        client.lookup = lookup
        yield client
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_lookup_returns_visible_puzzle_and_bridge_flag():
    async with _client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123")
        body = await resp.get_json()
        assert resp.status_code == 200
        assert body["bridge_enabled"] is True
        assert body["puzzle"] == {
            "id": 9, "name": "Cube", "solved": False, "channel_id": "555",
            "discord_url": "https://discord.com/channels/777/555",
            "sheet_url": body["puzzle"]["sheet_url"],
            "page_url": "https://hunt.example/puzzles/cube", "hunt_uid": "huntuid1",
            # "tabs", where this said "files" until stage 2 (2026-12-24): the
            # fixture's puzzle is a tab of the hunt's spreadsheet LIVE (no file
            # of its own, and its sheet_url below is on LIVE), and sheet_mode is
            # now this puzzle's answer, not the hunt's mode. The "files" answer
            # is pinned in test_the_lookup_says_how_to_match_this_puzzles_tab.
            "hunt_archived": False, "sheet_mode": "tabs", "on_solved_sheet": False,
            "hunt_sheet_url": None}
        assert "LIVE" in body["puzzle"]["sheet_url"] and "gid=123" in body["puzzle"]["sheet_url"]
        c.lookup.assert_awaited_once_with("LIVE", 123)


@pytest.mark.asyncio
async def test_lookup_says_when_the_puzzle_is_on_the_solved_spreadsheet():
    # Extension Close solved may close the last tab of a solved spreadsheet, never of the live one.
    async with _client(found=({**PUZZLE, "solved": 1, "on_solved_sheet": 1}, HUNT)) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=SOLVED&gid=123")
        assert (await resp.get_json())["puzzle"]["on_solved_sheet"] is True


@pytest.mark.asyncio
async def test_lookup_puzzle_without_a_page_has_null_page_url():
    async with _client(found=({**PUZZLE, "url": ""}, HUNT)) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123")
        assert (await resp.get_json())["puzzle"]["page_url"] is None


@pytest.mark.asyncio
async def test_lookup_bridge_disabled_and_non_integer_gid_is_absent():
    async with _client(bridge=False) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=abc")
        assert (await resp.get_json())["bridge_enabled"] is False
        c.lookup.assert_awaited_once_with("LIVE", None)


@pytest.mark.asyncio
async def test_lookup_hidden_hunt_is_404():
    async with _client(visible=False) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123")
        assert resp.status_code == 404
        assert await resp.get_json() == {"error": "not_found_or_forbidden"}


@pytest.mark.asyncio
async def test_lookup_unknown_sheet_is_404():
    async with _client(found=None) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=NOPE&gid=1")
        assert resp.status_code == 404
        assert await resp.get_json() == {"error": "not_found_or_forbidden"}


@pytest.mark.asyncio
async def test_lookup_missing_spreadsheet_is_404_without_lookup():
    async with _client() as c:
        resp = await c.get("/api/puzzles/by-sheet?gid=1")
        assert resp.status_code == 404
        c.lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_lookup_requires_login():
    async with _client(logged_in=False) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123")
        assert resp.status_code == 401


# --- GET /api/puzzles/<id>/chat: the drawer's puzzle, for the extension ---

@asynccontextmanager
async def _by_id_client(*, found=(PUZZLE, HUNT), visible=True):
    app = make_web_app("api")
    lookup = AsyncMock(return_value=None if found is None else {"puzzle": found[0], "hunt": found[1]})
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.data.find_puzzle_by_id", lookup),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={7: {"guild_snowflake": 777}})),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda *a: visible),
        patch("bot.web.api.config.web_bridge_enabled", True),
    ]
    start_patches(patches)
    try:
        client = app.test_client()
        client.lookup = lookup
        yield client
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_puzzle_chat_by_id_answers_like_the_sheet_lookup():
    async with _client() as c:
        by_sheet = await (await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123")).get_json()
    async with _by_id_client() as c:
        resp = await c.get("/api/puzzles/9/chat")
        assert resp.status_code == 200
        assert await resp.get_json() == by_sheet
        c.lookup.assert_awaited_once_with(9)


@pytest.mark.asyncio
@pytest.mark.parametrize("kw", [{"visible": False}, {"found": None}])
async def test_puzzle_chat_by_id_hidden_or_unknown_is_404(kw):
    async with _by_id_client(**kw) as c:
        resp = await c.get("/api/puzzles/9/chat")
        assert resp.status_code == 404
        assert await resp.get_json() == {"error": "not_found_or_forbidden"}


# --- ?hunt_sheets=1: the hunt's own spreadsheet answers with its general chat ---

HUNT_ROW = {**HUNT, "name": "Big Hunt", "role_id": 0, "channel_id": 321}


@asynccontextmanager
async def _hunt_sheet_client(*, puzzle_found=None, hunts=(HUNT_ROW,), visible=True):
    """`hunts`: the rows with that google_sheet_id, newest first. `visible`: a bool, or
    a predicate on the hunt row."""
    app = make_web_app("api")
    lookup = AsyncMock(return_value=None if puzzle_found is None
                       else {"puzzle": puzzle_found[0], "hunt": puzzle_found[1]})
    hunt_lookup = AsyncMock(
        side_effect=lambda sid: [h for h in hunts if h["google_sheet_id"] == sid])
    seen = visible if callable(visible) else (lambda h: visible)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.data.find_puzzle_by_sheet", lookup),
        patch("bot.web.api.data.find_hunts_by_sheet", hunt_lookup),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={7: {"guild_snowflake": 777}})),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda h, *a: seen(h)),
        patch("bot.web.api.config.web_bridge_enabled", True),
    ]
    start_patches(patches)
    try:
        client = app.test_client()
        client.hunt_lookup = hunt_lookup
        yield client
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_hunt_sheet_without_flag_is_404_as_before():
    async with _hunt_sheet_client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=77")
        assert resp.status_code == 404
        c.hunt_lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_hunt_sheet_flag_non_puzzle_gid_answers_with_hunt_chat():
    async with _hunt_sheet_client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=77&hunt_sheets=1")
        assert resp.status_code == 200
        body = await resp.get_json()
        c.hunt_lookup.assert_awaited_once_with("LIVE")
    assert body == {"bridge_enabled": True, "puzzle": {
        "id": None, "name": "Big Hunt (general)", "solved": False, "channel_id": "321",
        "discord_url": "https://discord.com/channels/777/321", "sheet_url": None, "page_url": None,
        "hunt_uid": "huntuid1", "hunt_archived": False, "sheet_mode": None,
        "hunt_sheet_url": None, "hunt_chat": True, "hunt_sheet": True}}


@pytest.mark.asyncio
async def test_hunt_sheet_flag_puzzle_gid_still_resolves_to_the_puzzle():
    async with _hunt_sheet_client(puzzle_found=(PUZZLE, HUNT)) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123&hunt_sheets=1")
        body = await resp.get_json()
        assert resp.status_code == 200
        assert body["puzzle"]["id"] == 9 and "hunt_sheet" not in body["puzzle"]
        c.hunt_lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_hunt_sheet_flag_hidden_hunt_is_404():
    # Only THIS hunt is hidden: a route that checked any other hunt (or none)
    # would find it visible and answer 200.
    checked = []

    def visible(h):
        checked.append(h)
        return h["uid"] != HUNT_ROW["uid"]

    async with _hunt_sheet_client(visible=visible) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=77&hunt_sheets=1")
        assert resp.status_code == 404
        assert await resp.get_json() == {"error": "not_found_or_forbidden"}
    assert checked == [HUNT_ROW]


@pytest.mark.asyncio
async def test_hunt_sheet_flag_solved_spreadsheet_is_404():
    async with _hunt_sheet_client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=SOLVED&gid=77&hunt_sheets=1")
        assert resp.status_code == 404
        c.hunt_lookup.assert_awaited_once_with("SOLVED")


@pytest.mark.asyncio
async def test_hunt_sheet_flag_hidden_newer_hunt_does_not_mask_visible_older():
    newer = {**HUNT_ROW, "id": 8, "uid": "newer", "name": "Hidden"}
    async with _hunt_sheet_client(hunts=(newer, HUNT_ROW),
                                  visible=lambda h: h["uid"] != "newer") as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=LIVE&gid=77&hunt_sheets=1")
        assert resp.status_code == 200
        assert (await resp.get_json())["puzzle"]["hunt_uid"] == "huntuid1"


@pytest.mark.asyncio
async def test_find_hunts_by_sheet_matches_the_hunt_spreadsheet_only():
    """The SQL keys on google_sheet_id, never solved_sheet_id, newest first, every
    row (no LIMIT); empty id: no query."""
    from bot.web import data
    fetch = AsyncMock(return_value=[HUNT_ROW])
    with patch("bot.web.data.fetch_all", fetch):
        assert await data.find_hunts_by_sheet("") == []
        fetch.assert_not_awaited()
        assert await data.find_hunts_by_sheet("LIVE") == [HUNT_ROW]
    sql, params = fetch.await_args.args
    where = sql.split("WHERE", 1)[1]
    assert "google_sheet_id = %s" in where and "solved_sheet_id" not in where
    assert "ORDER BY id DESC" in where and "LIMIT" not in where
    assert "channel_id" in sql and params == ("LIVE",)


# --- sheet_mode is one puzzle's answer, not the hunt's (sheet engine stage 2) ---

@pytest.mark.asyncio
@pytest.mark.parametrize("hunt_mode,sheet_id,file_kind,expected", [
    ("files", "CUBEFILE", "own", "files"),      # a file of its own: match the spreadsheet
    ("tabs", "CUBEFILE", "own", "files"),       # ... whatever the hunt's mode says
    ("files", "PLUMFILE", "group", "tabs"),     # a group's file: match the tab too
    ("files", "", "hunt", "tabs"),              # a tab of the hunt's spreadsheet in a files hunt
    ("tabs", "", "hunt", "tabs"),
    ("tabs", "", "solved", "tabs"),
])
async def test_the_lookup_says_how_to_match_this_puzzles_tab(hunt_mode, sheet_id, file_kind, expected):
    hunt = {**HUNT, "sheet_mode": hunt_mode}
    puzzle = {**PUZZLE, "google_sheet_id": sheet_id}
    app = make_web_app("api")
    lookup = AsyncMock(return_value={"puzzle": puzzle, "hunt": hunt, "file_kind": file_kind})
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.data.find_puzzle_by_sheet", lookup),
        patch("bot.web.api.data.get_guilds_map", AsyncMock(return_value={7: {"guild_snowflake": 777}})),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda *a: True),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().get("/api/puzzles/by-sheet?spreadsheet=X&gid=123")
        body = await resp.get_json()
    finally:
        stop_patches(patches)
    assert resp.status_code == 200
    assert body["puzzle"]["sheet_mode"] == expected


# --- an old address (sheet engine stage 3): opt-in with moved=1 -----------------

NEW_URL = "https://docs.google.com/spreadsheets/d/NEWFILE/edit#gid=1011"


@asynccontextmanager
async def _moved_client(*, moved=(PUZZLE, HUNT), visible=True, hunts=()):
    """Nothing lives at the address asked for; find_moved_sheet knows where it went."""
    async with _client(found=None, visible=visible) as c:
        answer = None if moved is None else {"puzzle": moved[0], "hunt": moved[1],
                                             "moved_to": NEW_URL}
        patches = [
            patch("bot.web.api.data.find_moved_sheet", AsyncMock(return_value=answer)),
            patch("bot.web.api.data.find_hunts_by_sheet", AsyncMock(return_value=list(hunts))),
        ]
        c.moved_lookup = patches[0].start()
        c.hunt_lookup = patches[1].start()
        try:
            yield c
        finally:
            stop_patches(patches)


@pytest.mark.asyncio
async def test_an_old_address_is_answered_with_the_puzzle_and_where_it_went():
    async with _moved_client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=OLD&gid=11&moved=1")
        body = await resp.get_json()
        assert resp.status_code == 200
        assert body["moved"] is True
        assert body["moved_to"] == NEW_URL
        assert body["puzzle"]["id"] == 9
        c.moved_lookup.assert_awaited_once_with("OLD", 11)


@pytest.mark.asyncio
async def test_no_moved_flag_keeps_the_old_reply():
    async with _moved_client() as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=OLD&gid=11")
        assert resp.status_code == 404
        c.moved_lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_puzzle_found_where_it_is_carries_no_moved_keys():
    async with _client() as c:
        with patch("bot.web.api.data.find_moved_sheet", AsyncMock()) as moved_lookup:
            body = await (await c.get(
                "/api/puzzles/by-sheet?spreadsheet=LIVE&gid=123&moved=1")).get_json()
        assert "moved" not in body and "moved_to" not in body
        moved_lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_moved_reply_is_hidden_from_someone_who_cannot_see_the_hunt():
    async with _moved_client(visible=False) as c:
        resp = await c.get("/api/puzzles/by-sheet?spreadsheet=OLD&gid=11&moved=1")
        assert resp.status_code == 404
        assert "moved_to" not in (await resp.get_json())


@pytest.mark.asyncio
async def test_an_old_tab_of_the_hunts_spreadsheet_is_sent_on_not_given_the_hunt_chat():
    """The moved answer is tried before the hunt-sheet fallback: the old gid is
    in the hunt's own spreadsheet, which would otherwise answer 'general'."""
    async with _moved_client(hunts=(HUNT_ROW,)) as c:
        body = await (await c.get(
            "/api/puzzles/by-sheet?spreadsheet=LIVE&gid=11&moved=1&hunt_sheets=1")).get_json()
        assert body["moved"] is True
        assert body["puzzle"]["id"] == 9
        c.hunt_lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_with_nothing_moved_the_hunt_sheet_fallback_still_answers():
    async with _moved_client(moved=None, hunts=(HUNT_ROW,)) as c:
        body = await (await c.get(
            "/api/puzzles/by-sheet?spreadsheet=LIVE&gid=11&moved=1&hunt_sheets=1")).get_json()
        assert body["puzzle"]["hunt_chat"] is True
        assert "moved" not in body
