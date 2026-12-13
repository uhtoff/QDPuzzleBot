"""The activity socket accepts presence frames from the extension, validates
them, tallies them in sheet_presence and publishes live counts."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import sheet_presence


@pytest.fixture(autouse=True)
def _reset_presence():
    sheet_presence.reset()
    yield
    sheet_presence.reset()


def _real_app():
    from bot.web import create_app
    bot = MagicMock()
    bot.get_cog.return_value = None
    with patch("bot.web.config") as cfg:
        cfg.web_session_secret = "x" * 40
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        cfg.web_attachment_max_bytes = 1024
        cfg.web_frontend_dist = ""
        return create_app(bot)


async def _until(predicate, timeout=2.0):
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached")


def _patches(api, allowed, **extra):
    return (
        patch("bot.web.api.session", {"user": {"id": 1}}),
        patch("bot.web.api.config"),
        patch.object(api, "resolve_membership", return_value=({7: object()}, {})),
        patch.object(api, "_presence_allowed", allowed),
        patch.object(api.events, "publish"),
    )


async def _open(ws):
    assert (await asyncio.wait_for(ws.receive_json(), 2))["type"] == "ready"


@pytest.mark.asyncio
async def test_presence_frame_updates_tally_and_publishes():
    from bot.web import api
    p = _patches(api, AsyncMock(return_value={10: 7}))
    with p[0], p[1] as cfg, p[2], p[3], p[4] as publish:
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        async with _real_app().test_client().websocket(
                "/api/ws/activity", headers={"Origin": "https://example.test"}) as ws:
            await _open(ws)
            await ws.send_json({"type": "presence", "channels": ["10"]})
            await _until(lambda: sheet_presence.count(10) == 1)
            publish.assert_called_with({"type": "presence", "guild_id": 7,
                                        "channel_id": "10", "presence_count": 1})


@pytest.mark.asyncio
async def test_closing_the_socket_drops_its_claims():
    from bot.web import api
    p = _patches(api, AsyncMock(return_value={10: 7}))
    with p[0], p[1] as cfg, p[2], p[3], p[4] as publish:
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        async with _real_app().test_client().websocket(
                "/api/ws/activity", headers={"Origin": "https://example.test"}) as ws:
            await _open(ws)
            await ws.send_json({"type": "presence", "channels": ["10"]})
            await _until(lambda: sheet_presence.count(10) == 1)
        await _until(lambda: sheet_presence.count(10) == 0)
        publish.assert_called_with({"type": "presence", "guild_id": 7,
                                    "channel_id": "10", "presence_count": 0})


@pytest.mark.asyncio
async def test_malformed_frames_do_not_close_the_socket():
    from bot.web import api
    p = _patches(api, AsyncMock(return_value={10: 7}))
    with p[0], p[1] as cfg, p[2], p[3], p[4], \
            patch.object(api, "_WS_PING_SECONDS", 0.02):
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        async with _real_app().test_client().websocket(
                "/api/ws/activity", headers={"Origin": "https://example.test"}) as ws:
            await _open(ws)
            await ws.send("not json")
            await ws.send_json({"type": "presence", "channels": "10"})
            await ws.send_json({"type": "other"})
            assert await asyncio.wait_for(ws.receive_json(), 2) == {"type": "ping"}
            # the reader survived: a valid frame afterwards is still tallied
            await ws.send_json({"type": "presence", "channels": ["10"]})
            await _until(lambda: sheet_presence.count(10) == 1)


def _fake_bot(get_channel_calls):
    member = object()
    guild7, guild8 = MagicMock(id=7), MagicMock(id=8)

    def chan(guild, can_view):
        c = MagicMock(guild=guild)
        c.permissions_for.return_value.view_channel = can_view
        return c

    channels = {10: chan(guild7, True), 11: chan(guild7, True),
                12: chan(guild8, True), 13: chan(guild7, False)}
    for i in range(100, 125):
        channels[i] = chan(guild7, True)

    def get_channel(cid):
        get_channel_calls.append(cid)
        return channels.get(cid)

    bot = MagicMock()
    bot.get_channel.side_effect = get_channel
    return bot, member


def _puzzle_rows(cid, **_):
    return object() if cid in (10, 12, 13) or 100 <= cid < 125 else None


@pytest.mark.asyncio
async def test_presence_allowed_rules():
    from bot.web import api
    calls: list[int] = []
    bot, member = _fake_bot(calls)
    with patch.object(api, "bot_app", return_value=MagicMock(bot=bot)), \
            patch.object(api, "get_or_fetch_member", AsyncMock(return_value=member)), \
            patch("bot.store.PuzzleJsonDb.get_by_attr",
                  side_effect=lambda channel_id: _puzzle_rows(channel_id)):
        got = await api._presence_allowed(["10", "11", "12", "13", "x", 5, "10"], 1, {7})
        assert got == {10: 7}
        assert await api._presence_allowed("10", 1, {7}) == {}
        calls.clear()
        await api._presence_allowed([str(i) for i in range(100, 125)], 1, {7})
        assert len(calls) == 20


@pytest.mark.asyncio
async def test_presence_events_use_channel_visibility():
    from bot.web import api
    event = {"type": "presence", "guild_id": 7, "channel_id": "10", "presence_count": 1}
    with patch.object(api, "_activity_event_visible", AsyncMock(return_value=False)):
        assert await api._ws_event_visible(event, 1, {7}, {}) is False
    with patch.object(api, "_activity_event_visible", AsyncMock(return_value=True)):
        assert await api._ws_event_visible(event, 1, {7}, {}) is True


@pytest.mark.asyncio
async def test_refresh_revalidates_claims():
    from bot.web import api
    p = _patches(api, AsyncMock(side_effect=[{10: 7}] + [{}] * 100))
    with p[0], p[1] as cfg, p[2], p[3], p[4], \
            patch.object(api, "_WS_AUTH_REFRESH_SECONDS", 0.05), \
            patch.object(api, "_WS_PING_SECONDS", 0.02):
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        async with _real_app().test_client().websocket(
                "/api/ws/activity", headers={"Origin": "https://example.test"}) as ws:
            await _open(ws)
            await ws.send_json({"type": "presence", "channels": ["10"]})
            await _until(lambda: sheet_presence.count(10) == 1)
            await _until(lambda: sheet_presence.count(10) == 0)
