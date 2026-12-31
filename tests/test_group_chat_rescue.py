"""When a group's category goes away, another group's chat in it does not.

Fern was folded into Plum's category and people had used its chat, so
#fern-general sits there still. Plum is then deleted, folded, converted to a
puzzle or archived (user, 2026-12-31): the chat travels with a fold, and
otherwise goes to the hunt's general category. These drive the real
category_layout and group_chat over tests/fake_guild.py.
"""
from functools import partial
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.puzzles import Puzzles
from bot.core import category_layout, group_chat
from tests.conftest import make_cog
from tests.fake_guild import World

SOMEONE = 7
PLUM, OLIVE, FERN = 1, 2, 3
PLUM_CHAT, FERN_CHAT = 100, 300


@pytest.fixture(params=["not split", "split"])
def world(request):
    w = World()
    w.plum = w.group(PLUM, "Plum", posts=[SOMEONE])
    w.olive = w.group(OLIVE, "Olive")
    plum_category = next(c for c in w.guild.categories if c.name == "Plum")
    w.fern = w.group(FERN, "Fern", home=plum_category, posts=[SOMEONE])
    # A puzzle of Fern's that is nothing to do with Plum, and one of Plum's.
    w.fennel = w.puzzle(31, "Fennel", plum_category, {FERN: "feeds"})
    w.damson = w.puzzle(11, "Damson", plum_category, {PLUM: "feeds"})
    w.is_split = request.param == "split"
    if w.is_split:
        w.split(w.plum)
    with w.patched():
        yield w


def _target(world, group):
    return next(p for p in world.puzzles if p.id == group.target_puzzle_id)


async def _delete_keeping(w):
    return await w.svc.delete_round(w.guild, w.hunt, w.plum, keep_puzzles=True)


async def _delete_fully(w):
    return await w.svc.delete_round(w.guild, w.hunt, w.plum, keep_puzzles=False)


async def _fold(w):
    return await w.svc.consolidate_to(w.guild, w.hunt, w.plum, w.olive)


async def _convert(w):
    return await w.svc.convert_to_puzzle(w.guild, w.hunt, _target(w, w.plum))


@pytest.mark.parametrize("action,where", [
    (_delete_keeping, "General"), (_delete_fully, "General"),
    (_fold, "Olive"), (_convert, "General")])
async def test_ferns_chat_outlives_plums_category(world, action, where):
    if action is _convert and not world.is_split:
        where = "Plum"          # an unsplit category stays when its group goes
    await action(world)
    await world.settle()

    chat = world.guild.get_channel(FERN_CHAT)
    assert chat is not None
    assert chat.messages[-1] == SOMEONE
    assert world.fern.chat_channel_id == FERN_CHAT
    assert world.category_of(FERN_CHAT) == where
    assert group_chat.channel(world.guild, world.fern) is chat
    assert ("Plum" in [c.name for c in world.guild.categories]) is (where == "Plum")


@pytest.mark.parametrize("action", [_delete_keeping, _delete_fully, _fold, _convert])
async def test_a_chat_that_will_not_move_keeps_its_category(world, action):
    world.guild.stuck.add(FERN_CHAT)
    if action is _fold:
        with pytest.raises(RuntimeError, match="discord_error"):
            await action(world)
        assert world.plum.category_id == world.guild.get_channel(FERN_CHAT).category_id
    else:
        await action(world)
    await world.settle()

    assert world.fern.chat_channel_id == FERN_CHAT
    assert world.category_of(FERN_CHAT) == "Plum"


@pytest.mark.parametrize("action", [_delete_keeping, _delete_fully])
async def test_a_chat_that_will_not_move_is_named_to_whoever_deleted_the_group(world, action):
    world.guild.stuck.add(FERN_CHAT)
    assert "fern-general" in await action(world)
    await world.settle()


@pytest.mark.parametrize("action", [_delete_keeping, _convert])
async def test_ferns_puzzles_outlive_plums_category_too(world, action):
    """Fern's own target also feeds Plum (the usual nested meta): its home is the
    doomed category, so "it is already home" must not read as moved out."""
    _target(world, world.fern).add_edge(PLUM, "feeds")
    await action(world)
    await world.settle()
    for puzzle in (_target(world, world.fern), world.fennel, world.damson):
        assert world.guild.get_channel(puzzle.channel_id) is not None, puzzle.name
        assert world.category_of(puzzle.channel_id) is not None, puzzle.name


