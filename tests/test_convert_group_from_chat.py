"""!convert_to_metapuzzle / capstone / runaround (and !convert_to_meta) run in a
plain Group's chat channel promote the GROUP, like the dashboard's change-type
route: there is no puzzle in context there, so the puzzle-keyed path used to
reply "This doesn't appear to be a puzzle." and Discord could not promote a
Group at all. The group path takes the web handler's locks (members via
convert_lock_ids + group_lock), re-reads the group under them, and calls
service.convert_tag_group_type.

Helpers are local to this file (the parallel runner shards by file).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.discord_channels import SOLVE_DIVIDER
from bot.core.errors import SheetRefreshError
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round
from tests.fake_guild import World, puzzles_cog, replies, typed_in

NOT_A_PUZZLE = ":x: This doesn't appear to be a puzzle."


def _round(*, type, **kw):
    r = make_round(**kw)
    r.type = type
    return r


def _ctx():
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    ctx.interaction = None
    return ctx


def _cog(*, puzzle=None, tag_group=None):
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None
    cog = Puzzles(bot)
    hunt = make_hunt()
    env = {"puzzle": puzzle, "tag_group": tag_group, "channel_type": None}
    cog.get_puzzle = lambda ctx: env["puzzle"]
    cog.get_tag_group = lambda ctx: env["tag_group"]
    cog.get_hunt = lambda ctx: hunt
    cog.get_guild = lambda ctx: ctx.guild
    cog.set_tag_group = lambda ctx, tg: env.__setitem__("tag_group", tg)
    cog.set_puzzle = lambda ctx, p: env.__setitem__("puzzle", p)
    cog.set_channel_type = lambda ctx, t: env.__setitem__("channel_type", t)
    cog.info = AsyncMock()
    cog._warn_stale_sheets = AsyncMock()
    cog.service = MagicMock()
    cog.service.convert_to_type = AsyncMock()
    cog.service.convert_tag_group_type = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.service.kept_target_for = MagicMock(return_value=None)   # no member to reuse
    return cog, hunt, env


def _sent(ctx):
    texts = [c.args[0] for c in ctx.send.await_args_list if c.args]
    texts += [c.args[0] for c in ctx.channel.send.await_args_list if c.args]
    return texts


def _held_puzzles(*ids):
    from bot.core.locks import _PUZZLE_LOCKS
    return {pid for pid in ids if _PUZZLE_LOCKS[pid].locked()}


def _group_held(gid):
    from bot.core.locks import _GROUP_LOCKS
    return _GROUP_LOCKS[gid].locked()


@pytest.mark.asyncio
@pytest.mark.parametrize("command, new_type", [
    ("convert_to_metapuzzle", "Metapuzzle"),
    ("convert_to_meta", "Metapuzzle"),
    ("convert_to_capstone", "Capstone"),
    ("convert_to_runaround", "Runaround"),
])
async def test_plain_group_chat_channel_promotes_the_group(command, new_type):
    from bot.cogs.puzzles import Puzzles

    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=None)
    promoted = _round(id=7001, name="Bog", type=new_type, target_puzzle_id=7050,
                          group_code="BOG001")
    meta = make_puzzle(id=7050, name="Bog", channel_id=4343)
    meta.channel_mention = "<#4343>"
    cog, hunt, env = _cog(tag_group=group)
    seen = {}

    async def fake_convert(guild, h, tg, nt):
        seen["held"] = _held_puzzles(7048, 7049)
        seen["group_held"] = _group_held(7001)
        return promoted, "summary text"

    cog.service.convert_tag_group_type = AsyncMock(side_effect=fake_convert)
    ctx = _ctx()
    ctx.channel.id = 4242

    rdb = MagicMock(); rdb.get_by_attr.return_value = group
    pdb = MagicMock()
    pdb.get_all_from_tag_group.return_value = [MagicMock(id=7048), MagicMock(id=7049)]
    pdb.get_by_attr.return_value = meta
    with patch("bot.store.TagGroupJsonDb", rdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(getattr(Puzzles, command).callback(cog, ctx), timeout=5)

    cog.service.convert_tag_group_type.assert_awaited_once_with(ctx.guild, hunt, group, new_type)
    cog.service.convert_to_type.assert_not_awaited()
    assert seen == {"held": {7048, 7049}, "group_held": True}   # the web handler's locks
    assert NOT_A_PUZZLE not in _sent(ctx)
    assert env["tag_group"] is promoted and env["channel_type"] == new_type
    # This channel is still the group's chat: it is not turned into the meta's
    # (the service refreshes its welcome), and the reply says where the meta is.
    assert env["puzzle"] is None
    cog.info.assert_not_awaited()
    assert any(t.startswith(":white_check_mark:") and "summary text" in t
               and "<#4343>" in t for t in _sent(ctx))
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_group_already_promoted_under_the_lock_is_no_change():
    """Re-read under the locks: a second !convert_to_metapuzzle that waited on
    the first must not promote again from its stale copy (a 2nd meta)."""
    from bot.cogs.puzzles import Puzzles

    stale = _round(id=7101, type="Group", target_puzzle_id=None)
    fresh = _round(id=7101, type="Metapuzzle", target_puzzle_id=7150)
    cog, hunt, env = _cog(tag_group=stale)
    ctx = _ctx()
    rdb = MagicMock(); rdb.get_by_attr.return_value = fresh
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    with patch("bot.store.TagGroupJsonDb", rdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(Puzzles.convert_to_metapuzzle.callback(cog, ctx), timeout=5)

    cog.service.convert_tag_group_type.assert_not_awaited()
    assert any("already" in t for t in _sent(ctx))


@pytest.mark.asyncio
async def test_group_promote_runtime_error_is_reported():
    from bot.cogs.puzzles import Puzzles

    group = _round(id=7201, type="Group", target_puzzle_id=None)
    cog, hunt, env = _cog(tag_group=group)
    cog.service.convert_tag_group_type = AsyncMock(side_effect=RuntimeError("no_template_category"))
    ctx = _ctx()
    rdb = MagicMock(); rdb.get_by_attr.return_value = group
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    with patch("bot.store.TagGroupJsonDb", rdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(Puzzles.convert_to_capstone.callback(cog, ctx), timeout=5)

    assert ":x: no_template_category" in _sent(ctx)
    cog.info.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_called()


@pytest.mark.asyncio
async def test_group_promote_sheet_refresh_error_is_saved_and_warned():
    """SheetRefreshError means the promote is committed but a sheet is stale:
    report success (from the re-read group) and warn, as the web route does."""
    from bot.cogs.puzzles import Puzzles

    group = _round(id=7301, type="Group", target_puzzle_id=None)
    promoted = _round(id=7301, type="Metapuzzle", target_puzzle_id=7350)
    cog, hunt, env = _cog(tag_group=group)
    exc = SheetRefreshError([])
    cog.service.convert_tag_group_type = AsyncMock(side_effect=exc)
    ctx = _ctx()
    reads = iter([group, promoted])
    rdb = MagicMock(); rdb.get_by_attr.side_effect = lambda **kw: next(reads)
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    pdb.get_by_attr.return_value = make_puzzle(id=7350)
    with patch("bot.store.TagGroupJsonDb", rdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(Puzzles.convert_to_metapuzzle.callback(cog, ctx), timeout=5)

    assert env["tag_group"] is promoted
    assert any(t.startswith(":white_check_mark:") for t in _sent(ctx))
    cog._warn_stale_sheets.assert_awaited_once_with(ctx, exc)
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_non_puzzle_non_group_channel_still_says_not_a_puzzle():
    from bot.cogs.puzzles import Puzzles

    cog, hunt, env = _cog(puzzle=None, tag_group=None)
    ctx = _ctx()
    await Puzzles.convert_to_metapuzzle.callback(cog, ctx)
    assert NOT_A_PUZZLE in _sent(ctx)
    cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_convert_to_group_in_a_plain_group_is_unchanged():
    """Only the promote commands get the group path; !convert_to_group in a
    Group's chat channel keeps its old reply."""
    from bot.cogs.puzzles import Puzzles

    group = _round(id=7401, type="Group", target_puzzle_id=None)
    cog, hunt, env = _cog(tag_group=group)
    ctx = _ctx()
    await Puzzles.convert_to_group.callback(cog, ctx)
    assert NOT_A_PUZZLE in _sent(ctx)
    cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_puzzle_channel_keeps_the_puzzle_path():
    from bot.cogs.puzzles import Puzzles

    puzzle = make_puzzle(id=7550, is_target=False)
    group = _round(id=7501, type="Group", target_puzzle_id=None)
    promoted = _round(id=7501, type="Metapuzzle", target_puzzle_id=7550)
    cog, hunt, env = _cog(puzzle=puzzle, tag_group=group)
    cog.service.convert_to_type = AsyncMock(return_value=(promoted, "ok"))
    ctx = _ctx()
    pdb = MagicMock(); pdb.get_by_attr.return_value = puzzle
    pdb.get_all_from_tag_group.return_value = []
    rdb = MagicMock(); rdb.get_by_attr.return_value = None
    with patch("bot.store.PuzzleJsonDb", pdb), patch("bot.store.TagGroupJsonDb", rdb), \
         patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(Puzzles.convert_to_meta.callback(cog, ctx), timeout=5)

    cog.service.convert_to_type.assert_awaited_once_with(ctx.guild, hunt, puzzle, "Metapuzzle")
    cog.service.convert_tag_group_type.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_puzzle_path_refusal_does_not_refresh_matching_tab():
    from bot.cogs.puzzles import Puzzles

    puzzle = make_puzzle(id=7560, is_target=False)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.convert_to_type = AsyncMock(side_effect=RuntimeError("nope"))
    ctx = _ctx()
    pdb = MagicMock(); pdb.get_by_attr.return_value = puzzle
    pdb.get_all_from_tag_group.return_value = []
    with patch("bot.store.PuzzleJsonDb", pdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(Puzzles.convert_to_meta.callback(cog, ctx), timeout=5)

    assert ":x: nope" in _sent(ctx)
    cog.service.refresh_matching_tab_safe.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["convert_to_meta", "convert_to_capstone", "convert_to_runaround"])
