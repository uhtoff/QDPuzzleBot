"""`!feeders` — report / set / clear a metapuzzle's expected feeding answers."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.core.matching import MetaCount
from tests.conftest import make_cog, make_ctx, make_puzzle


def _setup(counts=None, listed=True):
    p = make_puzzle(id=1, is_target=True)
    cog = make_cog(puzzle=p)
    group = MagicMock()
    group.name = "Fire"
    cog.service.meta_group_for_target = MagicMock(return_value=group if listed else None)
    cog.service.feeding_counts = MagicMock(return_value=counts)
    cog.service.set_expected_feeding_answers = AsyncMock()
    ctx = make_ctx()
    ctx.author.display_name = "Russ"
    return cog, p, group, ctx


def _last(ctx):
    return str(ctx.send.call_args_list[-1].args[0])


def _mc(assigned=3, pending=2, expected=5, confirmed=True, need=1):
    return MetaCount(1, assigned, pending, expected, confirmed, need)


async def test_report_confirmed():
    cog, p, g, ctx = _setup(_mc())
    await cog.feeders.callback(cog, ctx)
    assert _last(ctx) == ("Fire: 3 answers placed, 2 unsolved puzzles matched, "
                          "expecting 5 — 1 still needed.")
    cog.service.set_expected_feeding_answers.assert_not_awaited()


async def test_report_guess():
    cog, p, g, ctx = _setup(_mc(expected=6, confirmed=False, need=2))
    await cog.feeders.callback(cog, ctx)
    assert _last(ctx) == ("Fire: 3 answers placed, 2 unsolved puzzles matched, "
                          "expecting 6? — 2 still needed.")


async def test_report_over():
    cog, p, g, ctx = _setup(_mc(assigned=5, pending=1, expected=5, need=-1))
    await cog.feeders.callback(cog, ctx)
    assert _last(ctx).endswith("expecting 5 — 1 over.")


async def test_report_unknown():
    cog, p, g, ctx = _setup(_mc(expected=None, confirmed=False, need=None))
    await cog.feeders.callback(cog, ctx)
    assert _last(ctx) == ("Fire: 3 answers placed, 2 unsolved puzzles matched, "
                          "expecting an unknown number — set a count with !feeders N.")


async def test_set_confirmed():
    cog, p, g, ctx = _setup()
    await cog.feeders.callback(cog, ctx, count="6")
    args = cog.service.set_expected_feeding_answers.await_args
    assert args.args[1:] == (g, 6) and args.kwargs == {"confirmed": True, "by": "Russ"}
    assert _last(ctx) == ":white_check_mark: Fire now expects 6 feeding answers."


async def test_set_guess():
    cog, p, g, ctx = _setup()
    await cog.feeders.callback(cog, ctx, count="6?")
    args = cog.service.set_expected_feeding_answers.await_args
    assert args.args[1:] == (g, 6) and args.kwargs == {"confirmed": False, "by": "Russ"}
    assert _last(ctx) == ":white_check_mark: Fire now expects 6? feeding answers."


@pytest.mark.parametrize("word", ["clear", "CLEAR"])
async def test_clear(word):
    cog, p, g, ctx = _setup()
    await cog.feeders.callback(cog, ctx, count=word)
    args = cog.service.set_expected_feeding_answers.await_args
    assert args.args[1:] == (g, None) and args.kwargs == {"confirmed": True, "by": "Russ"}
    assert _last(ctx) == ":white_check_mark: Fire's expected count is cleared."


@pytest.mark.parametrize("bad", ["0", "51", "abc"])
async def test_bad_count_usage(bad):
    cog, p, g, ctx = _setup()
    await cog.feeders.callback(cog, ctx, count=bad)
    cog.service.set_expected_feeding_answers.assert_not_awaited()
    assert _last(ctx) == (":x: Usage: `!feeders N` (or `N?` for a guess, or `clear`), "
                          "N from 1 to 50.")


@pytest.mark.parametrize("count", ["", "6", "clear"])
async def test_not_a_listed_meta_refused(count):
    cog, p, g, ctx = _setup(listed=False)
    await cog.feeders.callback(cog, ctx, count=count)
    cog.service.set_expected_feeding_answers.assert_not_awaited()
    cog.service.feeding_counts.assert_not_called()
    assert _last(ctx).startswith(":x: ") and "metapuzzle's own channel" in _last(ctx)


async def test_report_singular():
    cog, p, g, ctx = _setup(_mc(assigned=1, pending=1, expected=3, need=1))
    await cog.feeders.callback(cog, ctx)
    assert _last(ctx) == ("Fire: 1 answer placed, 1 unsolved puzzle matched, "
                          "expecting 3 — 1 still needed.")


@pytest.mark.parametrize("count", ["6", "clear"])
async def test_service_valueerror_gets_refusal_line(count):
    cog, p, g, ctx = _setup()
    cog.service.set_expected_feeding_answers.side_effect = ValueError("metameta")
    await cog.feeders.callback(cog, ctx, count=count)
    assert _last(ctx) == ":x: `!feeders` runs in a metapuzzle's own channel."