async def test_plums_own_chat_goes_when_plum_is_converted(world):
    """Convert to feeder ends the group, so its chat goes with it, as for Delete group."""
    await _convert(world)
    await world.settle()
    assert world.guild.get_channel(PLUM_CHAT) is None
    assert world.plum not in world.groups
    # The puzzle that was the target, and its feeder, keep their channels.
    assert [world.guild.get_channel(p.channel_id).name for p in (world.damson, next(
        p for p in world.puzzles if p.id == PLUM * 10))] == ["damson", "plum"]


async def test_a_chat_discord_will_not_delete_is_told_and_listed_by_reconcile(world):
    """The group is gone and the chat is a stray where !reconcile looks."""
    world.guild.undeletable.add(PLUM_CHAT)
    told = []
    await world.svc.convert_to_puzzle(world.guild, world.hunt, _target(world, world.plum),
                                      warnings=told)
    await world.settle()
    assert len(told) == 1 and "refused to delete" in told[0] and "!reconcile" in told[0]
    assert world.plum not in world.groups
    assert world.category_of(PLUM_CHAT) == "General"
    report = MagicMock()
    world.svc._collect_orphan_channels(world.guild, world.hunt, world.puzzles, report,
                                       {world.hunt.category_id}, world.groups)
    assert PLUM_CHAT in [c.args[0] for c in report.add_orphan_channel.call_args_list]


async def test_a_chat_that_can_be_neither_deleted_nor_moved_is_told_as_that(world):
    world.guild.undeletable.add(PLUM_CHAT)
    world.guild.stuck.add(PLUM_CHAT)
    told = []
    await world.svc.convert_to_puzzle(world.guild, world.hunt, _target(world, world.plum),
                                      warnings=told)
    assert len(told) == 1 and "by hand" in told[0] and "!reconcile" not in told[0]


async def test_a_folded_groups_chat_goes_when_that_group_is_converted(world):
    await world.svc.convert_to_puzzle(world.guild, world.hunt, _target(world, world.fern))
    await world.settle()
    assert world.guild.get_channel(FERN_CHAT) is None
    assert world.guild.get_channel(PLUM_CHAT) is not None


async def test_converting_with_no_guild_deletes_no_channel(world):
    await world.svc.convert_to_puzzle(None, world.hunt, _target(world, world.plum))
    assert world.guild.get_channel(PLUM_CHAT) is not None


# ------------------------------------------------------------------- the helper

def test_other_groups_chats_leaves_out_the_groups_own(world):
    plum_category = next(c for c in world.guild.categories if c.name == "Plum")
    assert [c.id for c in group_chat.other_groups_chats(plum_category, world.plum)] == [FERN_CHAT]
    assert [c.id for c in group_chat.other_groups_chats(plum_category, world.fern)] == [PLUM_CHAT]
    assert group_chat.other_groups_chats(world.general, world.plum) == []


# ------------------------------------------------------------------ !archive_group

def _archive_cog(world, copied, *, fails_on=None):
    cog = make_cog(hunt=world.hunt)
    # A cog made without discord.py's set-up: its commands call each other unbound.
    cog.archive_category = partial(Puzzles.archive_category.callback, cog)
    cog.archive_channel = partial(Puzzles.archive_channel.callback, cog)
    cog._owner_for_channel = MagicMock(return_value=(world.plum, world.group_rows))
    lobby = world.guild.get_channel(world.hunt.channel_id)
    lobby.send = AsyncMock()
    cog.get_hunt_channel = MagicMock(return_value=lobby)
    cog.get_channel_type = MagicMock(return_value="Metapuzzle")

    async def archive(bot, dest, webhook, source, *, thread_name):
        if source.id == fails_on:
            raise discord.HTTPException(MagicMock(status=500, reason="x"), "copy failed")
        # Its id is still the group's while its messages are being copied.
        copied.append((source.name, list(source.messages), world.fern.chat_channel_id))
        await source.delete()
    ctx = MagicMock(guild=world.guild, send=AsyncMock())
    ctx.channel = world.guild.get_channel(_target(world, world.plum).channel_id)
    patches = (patch("bot.core.hunt_archive.archive_and_delete_channel", side_effect=archive),
               patch("bot.core.hunt_archive.ensure_webhook", AsyncMock()),
               patch("bot.core.hunt_archive.PuzzleJsonDb", world.puzzle_db),
               patch("bot.cogs.puzzles.TagGroupJsonDb", world.group_db))
    return cog, ctx, patches