async def test_a_convert_typed_in_a_minis_thread_says_the_sentence_not_the_code(command):
    """The service refuses a mini with the code "is_mini"; the bang says the one
    sentence make_target uses, never the raw code."""
    from bot.cogs.puzzles import Puzzles

    puzzle = make_puzzle(id=7570, is_target=False)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.convert_to_type = AsyncMock(side_effect=RuntimeError("is_mini"))
    ctx = _ctx()
    pdb = MagicMock(); pdb.get_by_attr.return_value = puzzle
    pdb.get_all_from_tag_group.return_value = []
    with patch("bot.store.PuzzleJsonDb", pdb), patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
        await asyncio.wait_for(getattr(Puzzles, command).callback(cog, ctx), timeout=5)

    assert ":x: This puzzle is a mini, so it can't be a group's target." in _sent(ctx)
    assert "is_mini" not in _sent(ctx)


# --- a chat answers for its own group, wherever it sits ----------------------
#
# The real cog_before_invoke over an in-memory server: Plum has a category of
# its own; Fern was folded into it, and its used chat came too.


def _folded():
    w = World()
    plum = w.group(1, "Plum")
    category = next(c for c in w.guild.categories if c.id == plum.category_id)
    fern = w.group(2, "Fern", home=category, posts=(42,))
    return w, plum, fern


