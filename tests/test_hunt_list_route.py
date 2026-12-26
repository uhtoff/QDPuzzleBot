"""GET /api/hunts: each visible hunt's card data (solved count, start and end)."""
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches

GUILDS = {5: {"guild_snowflake": 500, "guild_name": "Team"}}
START, END = 1_800_000_000, 1_800_172_800


def _row(id, uid, *, archived=0, guild_id=5, start=None, end=None):
    return {"id": id, "uid": uid, "name": uid, "url": "", "guild_id": guild_id, "role_id": 0,
            "archived": archived, "team_name": None, "start_time": None, "solve_time": None,
            "start_timestamp": start, "end_timestamp": end}


@pytest.fixture
def listing():
    app = make_web_app("api")
    progress = AsyncMock(return_value={1: (10, 21), 2: (34, 36)})
    rows = [_row(1, "RUNNING", start=START, end=END), _row(2, "OLD", archived=1),
            _row(3, "EMPTY"), _row(4, "ELSEWHERE", guild_id=6)]
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({500}, {}))),
        patch("bot.web.api.data.get_guilds_map", AsyncMock(return_value=GUILDS)),
        patch("bot.web.api.data.get_all_hunts", AsyncMock(return_value=rows)),
        patch("bot.web.api.data.get_hunt_progress", progress),
    ]
    start_patches(patches)
    try:
        yield app.test_client(), progress
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_each_visible_hunt_carries_its_own_count_and_dates(listing):
    client, _ = listing
    body = await (await client.get("/api/hunts")).get_json()
    active = {h["uid"]: h for h in body["active"]}
    old = {h["uid"]: h for h in body["archived"]}
    assert set(active) == {"RUNNING", "EMPTY"} and set(old) == {"OLD"}
    assert (active["RUNNING"]["solved"], active["RUNNING"]["total"]) == (10, 21)
    assert (old["OLD"]["solved"], old["OLD"]["total"]) == (34, 36)
    assert (active["RUNNING"]["start_timestamp"], active["RUNNING"]["end_timestamp"]) == (START, END)
    assert (old["OLD"]["start_timestamp"], old["OLD"]["end_timestamp"]) == (None, None)


@pytest.mark.asyncio
async def test_a_hunt_with_no_puzzles_reads_nought_of_nought(listing):
    client, _ = listing
    body = await (await client.get("/api/hunts")).get_json()
    empty = next(h for h in body["active"] if h["uid"] == "EMPTY")
    assert (empty["solved"], empty["total"]) == (0, 0)


@pytest.mark.asyncio
async def test_only_visible_hunts_are_counted(listing):
    """ELSEWHERE is on a server this person is not in: it is not listed, and its id is
    never sent to be counted."""
    client, progress = listing
    await client.get("/api/hunts")
    progress.assert_awaited_once_with([1, 2, 3])


def test_hunt_to_json_defaults_to_nought_of_nought_and_no_dates():
    from bot.web.data import hunt_to_json
    row = {"uid": "U", "name": "H", "url": "", "archived": 0, "guild_id": 5,
           "start_time": None, "solve_time": None}
    out = hunt_to_json(row, {})
    assert (out["solved"], out["total"], out["start_timestamp"], out["end_timestamp"]) == (0, 0, None, None)
    out = hunt_to_json({**row, "start_timestamp": START, "end_timestamp": END}, {}, (3, 5))
    assert (out["solved"], out["total"], out["start_timestamp"], out["end_timestamp"]) == (3, 5, START, END)
