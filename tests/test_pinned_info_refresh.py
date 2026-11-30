"""#20: pin-refresh must not assume (await channel.pins())[-1] is the bot's own
info message — it must find the bot's pin by author and recover (re-send +
re-pin) rather than raise if it's missing or unpinnable."""
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot.cogs.puzzles import Puzzles


def _make_cog(bot_user_id=999):
    cog = Puzzles.__new__(Puzzles)
    cog.bot = MagicMock()
    cog.bot.user.id = bot_user_id
    return cog


class _PinsIterator:
    """Like discord.py's: async-iterable, and (deprecated) awaitable as a list."""

    def __init__(self, msgs):
        self._msgs = list(msgs)

    def __aiter__(self):
        async def gen():
            for m in self._msgs:
                yield m
        return gen()

    def __await__(self):
        async def as_list():
            return list(self._msgs)
        return as_list().__await__()


def _pins_of(*oldest_to_newest):
    """A stand-in for discord.py 2.6+'s ``channel.pins()`` async iterator over
    pins held oldest pin first: the default is newest first and only 50
    (limit=None is every pin), as the real one is."""
    calls = []

    def pins(*, limit=50, before=None, oldest_first=False):
        calls.append({"limit": limit, "oldest_first": oldest_first})
        msgs = list(oldest_to_newest)
        newest = msgs[::-1] if limit is None else msgs[::-1][:limit]
        ordered = newest[::-1] if oldest_first else newest

        return _PinsIterator(ordered)

    mock = MagicMock(side_effect=pins)
    mock.calls = calls
    return mock


def _pin(author_id, msg_id):
    msg = MagicMock()
    msg.id = msg_id
    msg.author.id = author_id
    msg.edit = AsyncMock()
    return msg


@pytest.mark.asyncio
async def test_edits_the_bots_own_pin_not_just_the_last_one():
    """A user's message pinned after the bot's info message must not be edited
    instead of the bot's own pin — this is the >50-pins / not-last-anymore case."""
    cog = _make_cog(bot_user_id=999)
    bot_pin = _pin(author_id=999, msg_id=1)
    other_pin = _pin(author_id=111, msg_id=2)
    channel = MagicMock()
    channel.pins = _pins_of(bot_pin, other_pin)

    embed = MagicMock()
    await cog._refresh_pinned_info(channel, embed=embed)

    bot_pin.edit.assert_awaited_once_with(embed=embed)
    other_pin.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_recreates_pin_when_bots_message_is_gone():
    """If a mod unpinned/deleted the bot's info message, re-send + re-pin
    instead of raising IndexError on an empty/foreign pins list."""
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = _pins_of()
    new_message = MagicMock()
    new_message.pin = AsyncMock()
    channel.send = AsyncMock(return_value=new_message)

    embed = MagicMock()
    result = await cog._refresh_pinned_info(channel, embed=embed)

    channel.send.assert_awaited_once_with(embed=embed)
    new_message.pin.assert_awaited_once()
    assert result is new_message


@pytest.mark.asyncio
async def test_recreates_pin_when_edit_forbidden():
    cog = _make_cog(bot_user_id=999)
    bot_pin = _pin(author_id=999, msg_id=1)
    bot_pin.edit = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no perms"))
    channel = MagicMock()
    channel.pins = _pins_of(bot_pin)
    new_message = MagicMock()
    new_message.pin = AsyncMock()
    channel.send = AsyncMock(return_value=new_message)

    embed = MagicMock()
    result = await cog._refresh_pinned_info(channel, embed=embed)

    channel.send.assert_awaited_once_with(embed=embed)
    assert result is new_message


@pytest.mark.asyncio
async def test_returns_none_when_recreate_also_forbidden():
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = _pins_of()
    channel.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no perms"))

    result = await cog._refresh_pinned_info(channel, embed=MagicMock())

    assert result is None


