"""An answer write on a mini must refresh its PARENT minimeta's pinned
mini-list, from either edge (the bang !solve_mini path's info(update=True)
did this for the minimeta channel).

S3: was the dashboard-only _refresh_parent_minimeta_pin helper (bot/web/
actions.py), which the bang edge never called. Notifier.answer_written now
does it for both edges; these drive it directly."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import DiscordNotifier
from tests.conftest import make_puzzle


def _notifier(cog=None):
    bot = MagicMock()
    if cog is None:
        cog = MagicMock()
        cog._apply_solved_move = AsyncMock()
        cog._apply_unsolved_move = AsyncMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)
    n._emoji = lambda guild: ""
    return n


def _guild():
    guild = MagicMock()
    channel = MagicMock()
    channel.send = AsyncMock()
    guild.get_channel_or_thread.return_value = channel
    return guild, channel


async def _write(n, guild, hunt, puzzle):
    await n.answer_written(guild, hunt, puzzle, was_solved=False, mode="full",
                           origin="dashboard")


@pytest.mark.asyncio
async def test_refreshes_parent_pin_for_a_mini():
    n = _notifier()
    n.refresh_info = AsyncMock()
    (guild, _), hunt = _guild(), object()
    parent = make_puzzle(id=5, name="Cluster")
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)

    with patch("bot.store.PuzzleJsonDb") as PJ:
        PJ.get_by_attr.return_value = parent
        await _write(n, guild, hunt, mini)

    PJ.get_by_attr.assert_called_once_with(id=5)
    n.refresh_info.assert_any_await(guild, hunt, parent)


@pytest.mark.asyncio
async def test_noop_for_non_mini():
    n = _notifier()
    n.refresh_info = AsyncMock()
    guild, _ = _guild()
    puzzle = make_puzzle(id=1, solved=True, solution="A", parent_puzzle_id=None)

    with patch("bot.store.PuzzleJsonDb") as PJ:
        await _write(n, guild, object(), puzzle)

    PJ.get_by_attr.assert_not_called()
    # Only the puzzle's own pin: no parent refresh.
    assert [c.args[2] for c in n.refresh_info.await_args_list] == [puzzle]


@pytest.mark.asyncio
async def test_noop_when_cog_unavailable():
    bot = MagicMock()
    bot.get_cog.return_value = None
    n = DiscordNotifier(bot)
    n._emoji = lambda guild: ""
    guild, channel = _guild()
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)
    # Must not raise when the bot cog isn't loaded.
    with patch("bot.store.PuzzleJsonDb") as PJ:
        PJ.get_by_attr.return_value = make_puzzle(id=5)
        await _write(n, guild, object(), mini)
    channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_noop_when_parent_missing():
    n = _notifier()
    n.refresh_info = AsyncMock()
    guild, _ = _guild()
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)

    with patch("bot.store.PuzzleJsonDb") as PJ:
        PJ.get_by_attr.return_value = None
        await _write(n, guild, object(), mini)

    assert [c.args[2] for c in n.refresh_info.await_args_list] == [mini]
