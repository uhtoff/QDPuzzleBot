"""C1: !start_reminders cannot restart.

`tasks.Loop.cancel()` is asynchronous -- the loop's task hasn't finished when
the next statement runs, so a follow-up `start()` races the still-finishing
cancel and discord.py raises RuntimeError("Task is already launched...").
Re-running `!start_reminders` to repoint reminders at a new hunt is the
natural way to use it, and it always failed. `restart()` is discord.py's
supported idiom: it cancels the running task and defers the restart to a
done-callback once cancellation completes.

`reminder_loop` is a non-data descriptor (discord.ext.tasks.Loop.__get__)
that caches a per-instance copy into the instance `__dict__` on first access,
so replacing `cog.reminder_loop` with a plain mock before it is ever accessed
is a legitimate stand-in, not a bypass of real behaviour -- the command code
only ever calls `is_running()` / `restart()` / `start()` on whatever object
that attribute holds.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.puzzles import Puzzles
from tests.conftest import make_cog, make_ctx


def _cog(is_running):
    cog = make_cog()
    cog.bot = MagicMock()
    cog.reminder_loop = MagicMock()
    cog.reminder_loop.is_running.return_value = is_running
    guild_data = MagicMock()
    guild_data.website_url = "https://dash.example/"
    cog.get_guild_data = lambda ctx: guild_data
    hunt = MagicMock()
    hunt.uid = "mh27"
    cog.get_hunt = lambda ctx: hunt
    return cog


@pytest.mark.asyncio
async def test_start_reminders_restarts_when_already_running():
    """LOAD-BEARING: distinguishes 'always restart' (wrong -- would also start
    a loop that isn't running yet) from 'restart only when already running'.
    """
    cog = _cog(is_running=True)
    ctx = make_ctx()

    await Puzzles.start_reminders.callback(cog, ctx)

    cog.reminder_loop.restart.assert_called_once_with(cog.bot.get_channel.return_value)
    cog.reminder_loop.start.assert_not_called()
    cog.reminder_loop.cancel.assert_not_called()


@pytest.mark.asyncio
async def test_start_reminders_starts_when_not_running():
    """The keeper: without it, an implementation that unconditionally calls
    restart() would pass the test above too."""
    cog = _cog(is_running=False)
    ctx = make_ctx()

    await Puzzles.start_reminders.callback(cog, ctx)

    cog.reminder_loop.start.assert_called_once_with(cog.bot.get_channel.return_value)
    cog.reminder_loop.restart.assert_not_called()


@pytest.mark.asyncio
async def test_start_reminders_builds_the_help_message_for_its_hunt():
    """The loop has no ctx, so the links are built here: the guide on the
    server's dashboard address and the dashboard link to this hunt."""
    cog = _cog(is_running=False)

    await Puzzles.start_reminders.callback(cog, make_ctx())

    assert "[guide](<https://dash.example/guide/>)" in cog.reminder_help
    assert "[dashboard](<https://dash.example/hunts/mh27>)" in cog.reminder_help
    assert "docs.google.com" not in cog.reminder_help


def test_help_message_without_a_dashboard_address_has_no_links():
    message = Puzzles._reminder_help_message("", "/hunts/7")

    assert "](" not in message
    assert "**guide**" in message and "**dashboard**" in message


@pytest.mark.asyncio
async def test_reminder_loop_posts_help_every_second_run_and_a_tip_every_run():
    cog = make_cog()
    cog.reminder_index = 0
    cog.reminder_help = "HELP"
    channel = MagicMock()
    channel.send = AsyncMock()

    await Puzzles.reminder_loop.coro(cog, channel)
    await Puzzles.reminder_loop.coro(cog, channel)

    sent = [call.args[0] for call in channel.send.await_args_list]
    assert sent[0] == "HELP"
    assert len(sent) == 3
    for tip in sent[1:]:
        assert tip.startswith("@here ") and tip[len("@here "):] in Puzzles.REMINDERS


def test_each_tip_is_its_own_entry():
    """A missing comma once glued two tips into one."""
    assert not any("jog?Don't" in tip for tip in Puzzles.REMINDERS)
    assert not any("Duck Soup" in tip for tip in Puzzles.REMINDERS)


@pytest.mark.asyncio
async def test_start_reminders_outside_a_hunt_says_so_and_starts_nothing():
    """It used to trip an assertion, which the user saw as "Something went wrong"."""
    cog = _cog(is_running=False)
    cog.get_hunt = lambda ctx: None
    ctx = make_ctx()

    await Puzzles.start_reminders.callback(cog, ctx)

    assert "isn't part of a hunt" in ctx.send.await_args.args[0]
    cog.reminder_loop.start.assert_not_called()
    cog.reminder_loop.restart.assert_not_called()


@pytest.mark.asyncio
async def test_start_reminders_with_the_hunt_channel_gone_says_so_and_starts_nothing():
    cog = _cog(is_running=True)
    cog.bot.get_channel.return_value = None
    ctx = make_ctx()

    await Puzzles.start_reminders.callback(cog, ctx)

    assert "isn't part of a hunt" in ctx.send.await_args.args[0]
    cog.reminder_loop.start.assert_not_called()
    cog.reminder_loop.restart.assert_not_called()
