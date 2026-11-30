"""G5: !convert_to_group asks before a teardown that DELETES the meta.

The Group teardown deletes the target (sheet + record) when it is the meta the
bot made with its round, and demotes it otherwise. The bang used to delete with
no prompt. Now it asks service.group_convert_deletes_target first; on True it
prompts (no lock held: the converts take theirs in _convert_to_type_locked),
then re-asks under the lock and refuses if the answer changed, the L1
prompt-before-lock / re-check-under-lock pattern. Cancel changes nothing.

Helpers are local to this file (the parallel runner shards by file).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.locks import _PUZZLE_LOCKS
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round

PID = 9501


def _cog(deletes, confirm=True):
    """A real Puzzles cog in a meta's channel; the service is mocked.
    *deletes*: what group_convert_deletes_target answers, call by call."""
    from bot.cogs.puzzles import Puzzles

    meta = make_puzzle(id=PID, name="Alpha", is_target=True)
    bot = MagicMock()
    bot.get_cog.return_value = None
    cog = Puzzles(bot)
    cog.get_puzzle = lambda ctx: meta
    cog.get_hunt = lambda ctx: make_hunt()
    cog.set_tag_group = lambda ctx, tg: None
    cog.set_channel_type = lambda ctx, t: None
    cog.info = AsyncMock()
    cog.service = MagicMock()
    cog.service.convert_to_type = AsyncMock(
        return_value=(make_round(id=9502, name="Alpha", target_puzzle_id=0), "ok"))
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.service.group_convert_deletes_target = MagicMock(side_effect=list(deletes))
    held = []

    async def answer(ctx, description, **kw):
        held.append(_PUZZLE_LOCKS[PID].locked())
        return confirm
    cog._confirm_destructive = AsyncMock(side_effect=answer)
    return cog, meta, held


async def _run(cog, meta):
    from bot.cogs.puzzles import Puzzles

    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    pdb = MagicMock()
    pdb.get_by_attr.return_value = meta
    pdb.get_all_from_tag_group.return_value = []
    rdb = MagicMock()
    rdb.get_by_attr.return_value = None
    with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.store.TagGroupJsonDb", rdb):
        await asyncio.wait_for(Puzzles.convert_to_group.callback(cog, ctx), timeout=5)
    return ctx


def _sent(ctx):
    return ([c.args[0] for c in ctx.send.await_args_list if c.args]
            + [c.args[0] for c in ctx.channel.send.await_args_list if c.args])


@pytest.mark.asyncio
async def test_a_deleting_convert_asks_first_without_the_lock_then_converts():
    cog, meta, held = _cog(deletes=[True, True], confirm=True)
    await _run(cog, meta)
    cog._confirm_destructive.assert_awaited_once()
    assert "Alpha" in cog._confirm_destructive.await_args.args[1]
    assert held == [False]                      # prompt ran outside the lock
    cog.service.convert_to_type.assert_awaited_once()
    assert cog.service.group_convert_deletes_target.call_count == 2  # re-asked under the lock


@pytest.mark.asyncio
async def test_cancel_changes_nothing():
    cog, meta, _held = _cog(deletes=[True, True], confirm=False)
    ctx = await _run(cog, meta)
    cog._confirm_destructive.assert_awaited_once()
    cog.service.convert_to_type.assert_not_awaited()
    cog.info.assert_not_awaited()
    assert not any(s.startswith(":white_check_mark:") for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
async def test_a_demoting_convert_does_not_ask():
    cog, meta, _held = _cog(deletes=[False, False])
    await _run(cog, meta)
    cog._confirm_destructive.assert_not_awaited()
    cog.service.convert_to_type.assert_awaited_once()


@pytest.mark.asyncio
async def test_refused_when_it_would_now_delete_without_having_asked():
    """Asked no question (it would demote), but under the lock it would now
    delete: refuse rather than delete unconfirmed."""
    cog, meta, _held = _cog(deletes=[False, True])
    ctx = await _run(cog, meta)
    cog.service.convert_to_type.assert_not_awaited()
    assert any("changed" in s for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
async def test_refused_when_the_confirmed_delete_no_longer_holds():
    """Confirmed a delete, but under the lock it would demote: what the user
    confirmed no longer holds, so nothing is changed (as L1 refuses)."""
    cog, meta, _held = _cog(deletes=[True, False], confirm=True)
    ctx = await _run(cog, meta)
    cog.service.convert_to_type.assert_not_awaited()
    assert any("changed" in s for s in _sent(ctx)), _sent(ctx)