def _channel(w, name):
    return next(c for c in w.guild.channels if c.name == name)


@pytest.mark.parametrize("name, group_id, target", [
    ("fern-general", 2, None),      # folded: the category is Plum's
    ("plum-general", 1, None),
    ("plum", 1, 10),                # the meta's own channel
])
async def test_a_command_resolves_the_chats_own_group(name, group_id, target):
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        ctx = await typed_in(w, cog, _channel(w, name))
        puzzle = cog.get_puzzle(ctx)
        assert cog.get_tag_group(ctx).id == group_id
        assert (puzzle.id if puzzle else None) == target
        assert cog.get_channel_type(ctx) == "Metapuzzle"
        assert cog.get_hunt(ctx) is w.hunt


async def test_the_chat_names_the_group_and_the_category_still_names_the_owner():
    w, plum, fern = _folded()
    with puzzles_cog(w) as cog:
        chat = _channel(w, "fern-general")
        assert cog._tag_group_for_channel(chat) is fern
        assert cog._owner_for_channel(chat)[0] is plum
        assert cog._owner_for_channel(_channel(w, "plum-general"))[0] is plum


async def test_a_chat_with_no_category_of_a_group_still_resolves_its_group():
    """Fern's chat after Plum went: it sits in the hunt's general category."""
    w, _plum, fern = _folded()
    chat = _channel(w, "fern-general")
    chat.category_id = chat.really_in = w.general.id
    with puzzles_cog(w) as cog:
        ctx = await typed_in(w, cog, chat)
        assert cog.get_tag_group(ctx) is fern
        assert cog.get_hunt(ctx) is w.hunt


