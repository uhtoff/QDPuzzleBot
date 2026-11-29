"""Discord side of per-answer placement (stage 3): answer forms of !feeds /
!feeds_only / !remove_from, and !feeds_nothing / !feeds_something."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle


def _setup(*answers, is_target=False):
    p = make_puzzle(id=1, is_target=is_target)
    p.answers = [AnswerData(id=i + 10, answer=t, position=i + 1)
                 for i, t in enumerate(answers)]
    cog = make_cog(puzzle=p)
    group = MagicMock()
    group.name = "Animals"
    group.target_puzzle_id = 99
    cog.get_channel_type = lambda ctx: "Puzzle"
    cog.get_guild = lambda ctx: "GUILD"
    cog.resolve_target_group = AsyncMock(return_value=group)
    cog.service.place_answer = AsyncMock()
    cog.service.unplace_answer = AsyncMock()
    cog.service.set_feeds_nothing = AsyncMock()
    cog.service.tag_with_edge = AsyncMock()
    cog.service.tag_edge_only = AsyncMock()
    cog.service.untag_from = AsyncMock()
    cog.service.refresh_unassigned_safe = AsyncMock()
    cog.service._eligible = lambda puzzle: []
    cog._warn_stale_sheets = AsyncMock()
    return cog, p, group, make_ctx()


def _last(ctx):
    return str(ctx.send.call_args_list[-1].args[0])


async def _run(coro):
    await coro
    import asyncio
    await asyncio.sleep(0)  # let the scheduled refresh task run


@pytest.mark.asyncio
async def test_bare_feeds_unchanged():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE"))
    cog.service.tag_with_edge.assert_awaited_once_with(p, g, "feeds")
    cog.service.place_answer.assert_not_awaited()
    assert _last(ctx) == ":white_check_mark: This puzzle now feeds Animals. Meta sheets are being updated."


@pytest.mark.asyncio
async def test_feeds_answer():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.place_answer.assert_awaited_once_with(p, g, 11, only=False, guild="GUILD")
    cog.service.tag_with_edge.assert_not_awaited()
    cog.service.refresh_unassigned_safe.assert_awaited_once()
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` now feeds Animals. "
                          "Meta sheets are being updated.")


@pytest.mark.asyncio
async def test_feeds_answer_text_beats_position():
    cog, p, g, ctx = _setup("2", "KIWI")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="2"))
    assert cog.service.place_answer.await_args.args[2] == 10


@pytest.mark.asyncio
async def test_feeds_answer_by_position():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="2"))
    assert cog.service.place_answer.await_args.args[2] == 11


@pytest.mark.asyncio
async def test_feeds_only_answer_never_moves_channel():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_only.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog.service.place_answer.assert_awaited_once_with(p, g, 10, only=True, guild="GUILD")
    cog.service.tag_edge_only.assert_not_awaited()
    cog.service.refresh_unassigned_safe.assert_awaited_once()
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` now feeds only Animals. "
                          "Meta sheets are being updated.")


@pytest.mark.asyncio
async def test_remove_from_answer():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.remove_from.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog.service.unplace_answer.assert_awaited_once_with(p, g, 10)
    cog.service.untag_from.assert_not_awaited()
    cog.service.refresh_unassigned_safe.assert_awaited_once()
    assert _last(ctx) == ":white_check_mark: `GREY WHALE` no longer feeds Animals."


@pytest.mark.asyncio
async def test_remove_from_answer_not_placed():
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.unplace_answer.side_effect = ValueError("not placed")
    await _run(cog.remove_from.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    assert _last(ctx) == ":x: `GREY WHALE` isn't assigned to Animals."
    cog.service.refresh_unassigned_safe.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("err,text", [
    ("no target", ":x: Animals has no metapuzzle, so an answer can't feed it."),
    ("mini", ":x: A mini-puzzle's answers feed its minimeta, so they can't be assigned to a meta."),
])
async def test_place_refusals(err, text):
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.place_answer.side_effect = ValueError(err)
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    assert _last(ctx) == text
    cog.service.refresh_unassigned_safe.assert_not_awaited()


@pytest.mark.asyncio
async def test_place_sheet_error_warns_and_still_confirms():
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.place_answer.side_effect = SheetRefreshError(failed_group_ids=[1])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog._warn_stale_sheets.assert_awaited_once()
    assert "now feeds Animals" in _last(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("cmd,kw", [
    ("feeds", {"meta_code": "CODE"}), ("feeds_only", {"meta_code": "CODE"}),
    ("remove_from", {"meta_code": "CODE"}), ("feeds_nothing", {}), ("feeds_something", {}),
])
async def test_no_answers_yet(cmd, kw):
    cog, p, g, ctx = _setup()
    args = [kw["meta_code"]] if kw else []
    await getattr(cog, cmd).callback(cog, ctx, *args, answer="X")
    assert _last(ctx) == ":x: This puzzle has no answers yet."


@pytest.mark.asyncio
async def test_unknown_answer_lists_answers_with_placements():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    p.answers[0].placements = [5]
    cog.service._eligible = lambda puzzle: [5]
    placed = MagicMock()
    placed.name = "Fruit"
    with patch("bot.cogs.puzzles.TagGroupJsonDb.get_by_attr", return_value=placed):
        await _run(cog.feeds.callback(cog, ctx, "CODE", answer="NOPE"))
    msg = _last(ctx)
    assert msg.startswith(":x: No answer matches `NOPE`.")
    assert "1. `KIWI` → Fruit" in msg
    assert "2. `GREY WHALE`" in msg and "GREY WHALE` →" not in msg
    cog.service.place_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_feeds_nothing_forms():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_nothing.callback(cog, ctx, answer="GREY WHALE"))
    cog.service.set_feeds_nothing.assert_awaited_with(p, 10, True, guild="GUILD")
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` feeds nothing, "
                          "so it's out of Unassigned Feeders.")
    await _run(cog.feeds_nothing.callback(cog, ctx))
    cog.service.set_feeds_nothing.assert_awaited_with(p, None, True, guild="GUILD")
    assert _last(ctx) == (":white_check_mark: This puzzle feeds nothing, so it and its "
                          "answers are out of Unassigned Feeders.")
    assert cog.service.refresh_unassigned_safe.await_count == 2


@pytest.mark.asyncio
async def test_feeds_something_forms():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_something.callback(cog, ctx, answer="GREY WHALE"))
    cog.service.set_feeds_nothing.assert_awaited_with(p, 10, False, guild="GUILD")
    assert _last(ctx) == ":white_check_mark: `GREY WHALE` is back in Unassigned Feeders."
    await _run(cog.feeds_something.callback(cog, ctx))
    cog.service.set_feeds_nothing.assert_awaited_with(p, None, False, guild="GUILD")
    assert _last(ctx) == ":white_check_mark: This puzzle is back in Unassigned Feeders."
    assert cog.service.refresh_unassigned_safe.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("cmd", ["feeds_nothing", "feeds_something"])
@pytest.mark.parametrize("answer", ["", "GREY WHALE"])
async def test_metapuzzle_refused(cmd, answer):
    cog, p, g, ctx = _setup("GREY WHALE", is_target=True)
    await _run(getattr(cog, cmd).callback(cog, ctx, answer=answer))
    assert _last(ctx) == (":x: Metapuzzles never appear in Unassigned Feeders, "
                          "so this doesn't apply to them.")
    cog.service.set_feeds_nothing.assert_not_awaited()


@pytest.mark.asyncio
async def test_metapuzzle_service_valueerror_mapped():
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.set_feeds_nothing.side_effect = ValueError("target")
    await _run(cog.feeds_nothing.callback(cog, ctx))
    assert "Metapuzzles never appear" in _last(ctx)
