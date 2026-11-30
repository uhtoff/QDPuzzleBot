"""A dashboard partial/change/add must write to the puzzle channel like the
bang !partial/!change_solution/!add_solution commands.

Previously the web solve route (bot/web/actions.py) only posted an embed and
refreshed the pin for mode="full"; a dashboard partial/change/add mutated the
DB but left the puzzle channel silent and the pinned info stale (#62).

S3: was web_post_solution_update_embed; both edges now present through
Notifier.answer_written, so these drive it with origin="dashboard".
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
    return n


def _guild_with_channel(channel):
    guild = MagicMock()
    guild.id = 99
    guild.get_channel_or_thread.return_value = channel
    return guild


async def _present(n, guild, puzzle, mode, was_solved):
    await n.answer_written(guild, MagicMock(), puzzle, was_solved=was_solved, mode=mode,
                           origin="dashboard")


async def test_partial_posts_embed_and_refreshes_pin():
    n = _make_notifier()
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = _guild_with_channel(channel)
    puzzle = make_puzzle(channel_id=111, solution="BLUE")

    await _present(n, guild, puzzle, "partial", was_solved=False)

    channel.send.assert_awaited_once()
    embed = channel.send.call_args.kwargs["embed"]
    assert embed.title == "Partially SOLVED!"
    assert "BLUE" in embed.description
    n.refresh_info.assert_awaited_once()


async def test_change_posts_embed_and_refreshes_pin():
    n = _make_notifier()
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = _guild_with_channel(channel)
    puzzle = make_puzzle(channel_id=111, solved=True, solution="WHALE")

    await _present(n, guild, puzzle, "change", was_solved=True)

    embed = channel.send.call_args.kwargs["embed"]
    assert embed.title == "PUZZLE SOLUTION UPDATED!"
    assert "WHALE" in embed.description
    n.refresh_info.assert_awaited_once()


async def test_add_posts_embed_and_refreshes_pin():
    n = _make_notifier()
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = _guild_with_channel(channel)
    puzzle = make_puzzle(channel_id=111, solved=True, solution="BLUE/GREY")

    await _present(n, guild, puzzle, "add", was_solved=True)

    embed = channel.send.call_args.kwargs["embed"]
    assert embed.title == "EXTRA PUZZLE SOLUTION ADDED!"
    assert "BLUE/GREY" in embed.description
    n.refresh_info.assert_awaited_once()


async def test_mini_puzzle_thread_resolves_via_get_channel_or_thread():
    n = _make_notifier()
    thread = MagicMock(spec=discord.Thread)
    thread.send = AsyncMock()
    guild = _guild_with_channel(thread)
    puzzle = make_puzzle(channel_id=222, solved=True, solution="X")

    await _present(n, guild, puzzle, "change", was_solved=True)

    thread.send.assert_awaited_once()
    n.refresh_info.assert_awaited_once()


async def test_add_on_open_puzzle_says_answer_added_with_progress():
    """A dashboard "add" that leaves the puzzle open (cut-short "Just add the
    answer", or below the count) must not claim an extra SOLUTION, nor point
    at !unsolve for a puzzle that isn't solved."""
    from bot.store.answer_data import AnswerData

    n = _make_notifier()
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = _guild_with_channel(channel)
    puzzle = make_puzzle(id=1, channel_id=111, solved=False, solution="APPLE/KIWI",
                         status="partially solved")
    puzzle.answers = [AnswerData(id=1, answer="APPLE", position=1),
                      AnswerData(id=2, answer="KIWI", position=2)]
    puzzle.expected_answers = 3

    await _present(n, guild, puzzle, "add", was_solved=False)

    embed = channel.send.call_args.kwargs["embed"]
    assert embed.title == "ANSWER ADDED"
    assert embed.description == ":x: Added `KIWI` — 2 of 3"
    assert "!unsolve" not in embed.fields[0].value
    n.refresh_info.assert_awaited_once()