async def test_a_chat_resolves_into_its_own_groups_hunt():
    """An older hunt's chat dragged into this hunt's category stays its own."""
    w, _plum, fern = _folded()
    old = make_hunt(id=11, category_id=1111, channel_id=1112)
    fern.hunt_id = old.id
    with puzzles_cog(w, hunts=[old]) as cog:
        ctx = await typed_in(w, cog, _channel(w, "fern-general"))
        assert cog.get_hunt(ctx) is old


async def test_one_lookup_each_and_none_for_a_puzzle_channel():
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        await typed_in(w, cog, _channel(w, "fern-general"))
        assert w.group_db.get_by_chat_channel.call_count == 1
        assert not any("category_id" in c.kwargs for c in w.group_db.get_by_attr.call_args_list)
        w.group_db.get_by_chat_channel.reset_mock()
        await typed_in(w, cog, _channel(w, "plum"))
        w.group_db.get_by_chat_channel.assert_not_called()


async def test_solve_in_a_chat_is_refused_not_given_to_the_target():
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        cog.service.solve = AsyncMock()
        ctx = await typed_in(w, cog, _channel(w, "fern-general"))
        await cog.solve.callback(cog, ctx, solution="ANSWER")
        cog.service.solve.assert_not_awaited()
        assert replies(ctx) == [":x: This does not appear to be a puzzle channel"]


