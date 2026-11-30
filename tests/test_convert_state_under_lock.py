"""G4: the bang puzzle-keyed converts check the puzzle's state UNDER the lock.

`is_target` used to be checked on the copy read before the lock wait; after the
wait the puzzle was re-read but nothing was re-checked. Two `!convert_to_group`
in a target's channel: the first demotes (or deletes) it, the second had already
passed the check, so it promoted the now-plain puzzle into a new group of type
"Group" with a target (which the model forbids), or -- when the first deleted
the target -- fell back to the stale object and committed a tag_group row
pointing at a deleted puzzle. The web twin (_convert_to_type_handler) re-checks
under the lock; the bang edge now does the same, and convert_to_type itself
refuses to promote an ungrouped puzzle into a "Group".

Helpers are local to this file (the parallel runner shards by file).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round


def _cog(puzzle):
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None
    cog = Puzzles(bot)
    cog.get_puzzle = lambda ctx: puzzle
    cog.get_hunt = lambda ctx: make_hunt()
    cog.set_tag_group = lambda ctx, tg: None
    cog.set_channel_type = lambda ctx, t: None
    cog.info = AsyncMock()
    cog.service = MagicMock()
    cog.service.convert_to_type = AsyncMock(return_value=(make_round(id=8800), "ok"))
    cog.service.refresh_matching_tab_safe = AsyncMock()
    # The demote path: no G5 delete prompt (tests/test_convert_to_group_confirm.py).
    cog.service.group_convert_deletes_target = MagicMock(return_value=False)
    return cog


def _ctx():
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    return ctx


def _sent(ctx):
    return ([c.args[0] for c in ctx.send.await_args_list if c.args]
            + [c.args[0] for c in ctx.channel.send.await_args_list if c.args])


async def _run(command, stale, reread, group=None):
    """Run the bang *command* with *stale* in context and *reread* as what the
    puzzle row holds once the lock is taken."""
    from bot.cogs.puzzles import Puzzles

    cog = _cog(stale)
    ctx = _ctx()
    pdb = MagicMock()
    pdb.get_by_attr.return_value = reread
    pdb.get_all_from_tag_group.return_value = []
    rdb = MagicMock()
    rdb.get_by_attr.return_value = group
    with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.store.TagGroupJsonDb", rdb):
        await asyncio.wait_for(getattr(Puzzles, command).callback(cog, ctx), timeout=5)
    return cog, ctx


@pytest.mark.asyncio
async def test_second_convert_to_group_sees_the_first_demote():
    stale = make_puzzle(id=8801, is_target=True)        # what the second command read
    demoted = make_puzzle(id=8801, is_target=False)     # what the first left
    cog, ctx = await _run("convert_to_group", stale, demoted)
    cog.service.convert_to_type.assert_not_awaited()
    assert any("not a meta" in s for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
async def test_convert_to_meta_refused_when_it_became_a_target_while_waiting():
    stale = make_puzzle(id=8802, is_target=False)
    promoted = make_puzzle(id=8802, is_target=True)
    cog, ctx = await _run("convert_to_meta", stale, promoted)
    cog.service.convert_to_type.assert_not_awaited()
    assert any("already a metapuzzle" in s for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["convert_to_group", "convert_to_capstone"])
async def test_a_puzzle_deleted_while_waiting_is_gone_not_the_stale_copy(command):
    stale = make_puzzle(id=8803, is_target=True)
    cog, ctx = await _run(command, stale, None)
    cog.service.convert_to_type.assert_not_awaited()
    assert any("no longer exists" in s for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
async def test_convert_runs_on_the_reread_puzzle():
    stale = make_puzzle(id=8804, is_target=True)
    fresh = make_puzzle(id=8804, is_target=True)
    cog, _ctx_ = await _run("convert_to_metapuzzle", stale, fresh)
    cog.service.convert_to_type.assert_awaited_once()
    assert cog.service.convert_to_type.await_args.args[2] is fresh


@pytest.mark.asyncio
async def test_service_refuses_to_promote_an_ungrouped_puzzle_into_a_group():
    """Defence in depth for every caller: an ungrouped puzzle promoted 'into a
    Group' would make a Group with a target. Nothing may be written."""
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = Puzzles(bot).service
    svc.set_source_mode = AsyncMock()
    svc.bulk_re_edge = AsyncMock(return_value="")
    svc._make_target_in_place = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb:
        mrdb.get_by_attr.return_value = None        # no group targets this puzzle
        mrdb.generate_uid.return_value = "GCODE1"
        with pytest.raises(RuntimeError) as exc:
            await svc.convert_to_type(None, make_hunt(), make_puzzle(id=8805), "Group")
    assert str(exc.value) == "not_a_metapuzzle"
    mrdb.commit.assert_not_called()
    mpdb.commit.assert_not_called()
    svc._make_target_in_place.assert_not_awaited()