async def _run_archive_group(cog, ctx, patches):
    with patches[0], patches[1], patches[2], patches[3]:
        return await cog.archive_round.callback(cog, ctx)


async def test_archiving_plum_archives_ferns_chat_as_it_does_ferns_puzzles(world):
    """Fern's own puzzle channels in the category are copied into threads and
    deleted with it, so Fern's chat is too. Then Fern has no chat: its stored id
    must not go on naming a channel that has gone."""
    copied = []
    assert await _run_archive_group(*_archive_cog(world, copied)) is True
    by_name = {name: (messages, stored) for name, messages, stored in copied}
    assert set(by_name) == {"plum-general", "plum", "damson", "fern-general", "fern", "fennel"}
    assert by_name["fern-general"] == ([999, SOMEONE], FERN_CHAT)
    assert not world.fern.chat_channel_id
    assert not world.plum.chat_channel_id
    assert world.olive.chat_channel_id == 200


async def test_a_chat_that_cannot_be_copied_is_not_archived(world):
    copied = []
    with pytest.raises(discord.HTTPException):
        await _run_archive_group(*_archive_cog(world, copied, fails_on=FERN_CHAT))
    assert world.guild.get_channel(FERN_CHAT) is not None
    assert world.fern.chat_channel_id == FERN_CHAT
    assert "Plum" in [c.name for c in world.guild.categories]


def _solved_world():
    """The hunt's solved category, with Fern folded into it: a used chat, a
    solved target nobody wrote much in, and nothing else."""
    w = World()
    w.hunt.name = "Hunt"
    w.solved = w.guild.category("Hunt-solved")
    w.fern = w.group(FERN, "Fern", home=w.solved, posts=[SOMEONE])
    w.quiet = _target(w, w.fern)
    w.quiet.solved = True
    return w


async def _archive_solved(w):
    cog = make_cog(hunt=w.hunt)
    cog.get_solved_puzzle_category = MagicMock(return_value="Hunt-solved")
    lobby = MagicMock(send=AsyncMock())
    cog.get_hunt_channel = MagicMock(return_value=lobby)
    cog.service.safe_rename = AsyncMock()
    with w.patched(), patch("bot.cogs.puzzles.TagGroupJsonDb", w.group_db), \
            patch("bot.cogs.puzzles.PuzzleJsonDb", w.puzzle_db):
        await cog.archive_solved_manually.callback(cog, MagicMock(guild=w.guild, send=AsyncMock()))
    await w.settle()
    return cog, [c.args[0] for c in lobby.send.await_args_list]


async def test_archive_solved_manually_never_deletes_a_quiet_chat():
    """It deletes channels with few messages: a group's chat is moved instead,
    under its own name."""
    w = _solved_world()
    cog, said = await _archive_solved(w)
    assert w.guild.get_channel(w.quiet.channel_id) is None
    assert w.category_of(FERN_CHAT) == "General"
    assert w.solved not in w.guild.categories
    assert "successfully" in said[-1]
    cog.service.safe_rename.assert_not_awaited()


async def test_archive_solved_manually_moves_an_unsolved_puzzle_however_quiet():
    w = _solved_world()
    reopened = w.puzzle(31, "Reopened", w.solved, {FERN: "feeds"})
    cog, _said = await _archive_solved(w)
    assert w.category_of(reopened.channel_id) == "General"
    cog.service.safe_rename.assert_not_awaited()


@pytest.mark.parametrize("solved", [False, True])
async def test_archive_solved_manually_leaves_a_channel_that_has_just_left(solved):
    """The cache still shows it in the solved category. Solved or not, it is
    somewhere else now: neither deleted nor fetched back."""
    w = _solved_world()
    olive = w.group(OLIVE, "Olive")
    gone = w.puzzle(31, "Gone", w.solved, {OLIVE: "feeds"})
    gone.solved = solved
    w.guild.lag = 0.02
    w.guild.get_channel(gone.channel_id).put_in(olive.category_id)
    await _archive_solved(w)
    assert w.guild.get_channel(gone.channel_id) is not None
    assert w.category_of(gone.channel_id) == "Olive"