@pytest.mark.parametrize("chat, meta", [("fern-general", 20), ("plum-general", 10)])
async def test_convert_to_group_in_a_targeted_chat_acts_on_that_group(chat, meta):
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        cog._ask_on_target = AsyncMock(return_value="keep")
        ctx = await typed_in(w, cog, _channel(w, chat))
        group = cog.get_tag_group(ctx)
        cog.service.convert_to_type = AsyncMock(return_value=(group, ""))
        await cog.convert_to_group.callback(cog, ctx)

        asked_puzzle, asked_group = cog._ask_on_target.await_args.args[1:]
        assert (asked_puzzle.id, asked_group.id) == (meta, meta // 10)
        converted = cog.service.convert_to_type.await_args
        assert (converted.args[2].id, converted.args[3]) == (meta, "Group")
        assert converted.kwargs == {"on_target": "keep"}
        assert replies(ctx) == [
            f":white_check_mark: {group.name} is now a plain group; {group.name} stays in "
            "it as an ordinary puzzle."]


async def test_convert_to_group_elsewhere_in_the_category_is_still_refused():
    w, plum, _fern = _folded()
    category = next(c for c in w.guild.categories if c.id == plum.category_id)
    other = w.guild.channel("side-talk", category)
    with puzzles_cog(w) as cog:
        cog.service.convert_to_type = AsyncMock()
        cog._ask_on_target = AsyncMock(return_value=None)    # never wait on buttons
        ctx = await typed_in(w, cog, other)
        cog.set_tag_group(ctx, plum)     # however it resolved: not the chat
        await cog.convert_to_group.callback(cog, ctx)
        cog.service.convert_to_type.assert_not_awaited()
        assert replies(ctx) == [NOT_A_PUZZLE]


# The refusal of a category command in a chat that is outside its group's own
# categories: whose category it is, then what to do instead.

_COMMANDS = {"sync": "sync", "archive_round": "archive_group",
             "archive_category": "archive_category"}


async def _refused(w, command, chat):
    """Run *command* in *chat*, which must change nothing; its one reply."""
    before = [(c.id, c.really_in) for c in w.guild.channels]
    with puzzles_cog(w) as cog:
        cog.service.tag_edge_only = AsyncMock()
        cog.archive_channel = AsyncMock(return_value=True)
        ctx = await typed_in(w, cog, chat)
        await getattr(cog, command).callback(cog, ctx)

        cog.service.tag_edge_only.assert_not_awaited()
        cog.archive_channel.assert_not_awaited()
    assert [(c.id, c.really_in) for c in w.guild.channels] == before
    [reply] = replies(ctx)
    return reply


def _to_general(w, chat):
    chat.category_id = chat.really_in = w.general.id


@pytest.mark.parametrize("command", ["archive_round", "archive_category"])
async def test_archive_in_a_folded_chat_names_the_owner_and_where_to_run_it(command):
    w, _plum, _fern = _folded()
    name = _COMMANDS[command]
    assert await _refused(w, command, _channel(w, "fern-general")) == (
        f":x: This chat is in Plum's category, not one of Fern's own, so `!{name}` here "
        f"would archive everything in it. Nothing was changed. To archive Plum, run "
        f"`!archive_group` in {_channel(w, 'plum-general').mention}; for this chat alone, run "
        "`!archive_channel`.")


async def test_archive_where_the_owner_has_no_chat_points_at_a_puzzle_channel():
    w, plum, _fern = _folded()
    plum.chat_channel_id = 0
    assert "run `!archive_group` in a puzzle's channel here; for this chat alone" in (
        await _refused(w, "archive_round", _channel(w, "fern-general")))


async def test_sync_in_a_folded_chat_says_how_to_give_the_group_a_category():
    w, _plum, _fern = _folded()
    assert await _refused(w, "sync", _channel(w, "fern-general")) == (
        ":x: This chat is in Plum's category, not one of Fern's own, so `!sync` can't tell "
        "which puzzles there are Fern's. Nothing was changed. `!extract_target_to_category` in "
        f"{_channel(w, 'fern').mention} gives Fern its own category, with this chat; then "
        "run `!sync` here.")


@pytest.mark.parametrize("command", ["archive_round", "archive_category"])
async def test_archive_in_a_chat_in_the_general_category(command):
    w, _plum, _fern = _folded()
    chat = _channel(w, "fern-general")
    _to_general(w, chat)
    name = _COMMANDS[command]
    assert await _refused(w, command, chat) == (
        f":x: This chat is in the hunt's general category, not one of Fern's own, so "
        f"`!{name}` here would archive everything in it. Nothing was changed. To archive "
        "just this chat, run `!archive_channel` here.")


async def test_sync_in_a_folded_groups_chat_in_the_general_category():
    w, _plum, _fern = _folded()
    chat = _channel(w, "fern-general")
    _to_general(w, chat)
    assert await _refused(w, "sync", chat) == (
        ":x: This chat is in the hunt's general category, not one of Fern's own, so `!sync` "
        "can't tell which puzzles there are Fern's. Nothing was changed. "
        f"`!extract_target_to_category` in {_channel(w, 'fern').mention} gives Fern its own "
        "category, with this chat; then run `!sync` here.")


async def test_sync_in_a_plain_groups_chat_in_the_general_category():
    """No meta to extract from: each puzzle is added by hand."""
    w, _plum, _fern = _folded()
    chat = w.guild.channel("moss-general", w.general)
    moss = w.group_row(3, "Moss", category=None, chat=chat)
    moss.category_id, moss.group_code = chat.id, "MOSS01"
    assert await _refused(w, "sync", chat) == (
        ":x: This chat is in the hunt's general category, not one of Moss's own, so `!sync` "
        "can't tell which puzzles there are Moss's. Nothing was changed. To add a puzzle "
        "to Moss, run `!groups_with MOSS01` in its channel.")


@pytest.mark.parametrize("command", list(_COMMANDS))
async def test_a_chat_dragged_from_its_groups_category_is_to_be_dragged_back(command):
    w, plum, _fern = _folded()
    chat = _channel(w, "plum-general")
    _to_general(w, chat)
    name = _COMMANDS[command]
    reply = await _refused(w, command, chat)
    assert reply.endswith(
        "Nothing was changed. Drag this chat back into Plum's category, then run "
        f"`!{name}` again.")


@pytest.mark.parametrize("command", list(_COMMANDS))
async def test_a_chat_in_a_category_that_is_no_ones(command):
    w, _plum, _fern = _folded()
    chat = _channel(w, "fern-general")
    chat.category_id = chat.really_in = w.guild.category("Lounge").id
    name = _COMMANDS[command]
    reply = await _refused(w, command, chat)
    assert reply.startswith(
        f":x: This chat isn't in a category of Fern's own, so `!{name}` can't be run from "
        "it. Nothing was changed. ")
    assert reply.endswith(
        "then run `!sync` here." if command == "sync"
        else "To archive just this chat, run `!archive_channel` here.")


async def test_the_extract_the_sync_refusal_names_lets_sync_run_in_the_chat():
    w, _plum, fern = _folded()
    w.hunt_rows.get_for_group = MagicMock(return_value=[])
    with puzzles_cog(w) as cog, \
         patch("bot.core.puzzle_service.category_order"):
        cog.service.tag_edge_only = AsyncMock()
        cog.service.refresh_matching_tab_safe = AsyncMock()
        cog.service.groups_sharing_file = MagicMock(return_value=[])
        cog.service.target_is_a_hunt_tab = MagicMock(return_value=False)
        ctx = await typed_in(w, cog, _channel(w, "fern"))
        await cog.extract_target_to_category.callback(cog, ctx)
        chat = _channel(w, "fern-general")
        assert w.category_of(chat.id) == "Fern"
        ctx = await typed_in(w, cog, chat)
        await cog.sync.callback(cog, ctx)
        assert replies(ctx) == [f":white_check_mark: Synced 0 puzzle(s) to {fern.name}"]


async def test_archive_group_still_works_from_a_chat_in_its_own_category():
    w, plum, _fern = _folded()
    category = next(c for c in w.guild.categories if c.id == plum.category_id)
    held = [c.name for c in category.channels if c.name != SOLVE_DIVIDER]
    with puzzles_cog(w) as cog:
        cog.archive_channel = AsyncMock(return_value=True)
        cog.archive_category.cog = cog     # as add_cog would: archive_group calls it
        w.guild.get_channel(w.hunt.channel_id).send = AsyncMock()
        ctx = await typed_in(w, cog, _channel(w, "plum-general"))
        assert await cog.archive_round.callback(cog, ctx) is True
        archived = [c.args[1].name for c in cog.archive_channel.await_args_list]
    assert archived == held
    assert "plum-general" in held and "fern-general" in held
    assert category not in w.guild.categories


@pytest.mark.parametrize("name, displaced", [("fern-general", True), ("plum-general", False)])
async def test_info_leaves_sync_out_where_it_would_refuse(name, displaced):
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        chat = _channel(w, name)
        ctx = await typed_in(w, cog, chat)
        await cog.info.callback(cog, ctx)
        embed = chat.send.await_args.kwargs["embed"]
    organisers = [f.value for f in embed.fields if f.name == "Organisers"]
    # A targeted group's only organiser line is !sync, so the field goes with it.
    assert organisers == ([] if displaced else
                          ["`!sync` tag every puzzle in this category into the group"])


async def test_sync_in_a_chat_in_its_own_category_still_syncs():
    w, plum, _fern = _folded()
    loose = w.puzzle(77, "Loose", next(
        c for c in w.guild.categories if c.id == plum.category_id), {})
    with puzzles_cog(w) as cog:
        cog.service.tag_edge_only = AsyncMock()
        cog.service.refresh_matching_tab_safe = AsyncMock()
        ctx = await typed_in(w, cog, _channel(w, "plum-general"))
        await cog.sync.callback(cog, ctx)
        tagged = [c.args[:2] for c in cog.service.tag_edge_only.await_args_list]
        assert (loose, plum) in tagged
        assert all(group is plum for _puzzle, group in tagged)


async def test_tidy_in_a_folded_chat_orders_the_category_as_its_owners():
    w, plum, _fern = _folded()
    with puzzles_cog(w) as cog, \
         patch("bot.core.category_layout.add_missing_divider",
               AsyncMock(return_value=False)), \
         patch("bot.core.category_layout.tidy_category",
               AsyncMock(return_value=0)) as tidy:
        ctx = await typed_in(w, cog, _channel(w, "fern-general"))
        await cog.tidy_category.callback(cog, ctx)
        pinned, chat_first = tidy.await_args.args[-2:]
        assert pinned == _channel(w, "plum").id
        assert chat_first == plum.chat_channel_id


async def test_rebuild_in_a_folded_chat_rebuilds_its_own_group():
    w, _plum, fern = _folded()
    with puzzles_cog(w) as cog:
        cog.service.refresh_target = AsyncMock()
        ctx = await typed_in(w, cog, _channel(w, "fern-general"))
        await cog.rebuild.callback(cog, ctx)
        cog.service.refresh_target.assert_awaited_once_with(w.hunt, fern)


async def test_delete_group_in_a_folded_chat_deletes_that_group():
    w, _plum, _fern = _folded()
    with puzzles_cog(w) as cog:
        cog._confirm_destructive = AsyncMock(return_value=True)
        cog.service.delete_round = AsyncMock(return_value=[])
        hunt_channel = w.guild.get_channel(w.hunt.channel_id)
        hunt_channel.send = AsyncMock()
        ctx = await typed_in(w, cog, _channel(w, "fern-general"))
        await cog.delete_round.callback(cog, ctx, "keep")
        assert cog.service.delete_round.await_args.args[2].id == 2


@pytest.mark.parametrize("moved_to_general", [False, True])
async def test_voice_finds_the_hunt_from_a_chat(moved_to_general):
    from bot.cogs.voice import _hunt_for

    w, _plum, _fern = _folded()
    old = make_hunt(id=11, category_id=1111, channel_id=1112)
    w.group_db.fill(w.groups, w.puzzles, w.group_rows)
    next(g for g in w.groups if g.id == 2).hunt_id = old.id
    chat = _channel(w, "fern-general")
    if moved_to_general:
        chat.category_id = chat.really_in = w.general.id
    with puzzles_cog(w, hunts=[old]), \
         patch("bot.cogs.voice.TagGroupJsonDb", w.group_db), \
         patch("bot.cogs.voice.PuzzleJsonDb", w.puzzle_db), \
         patch("bot.cogs.voice.HuntJsonDb", w.hunt_db):
        assert _hunt_for(chat) is old
