"""POST /api/tag_groups/<id>/make-target: the dashboard twin of !make_target."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt, make_hunt_ctx, make_round, make_web_app,
                            start_patches, stop_patches)


@asynccontextmanager
async def _noop_lock(_ids):
    yield


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.make_group_target = AsyncMock(return_value=(make_round(id=5), "kept 2 as feeds", None))
    cog.service.refresh_matching_tab_safe = AsyncMock()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    group = make_round(id=5, name="Old")
    rdb = MagicMock(); rdb.get_by_attr.return_value = group
    puzzle = MagicMock(id=9)
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    pdb.get_by_attr.return_value = puzzle
    hdb = MagicMock(); hdb.get_by_attr.return_value = make_hunt()
    audit = AsyncMock()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.web.actions.puzzles_lock", _noop_lock),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(app=app, client=app.test_client(), cog=cog, rdb=rdb, pdb=pdb,
                              group=group, puzzle=puzzle, audit=audit)
    finally:
        stop_patches(patches)


URL = "/api/tag_groups/5/make-target"


@pytest.mark.asyncio
async def test_make_target_calls_service_with_choice(web):
    resp = await web.client.post(
        URL, json={"puzzle_id": 9, "type": "Round", "old_target": "remove", "expected_target_id": None})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body == {"ok": True, "summary": "kept 2 as feeds"}
    web.cog.service.make_group_target.assert_awaited_once()
    call = web.cog.service.make_group_target.await_args
    assert call.args[2] is web.group and call.args[3] is web.puzzle
    assert call.kwargs == {"new_type": "Metapuzzle", "old_target": "remove"}
    assert "old_target=remove" in web.audit.await_args.kwargs["detail"]
    assert web.audit.await_args.args[0] == "make_group_target"


@pytest.mark.asyncio
async def test_make_target_defaults_to_keep_and_no_type(web):
    resp = await web.client.post(URL, json={"puzzle_id": 9, "expected_target_id": None})
    assert resp.status_code == 200
    assert web.cog.service.make_group_target.await_args.kwargs == {
        "new_type": None, "old_target": "keep"}


@pytest.mark.asyncio
async def test_make_target_accepts_delete_old_target(web):
    resp = await web.client.post(
        URL, json={"puzzle_id": 9, "old_target": "delete", "expected_target_id": None})
    assert resp.status_code == 200
    assert web.cog.service.make_group_target.await_args.kwargs == {
        "new_type": None, "old_target": "delete"}
    assert "old_target=delete" in web.audit.await_args.kwargs["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["destroy", "DELETE", 1, None])
async def test_make_target_rejects_bad_old_target_without_calling_service(web, bad):
    resp = await web.client.post(URL, json={"puzzle_id": 9, "old_target": bad, "expected_target_id": None})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "invalid_old_target"
    web.cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_maps_runtime_error_400(web):
    web.cog.service.make_group_target = AsyncMock(side_effect=RuntimeError("type_needed"))
    resp = await web.client.post(URL, json={"puzzle_id": 9, "expected_target_id": None})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "type_needed"
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_sheet_warning_200(web):
    from bot.core.errors import SheetRefreshError
    web.cog.service.make_group_target = AsyncMock(
        side_effect=SheetRefreshError(failed_group_ids=[5], failed_puzzle_ids=()))
    resp = await web.client.post(URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": None})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["ok"] is True and body["sheet_warning"]
    web.audit.assert_awaited_once()


@pytest.mark.asyncio
async def test_make_target_http_error_is_a_warning_not_a_500(web):
    from googleapiclient.errors import HttpError
    web.cog.service.make_group_target = AsyncMock(
        side_effect=HttpError(MagicMock(status=503), b"down"))
    resp = await web.client.post(URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": None})
    assert resp.status_code == 200
    assert "sheet_warning" in await resp.get_json()


@pytest.mark.asyncio
async def test_make_target_route_rereads_under_lock(web):
    """The service gets the group and puzzle as re-read under the lock, not the
    copies read before waiting, so the second click sees already_target."""
    stale = make_round(id=5, name="G")
    fresh = make_round(id=5, name="G", target_puzzle_id=9)
    web.rdb.get_by_attr.side_effect = [stale, fresh, stale, fresh]
    web.cog.service.make_group_target = AsyncMock(
        side_effect=[(fresh, "done", None), RuntimeError("already_target")])
    # expected 9: the target the (second) modal showed; the first request's
    # under-lock read already sees it, so neither is a stale choice.
    first = await web.client.post(
        URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": 9})
    second = await web.client.post(
        URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": 9})
    assert first.status_code == 200
    assert second.status_code == 400
    assert (await second.get_json())["error"] == "already_target"
    for call in web.cog.service.make_group_target.await_args_list:
        assert call.args[2] is fresh
        assert call.args[3] is web.puzzle


@pytest.mark.asyncio
async def test_make_target_missing_puzzle_is_404(web):
    web.pdb.get_by_attr.return_value = None
    resp = await web.client.post(URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": None})
    assert resp.status_code == 404
    assert (await resp.get_json())["error"] == "puzzle_not_found"
    web.cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_missing_group_is_404(web):
    web.rdb.get_by_attr.return_value = None
    resp = await web.client.post(URL, json={"puzzle_id": 9, "expected_target_id": None})
    assert resp.status_code == 404
    assert (await resp.get_json())["error"] == "round_not_found"


@pytest.mark.asyncio
async def test_make_target_requires_organiser(web):
    with patch("bot.web.actions.require_organiser",
               AsyncMock(return_value=({"error": "insufficient_role"}, 403))):
        resp = await web.client.post(URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": None})
    assert resp.status_code == 403
    web.cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_stale_choice_is_409_without_calling_service(web):
    """The modal showed target 7; under the lock the group's target is 8:
    don't act on a choice about a puzzle the user never saw."""
    web.rdb.get_by_attr.return_value = make_round(id=5, name="G", target_puzzle_id=8)
    resp = await web.client.post(
        URL, json={"puzzle_id": 9, "old_target": "remove", "expected_target_id": 7})
    assert resp.status_code == 409
    assert (await resp.get_json())["error"] == "target_changed"
    web.cog.service.make_group_target.assert_not_awaited()
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_target_gained_since_a_promote_modal_is_409(web):
    # The modal showed no target (null); the group has gained one since.
    web.rdb.get_by_attr.return_value = make_round(id=5, name="G", target_puzzle_id=8)
    resp = await web.client.post(
        URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": None})
    assert resp.status_code == 409
    web.cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("target, expected", [(7, 7), (0, None)])
async def test_make_target_unchanged_target_proceeds(web, target, expected):
    group = make_round(id=5, name="G", target_puzzle_id=target)
    web.rdb.get_by_attr.return_value = group
    resp = await web.client.post(
        URL, json={"puzzle_id": 9, "type": "Metapuzzle", "expected_target_id": expected})
    assert resp.status_code == 200
    assert web.cog.service.make_group_target.await_args.args[2] is group


@pytest.mark.asyncio
async def test_make_target_rejects_a_non_int_expected_target(web):
    resp = await web.client.post(URL, json={"puzzle_id": 9, "expected_target_id": "7"})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "invalid_expected_target_id"
    web.cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("deleted", [True, False])
async def test_make_target_reports_the_delete_outcome(web, deleted):
    from bot.core.puzzle_service import OldTargetDeletion
    note = "Old was deleted." if deleted else "Old could not be deleted; retry."
    web.cog.service.make_group_target = AsyncMock(
        return_value=(web.group, "", OldTargetDeletion(deleted, note)))
    resp = await web.client.post(URL, json={"puzzle_id": 9, "old_target": "delete", "expected_target_id": None})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["ok"] is True
    assert body["deleted"] is deleted and body["delete_note"] == note
    web.audit.assert_awaited_once()


@pytest.mark.asyncio
async def test_make_target_delete_outcome_on_sheet_warning(web):
    from bot.core.errors import SheetRefreshError
    from bot.core.puzzle_service import OldTargetDeletion
    exc = SheetRefreshError(failed_group_ids=[5])
    exc.old_target_deletion = OldTargetDeletion(False, "Old could not be deleted; retry.")
    web.cog.service.make_group_target = AsyncMock(side_effect=exc)
    resp = await web.client.post(URL, json={"puzzle_id": 9, "old_target": "delete", "expected_target_id": None})
    body = await resp.get_json()
    assert resp.status_code == 200 and body["sheet_warning"]
    assert body["deleted"] is False


@pytest.mark.asyncio
async def test_make_target_no_delete_outcome_without_a_delete(web):
    resp = await web.client.post(URL, json={"puzzle_id": 9, "expected_target_id": None})
    body = await resp.get_json()
    assert "deleted" not in body and "delete_note" not in body


@pytest.mark.asyncio
async def test_make_target_without_expected_target_id_is_400(web):
    """The dashboard always sends the target its modal showed (null: none), and
    the stale-choice guard only works when it does: a body without it is
    refused, not run unchecked."""
    web.rdb.get_by_attr.return_value = make_round(id=5, name="G", target_puzzle_id=8)
    resp = await web.client.post(URL, json={"puzzle_id": 9, "old_target": "remove"})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "invalid_expected_target_id"
    web.cog.service.make_group_target.assert_not_awaited()
