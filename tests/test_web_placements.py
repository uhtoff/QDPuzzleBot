"""Web API for per-answer placement and "feeds nothing"."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches

URL = "/api/puzzles/9/answers/5/placement"


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


def _group(id, hunt_id=10, target=100 + 0):
    return SimpleNamespace(id=id, hunt_id=hunt_id, target_puzzle_id=target, group_code=f"G{id}")


@pytest.fixture
def web():
    cog = MagicMock()
    for name in ("place_answer", "unplace_answer", "set_feeds_nothing",
                 "refresh_matching_tab_safe"):
        setattr(cog.service, name, AsyncMock())
    cog.service._eligible.return_value = [1, 2]
    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    pdb = MagicMock()
    puzzle = make_puzzle(id=9)
    puzzle.answers = [AnswerData(id=5, answer="A", placements=[1, 2, 3])]
    pdb.get_by_attr.return_value = puzzle
    gdb = MagicMock()
    groups = {"GA": _group(1), "GB": _group(2), "GC": _group(3), "OTHER": _group(7, hunt_id=99)}
    gdb.get_by_attr.side_effect = lambda **kw: (
        groups.get(kw["group_code"]) if "group_code" in kw
        else next((g for g in groups.values() if g.id == kw["id"]), None))
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.TagGroupJsonDb", gdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, pdb=pdb, audit=audit,
                              puzzle=puzzle, groups=groups)
    finally:
        stop_patches(patches)


async def _post(web, body, url=URL):
    resp = await web.client.post(url, json=body)
    return resp.status_code, await resp.get_json()


@pytest.mark.asyncio
async def test_add_and_only_modes_call_place_answer(web):
    for mode, only in (("add", False), ("only", True)):
        web.cog.service.place_answer.reset_mock()
        status, body = await _post(web, {"group_code": "GA", "mode": mode})
        assert (status, body) == (200, {"ok": True})
        args = web.cog.service.place_answer.await_args
        assert args.args[1].id == 1 and args.args[2] == 5
        assert args.kwargs["only"] is only and "guild" in args.kwargs
    web.cog.service.unplace_answer.assert_not_awaited()
    assert web.audit.await_args.args[0] == "answer_placement"
    web.cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_remove_mode_calls_unplace_answer(web):
    status, body = await _post(web, {"group_code": "GB", "mode": "remove"})
    assert (status, body) == (200, {"ok": True})
    args = web.cog.service.unplace_answer.await_args
    assert args.args[1].id == 2 and args.args[2] == 5
    web.cog.service.place_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_unplaces_each_effective_placement_only(web):
    # stored [1, 2, 3]; eligible [1, 2] -> group 3 is not effective
    status, body = await _post(web, {"mode": "clear"})
    assert (status, body) == (200, {"ok": True})
    ids = [c.args[1].id for c in web.cog.service.unplace_answer.await_args_list]
    assert ids == [1, 2]
    # Unassigned at the end: no step may drop a tag (A2, review 2026-11-29).
    assert all(c.kwargs.get("untag_unused") is False
               for c in web.cog.service.unplace_answer.await_args_list)


@pytest.mark.asyncio
async def test_clear_continues_past_a_sheet_refresh_failure(web):
    web.cog.service.unplace_answer.side_effect = [
        SheetRefreshError(failed_group_ids=[1]), None]
    status, body = await _post(web, {"mode": "clear"})
    assert status == 200 and body["ok"] is True and body["sheet_warning"]
    ids = [c.args[1].id for c in web.cog.service.unplace_answer.await_args_list]
    assert ids == [1, 2]


@pytest.mark.asyncio
async def test_clear_with_no_placements_is_a_noop(web):
    web.puzzle.answers[0].placements = []
    status, body = await _post(web, {"mode": "clear"})
    assert (status, body) == (200, {"ok": True})
    web.cog.service.unplace_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_unknown_answer_404(web):
    status, body = await _post(web, {"mode": "clear"}, url="/api/puzzles/9/answers/99/placement")
    assert (status, body["error"]) == (404, "answer_not_found")


@pytest.mark.asyncio
async def test_bad_mode(web):
    for bad in (None, "move", 3):
        status, body = await _post(web, {"group_code": "GA", "mode": bad})
        assert (status, body["error"]) == (400, "bad_mode")


@pytest.mark.asyncio
async def test_bad_group_code(web):
    for mode in ("add", "only", "remove"):
        for body_ in ({"mode": mode}, {"group_code": "NOPE", "mode": mode},
                      {"group_code": "OTHER", "mode": mode}):
            status, body = await _post(web, body_)
            assert (status, body["error"]) == (400, "bad_group_code"), body_
    web.cog.service.place_answer.assert_not_awaited()
    web.cog.service.unplace_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_service_errors_map_to_slugs(web):
    cases = [
        (web.cog.service.place_answer, ValueError("no target"), 400, "no_target"),
        (web.cog.service.place_answer, ValueError("mini"), 400, "mini_answer"),
        (web.cog.service.place_answer, LookupError("5"), 404, "answer_not_found"),
        (web.cog.service.unplace_answer, ValueError("not placed"), 400, "not_placed"),
        (web.cog.service.unplace_answer, LookupError("5"), 404, "answer_not_found"),
    ]
    for fn, exc, status, slug in cases:
        fn.side_effect = exc
        mode = "remove" if fn is web.cog.service.unplace_answer else "add"
        got, body = await _post(web, {"group_code": "GA", "mode": mode})
        assert (got, body["error"]) == (status, slug)
        fn.side_effect = None


@pytest.mark.asyncio
async def test_sheet_refresh_failure_is_a_warning(web):
    web.cog.service.place_answer.side_effect = SheetRefreshError(failed_group_ids=[1])
    status, body = await _post(web, {"group_code": "GA", "mode": "add"})
    assert status == 200 and body["ok"] is True and body["sheet_warning"]
    web.audit.assert_awaited()


@pytest.mark.asyncio
async def test_feeds_nothing_puzzle_and_answer_forms(web):
    url = "/api/puzzles/9/feeds_nothing"
    status, body = await _post(web, {"on": True, "answer_id": None}, url)
    assert (status, body) == (200, {"ok": True})
    assert web.cog.service.set_feeds_nothing.await_args.args[1:] == (None, True)
    assert "guild" in web.cog.service.set_feeds_nothing.await_args.kwargs
    status, _ = await _post(web, {"on": False, "answer_id": 5}, url)
    assert status == 200
    assert web.cog.service.set_feeds_nothing.await_args.args[1:] == (5, False)
    assert web.audit.await_args.args[0] == "feeds_nothing"


@pytest.mark.asyncio
async def test_feeds_nothing_errors(web):
    url = "/api/puzzles/9/feeds_nothing"
    for bad in ({"on": "yes"}, {}, {"on": True, "answer_id": "5"},
                {"on": True, "answer_id": True}):
        status, body = await _post(web, bad, url)
        assert (status, body["error"]) == (400, "bad_request"), bad
    web.cog.service.set_feeds_nothing.assert_not_awaited()
    web.cog.service.set_feeds_nothing.side_effect = ValueError("target")
    status, body = await _post(web, {"on": True, "answer_id": None}, url)
    assert (status, body["error"]) == (400, "cannot_on_meta")
    web.cog.service.set_feeds_nothing.side_effect = LookupError("5")
    status, body = await _post(web, {"on": True, "answer_id": 5}, url)
    assert (status, body["error"]) == (404, "answer_not_found")
