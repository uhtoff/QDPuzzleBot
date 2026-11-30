"""Notifier.answer_written (S3): the one presentation of an answer write, for
the bang and dashboard edges alike: the embed for where the write left the
puzzle, the channel move across the solved line, the puzzle's pin and a mini's
minimeta pin, and a solved mini's thread archived last."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.core.notifier import DiscordNotifier, answer_transition
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle, wire_answer_notifier


def _rows(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _notifier(channel):
    """A DiscordNotifier over a cog whose moves are AsyncMocks, a guild that
    resolves every id to `channel`, and refresh_info as an AsyncMock."""
    cog = MagicMock()
    cog._apply_solved_move = AsyncMock()
    cog._apply_unsolved_move = AsyncMock()
    bot = MagicMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)
    n._emoji = lambda guild: ":e:"
    n.refresh_info = AsyncMock()
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = channel
    return n, cog, guild


def _channel():
    ch = MagicMock()
    ch.send = AsyncMock()
    ch.category = MagicMock()
    return ch


def _thread():
    th = MagicMock(spec=discord.Thread)
    th.id = 777
    th.send = AsyncMock()
    th.edit = AsyncMock()
    return th


def _embed(channel):
    return channel.send.await_args.kwargs["embed"]


@pytest.mark.parametrize("solved, was, mode, want", [
    (True, False, "full", "solved"),
    (False, True, "answers", "reopened"),
    (False, False, "partial", "updated"),
    (True, True, "change", "updated"),
    (False, True, "unsolved", "unsolved"),
    (False, False, "unsolved", "unsolved"),
])
def test_transition(solved, was, mode, want):
    assert answer_transition(SimpleNamespace(solved=solved), was, mode) == want


@pytest.mark.asyncio
async def test_solve_posts_solved_embed_moves_to_solved_and_refreshes_the_pin():
    ch = _channel()
    n, cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=True, solution="BLUE")
    hunt = MagicMock()

    await n.answer_written(guild, hunt, p, was_solved=False, mode="full", origin="dashboard")

    embed = _embed(ch)
    assert embed.title == "PUZZLE SOLVED!"
    assert embed.fields[0].value == "Solved from the dashboard. Tidying up the sheets…"
    cog._apply_solved_move.assert_awaited_once_with(guild, ch)
    cog._apply_unsolved_move.assert_not_awaited()
    n.refresh_info.assert_awaited_once_with(guild, hunt, p)


@pytest.mark.asyncio
async def test_reopen_posts_reopened_embed_and_moves_back():
    ch = _channel()
    n, cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=False, solution="A/B")
    p.answers = _rows("A", "B")
    p.expected_answers = 3

    await n.answer_written(guild, MagicMock(), p, was_solved=True, mode="answers",
                           origin="discord")

    embed = _embed(ch)
    assert embed.title == "PUZZLE REOPENED"
    assert "2 of 3" in embed.description
    assert "!partial" in embed.fields[0].value
    cog._apply_unsolved_move.assert_awaited_once_with(guild, ch)
    cog._apply_solved_move.assert_not_awaited()
    n.refresh_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_unsolve_posts_unsolved_embed_with_the_cleared_solution():
    ch = _channel()
    n, cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=False, solution=None)

    await n.answer_written(guild, MagicMock(), p, was_solved=True, mode="unsolved",
                           origin="discord", prev_solution="BLUE")

    embed = _embed(ch)
    assert embed.title == "PUZZLE UNSOLVED"
    assert "`BLUE`" in embed.description
    assert embed.fields[0].value == "Give me a sec to restore the sheets."
    cog._apply_unsolved_move.assert_awaited_once_with(guild, ch)
    n.refresh_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_partial_names_the_answer_just_added_and_does_not_move():
    ch = _channel()
    n, cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=False, solution="RED/BLUE")
    p.answers = _rows("RED", "BLUE")

    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="partial",
                           origin="dashboard")

    embed = _embed(ch)
    assert embed.title == "Partially SOLVED!"
    assert "`BLUE`" in embed.description and "RED" not in embed.description
    assert embed.fields[0].value == "Updated from the dashboard."
    cog._apply_solved_move.assert_not_awaited()
    cog._apply_unsolved_move.assert_not_awaited()
    n.refresh_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_solved_note_is_added_to_the_description():
    ch = _channel()
    n, _cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=True, solution="A")

    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="full",
                           origin="discord", note="Answer count set to 1.")

    assert _embed(ch).description.endswith("\nAnswer count set to 1.")


@pytest.mark.asyncio
async def test_send_replaces_the_channel_for_the_embed():
    ch = _channel()
    n, _cog, guild = _notifier(ch)
    send = AsyncMock()
    p = make_puzzle(id=1, solved=True, solution="A", channel_id=111)

    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="full",
                           origin="discord", send=send)

    assert send.await_args.kwargs["embed"].title == "PUZZLE SOLVED!"
    ch.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_mini_refreshes_its_minimeta_pin_too():
    th = _thread()
    n, cog, guild = _notifier(th)
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)
    parent = make_puzzle(id=5, name="Cluster")
    hunt = MagicMock()

    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = parent
        await n.answer_written(guild, hunt, mini, was_solved=False, mode="full",
                               origin="dashboard")

    pdb.get_by_attr.assert_called_once_with(id=5)
    assert [c.args for c in n.refresh_info.await_args_list] == [(guild, hunt, mini),
                                                                (guild, hunt, parent)]
    cog._apply_solved_move.assert_not_awaited()       # a thread is never repositioned


@pytest.mark.asyncio
async def test_a_solved_mini_thread_is_archived_after_the_embed():
    th = _thread()
    n, _cog, guild = _notifier(th)
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)
    order = []
    th.send.side_effect = lambda **kw: order.append("embed")
    th.edit.side_effect = lambda **kw: order.append(("edit", kw))

    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = None
        await n.answer_written(guild, MagicMock(), mini, was_solved=False, mode="full",
                               origin="dashboard")

    assert order == ["embed", ("edit", {"archived": True})]


@pytest.mark.asyncio
async def test_defer_archive_leaves_the_thread_to_archive_solved_mini():
    th = _thread()
    n, _cog, guild = _notifier(th)
    mini = make_puzzle(id=2, solved=True, solution="A", parent_puzzle_id=5)

    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = None
        await n.answer_written(guild, MagicMock(), mini, was_solved=False, mode="full",
                               origin="discord", defer_archive=True)
    th.edit.assert_not_awaited()

    await n.archive_solved_mini(guild, mini)
    th.edit.assert_awaited_once_with(archived=True)


@pytest.mark.asyncio
async def test_an_unsolved_mini_thread_is_not_archived():
    th = _thread()
    n, _cog, guild = _notifier(th)
    mini = make_puzzle(id=2, solved=False, parent_puzzle_id=5)
    await n.archive_solved_mini(guild, mini)
    th.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_post_still_moves_and_refreshes():
    ch = _channel()
    ch.send.side_effect = RuntimeError("discord down")
    n, cog, guild = _notifier(ch)
    p = make_puzzle(id=1, solved=True, solution="A")

    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="full",
                           origin="dashboard")

    cog._apply_solved_move.assert_awaited_once()
    n.refresh_info.assert_awaited_once()


# --- the bang edge --------------------------------------------------------

def _bang_cog(puzzle):
    cog = make_cog(puzzle=puzzle)
    cog.get_guild = lambda ctx: MagicMock()
    cog._warn_stale_sheets = AsyncMock()
    notifier = wire_answer_notifier(cog)
    return cog, notifier


@pytest.mark.asyncio
async def test_bang_solve_in_a_mini_thread_refreshes_the_minimeta_pin():
    """The drift S3 names: the dashboard refreshed a mini's minimeta pin, the
    bang !solve did not. Both go through answer_written now."""
    mini = make_puzzle(id=2, solved=False, parent_puzzle_id=5)
    parent = make_puzzle(id=5, name="Cluster")
    cog, notifier = _bang_cog(mini)

    async def _solve(guild, hunt, p, solution, **kw):
        p.solved = True
        p.solution = solution
        return True
    cog.service.solve = AsyncMock(side_effect=_solve)

    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = parent
        await cog._solve_impl(make_ctx(), "BLUE")

    assert [c.args[2] for c in notifier.refresh_info.await_args_list] == [mini, parent]


@pytest.mark.asyncio
async def test_bang_solve_replies_with_the_embed_then_the_sheets_note():
    p = make_puzzle(id=1, solved=False)
    cog, _ = _bang_cog(p)

    async def _solve(guild, hunt, puzzle, solution, **kw):
        puzzle.solved = True
        puzzle.solution = solution
        return True
    cog.service.solve = AsyncMock(side_effect=_solve)
    ctx = make_ctx()
    await cog._solve_impl(ctx, "BLUE")

    calls = ctx.send.await_args_list
    assert calls[0].kwargs["embed"].title == "PUZZLE SOLVED!"
    assert "!update_solution" in calls[0].kwargs["embed"].fields[0].value
    assert calls[1].args == (":white_check_mark: Sheets all tidied away.",)
    assert len(calls) == 2
    cog._apply_solved_move.assert_awaited_once()
