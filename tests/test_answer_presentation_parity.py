"""S3: the bang commands and the dashboard routes present an answer write the
same way, because both call Notifier.answer_written. For each write (solve,
partial, change, a count raised so the puzzle reopens, unsolve), on a plain
puzzle and on a mini, the two edges must produce the same embed (title and
description; only the Follow-up text says where it came from), the same
channel move, and the same pins refreshed, the mini's minimeta included."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.store.answer_data import AnswerData
from tests.conftest import (make_cog, make_ctx, make_puzzle, make_web_app, start_patches,
                            stop_patches, wire_answer_notifier)

PARENT_ID = 5


@pytest.fixture(autouse=True)
def _first_solve_line():
    """A solved embed opens with a line picked at random from a pool
    (bot/core/solve_lines.py). The service is mocked here, so each edge's embed
    picks its own; pin the pick so the two edges can be compared exactly."""
    with patch("bot.core.solve_lines.random.choice", lambda pool: pool[0]):
        yield


def _rows(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _fresh(parent):
    p = make_puzzle(id=9, solved=False, solution=None, mini_of=parent)
    p.answers = []
    return p


def _partial_open(parent):
    p = make_puzzle(id=9, solved=False, solution="RED", status="partially solved",
                    mini_of=parent)
    p.answers = _rows("RED")
    p.expected_answers, p.expected_answers_confirmed = 3, True
    return p


def _solved_one(parent):
    p = make_puzzle(id=9, solved=True, solution="RED", status="solved", mini_of=parent)
    p.answers = _rows("RED")
    return p


def _solved_two(parent):
    p = make_puzzle(id=9, solved=True, solution="A/B", status="solved", mini_of=parent)
    p.answers = _rows("A", "B")
    p.expected_answers, p.expected_answers_confirmed = 2, True
    return p


async def _solve(guild, hunt, p, solution, **kw):
    p.solved, p.solution, p.answers = True, "BLUE", _rows("BLUE")
    return True


async def _partial(guild, hunt, p, solution, **kw):
    p.answers = _rows("RED", "BLUE")
    p.solution = "RED/BLUE"


async def _change(guild, hunt, p, solution, **kw):
    p.answers, p.solution = _rows("BLUE"), "BLUE"


async def _raise_count(guild, hunt, p, count, **kw):
    p.expected_answers, p.solved, p.status = count, False, "partially solved"


async def _unsolve(guild, hunt, p):
    p.solved, p.solution, p.answers = False, None, []


# name: (make, service method, side effect, bang call, web (path, json))
CASES = {
    "solve": (_fresh, "solve", _solve,
              lambda cog, ctx: cog._solve_impl(ctx, "blue"),
              ("/api/puzzles/9/solve", {"solution": "blue", "mode": "full"})),
    "partial": (_partial_open, "add_partial", _partial,
                lambda cog, ctx: cog._partial_impl(ctx, "blue"),
                ("/api/puzzles/9/solve", {"solution": "blue", "mode": "partial"})),
    "change": (_solved_one, "change_solution", _change,
               lambda cog, ctx: cog._change_or_add_solution_impl(ctx, "blue", mode="change"),
               ("/api/puzzles/9/solve", {"solution": "blue", "mode": "change"})),
    "reopen": (_solved_two, "set_expected_answers", _raise_count,
               lambda cog, ctx: cog.answers.callback(cog, ctx, count="3"),
               ("/api/puzzles/9/answers/expected", {"count": 3})),
    "unsolve": (_solved_one, "unsolve", _unsolve,
                lambda cog, ctx: cog.unsolve.callback(cog, ctx),
                ("/api/puzzles/9/unsolve", None)),
}


def _guild():
    guild = MagicMock()
    guild.id = 99
    channel = MagicMock()
    channel.send = AsyncMock()
    channel.category = MagicMock()
    guild.get_channel_or_thread.return_value = channel
    return guild, channel


def _db(puzzle, parent):
    return MagicMock(**{"get_by_attr.side_effect":
                        lambda **kw: {9: puzzle, PARENT_ID: parent}.get(kw.get("id"))})


def _outcome(embed, cog, notifier):
    moves = [name for name in ("_apply_solved_move", "_apply_unsolved_move")
             if getattr(cog, name).await_count]
    assert all(getattr(cog, name).await_count <= 1 for name in moves)
    return {
        "title": embed.title,
        "description": embed.description,
        "moves": moves,
        "pins": [c.args[2].id for c in notifier.refresh_info.await_args_list],
    }


async def _bang(case, parent_id):
    make, method, effect, call, _web = CASES[case]
    puzzle = make(parent_id)
    parent = make_puzzle(id=PARENT_ID, name="Cluster")
    cog = make_cog(puzzle=puzzle)
    guild, _channel = _guild()
    cog.get_guild = lambda ctx: guild
    cog._warn_stale_sheets = AsyncMock()
    notifier = wire_answer_notifier(cog, emoji=":e:")
    setattr(cog.service, method, AsyncMock(side_effect=effect))
    ctx = make_ctx()
    with patch("bot.store.PuzzleJsonDb", _db(puzzle, parent)), \
         patch("bot.cogs.puzzles.PuzzleJsonDb", _db(puzzle, parent)):
        await call(cog, ctx)
    embeds = [c.kwargs["embed"] for c in ctx.send.await_args_list if "embed" in c.kwargs]
    assert len(embeds) == 1
    return _outcome(embeds[0], cog, notifier)


async def _web(case, parent_id):
    make, method, effect, _call, (path, body) = CASES[case]
    puzzle = make(parent_id)
    parent = make_puzzle(id=PARENT_ID, name="Cluster")
    cog = MagicMock()
    setattr(cog.service, method, AsyncMock(side_effect=effect))
    notifier = wire_answer_notifier(cog, emoji=":e:")
    guild, channel = _guild()
    app = make_web_app("actions", cog=cog, get_guild=guild)
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb",
              MagicMock(**{"get_by_attr.return_value": SimpleNamespace(id=10, uid="U1")})),
        patch("bot.store.PuzzleJsonDb", _db(puzzle, parent)),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().post(path, json=body)
    finally:
        stop_patches(patches)
    assert resp.status_code == 200, await resp.get_json()
    assert channel.send.await_count == 1
    return _outcome(channel.send.await_args.kwargs["embed"], cog, notifier)


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_id", [None, PARENT_ID], ids=["puzzle", "mini"])
@pytest.mark.parametrize("case", list(CASES))
async def test_bang_and_dashboard_present_the_same(case, parent_id):
    bang = await _bang(case, parent_id)
    web = await _web(case, parent_id)
    assert bang == web
    # The pins: the puzzle's own, then (a mini) its minimeta's — on both edges.
    assert bang["pins"] == ([9, PARENT_ID] if parent_id else [9])


@pytest.mark.asyncio
@pytest.mark.parametrize("case, title, moves", [
    ("solve", "PUZZLE SOLVED!", ["_apply_solved_move"]),
    ("partial", "Partially SOLVED!", []),
    ("change", "PUZZLE SOLUTION UPDATED!", []),
    ("reopen", "PUZZLE REOPENED", ["_apply_unsolved_move"]),
    ("unsolve", "PUZZLE UNSOLVED", ["_apply_unsolved_move"]),
])
async def test_each_case_is_the_presentation_it_names(case, title, moves):
    """Guards the parity test against agreeing on nothing (e.g. no embed)."""
    out = await _web(case, None)
    assert out["title"] == title
    assert out["moves"] == moves