async def test_archive_solved_manually_keeps_the_category_of_a_chat_the_cache_misses():
    w = _solved_world()
    w.group(OLIVE, "Olive", posts=[SOMEONE])
    w.guild.get_channel(200).really_in = w.solved.id
    _cog, said = await _archive_solved(w)
    assert w.category_of(200) == "Hunt-solved"
    assert "Hunt-solved" in said[-1] and "not deleted" in said[-1]


# ---------------------------------------------------- category clean-up, for real

async def test_folding_an_overflow_category_moves_a_chat_out_first():
    w = World()
    plum = w.group(PLUM, "Plum")
    w.split(plum)
    overflow = w.guild.category("Plum (2)")
    w.group_rows.commit(w.group_rows.make_row(PLUM, overflow.id, "unsolved", 1))
    w.group(FERN, "Fern", home=overflow, posts=[SOMEONE])
    with w.patched():
        await category_layout.consolidate(w.guild, PLUM, w.group_rows)
    assert overflow not in w.guild.categories
    assert w.category_of(FERN_CHAT) == "Plum"


async def test_undoing_a_split_moves_a_chat_out_of_the_solved_category_first():
    w = World()
    plum = w.group(PLUM, "Plum")
    solved = w.split(plum)
    w.group(FERN, "Fern", home=solved, posts=[SOMEONE])
    with w.patched():
        await category_layout.consolidate(w.guild, PLUM, w.group_rows)
    assert solved not in w.guild.categories
    assert w.category_of(FERN_CHAT) == "Plum"


async def test_an_overflow_category_holding_only_a_chat_is_not_empty():
    w = World()
    plum = w.group(PLUM, "Plum")
    w.split(plum)
    overflow = w.guild.category("Plum (2)")
    w.group_rows.commit(w.group_rows.make_row(PLUM, overflow.id, "unsolved", 1))
    w.guild.channel("fern-general", overflow, id=FERN_CHAT)
    w.guild.stuck.add(FERN_CHAT)
    with w.patched():
        await category_layout.consolidate(w.guild, PLUM, w.group_rows)
    assert w.category_of(FERN_CHAT) == "Plum (2)"


async def test_absorbing_a_hand_made_category_leaves_a_chat_and_the_category():
    w = World()
    hand_made = w.guild.category("By hand")
    w.group(FERN, "Fern", home=hand_made, posts=[SOMEONE])
    with w.patched(), patch.object(category_layout, "is_managed_category", return_value=False):
        report = await w.svc.absorb_category(w.guild, w.hunt, hand_made)
    assert report["deleted"] is False
    assert w.category_of(FERN_CHAT) == "By hand"


def test_reconcile_reserves_a_folded_chat():
    """Orphans are what `!reconcile apply-orphans` deletes."""
    w = World()
    w.group(PLUM, "Plum")
    plum_category = next(c for c in w.guild.categories if c.name == "Plum")
    w.group(FERN, "Fern", home=plum_category, posts=[SOMEONE])
    stray = w.guild.channel("stray", plum_category)
    report = MagicMock()
    with w.patched():
        w.svc._collect_orphan_channels(
            w.guild, w.hunt, w.puzzles, report, {c.id for c in w.guild.categories}, w.groups)
    report.add_orphan_channel.assert_called_once_with(stray.id, "stray")


async def test_the_fake_server_orphans_channels_as_discord_does():
    """The tests above lean on this: a deleted category leaves its channels at
    the top level, it does not take them with it."""
    w = World()
    lobby = w.general.channels[0]
    await w.general.delete()
    assert w.guild.get_channel(lobby.id) is lobby
    assert lobby.category is None


# ----------------------------------------------------- what the previews are told

@pytest.mark.parametrize("posts,unreadable,used", [
    ([], False, False), ([SOMEONE], False, True), ([], True, True)])
async def test_group_chat_used(posts, unreadable, used):
    w = World()
    plum = w.group(PLUM, "Plum", posts=posts)
    w.guild.get_channel(PLUM_CHAT).unreadable = unreadable
    assert await w.svc.group_chat_used(w.guild, plum) is used


async def test_a_group_with_no_chat_or_no_server_has_none_used():
    w = World()
    assert await w.svc.group_chat_used(w.guild, w.group(PLUM, "Plum", chat=False)) is False
    assert await w.svc.group_chat_used(None, w.group(OLIVE, "Olive", posts=[SOMEONE])) is False
