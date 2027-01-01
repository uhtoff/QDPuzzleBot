"""Change type to a plain Group, end to end through the REAL category_layout and
group_chat, on its own and after make_group_target.

The meta is the user's to keep or delete (user, 2026-12-31): "keep" is the
default and the bot never guesses from a name. The group's general chat stays
either way. A group with no category can only keep: its puzzle's channel is its
only home.
"""
from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.core.discord_channels import SOLVE_DIVIDER, clean_channel_name
from bot.core.errors import SheetRefreshError
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_make_group_target import _service

GROUP_ID = 42
CATEGORY_ID = 900


def _chan(id, name):
    ch = MagicMock()
    ch.id = id
    ch.name = name
    return ch


CHAT_ID = 321


def _r_round(meta_name):
    """A `!r Alpha` round: category 900, its general chat (channel 321), its
    meta (id 7, channel 555) and one member (id 5, channel 444)."""
    group = make_round(id=GROUP_ID, name="Alpha", target_puzzle_id=7,
                       category_id=CATEGORY_ID)
    group.chat_channel_id = CHAT_ID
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
    guild.get_channel_or_thread.side_effect = lambda cid: guild.get_channel(cid)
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
         patch("bot.core.puzzle_service.EvidenceJsonDb"), \
         patch("bot.core.puzzle_service.voice.delete_puzzle_voice_now", AsyncMock()), \
         patch("bot.core.category_layout.maybe_consolidate_category"), \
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


# --- the choice: keep (the default) or delete --------------------------------

def _alpha_guild():
    """Alpha's category: its chat, its meta's channel and the member's."""
    chat = _chan(CHAT_ID, "alpha-general")
    for method in ("edit", "delete"):
        setattr(chat, method, AsyncMock())
    return _guild(chat, _chan(555, "⭐🧩-alpha"), _chan(444, "late-meta")), chat


def _assert_chat_untouched(svc, group, chat):
    assert group.chat_channel_id == CHAT_ID
    chat.edit.assert_not_awaited()
    chat.delete.assert_not_awaited()
    svc.safe_rename.assert_not_awaited()
    assert CHAT_ID not in [c.args[1] for c in svc._safe_delete_channel.await_args_list]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [{}, {"on_target": "keep"}])
@pytest.mark.parametrize("meta_name", ["Alpha", "ALPHA", "Alpha - meta", "Final Answer"])
async def test_the_meta_is_kept_unless_asked_whatever_its_name(meta_name, choice):
    """"Alpha" and "Alpha - meta" are the names the create command gives: those
    metas used to be deleted unasked."""
    group, meta, member = _r_round(meta_name)
    guild, chat = _alpha_guild()

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(guild, hunt, meta, "Group", **choice)

    svc, gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    svc._safe_delete_channel.assert_not_awaited()
    assert (group.type, group.target_puzzle_id) == ("Group", 0)
    assert meta.is_target is False and meta.channel_id == 555
    assert meta.edges_for(GROUP_ID) == {"none"}
    _assert_chat_untouched(svc, group, chat)


@pytest.mark.asyncio
async def test_a_meta_named_like_its_group_is_kept_where_no_chat_is_stored():
    """Exactly what used to be deleted: the group's name, its own category and no
    chat to be found (deleted by hand, or not adopted yet). No chat is made here,
    and the meta's channel does not become one."""
    group, meta, member = _r_round("Alpha")
    group.chat_channel_id = 0
    guild = _guild(_chan(555, "⭐🧩-alpha"), _chan(444, "late-meta"))

    async def to_group(svc, guild, hunt):
        await svc.convert_to_type(guild, hunt, meta, "Group")

    svc, gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    svc._safe_delete_channel.assert_not_awaited()
    svc.safe_rename.assert_not_awaited()
    assert meta.edges_for(GROUP_ID) == {"none"} and meta.channel_id == 555
    assert group.chat_channel_id == 0
    guild.create_text_channel.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("meta_name", ["Alpha", "Final Answer"])
