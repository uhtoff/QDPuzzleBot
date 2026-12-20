"""POST /api/puzzles/<id>/given_matching/rebuild: the dashboard's `!rebuild_matching`
for one puzzle (given answers, stage 4). Mocked service, store and audit."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import locks
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches

PROBLEM = "the GivenAnswers 42 table is missing from the matching tab"


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


def _puzzle(given_answers=None, **kw):
    p = make_puzzle(id=9, name="Soup Test", **kw)
    p.given_answers = ([AnswerData(id=1, answer="ARIEL", position=1)]
                       if given_answers is None else given_answers)
    p.additional_sheets = []
    return p


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.refresh_given_matching_tab = AsyncMock(return_value=[PROBLEM])
    app = make_web_app("actions", cog=cog)
    pdb = MagicMock()
    pdb.get_by_attr.return_value = _puzzle()
    hunt = SimpleNamespace(id=10, uid="U1")
    audit = AsyncMock()
    require = AsyncMock(return_value=None)
    patches = [
        patch("bot.web.actions.require_organiser", require),
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", MagicMock(get_by_attr=MagicMock(return_value=hunt))),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, svc=cog.service,
                              pdb=pdb, audit=audit, hunt=hunt, require=require)
    finally:
        stop_patches(patches)


async def _rebuild(web):
    resp = await web.client.post("/api/puzzles/9/given_matching/rebuild")
    return resp.status_code, await resp.get_json()


async def test_rebuild_awaits_the_refresh_with_header_rows_and_returns_its_problems(web):
    puzzle = web.pdb.get_by_attr.return_value
    status, body = await _rebuild(web)
    web.svc.refresh_given_matching_tab.assert_awaited_once_with(
        web.hunt, puzzle, rewrite_header_rows=True)
    assert (status, body) == (200, {"ok": True, "problems": [PROBLEM]})


async def test_rebuild_holds_no_puzzle_lock_while_it_awaits(web):
    seen = []

    async def fake(hunt, puzzle, *, rewrite_header_rows=False):
        seen.append(locks._PUZZLE_LOCKS[puzzle.id].locked() if puzzle.id in locks._PUZZLE_LOCKS
                    else False)
        return []

    web.svc.refresh_given_matching_tab = fake
    assert (await _rebuild(web)) == (200, {"ok": True, "problems": []})
    assert seen == [False]


async def test_rebuild_refuses_a_mini_and_a_puzzle_with_nothing_to_match(web):
    for p in (_puzzle(mini_of=3), _puzzle(given_answers=[])):
        web.pdb.get_by_attr.return_value = p
        assert await _rebuild(web) == (400, {"error": "no_given_answers"})
    web.svc.refresh_given_matching_tab.assert_not_awaited()
    web.audit.assert_not_awaited()


async def test_rebuild_accepts_a_puzzle_with_only_a_matching_extra(web):
    p = _puzzle(given_answers=[])
    p.additional_sheets = [SimpleNamespace(id=1, given_matching=True)]
    web.pdb.get_by_attr.return_value = p
    assert (await _rebuild(web))[0] == 200


async def test_rebuild_unknown_puzzle_is_404(web):
    web.pdb.get_by_attr.return_value = None
    assert await _rebuild(web) == (404, {"error": "puzzle_not_found"})


async def test_rebuild_audits_only_on_success(web):
    await _rebuild(web)
    kw = web.audit.await_args
    assert kw.args == ("given_matching_rebuild",)
    assert kw.kwargs["puzzle_id"] == 9 and kw.kwargs["detail"] == "Soup Test: 1 problem"
    web.svc.refresh_given_matching_tab.return_value = []
    await _rebuild(web)
    assert web.audit.await_args.kwargs["detail"] == "Soup Test: ok"
    web.audit.reset_mock()
    web.svc.refresh_given_matching_tab.side_effect = RuntimeError("boom")
    assert await _rebuild(web) == (200, {"ok": False, "error": "internal_error"})
    web.audit.assert_not_awaited()


async def test_rebuild_is_organiser_only(web):
    from quart import jsonify

    async def refuse(_snowflake):
        return jsonify({"error": "forbidden"}), 403

    web.require.side_effect = refuse
    assert await _rebuild(web) == (403, {"error": "forbidden"})
    web.require.assert_awaited_once()
    web.svc.refresh_given_matching_tab.assert_not_awaited()
