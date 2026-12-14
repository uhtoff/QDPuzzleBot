"""DELETE /api/puzzles/<id>/minis.

The route's except-clause ORDER is load-bearing (M35). `SheetRefreshError`
subclasses `RuntimeError`, and the route catches both. If the two clauses are ever
swapped, a benign stale-sheet warning is reported as a 400 `no_minis` for an
operation that in fact SUCCEEDED -- the minis are already gone by then.

Both sibling routes have this contract route-tested (tests/test_delete_mini_web.py,
tests/test_change_group_type_web.py). The old POST /remove-minimeta and
/make-minimeta paths are gone.

The archived case is here too because this is one of the routes moved onto the
shared _route_ctx prologue: it checks that migration kept the guard.
"""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from tests.conftest import (make_hunt, make_hunt_ctx, make_puzzle, make_web_app,
                            start_patches, stop_patches)


@asynccontextmanager
async def _noop_lock(_id):
    yield


def _web(remove_side_effect=None, archived=False, organiser=True, deleted=3):
    cog = MagicMock()
    cog.service.delete_minis = AsyncMock(side_effect=remove_side_effect, return_value=deleted)
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)

    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=9)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle",
              AsyncMock(return_value=(make_hunt_ctx(archived=archived), None))),
        patch("bot.web.actions.require_organiser",
              AsyncMock(return_value=None if organiser else ({"error": "forbidden"}, 403))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    start_patches(patches)
    return SimpleNamespace(app=app, client=app.test_client(), cog=cog, patches=patches)


async def _post(web, method="DELETE", path="/api/puzzles/9/minis"):
    try:
        resp = await web.client.open(path, method=method)
        return resp, await resp.get_json()
    finally:
        stop_patches(web.patches)


@pytest.mark.asyncio
async def test_a_stale_sheet_is_a_warning_not_a_400():
    """Swap the two except clauses and this becomes 400 not_minimeta for an
    operation that succeeded. That is the whole finding."""
    error = SheetRefreshError(failed_group_ids=[5])
    error.deleted = 3
    resp, body = await _post(_web(remove_side_effect=error))

    assert resp.status_code == 200, body
    assert body["ok"] is True
    assert "sheet_warning" in body
    assert body["deleted"] == 3
    assert "5" in body["sheet_warning"]


@pytest.mark.asyncio
async def test_a_puzzle_with_no_minis_is_a_400():
    """The keeper. Without it, deleting the RuntimeError clause entirely would
    pass the test above -- the pair is what pins the ORDER rather than the mere
    presence of one handler."""
    resp, body = await _post(_web(remove_side_effect=RuntimeError("no_minis")))

    assert resp.status_code == 400
    assert body["error"] == "no_minis"


@pytest.mark.asyncio
async def test_a_clean_removal_carries_no_warning():
    resp, body = await _post(_web())

    assert resp.status_code == 200
    assert body == {"ok": True, "deleted": 3}


@pytest.mark.asyncio
async def test_an_archived_hunt_is_refused_before_anything_is_removed():
    """Also a check on the _route_ctx migration: this route is one of the
    fifteen moved onto the shared prologue."""
    web = _web(archived=True)
    resp, body = await _post(web)

    assert resp.status_code == 403
    assert body["error"] == "hunt_archived"
    web.cog.service.delete_minis.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_count_is_what_the_service_deleted_and_the_pin_and_audit_follow():
    web = _web(deleted=2)
    audit = web.patches[3].new  # bot.web.actions._audit
    resp, body = await _post(web)

    assert body == {"ok": True, "deleted": 2}
    web.cog.service.delete_minis.assert_awaited_once()
    web.cog.web_refresh_info.assert_awaited_once()
    audit.assert_awaited_once()
    assert audit.await_args.args == ("delete_minis",)


@pytest.mark.asyncio
async def test_a_non_organiser_is_refused_and_nothing_is_deleted():
    web = _web(organiser=False)
    resp, body = await _post(web)

    assert resp.status_code == 403
    web.cog.service.delete_minis.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", [
    ("POST", "/api/puzzles/9/remove-minimeta"),
    ("POST", "/api/puzzles/9/make-minimeta"),
])
async def test_the_old_routes_are_gone(method, path):
    web = _web()
    resp, _ = await _post(web, method, path)

    assert resp.status_code in (404, 405)
    web.cog.service.delete_minis.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_all_holds_the_puzzles_lock_and_every_minis():
    """The parent's lock, so nobody adds a mini meanwhile, and each mini's, so no
    answer write to one runs inside its delete (user, 2026-12-13)."""
    from bot.core.locks import _PUZZLE_LOCKS
    web = _web()
    held = []

    async def delete(*a):
        held.append([_PUZZLE_LOCKS[i].locked() for i in (9, 21, 22, 23)])
        return 2
    web.cog.service.delete_minis = AsyncMock(side_effect=delete)
    with patch("bot.store.PuzzleJsonDb.get_minis",
               MagicMock(return_value=[make_puzzle(id=21, mini_of=9), make_puzzle(id=22, mini_of=9)])):
        resp, body = await _post(web)
    assert resp.status_code == 200, body
    assert held == [[True, True, True, False]]         # 23 is nobody's mini here
    assert not any(_PUZZLE_LOCKS[i].locked() for i in (9, 21, 22))
