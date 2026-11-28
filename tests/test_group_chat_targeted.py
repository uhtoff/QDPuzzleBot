"""Task 4: a targeted group may keep a live general chat.

group_chat_channel no longer returns None just because the group has a target;
it finds the chat by name in the primary category and NEVER returns the target's
own channel. Readers (reconcile reservation, rename plan, info refresh, welcome)
follow suit.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import category_layout as layout
from bot.core.discord_channels import clean_channel_name
from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_cog, make_hunt, make_round


def _chan(id, name):
    ch = MagicMock()
    ch.id = id
    ch.name = name
    return ch


def _targeted_group(name="Alpha", category_id=100, target_puzzle_id=7):
    g = make_round(id=5, name=name, category_id=category_id,
                   target_puzzle_id=target_puzzle_id)
    g.type = "Metapuzzle"
    return g


def _guild_with(*channels, category_id=100):
    primary = MagicMock(id=category_id)
    primary.text_channels = list(channels)
    guild = MagicMock()
    guild.categories = [primary]
    return guild


# ------------------------------------------------------------ group_chat_channel

def test_group_chat_channel_found_for_targeted_group():
    group = _targeted_group()
    chat = _chan(300, clean_channel_name(group.name))
    target_ch = _chan(400, "⭐🧩-alpha")
    guild = _guild_with(target_ch, chat)
    assert layout.group_chat_channel(guild, group, target_channel_id=400) is chat


def test_group_chat_channel_found_for_targeted_group_looks_up_target():
    # No target_channel_id given: the target is looked up and excluded.
    group = _targeted_group()
    target_ch = _chan(400, clean_channel_name(group.name))   # stale, unglyphed
    chat = _chan(300, clean_channel_name(group.name))
    guild = _guild_with(target_ch, chat)
    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = SimpleNamespace(id=7, channel_id=400)
        assert layout.group_chat_channel(guild, group) is chat
    pdb.get_by_attr.assert_called_once_with(id=7)


def test_group_chat_channel_never_returns_target_channel():
    group = _targeted_group()
    name = clean_channel_name(group.name)
    target_ch = _chan(400, name)   # listed FIRST, so a plain name match would pick it
    chat = _chan(300, name)
    assert layout.group_chat_channel(
        _guild_with(target_ch, chat), group, target_channel_id=400) is chat
    assert layout.group_chat_channel(
        _guild_with(target_ch), group, target_channel_id=400) is None


# ------------------------------------------------------------ reconcile reservation

def test_reserved_ids_include_targeted_groups_chat():
    group = _targeted_group(category_id=100)
    chat = _chan(300, clean_channel_name(group.name))
    target_ch = _chan(400, clean_channel_name(group.name))
    guild = _guild_with(target_ch, chat)
    target = SimpleNamespace(id=7, channel_id=400)
    ids = PuzzleService._reserved_channel_ids(
        guild, make_hunt(id=1, channel_id=111), [target], [group])
    assert 300 in ids
    assert 400 in ids   # the target's own channel, as a puzzle channel


# ------------------------------------------------------------ rename plan

def test_rename_plan_renames_kept_chat_not_target():
    group = _targeted_group(name="Alpha", category_id=100)
    name = clean_channel_name(group.name)
    target_ch = _chan(400, name)
    chat = _chan(300, name)
    guild = _guild_with(target_ch, chat)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = SimpleNamespace(id=7, channel_id=400)
        plan = layout.group_rename_plan(guild, group, "Beta", dao)
    renamed = {obj.id: new for obj, new in plan if obj in (chat, target_ch)}
    assert renamed == {300: clean_channel_name("Beta")}


# ------------------------------------------------------------ refresh_group_info

@pytest.mark.asyncio
async def test_refresh_group_info_targeted_without_chat_does_nothing():
    from bot.core.notifier import DiscordNotifier
    bot = MagicMock()
    cog = MagicMock()
    cog.send_initial_group_channel_messages = AsyncMock()
    bot.get_cog.return_value = cog
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = MagicMock()   # the category_id fallback
    group = _targeted_group(category_id=222)
    with patch("bot.core.category_layout.group_chat_channel", return_value=None), \
         patch("bot.store.GuildSettingsDb"):
        await DiscordNotifier(bot).refresh_group_info(guild, make_hunt(), group)
    cog.send_initial_group_channel_messages.assert_not_awaited()
    guild.get_channel_or_thread.assert_not_called()


# ------------------------------------------------------------ welcome copy

@pytest.mark.asyncio
@pytest.mark.parametrize("gtype, kind", [
    ("Metapuzzle", "meta"), ("Capstone", "capstone"), ("Runaround", "runaround")])
async def test_group_welcome_names_target(gtype, kind):
    from bot.cogs.puzzles import Puzzles
    cog = make_cog()
    group = _targeted_group()
    group.type = gtype
    channel = MagicMock()
    channel.send = AsyncMock()
    guild_data = MagicMock(website_url="https://x")
    target = SimpleNamespace(id=7, channel_mention="<#400>")
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = target
        await Puzzles.send_initial_group_channel_messages(
            cog, None, channel, tag_group=group, hunt=make_hunt(), guild_data=guild_data)
    embed = channel.send.await_args.kwargs["embed"]
    overview = next(f for f in embed.fields if f.name == "Overview")
    assert overview.value == (
        f"This channel is for general discussion of the round. Its {kind} is <#400>.")


@pytest.mark.asyncio
async def test_group_welcome_targetless_unchanged():
    from bot.cogs.puzzles import Puzzles
    cog = make_cog()
    group = make_round(id=5, name="Alpha", category_id=100)
    group.type = "Group"
    channel = MagicMock()
    channel.send = AsyncMock()
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        await Puzzles.send_initial_group_channel_messages(
            cog, None, channel, tag_group=group, hunt=make_hunt(),
            guild_data=MagicMock(website_url="https://x"))
    pdb.get_by_attr.assert_not_called()
    embed = channel.send.await_args.kwargs["embed"]
    overview = next(f for f in embed.fields if f.name == "Overview")
    assert overview.value == "This channel is for general discussion of the round."