async def test_delete_takes_the_record_sheet_and_channel_and_leaves_the_chat(meta_name):
    group, meta, member = _r_round(meta_name)
    guild, chat = _alpha_guild()
    said = []

    async def to_group(svc, guild, hunt):
        said.append((await svc.convert_to_type(
            guild, hunt, meta, "Group", on_target="delete"))[1])

    svc, gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [7]
    gsheet.delete_puzzle_spreadsheet.assert_awaited_once_with(meta)
    svc._safe_delete_channel.assert_awaited_once_with(guild, 555)
    assert (group.type, group.target_puzzle_id) == ("Group", 0)
    assert said[0].endswith(f"{meta_name} was deleted.")
    _assert_chat_untouched(svc, group, chat)
    svc.notifier.refresh_group_info.assert_awaited()    # the welcome no longer names it


@pytest.mark.asyncio
async def test_delete_sweeps_the_targets_minis():
    group, meta, member = _r_round("Alpha")
    mini = make_puzzle(id=71, name="Alpha mini 1", channel_id=5551, tags=[])
    mini.mini_of = 7
    guild, _chat = _alpha_guild()

    async def to_group(svc, guild, hunt):
        svc._rehome_minis = MagicMock()
        svc._drop_empty_minimeta_group = MagicMock()
        svc._shift_hand_set_expected = MagicMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb.get_minis",
                   side_effect=lambda pid: [mini] if pid == 7 else []):
            await svc.convert_to_type(guild, hunt, meta, "Group", on_target="delete")

    svc, gsheet, deleted = await _drive(
        group, {7: meta, 5: member, 71: mini}, guild, [to_group])
    assert deleted == [71, 7]
    gsheet.delete_puzzle_spreadsheet.assert_any_await(mini)
    gsheet.delete_puzzle_spreadsheet.assert_any_await(meta)
    assert [c.args[1] for c in svc._safe_delete_channel.await_args_list] == [5551, 555]


@pytest.mark.asyncio
async def test_deleting_a_meta_that_feeds_a_metameta_refreshes_the_metameta():
    group, meta, member = _r_round("Alpha")
    meta.add_edge(20, "feeds")
    meta.tags.append(20)
    outer = make_round(id=20, name="Outer", target_puzzle_id=99)
    guild, _chat = _alpha_guild()

    async def to_group(svc, guild, hunt):
        from bot.core import puzzle_service
        real = puzzle_service.TagGroupJsonDb.get_by_attr.side_effect
        puzzle_service.TagGroupJsonDb.get_by_attr.side_effect = (
            lambda **kw: outer if kw.get("id") == 20 else real(**kw))
        await svc.convert_to_type(guild, hunt, meta, "Group", on_target="delete")

    svc, _gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [7]
    refreshed = [g.id for c in svc.refresh_targets.await_args_list
                 for g in c.args[1] if g is not None]
    assert refreshed[-1] == 20          # the delete's own refresh, after the tags went
    assert set(refreshed) <= {20, GROUP_ID}
    assert set(svc._refresh_host_target_glyphs.await_args.args[2]) == {20}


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
async def test_a_group_with_no_category_keeps_its_puzzle_and_gains_no_chat():
    group, meta, member = _promoted_in_place()
    guild = _guild(_chan(555, "⭐🧩-foo"), _chan(444, "feeder"))

    async def to_group(svc, guild, hunt):
        assert svc.can_delete_target(guild, group) is False
        await svc.convert_to_type(guild, hunt, meta, "Group")

    svc, gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == []
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    assert group.target_puzzle_id == 0
    assert meta.is_target is False
    assert meta.edges_for(GROUP_ID) == {"none"}
    assert not group.chat_channel_id
    guild.create_text_channel.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("no_guild", [False, True])
