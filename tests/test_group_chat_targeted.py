"""A targeted group may keep a live general chat.

The chat is the channel stored on the group, never the target's own. Adoption's
name rules (group_chat.find_existing) never take a puzzle's channel. Readers
(reconcile reservation, rename plan, info refresh, welcome, deletes) follow the
stored id.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import category_layout as layout
from bot.core import group_chat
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
    by_id = {c.id: c for c in channels}
    guild.get_channel.side_effect = by_id.get
    return guild


# ------------------------------------------------------------ find_existing
#
# The name rules that used to be category_layout.group_chat_channel: they now
# run only to adopt a chat, and every other reader takes the stored id.

@pytest.fixture
def tables():
    """The tables find_existing consults; the puzzles table is each test's."""
    with patch("bot.core.group_chat.PuzzleJsonDb") as pdb, \
         patch("bot.core.group_chat.TagGroupJsonDb") as tdb, \
         patch("bot.core.group_chat.HuntJsonDb") as hdb:
        pdb.get_solved_by_channel_ids.return_value = {}
        tdb.get_by_chat_channel.return_value = None
        tdb.get_by_attr.return_value = None
        hdb.get_by_attr.return_value = None
        yield pdb


def _puzzle_channels(pdb, *ids):
    pdb.get_solved_by_channel_ids.side_effect = lambda asked: {
        cid: False for cid in asked if cid in ids}


def test_find_existing_chat_for_targeted_group(tables):
    group = _targeted_group()
    chat = _chan(300, clean_channel_name(group.name))
    target_ch = _chan(400, "⭐🧩-alpha")
    _puzzle_channels(tables, 400)
    assert group_chat.find_existing(_guild_with(target_ch, chat), group) is chat


def test_find_existing_checks_the_named_candidates_in_one_read(tables):
    group = _targeted_group()
    target_ch = _chan(400, clean_channel_name(group.name))   # stale, unglyphed
    chat = _chan(300, clean_channel_name(group.name))
    reads = []

    def solved_by_channel(ids):
        ids = list(ids)
        reads.append(sorted(ids))
        return {cid: False for cid in ids if cid == 400}
    tables.get_solved_by_channel_ids.side_effect = solved_by_channel
    assert group_chat.find_existing(_guild_with(target_ch, chat), group) is chat
    assert reads == [[300, 400]]


def test_find_existing_skips_a_demoted_ex_targets_channel(tables):
    """After a swap on a `!r` round whose default meta is named like the round,
    the demoted ex-meta's glyph-refreshed channel IS the bare chat name. It
    belongs to a puzzle row, so it is not the group's chat: there is none."""
    group = _targeted_group(target_puzzle_id=9)   # the new target, elsewhere
    ex_meta_ch = _chan(400, clean_channel_name(group.name))
    new_target_ch = _chan(500, "⭐🧩-late-meta")
    _puzzle_channels(tables, 400, 500)
    assert group_chat.find_existing(
        _guild_with(ex_meta_ch, new_target_ch), group) is None


def test_find_existing_takes_a_genuine_chat_beside_a_puzzle_channel(tables):
    group = _targeted_group(target_puzzle_id=9)
    name = clean_channel_name(group.name)
    ex_meta_ch = _chan(400, name)    # listed FIRST: a plain name match would pick it
    chat = _chan(300, name)          # no puzzle row: the real chat
    _puzzle_channels(tables, 400)
    assert group_chat.find_existing(_guild_with(ex_meta_ch, chat), group) is chat


def test_find_existing_reads_nothing_when_no_channel_has_the_name(tables):
    group = _targeted_group()
    assert group_chat.find_existing(
        _guild_with(_chan(400, "⭐🧩-alpha")), group) is None
    tables.get_solved_by_channel_ids.assert_not_called()


def test_the_stored_chat_is_returned_and_no_other_name_match():
    group = _targeted_group()
    name = clean_channel_name(group.name)
    target_ch = _chan(400, name)   # listed FIRST, so a plain name match would pick it
    chat = _chan(300, name)
    guild = _guild_with(target_ch, chat)
    assert group_chat.channel(guild, group) is None   # nothing stored: none
    group.chat_channel_id = 300
    assert group_chat.channel(guild, group) is chat


# ------------------------------------------------------------ reconcile reservation

def test_reserved_ids_include_targeted_groups_chat():
    group = _targeted_group(category_id=100)
    group.chat_channel_id = 300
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
    group.chat_channel_id = 300
    name = clean_channel_name(group.name)
    target_ch = _chan(400, name)
    chat = _chan(300, name)
    guild = _guild_with(target_ch, chat)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    plan = layout.group_rename_plan(guild, group, "Beta", dao)
    renamed = {obj.id: new for obj, new in plan if obj in (chat, target_ch)}
    assert renamed == {300: "beta-general"}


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
    with patch("bot.store.GuildSettingsDb"):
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
    assert embed.description == f"General chat for {group.name}. Its {kind} is <#400>."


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
    assert embed.description == "General chat for Alpha."


# ------------------------------------------------------------ welcome: empty mention

@pytest.mark.asyncio
async def test_group_welcome_empty_target_mention_keeps_plain_text():
    from bot.cogs.puzzles import Puzzles
    cog = make_cog()
    group = _targeted_group()
    channel = MagicMock()
    channel.send = AsyncMock()
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = SimpleNamespace(id=7, channel_mention="")
        await Puzzles.send_initial_group_channel_messages(
            cog, None, channel, tag_group=group, hunt=make_hunt(),
            guild_data=MagicMock(website_url="https://x"))
    embed = channel.send.await_args.kwargs["embed"]
    assert embed.description == f"General chat for {group.name}."


