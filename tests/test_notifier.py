"""M3.5 + Phase B: Notifier interface, NullNotifier no-op contract, CompositeNotifier seam.

Method arg shapes pinned against the relocated callers:
  welcome      <- _web_send_welcome(guild, hunt, hunt_round, puzzle, channel)  (:700)
  refresh_info <- web_refresh_info(guild, hunt, puzzle)                        (:708)
  board_changed<- PuzzleService mutations (Phase B)

(puzzle_solved was removed from the interface: nothing outside notifier.py
ever called it — the live SOLVED-embed push is Puzzles.web_post_solved_embed,
called directly by bot/web/actions.py, not through the Notifier interface.)
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import (   # <-- new → right reason
    Notifier,
    NullNotifier,
    DiscordNotifier,
    CompositeNotifier,
)


@pytest.mark.asyncio
async def test_null_notifier_methods_are_noops():
    n = NullNotifier()
    # Each interface method awaits cleanly and returns None.
    assert await n.welcome(guild=None, hunt=None, tag_group=None, puzzle=None, channel=None) is None
    assert await n.refresh_info(guild=None, hunt=None, puzzle=None) is None


def test_null_notifier_implements_interface():
    assert issubclass(NullNotifier, Notifier)


def test_discord_notifier_implements_interface():
    assert issubclass(DiscordNotifier, Notifier)


def test_composite_notifier_implements_interface():
    assert issubclass(CompositeNotifier, Notifier)


@pytest.mark.asyncio
async def test_composite_notifier_fans_out_each_method_to_all_sinks():
    # The Phase B sink seam: every interface call must reach every child notifier.
    # (Phase B registers events.publish as one such sink without reshaping this interface.)
    def _sink():
        s = MagicMock()
        s.welcome = AsyncMock()
        s.refresh_info = AsyncMock()
        return s

    a, b = _sink(), _sink()
    comp = CompositeNotifier([a, b])

    await comp.welcome(guild=None, hunt=None, tag_group=None, puzzle=None, channel=None)
    await comp.refresh_info(guild=None, hunt=None, puzzle=None)

    for s in (a, b):
        s.welcome.assert_awaited_once()
        s.refresh_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_composite_notifier_with_no_sinks_is_a_noop():
    comp = CompositeNotifier([])
    assert await comp.refresh_info(guild=None, hunt=None, puzzle=None) is None


# ---- welcome: hunt-channel dispatch (#81) ----

@pytest.mark.asyncio
async def test_welcome_dispatches_to_hunt_channel_when_no_tag_group_or_puzzle():
    """tag_group=None and puzzle=None means the hunt's own channel — used by
    hunt creation (bang !hunt and web POST /api/hunts), both routed through
    this one seam so they can't drift on welcome/pin semantics."""
    cog = MagicMock()
    message = MagicMock()
    message.pin = AsyncMock()
    cog.send_initial_hunt_channel_messages = AsyncMock(return_value=message)
    bot = MagicMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)

    guild = MagicMock()
    hunt = MagicMock()
    channel = MagicMock()

    with patch("bot.store.GuildSettingsDb") as gsdb:
        gsdb.get.return_value = MagicMock()
        await n.welcome(guild, hunt, channel=channel)

    cog.send_initial_hunt_channel_messages.assert_awaited_once_with(
        None, channel, hunt=hunt, guild_data=gsdb.get.return_value,
    )
    message.pin.assert_awaited_once()


@pytest.mark.asyncio
async def test_welcome_still_dispatches_to_group_when_tag_group_given_no_puzzle():
    """A bare group welcome (tag_group set, puzzle=None) must still go to
    send_initial_group_channel_messages, not the new hunt-channel branch."""
    cog = MagicMock()
    message = MagicMock()
    message.pin = AsyncMock()
    cog.send_initial_group_channel_messages = AsyncMock(return_value=message)
    bot = MagicMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)

    guild = MagicMock()
    hunt = MagicMock()
    tag_group = MagicMock()
    channel = MagicMock()

    with patch("bot.store.GuildSettingsDb") as gsdb:
        gsdb.get.return_value = MagicMock()
        await n.welcome(guild, hunt, tag_group=tag_group, channel=channel)

    cog.send_initial_group_channel_messages.assert_awaited_once()
    message.pin.assert_awaited_once()


# ---- Phase B: board_changed ----

@pytest.mark.asyncio
async def test_null_notifier_board_changed_is_noop():
    n = NullNotifier()
    assert await n.board_changed(hunt=None) is None


@pytest.mark.asyncio
async def test_composite_notifier_fans_out_board_changed():
    def _sink():
        s = MagicMock()
        s.board_changed = AsyncMock()
        return s

    a, b = _sink(), _sink()
    comp = CompositeNotifier([a, b])
    hunt = MagicMock()

    await comp.board_changed(hunt)

    a.board_changed.assert_awaited_once_with(hunt)
    b.board_changed.assert_awaited_once_with(hunt)


@pytest.mark.asyncio
async def test_composite_notifier_add_sink_registers_for_future_calls():
    sink = MagicMock()
    sink.board_changed = AsyncMock()
    comp = CompositeNotifier([])
    hunt = MagicMock()

    comp.add_sink(sink)
    await comp.board_changed(hunt)

    sink.board_changed.assert_awaited_once_with(hunt)


# ---- refresh_group_info: bare-Group channel pin refresh ----

from tests.conftest import make_hunt, make_round  # noqa: E402


@pytest.mark.asyncio
async def test_refresh_group_info_updates_group_pin():
    bot = MagicMock()
    cog = MagicMock()
    cog.send_initial_group_channel_messages = AsyncMock()
    bot.get_cog.return_value = cog
    guild = MagicMock()
    channel = MagicMock()
    guild.get_channel.side_effect = {300: channel}.get   # the stored id only
    n = DiscordNotifier(bot)
    tag_group = make_round(id=5, category_id=222)
    tag_group.chat_channel_id = 300
    with patch("bot.store.GuildSettingsDb") as gsdb:
        gsdb.get.return_value = MagicMock()
        await n.refresh_group_info(guild, make_hunt(), tag_group)
    cog.send_initial_group_channel_messages.assert_awaited_once()
    assert cog.send_initial_group_channel_messages.await_args.kwargs["update"] is True


@pytest.mark.asyncio
async def test_null_notifier_has_refresh_group_info():
    await NullNotifier().refresh_group_info(None, None, None)  # no raise


def test_group_info_channel_skips_a_chatless_bare_groups_category():
    """A chatless bare Group's category_id names its Discord category, not a
    channel: group_info_channel returns None rather than the category, so
    !refresh_pins skips the group instead of counting it as failed."""
    import discord
    from bot.core.notifier import group_info_channel
    from tests.conftest import make_round
    group = make_round(id=1, name="Bog", target_puzzle_id=0)
    group.type, group.category_id = "Group", 555
    category = MagicMock(spec=discord.CategoryChannel)
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = category
    assert group_info_channel(guild, group) is None


def test_group_info_channel_returns_a_channel_home_groups_channel():
    """A channel-home Group's channel is its chat once stored; unstored, the
    home id alone no longer names one."""
    import discord
    from bot.core.notifier import group_info_channel
    from tests.conftest import make_round
    group = make_round(id=1, name="Bog", target_puzzle_id=0)
    group.type, group.category_id = "Group", 555
    channel = MagicMock(spec=discord.TextChannel)
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = channel
    guild.get_channel.side_effect = {555: channel}.get
    assert group_info_channel(guild, group) is None
    group.chat_channel_id = 555
    assert group_info_channel(guild, group) is channel
