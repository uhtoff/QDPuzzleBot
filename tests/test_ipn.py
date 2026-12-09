"""!ipn: one alert line plus one of the silly IPN_LINES."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.utility import IPN_LINES, IpnCooldown, Utility


@pytest.mark.asyncio
async def test_ipn_sounds_the_alert_with_one_of_its_lines():
    cog = Utility.__new__(Utility)
    cog.ipn_cooldown = IpnCooldown()   # the cog now keeps the chat-26 cooldown
    ctx = MagicMock()
    ctx.send = AsyncMock()
    await Utility.ipn.callback(cog, ctx)
    text = ctx.send.await_args.args[0]
    head, line = text.split("\n")
    assert "IPN ALERT" in head
    assert line in IPN_LINES


# ---- 26 in chat sounds the alert, at most once a half hour per server (user, 2026-12-09) ----

from bot.cogs.utility import mentions_ipn  # noqa: E402


@pytest.mark.parametrize("text", [
    "26", "it's 26!", "row 26.", "#26", "(26)", "answer is 26, surely", "26?", "count: 26",
])
def test_26_on_its_own_counts(text):
    assert mentions_ipn(text)


@pytest.mark.parametrize("text", [
    "2026", "260", "126", "26th", "A26", "1.26", "26.5", "2,600", "26%",
    "see https://hunt.example/puzzle/26", "<#1234526789>", "<:emoji:2611>", "no number here",
])
def test_26_inside_something_else_does_not(text):
    assert not mentions_ipn(text)


def test_cooldown_is_per_server_and_half_an_hour():
    now = [1000.0]
    cd = IpnCooldown(clock=lambda: now[0])
    assert cd.take(1) is True
    assert cd.take(1) is False          # same server, straight away
    assert cd.take(2) is True           # another server has its own
    now[0] += 29 * 60
    assert cd.take(1) is False
    now[0] += 60
    assert cd.take(1) is True           # 30 minutes on


def _message(text, *, bot=False, webhook=False, guild_id=7):
    m = MagicMock()
    m.content = text
    m.author.bot = bot
    m.webhook_id = 99 if webhook else None
    m.guild.id = guild_id
    m.reply = AsyncMock()
    return m


def _cog(now):
    cog = Utility.__new__(Utility)
    cog.ipn_cooldown = IpnCooldown(clock=lambda: now[0])
    return cog


@pytest.mark.asyncio
async def test_a_message_with_26_gets_the_alert_once_per_half_hour():
    now = [0.0]
    cog = _cog(now)
    first, second = _message("hmm, 26 letters"), _message("26 again")
    await cog.on_message(first)
    await cog.on_message(second)
    first.reply.assert_awaited_once()
    assert "IPN ALERT" in first.reply.await_args.args[0]
    assert first.reply.await_args.kwargs.get("mention_author") is False
    second.reply.assert_not_awaited()


@pytest.mark.asyncio
async def test_bots_commands_and_dms_are_ignored_but_the_dashboard_relay_counts():
    now = [0.0]
    cog = _cog(now)
    for m in (_message("26", bot=True), _message("!solve 26")):
        await cog.on_message(m)
        m.reply.assert_not_awaited()
    dm = _message("26")
    dm.guild = None
    await cog.on_message(dm)
    dm.reply.assert_not_awaited()
    relayed = _message("26", bot=True, webhook=True)   # sent from the dashboard/extension
    await cog.on_message(relayed)
    relayed.reply.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_manual_ipn_starts_the_half_hour():
    now = [0.0]
    cog = _cog(now)
    ctx = MagicMock()
    ctx.send = AsyncMock()
    ctx.guild.id = 7
    await Utility.ipn.callback(cog, ctx)
    m = _message("26")
    await cog.on_message(m)
    m.reply.assert_not_awaited()
