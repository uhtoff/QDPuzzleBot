"""The create endpoints and their gates.

Any guild member can create a PUZZLE: the organiser gate is deliberately absent
from create_puzzle, and these tests hold that open.

Creating a GROUP was levelled to organiser on 2026-08-11 — creating a tag group
is gated like renaming, deleting and retyping one, and matches !round on the bang
edge. test_member_can_create_group inverted accordingly; its sibling puzzle test
is untouched, which is what proves the two did not move together.

Pattern mirrors tests/test_edge_web.py: minimal Quart app, patched auth helpers.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt_ctx, make_puzzle, make_round, make_web_app,
                            start_patches, stop_patches)

_ASYNC_SERVICE_METHODS = [
    "create_puzzle", "create_tag_group", "refresh_matching_tab_safe", "set_source_mode",
]


def _build_cog():
    cog = MagicMock()
    svc = cog.service
    for name in _ASYNC_SERVICE_METHODS:
        setattr(svc, name, AsyncMock())
    puzzle = make_puzzle(id=9, channel_id=100)
    svc.create_puzzle = AsyncMock(return_value=puzzle)
    svc.create_tag_group = AsyncMock(
        return_value=(make_round(id=5, group_code="R1"), puzzle)
    )
    return cog, puzzle


@pytest.fixture
def web():
    cog, puzzle = _build_cog()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        # _visible_hunt_by_uid is patched (NOT _organiser_hunt) — member-level only
        patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb"),
        patch("bot.store.PuzzleJsonDb"),
        patch("bot.store.TagGroupJsonDb"),
    ]
    started = start_patches(patches)
    _hdb, _pdb, _rdb = started[3], started[4], started[5]
    _pdb.get_by_attr.return_value = puzzle
    _pdb.check_duplicates_in_hunt.return_value = False
    _rdb.get_by_attr.return_value = None
    _hdb.get_by_attr.return_value = MagicMock()

    try:
        yield SimpleNamespace(
            app=app, client=app.test_client(), cog=cog, svc=cog.service,
            puzzle=puzzle,
        )
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_member_can_create_puzzle(web):
    """Any member (no organiser role) can POST /api/hunts/<uid>/puzzles."""
    resp = await web.client.post("/api/hunts/U1/puzzles", json={"name": "My Puzzle"})
    assert resp.status_code == 200
    data = await resp.get_json()
    assert data["ok"] is True


@pytest.mark.asyncio
async def test_member_cannot_create_group(web):
    """A member with no organiser role is refused POST /api/hunts/<uid>/metas.

    Was test_member_can_create_group, asserting 200. Inverted deliberately: the
    contract changed, not the test's grip on it — it still fails if the gate is
    dropped, and it now also asserts nothing was created behind the refusal."""
    with patch("bot.web.actions.require_organiser",
               AsyncMock(return_value=({"error": "insufficient_role"}, 403))):
        resp = await web.client.post("/api/hunts/U1/metas", json={"name": "My Round"})
    assert resp.status_code == 403
    web.svc.create_tag_group.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_puzzle_rejects_archived_hunt(web):
    """create_puzzle returns 403 when the hunt is archived."""
    archived_ctx = {"hunt": {"id": 10, "uid": "U1", "archived": True}, "guild_snowflake": "123"}
    with patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(archived_ctx, None))):
        resp = await web.client.post("/api/hunts/U1/puzzles", json={"name": "My Puzzle"})
    assert resp.status_code == 403
    data = await resp.get_json()
    assert data["error"] == "hunt_archived"


@pytest.mark.asyncio
async def test_create_group_rejects_archived_hunt(web):
    """create_meta returns 403 when the hunt is archived."""
    archived_ctx = {"hunt": {"id": 10, "uid": "U1", "archived": True}, "guild_snowflake": "123"}
    with patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(archived_ctx, None))):
        resp = await web.client.post("/api/hunts/U1/metas", json={"name": "My Round"})
    assert resp.status_code == 403
    data = await resp.get_json()
    assert data["error"] == "hunt_archived"


@pytest.mark.asyncio
async def test_create_puzzle_null_guild_snowflake_degrades_gracefully(web):
    """#82: create_puzzle used to call int(ctx["guild_snowflake"]) unconditionally,
    so a hunt whose guild row has a NULL guild_snowflake (unlike every other
    handler in the file) raised TypeError -> 500 instead of degrading to
    guild=None like the rest of the file's handlers."""
    null_ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": None}
    with patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(null_ctx, None))):
        resp = await web.client.post("/api/hunts/U1/puzzles", json={"name": "My Puzzle"})
    assert resp.status_code == 200
    assert web.svc.create_puzzle.call_args[0][0] is None  # guild positional arg


@pytest.mark.asyncio
async def test_create_meta_null_guild_snowflake_degrades_gracefully(web):
    """Same fix as create_puzzle, for its sibling create_meta (#82)."""
    null_ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": None}
    # The organiser gate now sits in front of this route and denies a NULL
    # snowflake outright (user_can_manage returns False without one), which would
    # mask the #82 degradation this test exists to guard. Allow the gate so the
    # assertion below still lands on the guild=None handling, unchanged.
    with patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(null_ctx, None))), \
         patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)):
        resp = await web.client.post("/api/hunts/U1/metas", json={"name": "My Round"})
    assert resp.status_code == 200
    assert web.svc.create_tag_group.call_args[0][0] is None  # guild positional arg
