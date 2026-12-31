from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.puzzles import Puzzles
from bot.store.tag_group_data import TagGroupData


def _cog_and_ctx(meta, hunt, puzzle, dest):
    cog = MagicMock()
    cog.get_hunt = MagicMock(return_value=hunt)
    cog.get_tag_group = MagicMock(return_value=meta)
    cog.get_puzzle = MagicMock(return_value=puzzle)
    cog.resolve_target_group = AsyncMock(return_value=dest)
    cog.service = MagicMock()
    ctx = MagicMock(); ctx.guild = MagicMock(); ctx.send = AsyncMock()
    return cog, ctx


def _meta():
    m = TagGroupData(name="spooky-meta"); m.id = 10; m.target_puzzle_id = 1
    return m


@pytest.mark.parametrize("after_question", [False, True])
async def test_a_full_category_the_destination_only_shares_is_said_as_that(after_question):
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(_meta(), MagicMock(), target, dest)
    cog.service.consolidate_to = AsyncMock(side_effect=(
        [RuntimeError("would_overflow")] if after_question else [])
        + [RuntimeError("destination_full")])
    cog._confirm_destructive = AsyncMock(return_value=True)
    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")
    said = ctx.send.await_args.args[0]
    assert "is full" in said and "destination_full" not in said


@pytest.mark.parametrize("after_question", [False, True])
async def test_a_destination_that_cannot_take_it_is_said_in_words(after_question):
    from bot.core.errors import FoldRefused
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(_meta(), MagicMock(), target, dest)
    cog.service.consolidate_to = AsyncMock(side_effect=(
        [RuntimeError("would_overflow")] if after_question else [])
        + [FoldRefused("bad_destination", "Why, and what to do.")])
    cog._confirm_destructive = AsyncMock(return_value=True)
    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")
    assert ctx.send.await_args.args == (":x: Couldn't consolidate: Why, and what to do.",)


async def test_a_fold_that_left_something_undone_says_so():
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(_meta(), MagicMock(), target, dest)

    async def fold(*_args, warnings, **_kwargs):
        warnings.append("the category stays")
        return dest
    cog.service.consolidate_to = fold
    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")
    assert ":warning: the category stays" in [c.args[0] for c in ctx.send.await_args_list]


async def test_consolidate_calls_service_and_acks():
    meta = _meta(); hunt = MagicMock()
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(meta, hunt, target, dest)
    cog.service.consolidate_to = AsyncMock(return_value=dest)

    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")

    cog.service.consolidate_to.assert_awaited_once_with(
        ctx.guild, hunt, meta, dest, force=False, warnings=[])
    ctx.send.assert_awaited()


async def test_consolidate_refuses_outside_target_channel():
    meta = _meta(); hunt = MagicMock()
    feeder = MagicMock(); feeder.id = 999
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(meta, hunt, feeder, dest)
    cog.service.consolidate_to = AsyncMock()

    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")

    cog.service.consolidate_to.assert_not_awaited()
    ctx.send.assert_awaited()


async def test_consolidate_refuses_self_destination():
    meta = _meta(); hunt = MagicMock()
    target = MagicMock(); target.id = 1
    cog, ctx = _cog_and_ctx(meta, hunt, target, meta)  # dest resolves to the same meta
    cog.service.consolidate_to = AsyncMock()

    await Puzzles.consolidate_to.callback(cog, ctx, "SELF")

    cog.service.consolidate_to.assert_not_awaited()
    ctx.send.assert_awaited()


async def test_consolidate_confirms_on_would_overflow_then_forces():
    meta = _meta(); hunt = MagicMock()
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(meta, hunt, target, dest)
    cog.service.consolidate_to = AsyncMock(side_effect=[RuntimeError("would_overflow"), dest])
    cog._confirm_destructive = AsyncMock(return_value=True)

    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")

    assert cog.service.consolidate_to.await_count == 2
    assert cog.service.consolidate_to.await_args_list[1].kwargs.get("force") is True
    # The overflow confirm button must read "consolidate", not the default "delete".
    assert cog._confirm_destructive.await_args.kwargs.get("confirm_label") == "Confirm consolidate"


async def test_consolidate_overflow_cancelled_does_not_force():
    meta = _meta(); hunt = MagicMock()
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(meta, hunt, target, dest)
    cog.service.consolidate_to = AsyncMock(side_effect=RuntimeError("would_overflow"))
    cog._confirm_destructive = AsyncMock(return_value=False)

    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")

    assert cog.service.consolidate_to.await_count == 1
    ctx.send.assert_awaited()


# --- the target's lock, as the dashboard's fold holds it (review 2026-12-25) ---

async def test_the_fold_runs_under_the_targets_lock_and_nothing_else_does(monkeypatch):
    """!consolidate_to holds the target puzzle's lock for each service call, as
    the dashboard route does, and for nothing else: not the overflow question
    (a person may take minutes) and not fold_sheets, which takes that puzzle's
    lock itself and would wait on it for ever."""
    from bot.cogs import puzzles as cog_module
    from bot.core.locks import _PUZZLE_LOCKS

    meta = _meta(); hunt = MagicMock()
    target = MagicMock(); target.id = 1
    dest = TagGroupData(name="round-a"); dest.id = 20
    cog, ctx = _cog_and_ctx(meta, hunt, target, dest)
    held = {"fold": [], "question": [], "sheets": [], "other": []}

    async def fold(*_a, force=False, **_k):
        held["fold"].append(_PUZZLE_LOCKS[1].locked())
        held["other"].append(_PUZZLE_LOCKS[20].locked())
        if not force:
            raise RuntimeError("would_overflow")
        return dest

    async def question(*_a, **_k):
        held["question"].append(_PUZZLE_LOCKS[1].locked())
        return True

    async def sheets(*_a, **_k):
        held["sheets"].append(_PUZZLE_LOCKS[1].locked())
        return {"ok": True, "moved": [], "failed": []}

    cog.service.consolidate_to = fold
    cog._confirm_destructive = question
    monkeypatch.setattr(cog_module.sheet_ops, "fold_sheets", sheets)

    await Puzzles.consolidate_to.callback(cog, ctx, "ROUNDA")

    assert held["fold"] == [True, True]          # both tries, the forced one too
    assert held["other"] == [False, False]       # the target's lock, not another puzzle's
    assert held["question"] == [False]
    assert held["sheets"] == [False]
    assert not _PUZZLE_LOCKS[1].locked()         # released at the end
