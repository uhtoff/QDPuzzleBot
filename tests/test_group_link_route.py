"""POST /api/groups/<id>/link: the web edge of bot/core/group_link.py."""
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from bot.core.group_link import Outcome
from tests.conftest import make_hunt, make_web_app, start_patches, stop_patches

PAGE = "https://a.ex/round/plum"


async def _post(body, outcome=Outcome(changed=True)):
    """(status, json, mocks) for group 1 of hunt U1, with the module's answer given."""
    cog = MagicMock()
    cog.service.refresh_group_pins = pins = AsyncMock()
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    m = MagicMock()
    m.set_link.return_value = outcome
    m.unlink.return_value = outcome
    m.share.return_value = []
    audit = AsyncMock()
    notify = MagicMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._route_ctx",
              AsyncMock(return_value=(ctx, make_hunt(), cog, MagicMock(), None))),
        patch("bot.web.actions._visible_hunt_for_tag_group", MagicMock()),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions._notify_board", notify),
        patch("bot.web.actions.group_link", m),
    ]
    start_patches(patches)
    try:
        resp = await make_web_app("actions", cog=cog).test_client().post(
            "/api/groups/1/link", json=body)
        m.audit, m.notify, m.pins = audit, notify, pins
        return resp.status_code, await resp.get_json(), m
    finally:
        stop_patches(patches)


async def test_set_audits_and_tells_the_board():
    status, data, m = await _post({"url": f" {PAGE} ", "expected_url": ""})
    assert (status, data) == (200, {"ok": True})
    m.set_link.assert_called_once_with(1, PAGE, expected="", clear_ids=[])
    m.audit.assert_awaited_once_with("group_link", hunt_uid="U1", detail="group 1")
    m.notify.assert_called_once_with("U1", "123")


async def test_move_audits_each_group_cleared():
    status, data, m = await _post(
        {"url": PAGE, "clear_group_ids": [2, 3, 2], "confirm_move": True},
        Outcome(changed=True, group_ids=(2, 3)))
    assert (status, data) == (200, {"ok": True})
    m.set_link.assert_called_once_with(1, PAGE, expected=None, clear_ids=[2, 3])
    assert m.audit.await_args_list == [
        call("group_link", hunt_uid="U1", detail="group 1"),
        call("group_link_cleared", hunt_uid="U1", detail="group 2: moved to group 1"),
        call("group_link_cleared", hunt_uid="U1", detail="group 3: moved to group 1")]
    m.notify.assert_called_once_with("U1", "123")
    m.pins.assert_called_once_with([1, 2, 3])


async def test_unlink():
    status, data, m = await _post({"unlink": True, "expected_url": PAGE})
    assert (status, data) == (200, {"ok": True})
    m.unlink.assert_called_once_with(1, PAGE)
    m.set_link.assert_not_called()
    m.audit.assert_awaited_once_with("group_link_cleared", hunt_uid="U1",
                                     detail="group 1: unlinked")
    m.notify.assert_called_once_with("U1", "123")


async def test_nothing_changed_is_quiet():
    status, data, m = await _post({"url": PAGE}, Outcome())
    assert (status, data) == (200, {"ok": True})
    m.audit.assert_not_awaited()
    m.notify.assert_not_called()


@pytest.mark.parametrize("body, status, error", [
    ({"url": PAGE, "clear_group_ids": [2]}, 409, "move_not_confirmed"),
    ({"url": PAGE, "clear_group_ids": [], "confirm_move": True}, 400, "bad_request"),
    ({"url": PAGE, "clear_group_ids": [True], "confirm_move": True}, 400, "bad_request"),
    ({"url": PAGE, "clear_group_ids": ["2"], "confirm_move": True}, 400, "bad_request"),
    ({"unlink": True}, 400, "bad_request"),
    ({"unlink": "yes", "expected_url": PAGE}, 400, "bad_request"),
    ({"url": 7}, 400, "bad_url"),
    ([1], 400, "bad_url"),
])
async def test_bad_bodies_never_reach_the_module(body, status, error):
    got, data, m = await _post(body)
    assert (got, data) == (status, {"error": error})
    m.set_link.assert_not_called()
    m.unlink.assert_not_called()


@pytest.mark.parametrize("outcome, status, data", [
    (Outcome("url_changed", current_url="https://a.ex/x"), 409,
     {"error": "url_changed", "current_url": "https://a.ex/x"}),
    (Outcome("move_changed", group_ids=(2,)), 409, {"error": "move_changed", "group_id": 2}),
    (Outcome("page_taken", group_ids=(2, 3)), 409, {"error": "page_taken", "group_ids": [2, 3]}),
    (Outcome("bad_url"), 400, {"error": "bad_url"}),
    (Outcome("round_not_found"), 404, {"error": "round_not_found"}),
])
async def test_refusals(outcome, status, data):
    got, body, m = await _post({"url": PAGE}, outcome)
    assert (got, body) == (status, data)
    m.audit.assert_not_awaited()
    m.notify.assert_not_called()
    m.share.assert_not_called()
