"""!refresh_pins: re-render every pinned info message in a hunt through the
existing per-channel welcome paths, one at a time, in the background."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs import puzzles as mod
from bot.cogs.puzzles import Puzzles
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round


@pytest.fixture(autouse=True)
def _clear_running():
    mod._PIN_REFRESH_RUNNING.clear()
    yield
    mod._PIN_REFRESH_RUNNING.clear()


def _chan(cid):
    ch = MagicMock(); ch.id = cid
    return ch


def _setup(*, channel_type="Hunt", archived=False):
    """A hunt with a hunt channel, a bare Group chat, a targeted group whose
    chat was kept, a meta, a capstone with no chat, an unsolved and a solved
    puzzle, a mini (thread) and a puzzle whose channel is gone."""
    hunt = make_hunt(id=10)
    hunt.name, hunt.channel_id, hunt.archived = "Brown", 1000, archived
    bare = make_round(id=1, name="Bog", target_puzzle_id=0)
    bare.type = "Group"
    kept = make_round(id=2, name="Lights", target_puzzle_id=50)
    kept.type = "Metapuzzle"
    cap = make_round(id=3, name="Finale", target_puzzle_id=60)
    cap.type = "Capstone"
    meta = make_puzzle(id=50, name="Lights - meta", is_target=True, channel_id=2050)
    capstone = make_puzzle(id=60, name="Finale", is_target=True, channel_id=2060)
    open_p = make_puzzle(id=70, name="Open", channel_id=2070)
    solved_p = make_puzzle(id=71, name="Done", solved=True, solution="X", channel_id=2071)
    mini = make_puzzle(id=72, name="Mini", parent_puzzle_id=70, channel_id=2072)
    gone = make_puzzle(id=73, name="Gone", channel_id=2073)
    puzzles = [open_p, meta, solved_p, mini, capstone, gone]
    channels = {cid: _chan(cid) for cid in (1000, 2050, 2060, 2070, 2071, 2072)}
    chats = {1: _chan(3001), 2: _chan(3002), 3: None}

    cog = Puzzles.__new__(Puzzles)
    cog.get_channel_type = MagicMock(return_value=channel_type)
    cog.get_hunt = MagicMock(return_value=hunt)
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    ctx.guild.id = 99
    ctx.guild.get_channel_or_thread = lambda cid: channels.get(cid)
    for name in ("send_initial_hunt_channel_messages", "send_initial_group_channel_messages",
                 "send_initial_metapuzzle_channel_messages", "send_initial_puzzle_channel_messages"):
        setattr(cog, name, AsyncMock(return_value=MagicMock()))
    groups = {g.target_puzzle_id: g for g in (kept, cap)}
    patches = [
        patch("bot.cogs.puzzles.GuildSettingsDb"),
        patch("bot.cogs.puzzles.TagGroupJsonDb"),
        patch("bot.cogs.puzzles.PuzzleJsonDb"),
        patch("bot.core.notifier.group_info_channel", side_effect=lambda g, grp: chats[grp.id]),
    ]
    started = [p.start() for p in patches]
    _, tgdb, pdb, _ = started
    tgdb.get_all.return_value = [bare, kept, cap]
    tgdb.get_by_attr.side_effect = lambda target_puzzle_id: groups.get(target_puzzle_id)
    pdb.get_all_from_hunt.return_value = puzzles
    return SimpleSetup(cog, ctx, hunt, patches)


class SimpleSetup:
    def __init__(self, cog, ctx, hunt, patches):
        self.cog, self.ctx, self.hunt, self._patches = cog, ctx, hunt, patches

    def stop(self):
        for p in self._patches:
            p.stop()


async def _run(s):
    task = await Puzzles.refresh_pins.callback(s.cog, s.ctx)
    if task is not None:
        await task
    return task


def _channels_for(mock):
    return [c.args[1].id for c in mock.await_args_list]


async def test_refuses_outside_the_hunt_channel():
    s = _setup(channel_type="Puzzle")
    try:
        assert await _run(s) is None
        s.ctx.channel.send.assert_awaited_once_with(
            ":x: This command must be done from the main Hunt channel")
        s.cog.send_initial_puzzle_channel_messages.assert_not_awaited()
    finally:
        s.stop()


async def test_refuses_on_an_archived_hunt():
    s = _setup(archived=True)
    try:
        assert await _run(s) is None
        s.ctx.send.assert_awaited_once_with(":x: **Brown** is archived.")
        s.cog.send_initial_hunt_channel_messages.assert_not_awaited()
    finally:
        s.stop()


async def test_refreshes_every_pin_exactly_once():
    s = _setup()
    try:
        await _run(s)
        c = s.cog
        assert _channels_for(c.send_initial_hunt_channel_messages) == [1000]
        assert _channels_for(c.send_initial_group_channel_messages) == [3001, 3002]
        assert _channels_for(c.send_initial_metapuzzle_channel_messages) == [2050, 2060]
        # Unsolved and solved puzzles; not the mini thread or the missing channel.
        assert _channels_for(c.send_initial_puzzle_channel_messages) == [2070, 2071]
        for m in (c.send_initial_hunt_channel_messages, c.send_initial_group_channel_messages,
                  c.send_initial_metapuzzle_channel_messages, c.send_initial_puzzle_channel_messages):
            for call in m.await_args_list:
                assert call.args[0] is None and call.kwargs["update"] is True
                assert call.kwargs["hunt"] is s.hunt
        metas = c.send_initial_metapuzzle_channel_messages.await_args_list
        assert [m.kwargs["tag_group"].id for m in metas] == [2, 3]
        assert s.ctx.send.await_args_list[0].args[0] == (
            ":arrows_counterclockwise: Refreshing 7 pinned messages in Brown…")
        s.ctx.channel.send.assert_awaited_once_with("✅ Refreshed 7 pinned messages")
        assert 10 not in mod._PIN_REFRESH_RUNNING
    finally:
        s.stop()


async def test_one_failure_does_not_stop_the_rest_and_is_named():
    s = _setup()
    try:
        s.cog.send_initial_metapuzzle_channel_messages.side_effect = [
            RuntimeError("boom"), MagicMock()]
        # A pin that couldn't be edited or re-sent comes back as None.
        s.cog.send_initial_puzzle_channel_messages.side_effect = [None, MagicMock()]
        with patch.object(mod.logger, "exception") as log:
            await _run(s)
        assert log.call_count == 1
        assert _channels_for(s.cog.send_initial_puzzle_channel_messages) == [2070, 2071]
        s.ctx.channel.send.assert_awaited_once_with(
            "✅ Refreshed 5 pinned messages · 2 couldn't be refreshed: Lights - meta, Open")
    finally:
        s.stop()


async def test_a_second_concurrent_run_is_refused():
    s = _setup()
    gate = asyncio.Event()

    async def slow(*a, **k):
        await gate.wait()
        return MagicMock()
    s.cog.send_initial_hunt_channel_messages.side_effect = slow
    try:
        task = await Puzzles.refresh_pins.callback(s.cog, s.ctx)
        await asyncio.sleep(0)
        assert await Puzzles.refresh_pins.callback(s.cog, s.ctx) is None
        s.ctx.send.assert_awaited_with(":x: Pins are already being refreshed in **Brown**.")
        gate.set()
        await task
        assert s.cog.send_initial_hunt_channel_messages.await_count == 1
        assert 10 not in mod._PIN_REFRESH_RUNNING
    finally:
        s.stop()
