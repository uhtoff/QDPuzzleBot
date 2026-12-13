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

from bot.core.errors import SheetRefreshError
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round

NOT_A_PUZZLE = ":x: This doesn't appear to be a puzzle."


def _round(*, type, **kw):
    r = make_round(**kw)
    r.type = type
    return r


def _ctx():
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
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
    # The demote path: no G5 delete prompt (tests/test_convert_to_group_confirm.py).
    cog.service.group_convert_deletes_target = MagicMock(return_value=False)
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
    meta = make_puzzle(id=7050, name="Bog", channel_id=4242)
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
    assert env["puzzle"] is meta
    cog.info.assert_awaited_once_with(ctx, update=True)
    assert any(t.startswith(":white_check_mark:") and "summary text" in t for t in _sent(ctx))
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


def _convert_to_group_in_target_channel(puzzle_survives):
    """!convert_to_group in a meta's channel: the service tore the target
    down; *puzzle_survives* says whether it demoted (row kept) or deleted."""
    from bot.cogs.puzzles import Puzzles

    meta = make_puzzle(id=7650, name="Late Meta", is_target=True)
    group = _round(id=7601, name="Alpha", type="Metapuzzle", target_puzzle_id=7650)
    torn_down = _round(id=7601, name="Alpha", type="Group", target_puzzle_id=0)
    cog, hunt, env = _cog(puzzle=meta, tag_group=group)
    cog.service.convert_to_type = AsyncMock(return_value=(torn_down, "flipped 2"))
    ctx = _ctx()
    pdb = MagicMock()
    # The row goes only when the convert deletes it: the under-lock re-read
    # before the convert still finds it (G4 refuses a puzzle already gone).
    pdb.get_by_attr.side_effect = lambda **kw: (
        meta if puzzle_survives or not cog.service.convert_to_type.await_count else None)
    pdb.get_all_from_tag_group.return_value = []
    rdb = MagicMock(); rdb.get_by_attr.return_value = None

    async def run():
        with patch("bot.store.PuzzleJsonDb", pdb), patch("bot.store.TagGroupJsonDb", rdb), \
             patch("bot.cogs.puzzles.PuzzleJsonDb", pdb):
            await asyncio.wait_for(Puzzles.convert_to_group.callback(cog, ctx), timeout=5)
    return cog, ctx, env, run


@pytest.mark.asyncio
async def test_convert_to_group_that_demoted_the_target_keeps_its_puzzle_channel():
    """A demoted target is still a puzzle: its channel keeps its puzzle type
    and pin (no round welcome posted over it), and the reply says so."""
    cog, ctx, env, run = _convert_to_group_in_target_channel(puzzle_survives=True)
    meta = env["puzzle"]
    await run()
    assert env["channel_type"] is None          # not re-typed as "Group"
    assert env["tag_group"].type == "Metapuzzle"  # ctx left on the puzzle
    cog.info.assert_not_awaited()
    assert _sent(ctx) == [":white_check_mark: Alpha is now a plain group; "
                          "Late Meta stays in it as an ordinary puzzle."]
    assert meta.name == "Late Meta"


@pytest.mark.asyncio
async def test_convert_to_group_that_deleted_the_target_repurposes_the_channel():
    """The bot-made meta was deleted and its channel became the chat: the old
    re-type + welcome path is unchanged."""
    cog, ctx, env, run = _convert_to_group_in_target_channel(puzzle_survives=False)
    await run()
    assert env["channel_type"] == "Group"
    cog.info.assert_awaited_once()
    assert _sent(ctx) == [":white_check_mark: I've converted this puzzle into a group. flipped 2"]
