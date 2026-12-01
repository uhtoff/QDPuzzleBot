"""POST /api/page-feedback: audit-only log of the extension's page-match corrections."""
import json
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_web_app

URL = "https://hunt.example/puzzle/foo"


def _body(**over):
    body = {"page_url": URL, "title": "T", "hunt_uid": "A",
            "matched": {"kind": "ambiguous", "key": None},
            "chosen_puzzle_id": 12, "action": "show_here"}
    body.update(over)
    return body


@pytest.mark.asyncio
async def test_feedback_writes_audit():
    audit = AsyncMock()
    with patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._audit", audit):
        resp = await make_web_app("api").test_client().post("/api/page-feedback", json=_body())
        assert resp.status_code == 200
        assert await resp.get_json() == {"ok": True}
    audit.assert_awaited_once()
    args, kwargs = audit.await_args
    assert args == ("page_match_feedback",)
    assert kwargs["puzzle_id"] == 12
    assert kwargs["hunt_uid"] == "A"
    assert json.loads(kwargs["detail"]) == {
        "page_url": URL, "title": "T",
        "matched": {"kind": "ambiguous", "key": None}, "action": "show_here"}


@pytest.mark.asyncio
@pytest.mark.parametrize("over,error", [
    ({"page_url": "ftp://x"}, "bad_url"),
    ({"action": "delete"}, "bad_action"),
    ({"chosen_puzzle_id": "12"}, "bad_puzzle"),
    ({"chosen_puzzle_id": True}, "bad_puzzle"),
])
async def test_feedback_rejects_bad_input(over, error):
    audit = AsyncMock()
    with patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._audit", audit):
        resp = await make_web_app("api").test_client().post(
            "/api/page-feedback", json=_body(**over))
        assert resp.status_code == 400
        assert await resp.get_json() == {"error": error}
    audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_feedback_cuts_hunt_uid_to_column_width():
    audit = AsyncMock()
    with patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._audit", audit):
        resp = await make_web_app("api").test_client().post(
            "/api/page-feedback", json=_body(hunt_uid="U" * 100))
        assert resp.status_code == 200
    assert audit.await_args.kwargs["hunt_uid"] == "U" * 64
