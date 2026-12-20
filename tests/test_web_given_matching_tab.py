"""DELETE /api/puzzles/<id>/sheets/<sheet_id> refuses a puzzle's given matching tab."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from contextlib import asynccontextmanager

import pytest

from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


@asynccontextmanager
async def _noop_lock(_id):
    yield


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.remove_sheet = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=9)
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, audit=audit)
    finally:
        stop_patches(patches)


async def test_matching_tab_is_refused_with_400_and_no_audit(web):
    web.cog.service.remove_sheet.side_effect = RuntimeError("matching_sheet")
    resp = await web.client.delete("/api/puzzles/9/sheets/22")
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "matching_sheet"}
    assert web.cog.service.remove_sheet.await_args.args[2] == 22
    web.audit.assert_not_awaited()
    web.cog.web_refresh_info.assert_not_awaited()


async def test_an_ordinary_sheet_is_still_removed(web):
    resp = await web.client.delete("/api/puzzles/9/sheets/21")
    assert resp.status_code == 200
    assert web.cog.service.remove_sheet.await_args.args[2] == 21
    web.audit.assert_awaited_once()


async def test_other_refusals_stay_404(web):
    web.cog.service.remove_sheet.side_effect = RuntimeError("sheet_not_found")
    resp = await web.client.delete("/api/puzzles/9/sheets/21")
    assert resp.status_code == 404
