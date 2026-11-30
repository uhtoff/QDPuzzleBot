"""A dashboard unsolve must write to the puzzle channel like the bang !unsolve.

Previously the web unsolve path only repositioned the channel and posted no
message, so an unsolve triggered from the dashboard was silent in Discord.
It now posts an UNSOLVED embed and refreshes the pinned info, in addition to
the reposition.

S3: was web_post_unsolved; both edges now present through
Notifier.answer_written (mode="unsolved"), so these drive it directly.
"""
from unittest.mock import AsyncMock, MagicMock

import discord

from bot.core.notifier import DiscordNotifier
from tests.conftest import make_puzzle


def _make_notifier():
    cog = MagicMock()
    cog._apply_solved_move = AsyncMock()
    cog._apply_unsolved_move = AsyncMock()
    bot = MagicMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)
    n._emoji = lambda guild: ":x:"
    n.refresh_info = AsyncMock()
    return n, cog


def _guild_with_channel(channel):
    guild = MagicMock()
    guild.id = 99
    guild.get_channel_or_thread.return_value = channel
    return guild


async def _unsolve(n, guild, puzzle):
    await n.answer_written(guild, MagicMock(), puzzle, was_solved=True, mode="unsolved",
                           origin="dashboard", prev_solution="ANSWER")


async def test_posts_embed_repositions_and_refreshes_for_a_channel():
    n, cog = _make_notifier()
    channel = MagicMock()  # not a discord.Thread
    channel.category = MagicMock()
    channel.send = AsyncMock()
    guild = _guild_with_channel(channel)
    puzzle = make_puzzle(channel_id=111)

    await _unsolve(n, guild, puzzle)

    channel.send.assert_awaited_once()
    embed = channel.send.call_args.kwargs["embed"]
    assert "ANSWER" in embed.description
    cog._apply_unsolved_move.assert_awaited_once_with(guild, channel)
    n.refresh_info.assert_awaited_once()


async def test_thread_gets_embed_and_refresh_but_no_reposition():
    n, cog = _make_notifier()
    thread = MagicMock(spec=discord.Thread)
    thread.send = AsyncMock()
    guild = _guild_with_channel(thread)
    puzzle = make_puzzle(channel_id=222)

    await _unsolve(n, guild, puzzle)

    thread.send.assert_awaited_once()
    cog._apply_unsolved_move.assert_not_awaited()
    n.refresh_info.assert_awaited_once()