@pytest.mark.asyncio
async def test_pins_fetch_forbidden_falls_back_to_recreate():
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = MagicMock(side_effect=discord.Forbidden(MagicMock(status=403), "no perms"))
    new_message = MagicMock()
    new_message.pin = AsyncMock()
    channel.send = AsyncMock(return_value=new_message)

    result = await cog._refresh_pinned_info(channel, embed=MagicMock())

    assert result is new_message


@pytest.mark.asyncio
async def test_embeds_variant_uses_embeds_kwarg():
    cog = _make_cog(bot_user_id=999)
    bot_pin = _pin(author_id=999, msg_id=1)
    channel = MagicMock()
    channel.pins = _pins_of(bot_pin)

    embeds = [MagicMock(), MagicMock()]
    await cog._refresh_pinned_info(channel, embeds=embeds)

    bot_pin.edit.assert_awaited_once_with(embeds=embeds)


def _http_error(status=400, text="Invalid Form Body"):
    return discord.HTTPException(MagicMock(status=status), text)


@pytest.mark.asyncio
async def test_a_rejected_edit_is_logged_not_raised():
    """P1: an over-long field makes Discord reject the edit (400). That used to
    propagate and kill the command after its change was saved. It is logged;
    no duplicate pin is posted (the re-send would be rejected the same way)."""
    cog = _make_cog(bot_user_id=999)
    bot_pin = _pin(author_id=999, msg_id=1)
    bot_pin.edit = AsyncMock(side_effect=_http_error())
    channel = MagicMock()
    channel.pins = _pins_of(bot_pin)
    channel.send = AsyncMock()

    result = await cog._refresh_pinned_info(channel, embed=MagicMock())

    assert result is None
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_rejected_resend_is_logged_not_raised():
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = _pins_of()
    channel.send = AsyncMock(side_effect=_http_error())

    assert await cog._refresh_pinned_info(channel, embeds=[MagicMock()]) is None


@pytest.mark.asyncio
async def test_a_failed_pins_fetch_is_logged_not_raised_and_posts_nothing():
    """A 5xx reading the pins says nothing about whether our pin exists, so no
    second copy is posted."""
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = MagicMock(side_effect=_http_error(503, "Service Unavailable"))
    channel.send = AsyncMock()

    assert await cog._refresh_pinned_info(channel, embed=MagicMock()) is None
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_reads_every_pin_oldest_first():
    cog = _make_cog(bot_user_id=999)
    channel = MagicMock()
    channel.pins = _pins_of(_pin(author_id=999, msg_id=1))

    await cog._refresh_pinned_info(channel, embed=MagicMock())

    assert channel.pins.calls == [{"limit": None, "oldest_first": True}]


@pytest.mark.asyncio
async def test_the_oldest_bot_pin_is_the_info_pin():
    """Later bot pins (e.g. a pinned announcement) must not be overwritten."""
    cog = _make_cog(bot_user_id=999)
    info = _pin(author_id=999, msg_id=1)
    later = _pin(author_id=999, msg_id=3)
    channel = MagicMock()
    channel.pins = _pins_of(info, _pin(author_id=111, msg_id=2), later)

    embed = MagicMock()
    await cog._refresh_pinned_info(channel, embed=embed)

    info.edit.assert_awaited_once_with(embed=embed)
    later.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_finds_the_info_pin_behind_fifty_newer_pins():
    """Past 50 pins the default read never reached the info pin, so every
    refresh posted (and pinned) another copy."""
    cog = _make_cog(bot_user_id=999)
    info = _pin(author_id=999, msg_id=1)
    others = [_pin(author_id=111, msg_id=10 + i) for i in range(60)]
    channel = MagicMock()
    channel.pins = _pins_of(info, *others)
    channel.send = AsyncMock()

    embed = MagicMock()
    await cog._refresh_pinned_info(channel, embed=embed)

    info.edit.assert_awaited_once_with(embed=embed)
    channel.send.assert_not_awaited()
