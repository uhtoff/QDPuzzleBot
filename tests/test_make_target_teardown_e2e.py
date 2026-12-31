"""make_group_target then !convert_to_group, end to end through the REAL
category_layout and group_chat (neither group_chat.channel nor
primary_category is mocked).

The feature rescues game state, so the Group teardown may delete the target
ONLY on positive evidence that it is the bot-made meta of a `!r` round: a
guild in hand, no kept general chat, and the target named like the group. A
`!r` round has no separate chat (its meta's channel is the round's chat), so
the old "a channel named like the group exists" test could not tell a member
adopted by make_group_target from the bot-made meta, and deleted the former.
"""
from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.discord_channels import SOLVE_DIVIDER, clean_channel_name
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_make_group_target import _service

GROUP_ID = 42
CATEGORY_ID = 900


def _chan(id, name):
    ch = MagicMock()
    ch.id = id
    ch.name = name
    return ch


def _r_round(meta_name):
    """A `!r Alpha` round: category 900, its meta (id 7, channel 555) and one
    member (id 5, channel 444). No general chat channel: a `!r` round has
    none."""
    group = make_round(id=GROUP_ID, name="Alpha", target_puzzle_id=7,
                       category_id=CATEGORY_ID)
    group.type = "Metapuzzle"
    meta = make_puzzle(id=7, name=meta_name, is_target=True, channel_id=555,
                       tags=[GROUP_ID])
    meta.add_edge(GROUP_ID, "target")
    member = make_puzzle(id=5, name="Late Meta", channel_id=444, tags=[GROUP_ID])
    member.add_edge(GROUP_ID, "feeds")
    return group, meta, member


def _guild(*channels):
    category = MagicMock(id=CATEGORY_ID)
    category.text_channels = list(channels)
    guild = MagicMock()
    guild.categories = [category]
    guild.get_channel.side_effect = lambda cid: next(
        (c for c in channels if c.id == cid), None)
    return guild


def _fake_puzzle_db(mpdb, puzzles):
    """The puzzles table over *puzzles*: by id, by channel, and the
    duplicate-name check (case-insensitive, like the puzzles.name collation)."""
    mpdb.commit.side_effect = lambda p: None
    mpdb.get_by_attr.side_effect = lambda **kw: puzzles.get(kw.get("id"))
    mpdb.get_minis.return_value = []
    mpdb.get_all_from_tag_group.return_value = list(puzzles.values())
    mpdb.get_solved_by_channel_ids.side_effect = lambda ids: {
        cid: False for cid in ids if any(p.channel_id == cid for p in puzzles.values())}

    def dupes(name, hunt_id, exclude_puzzle_id=None):
        return any(p.name.casefold() == name.casefold() and p.id != exclude_puzzle_id
                   for p in puzzles.values())
    mpdb.check_duplicates_in_hunt.side_effect = dupes
    deleted = []

    def delete(pid):
        deleted.append(pid)
        puzzles.pop(pid, None)
    mpdb.delete.side_effect = delete
    return deleted


async def _drive(group, puzzles, guild, steps, *, real_tidy=False):
    svc = _service()
    gsheet = MagicMock()
    gsheet.delete_puzzle_spreadsheet = AsyncMock()
    gsheet.promote_tab_to_group = AsyncMock()
    svc.bot.get_cog.return_value = gsheet

    def tag_group_by_attr(**kw):
        if "target_puzzle_id" in kw:
            return group if group.target_puzzle_id == kw["target_puzzle_id"] else None
        return group if kw.get("id") == GROUP_ID else None
    hunt = make_hunt()
    mpdb = MagicMock()
    deleted = _fake_puzzle_db(mpdb, puzzles)
    tidy = (nullcontext() if real_tidy else
            patch("bot.core.category_layout.tidy_category", AsyncMock(return_value=0)))
    with patch("bot.core.puzzle_service.PuzzleJsonDb", mpdb), \
         patch("bot.store.PuzzleJsonDb", mpdb), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as mhdb, \
         tidy:
        mrdb.commit.side_effect = lambda r: None
        mrdb.get_by_attr.side_effect = tag_group_by_attr
        mhdb.get_by_attr.return_value = hunt
        for step in steps:
            await step(svc, guild, hunt)
    return svc, gsheet, deleted