# ------------------------------------------------------------ deletes: stale target channel

def _stale_target_guild(group):
    """A primary category holding a stale, unglyphed target channel (400) ahead of
    the kept chat (300), both named like the group. 400 stays in the guild cache
    after its delete, as discord.py's does until the gateway event."""
    name = clean_channel_name(group.name)
    target_ch = _chan(400, name)
    chat = _chan(300, name)
    cat = MagicMock(id=group.category_id)
    cat.text_channels = [target_ch, chat]
    cat.channels = [target_ch, chat]
    cat.delete = AsyncMock()
    guild = MagicMock()
    guild.categories = [cat]
    by_id = {400: target_ch, 300: chat}
    guild.get_channel = MagicMock(side_effect=by_id.get)
    guild.get_channel_or_thread = guild.get_channel
    return guild


@pytest.mark.asyncio
async def test_narrow_delete_round_deletes_kept_chat_not_stale_target_twice():
    from bot.core.puzzle_service import PuzzleService
    from tests.conftest import make_puzzle
    svc = PuzzleService(MagicMock(**{"get_cog.return_value": None}))
    group = _targeted_group(category_id=100, target_puzzle_id=7)
    group.chat_channel_id = 300
    guild = _stale_target_guild(group)
    target = make_puzzle(id=7, is_target=True, channel_id=400, tags=[5])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.store.PuzzleJsonDb") as store_pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as tgcdb, \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=False)), \
         patch.object(svc, "_safe_delete_channel", AsyncMock(return_value=True)) as safe_delete:
        pdb.get_all_from_tag_group.return_value = [target]
        pdb.get_by_attr.return_value = None
        pdb.get_minis.return_value = []
        store_pdb.get_by_attr.return_value = None   # the target row is already deleted
        tgcdb.get_for_group.return_value = []
        await svc.delete_round(guild, make_hunt(category_id=500), group, keep_puzzles=True)
    deleted = [c.args[1] for c in safe_delete.await_args_list]
    assert deleted.count(300) == 1    # the kept chat
    assert deleted.count(400) == 1    # the target, once, never again as "the chat"


@pytest.mark.asyncio
async def test_delete_hunt_deletes_kept_chat_not_stale_target_twice():
    from bot.core.puzzle_service import PuzzleService
    from tests.conftest import make_puzzle
    svc = PuzzleService(MagicMock(**{"get_cog.return_value": None}))
    group = _targeted_group(category_id=100, target_puzzle_id=7)
    group.chat_channel_id = 300
    guild = _stale_target_guild(group)
    target = make_puzzle(id=7, is_target=True, channel_id=400, tags=[5])
    with patch("bot.core.puzzle_service.HuntJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.store.PuzzleJsonDb") as store_pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as tgcdb, \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=False)), \
         patch.object(svc, "_gsheet_cog", return_value=None), \
         patch.object(svc, "_safe_delete_channel", AsyncMock(return_value=True)) as safe_delete:
        pdb.get_all_from_hunt.return_value = [target]
        store_pdb.get_by_attr.return_value = None   # puzzle rows are already deleted
        rdb.get_all.return_value = [group]
        tgcdb.get_for_group.return_value = []
        await svc.delete_hunt(guild, make_hunt(id=10))
    deleted = [c.args[1] for c in safe_delete.await_args_list]
    assert deleted.count(300) == 1
    assert deleted.count(400) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("target_puzzle_id", [0, 7], ids=["bare-group", "targeted-group"])
async def test_full_delete_round_deletes_the_group_chat(target_puzzle_id):
    """keep_puzzles=False on a single-category round used to delete only the
    divider + category; Discord does not cascade, so the group's chat channel
    was left orphaned at guild root."""
    from bot.core.puzzle_service import PuzzleService
    from tests.conftest import make_puzzle
    svc = PuzzleService(MagicMock(**{"get_cog.return_value": None}))
    group = _targeted_group(category_id=100, target_puzzle_id=target_puzzle_id)
    if not target_puzzle_id:
        group.type = "Group"
    group.chat_channel_id = 300
    chat = _chan(300, clean_channel_name(group.name))
    feeder_ch = _chan(800, "feeder")
    cat = MagicMock(id=100)
    cat.text_channels = [chat, feeder_ch]
    cat.channels = [chat, feeder_ch]
    cat.delete = AsyncMock()
    guild = MagicMock()
    guild.categories = [cat]
    by_id = {300: chat, 800: feeder_ch}
    guild.get_channel = MagicMock(side_effect=by_id.get)
    guild.get_channel_or_thread = guild.get_channel
    members = [make_puzzle(id=8, channel_id=800, tags=[5])]
    if target_puzzle_id:
        members.append(make_puzzle(id=7, is_target=True, channel_id=0, tags=[5]))
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.store.PuzzleJsonDb") as store_pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as tgcdb, \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=False)), \
         patch.object(svc, "_gsheet_cog", return_value=None), \
         patch.object(svc, "_safe_delete_channel", AsyncMock(return_value=True)) as safe_delete:
        pdb.get_all_from_tag_group.return_value = members
        pdb.get_by_attr.return_value = None
        pdb.get_minis.return_value = []
        store_pdb.get_by_attr.return_value = None
        store_pdb.get_solved_by_channel_ids.return_value = {}   # rows already deleted
        rdb.get_all.return_value = [group]
        tgcdb.get_for_group.return_value = []
        await svc.delete_round(guild, make_hunt(category_id=500), group, keep_puzzles=False)
    deleted = [c.args[1] for c in safe_delete.await_args_list]
    assert 300 in deleted
    cat.delete.assert_awaited_once()