async def test_delete_is_refused_before_any_change_without_a_category(no_guild):
    """Also with no guild in hand: nothing shows the group has a category, and
    the puzzle's channel could not be deleted."""
    group, meta, member = _r_round("Foo") if no_guild else _promoted_in_place()
    guild = None if no_guild else _guild(_chan(555, "⭐🧩-foo"), _chan(444, "feeder"))
    writes = {}

    async def to_group(svc, guild, hunt):
        from bot.core import puzzle_service
        with pytest.raises(RuntimeError, match="^no_category_keep_only$"):
            await svc.convert_to_type(guild, hunt, meta, "Group", on_target="delete")
        writes["puzzle"] = puzzle_service.PuzzleJsonDb.commit.call_count
        writes["group"] = puzzle_service.TagGroupJsonDb.commit.call_count
        svc.bulk_re_edge.assert_not_awaited()
        svc.set_source_mode.assert_not_awaited()

    svc, gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [] and writes == {"puzzle": 0, "group": 0}
    gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
    svc._safe_delete_channel.assert_not_awaited()
    assert (group.type, group.target_puzzle_id) == ("Metapuzzle", 7)
    assert meta.is_target and meta.edges_for(GROUP_ID) == {"target"}


@pytest.mark.asyncio
async def test_an_unknown_choice_is_refused_before_any_change():
    group, meta, member = _r_round("Alpha")
    guild, _chat = _alpha_guild()

    async def to_group(svc, guild, hunt):
        with pytest.raises(ValueError):
            await svc.convert_to_type(guild, hunt, meta, "Group", on_target="remove")

    _svc, _gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [] and (group.type, group.target_puzzle_id) == ("Metapuzzle", 7)


@pytest.mark.asyncio
async def test_the_choice_reaches_the_target_through_the_group_keyed_call():
    group, meta, member = _r_round("Alpha")
    guild, _chat = _alpha_guild()

    async def to_group(svc, guild, hunt):
        await svc.convert_tag_group_type(guild, hunt, group, "Group", on_target="delete")

    _svc, _gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [7]


@pytest.mark.asyncio
@pytest.mark.parametrize("broken, deleted_rows, says", [
    ("channel", [7], "its Discord channel could not be"),
    ("sheet", [], "could not be deleted (its sheet delete failed)"),
])
async def test_a_delete_that_only_half_works_is_saved_and_says_so(broken, deleted_rows, says):
    """The type change stands (the board is pushed: SheetRefreshError means
    "saved"), and the error's text is the sentence to show."""
    group, meta, member = _r_round("Alpha")
    guild, chat = _alpha_guild()
    raised = []

    async def to_group(svc, guild, hunt):
        if broken == "channel":
            svc._safe_delete_channel.return_value = False
        else:
            svc.bot.get_cog.return_value.delete_puzzle_spreadsheet.side_effect = HttpError(
                MagicMock(status=500), b"boom")
        with pytest.raises(SheetRefreshError) as exc:
            await svc.convert_to_type(guild, hunt, meta, "Group", on_target="delete")
        raised.append(exc.value)

    svc, _gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == deleted_rows
    assert says in str(raised[0])
    assert raised[0].old_target_deletion.deleted is bool(deleted_rows)
    assert raised[0].channel_deleted is False
    assert (group.type, group.target_puzzle_id) == ("Group", 0)
    svc.notifier.board_changed.assert_awaited()
    _assert_chat_untouched(svc, group, chat)


@pytest.mark.asyncio
async def test_a_stale_metameta_sheet_does_not_hide_that_the_delete_worked():
    group, meta, member = _r_round("Alpha")
    guild, _chat = _alpha_guild()
    raised = []

    async def to_group(svc, guild, hunt):
        svc.refresh_targets.return_value = [20]
        with pytest.raises(SheetRefreshError) as exc:
            await svc.convert_to_type(guild, hunt, meta, "Group", on_target="delete")
        raised.append(exc.value)

    _svc, _gsheet, deleted = await _drive(group, {7: meta, 5: member}, guild, [to_group])
    assert deleted == [7]
    assert raised[0].failed_group_ids == [20]
    assert raised[0].old_target_deletion.deleted is True
    assert raised[0].channel_deleted is True


# --- the tidy after make_group_target keeps the chat first (user, 2026-12-31) ---

@pytest.mark.asyncio
async def test_make_group_target_leaves_the_chat_above_the_new_target():
    """A group with a general chat: after the swap the category reads chat, new
    target, the rest, divider. The real tidy_category does the ordering."""
    group, meta, member = _r_round("Old Meta")
    channels = [_chan(CHAT_ID, "alpha-general"), _chan(555, "old-meta"),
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
    assert [entry["id"] for entry in args[1]] == [CHAT_ID, 444, 555, 99]