@pytest.mark.asyncio
async def test_swap_then_convert_to_group_demotes_the_adopted_target():
    """`!r Alpha` with its meta renamed "Final Answer": swap the target to a
    member, then convert to a plain Group. The adopted member is a real puzzle
    and must be demoted, never deleted (sheet and row kept)."""
    group, meta, member = _r_round("Final Answer")
    puzzles = {7: meta, 5: member}
    guild = _guild(_chan(555, "final-answer"), _chan(444, "late-meta"))

    async def swap(svc, guild, hunt):
        await svc.make_group_target(guild, hunt, group, member, old_target="keep")

    async def to_group(svc, guild, hunt):
        assert group.target_puzzle_id == 5
        await svc.convert_to_type(guild, hunt, member, "Group")

    svc, gsheet, deleted = await _drive(group, puzzles, guild, [swap, to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    assert group.target_puzzle_id == 0
    assert member.is_target is False
    assert member.edges_for(GROUP_ID) == {"none"}
    svc.safe_rename.assert_not_awaited()


@pytest.mark.asyncio
async def test_swap_on_a_round_named_like_its_meta_then_convert_demotes():
    """The default `!r Alpha` meta is named "Alpha"; after the swap its
    channel is the bare chat name, but it is a puzzle's channel, not a chat.
    The adopted target ("Late Meta") is still demoted on a Group convert."""
    group, meta, member = _r_round("Alpha")
    puzzles = {7: meta, 5: member}
    guild = _guild(_chan(555, clean_channel_name("Alpha")), _chan(444, "late-meta"))

    async def swap(svc, guild, hunt):
        await svc.make_group_target(guild, hunt, group, member, old_target="keep")

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(guild, hunt, member, "Group")

    svc, gsheet, deleted = await _drive(group, puzzles, guild, [swap, to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    assert member.edges_for(GROUP_ID) == {"none"}
    assert meta.edges_for(GROUP_ID) == {"feeds"}   # kept, re-edged by the swap


@pytest.mark.asyncio
async def test_no_guild_demotes():
    """Without a guild the teardown cannot see whether a chat exists, so it
    has no positive evidence and demotes — even the bot-made meta."""
    group, meta, member = _r_round("Alpha")
    puzzles = {7: meta, 5: member}

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(None, hunt, meta, "Group")

    _svc, gsheet, deleted = await _drive(group, puzzles, None, [to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    assert meta.edges_for(GROUP_ID) == {"none"}


@pytest.mark.asyncio
async def test_bot_made_meta_with_no_chat_is_deleted_and_its_channel_repurposed():
    """Today's behaviour kept: the bot-made `!r Alpha` meta, named like the
    round, with no kept chat, is deleted and its channel becomes the chat."""
    group, meta, member = _r_round("Alpha")
    puzzles = {7: meta, 5: member}
    meta_ch = _chan(555, "⭐🧩-alpha")
    guild = _guild(meta_ch, _chan(444, "late-meta"))

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(guild, hunt, meta, "Group")

    svc, gsheet, deleted = await _drive(group, puzzles, guild, [to_group])
    assert deleted == [7]
    gsheet.delete_puzzle_spreadsheet.assert_awaited_once_with(meta)
    assert group.target_puzzle_id == 0
    svc.safe_rename.assert_awaited_once_with(meta_ch, clean_channel_name("Alpha"))
    assert group.chat_channel_id == 555   # found by its id from here on


@pytest.mark.asyncio
async def test_bot_made_name_match_is_case_insensitive():
    """The name test is the duplicate-name check's (case-insensitive)."""
    group, meta, member = _r_round("ALPHA")
    puzzles = {7: meta, 5: member}
    guild = _guild(_chan(555, "⭐🧩-alpha"), _chan(444, "late-meta"))

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(guild, hunt, meta, "Group")

    _svc, _gsheet, deleted = await _drive(group, puzzles, guild, [to_group])
    assert deleted == [7]


# --- G5: an in-place promote is never deleted; the delete sweeps minis ------

def _promoted_in_place(name="Foo"):
    """A hand-made puzzle "Foo" (id 7, channel 555) promoted in place by
    !convert_to_meta: the group is named like it and its home
    (tag_group.category_id) is the puzzle's own channel, so there is no
    primary category and no chat. One member (id 5)."""
    group = make_round(id=GROUP_ID, name=name, target_puzzle_id=7, category_id=555)
    group.type = "Metapuzzle"
    meta = make_puzzle(id=7, name=name, is_target=True, channel_id=555, tags=[GROUP_ID])
    meta.add_edge(GROUP_ID, "target")
    member = make_puzzle(id=5, name="Feeder", channel_id=444, tags=[GROUP_ID])
    member.add_edge(GROUP_ID, "feeds")
    return group, meta, member


@pytest.mark.asyncio
async def test_in_place_promote_then_convert_to_group_demotes_and_keeps_the_sheet():
    """G5: category_id == the target's channel is positive evidence of an
    in-place promote, so the name match must not delete solver work."""
    group, meta, member = _promoted_in_place()
    puzzles = {7: meta, 5: member}
    guild = _guild(_chan(555, "⭐🧩-foo"), _chan(444, "feeder"))

    async def to_group(svc, guild, hunt):
        assert svc.group_convert_deletes_target(guild, hunt, meta) is False
        await svc.convert_to_type(guild, hunt, meta, "Group")

    svc, gsheet, deleted = await _drive(group, puzzles, guild, [to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    assert group.target_puzzle_id == 0
    assert meta.is_target is False
    assert meta.edges_for(GROUP_ID) == {"none"}


@pytest.mark.asyncio
async def test_group_convert_deletes_target_predicts_the_bot_made_delete():
    """The predicate the confirm prompt asks answers True for the `!r` meta
    the teardown deletes, and False for a puzzle that is not a target."""
    group, meta, member = _r_round("Alpha")
    puzzles = {7: meta, 5: member}
    guild = _guild(_chan(555, "⭐🧩-alpha"), _chan(444, "late-meta"))
    seen = {}

    async def ask(svc, guild, hunt):
        seen["meta"] = svc.group_convert_deletes_target(guild, hunt, meta)
        seen["member"] = svc.group_convert_deletes_target(guild, hunt, member)

    await _drive(group, puzzles, guild, [ask])
    assert seen == {"meta": True, "member": False}


@pytest.mark.asyncio
async def test_bot_made_delete_sweeps_the_targets_minis():
    """The delete branch removes the target's minis through delete_puzzle,
    as delete_puzzle and delete_round do, instead of leaving them orphaned
    (nothing deletes a mini's row when its parent's goes)."""
    group, meta, member = _r_round("Alpha")
    mini = make_puzzle(id=71, name="Alpha mini 1", channel_id=5551, tags=[])
    mini.mini_of = 7
    puzzles = {7: meta, 5: member, 71: mini}
    guild = _guild(_chan(555, "⭐🧩-alpha"), _chan(444, "late-meta"))

    async def to_group(svc, guild, hunt):
        svc.bot.get_cog.return_value.delete_puzzle_spreadsheet.reset_mock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb.get_minis",
                   side_effect=lambda pid: [mini] if pid == 7 else []), \
             patch("bot.core.puzzle_service.voice.delete_puzzle_voice_now", AsyncMock()):
            await svc.convert_to_type(guild, hunt, meta, "Group")

    _svc, gsheet, deleted = await _drive(group, puzzles, guild, [to_group])
    assert deleted == [71, 7]
    gsheet.delete_puzzle_spreadsheet.assert_any_await(mini)
    gsheet.delete_puzzle_spreadsheet.assert_any_await(meta)


# --- !r names its meta "X - meta": that is bot-made too ---------------------

async def _deletes_target(group, meta, *others):
    """What group_convert_deletes_target (the confirm prompt's predicate)
    answers for *meta*, through the real category_layout, with *meta* and
    *others* as the hunt's puzzles."""
    puzzles = {p.id: p for p in (meta, *others)}
    guild = _guild(*(_chan(p.channel_id, clean_channel_name(p.name)) for p in puzzles.values()))
    seen = {}

    async def ask(svc, guild, hunt):
        seen["meta"] = svc.group_convert_deletes_target(guild, hunt, meta)

    await _drive(group, puzzles, guild, [ask])
    return seen["meta"]


@pytest.mark.asyncio
@pytest.mark.parametrize("meta_name, bot_made", [
    ("Alpha - meta", True),    # what `!r Alpha` names it (meta_puzzle_name_for "Round")
    ("alpha - META", True),    # same case-insensitive comparison as today
    ("Alpha", True),           # what `!mp Alpha` names it
    ("Final Answer", False),   # a hand-renamed meta
    ("Alpha - meta 2", False), # near miss: not a name the create command gives
    ("Alpha meta", False),
])
async def test_bot_made_accepts_either_name_the_create_command_gives(meta_name, bot_made):
    group, meta, member = _r_round(meta_name)
    assert await _deletes_target(group, meta, member) is bot_made


@pytest.mark.asyncio
async def test_an_r_meta_name_shared_with_another_puzzle_is_not_bot_made():
    """The uniqueness check applies to the "X - meta" name too: if another
    puzzle has that name, the target is not positively the bot's meta."""
    group, meta, member = _r_round("Alpha - meta")
    twin = make_puzzle(id=9, name="Alpha - Meta", channel_id=666, tags=[])
    assert await _deletes_target(group, meta, member, twin) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("meta_name", ["Foo", "Foo - meta"])
async def test_an_in_place_promote_is_never_bot_made_whatever_its_name(meta_name):
    group, meta, member = _promoted_in_place("Foo")
    meta.name = meta_name
    assert await _deletes_target(group, meta, member) is False


# --- the tidy after make_group_target keeps the chat first (user, 2026-12-31) ---

@pytest.mark.asyncio
async def test_make_group_target_leaves_the_chat_above_the_new_target():
    """A group with a general chat: after the swap the category reads chat, new
    target, the rest, divider. The real tidy_category does the ordering."""
    group, meta, member = _r_round("Old Meta")
    group.chat_channel_id = 321
    channels = [_chan(321, "alpha-general"), _chan(555, "old-meta"),
                _chan(444, "late-meta"), _chan(99, SOLVE_DIVIDER)]
    for position, channel in enumerate(channels):
        channel.position, channel.category_id = position, CATEGORY_ID
    guild = _guild(*channels)
    guild._state.http.bulk_channel_update = AsyncMock()

    async def swap(svc, guild, hunt):
        await svc.make_group_target(guild, hunt, group, member, old_target="keep")

    await _drive(group, {7: meta, 5: member}, guild, [swap], real_tidy=True)

    guild._state.http.bulk_channel_update.assert_awaited_once()
    args, _ = guild._state.http.bulk_channel_update.await_args
    assert [entry["id"] for entry in args[1]] == [321, 444, 555, 99]
