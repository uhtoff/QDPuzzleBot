"""Web API for expected feeding answers on a metapuzzle (mirrors !feeders N)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from quart import jsonify

from tests.conftest import make_web_app, start_patches, stop_patches

URL = "/api/tag_groups/7/expected_feeding_answers"


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.set_expected_feeding_answers = AsyncMock()
    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    group = SimpleNamespace(id=7, hunt_id=10)
    gdb = MagicMock()
    gdb.get_by_attr.side_effect = lambda **kw: group if kw.get("id") == 7 else None
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group",
              AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.TagGroupJsonDb", gdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, audit=audit, group=group)
    finally:
        stop_patches(patches)


async def _post(web, body, url=URL):
    resp = await web.client.post(url, json=body)
    return resp.status_code, await resp.get_json()


def _call(web):
    c = web.cog.service.set_expected_feeding_answers.await_args
    return c.args[1], c.args[2], c.kwargs["confirmed"]


@pytest.mark.asyncio
async def test_sets_confirmed_count(web):
    status, body = await _post(web, {"count": 6})
    assert (status, body) == (200, {"ok": True})
    assert _call(web) == (web.group, 6, True)
    assert web.cog.service.set_expected_feeding_answers.await_args.kwargs["by"] == "t"
    assert web.audit.await_args.args[0] == "expected_feeding_answers"
    assert "count=6" in web.audit.await_args.kwargs["detail"]
    assert "?" not in web.audit.await_args.kwargs["detail"]


@pytest.mark.asyncio
async def test_guess_is_unconfirmed(web):
    status, _ = await _post(web, {"count": 4, "guess": True})
    assert status == 200
    assert _call(web) == (web.group, 4, False)
    assert web.audit.await_args.kwargs["detail"].endswith("count=4?")


@pytest.mark.asyncio
async def test_null_count_clears_even_with_guess(web):
    for body in ({"count": None}, {"count": None, "guess": True}):
        web.cog.service.set_expected_feeding_answers.reset_mock()
        status, _ = await _post(web, body)
        assert status == 200
        assert _call(web) == (web.group, None, True)


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [True, 0, 51, "6", 2.5])
async def test_bad_count_rejected(web, count):
    status, body = await _post(web, {"count": count})
    assert (status, body) == (400, {"error": "bad_count"})
    web.cog.service.set_expected_feeding_answers.assert_not_awaited()


@pytest.mark.asyncio
async def test_unknown_group_404(web):
    status, body = await _post(web, {"count": 3}, url="/api/tag_groups/99/expected_feeding_answers")
    assert (status, body) == (404, {"error": "round_not_found"})


@pytest.mark.asyncio
async def test_non_metapuzzle_is_400(web):
    web.cog.service.set_expected_feeding_answers.side_effect = ValueError("nope")
    status, body = await _post(web, {"count": 3})
    assert (status, body) == (400, {"error": "not_a_metapuzzle"})


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"guess": True}, {"expected": 6}, [], "x"])
async def test_missing_count_key_rejected(web, body):
    status, resp = await _post(web, body)
    assert (status, resp) == (400, {"error": "bad_count"})
    web.cog.service.set_expected_feeding_answers.assert_not_awaited()


@pytest.mark.asyncio
async def test_invisible_group_404_without_service_call(web):
    async def refuse(_tag_group_id):  # jsonify needs the request's app context
        return None, (jsonify({"error": "round_not_found"}), 404)

    with patch("bot.web.actions._visible_hunt_for_tag_group", refuse):
        status, body = await _post(web, {"count": 3})
    assert (status, body) == (404, {"error": "round_not_found"})
    web.cog.service.set_expected_feeding_answers.assert_not_awaited()


@pytest.mark.asyncio
async def test_below_the_minis_total_is_409_with_the_sentence(web):
    web.cog.service.set_expected_feeding_answers.side_effect = ValueError("below_minis")
    web.cog.service.group_mini_total = MagicMock(return_value=6)
    status, body = await _post(web, {"count": 5})
    assert (status, body) == (409, {
        "error": "below_minis",
        "message": "It can't be set below the 6 answers its minis give."})
    web.audit.assert_not_awaited()
