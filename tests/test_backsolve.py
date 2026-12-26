"""!backsolve and the dashboard's Backsolved tick: a normal solve, through the
one service solve, recorded with the `backsolved` status instead of `solved`."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.answers import AnswerCountShort
from bot.core.solve_lines import BACKSOLVE_LINES, SOLVE_LINES
from bot.store.answer_data import AnswerData
from tests.conftest import (make_cog, make_ctx, make_hunt, make_puzzle, make_web_app,
                            start_patches, stop_patches, wire_answer_notifier)


def _svc():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None   # no sheets
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), feeder_answer_changed=AsyncMock())
    return svc


async def _service_solve(puzzle, solution="MINE", **kw):
    """Run the real service solve; returns (service, [status at each commit])."""
    svc = _svc()
    svc._enter_solved = AsyncMock(return_value=([], []))
    committed = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        pdb.commit.side_effect = lambda p: committed.append(p.status)
        await svc.solve(None, make_hunt(), puzzle, solution, solved_by="Ann", **kw)
    return svc, committed


# ------------------------------------------------------------------ service
@pytest.mark.asyncio
@pytest.mark.parametrize("backsolved, status", [(True, "backsolved"), (False, "solved")])
async def test_solve_records_the_status_and_is_otherwise_the_same_solve(backsolved, status):
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution=None)
    puzzle.answers = []
    svc, committed = await _service_solve(puzzle, backsolved=backsolved)
    assert committed == [status]
    assert puzzle.status == status
    # The same solve either way: answer, count, solver, time, the solved side effects.
    assert puzzle.solved is True and puzzle.solution == "MINE"
    assert [a.answer for a in puzzle.answers] == ["MINE"]
    assert puzzle.expected_answers == 1 and puzzle.solved_by == "Ann"
    assert puzzle.solve_time is not None
    svc._enter_solved.assert_awaited_once()


@pytest.mark.asyncio
async def test_solve_defaults_to_an_ordinary_solve():
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution=None)
    puzzle.answers = []
    _, committed = await _service_solve(puzzle)
    assert committed == ["solved"]


@pytest.mark.asyncio
async def test_a_backsolve_keeps_the_partial_answers_already_in():
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution="RED", status="partially solved")
    puzzle.answers = [AnswerData(id=1, answer="RED", position=1)]
    puzzle.expected_answers, puzzle.expected_answers_confirmed = 2, False
    await _service_solve(puzzle, "BLUE", backsolved=True)
    assert puzzle.status == "backsolved"
    assert puzzle.solution == "RED/BLUE" and puzzle.expected_answers == 2


@pytest.mark.asyncio
async def test_a_backsolve_short_of_the_count_is_refused_before_any_write():
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution=None, status="in progress")
    puzzle.answers = []
    puzzle.expected_answers, puzzle.expected_answers_confirmed = 3, True
    with pytest.raises(AnswerCountShort):
        await _service_solve(puzzle, backsolved=True)
    assert puzzle.status == "in progress" and not puzzle.solved and puzzle.answers == []


@pytest.mark.asyncio
@pytest.mark.parametrize("backsolved, pool", [(True, BACKSOLVE_LINES), (False, SOLVE_LINES)])
async def test_solve_chooses_the_line_from_the_pool_for_its_kind(backsolved, pool):
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution=None)
    puzzle.answers = []
    with patch("bot.core.solve_lines.random.choice", lambda lines: lines[-1]):
        await _service_solve(puzzle, backsolved=backsolved)
    assert puzzle.solve_line == pool[-1]


@pytest.mark.asyncio
async def test_solve_offers_the_solvers_own_lines():
    from bot.core import notifier
    puzzle = make_puzzle(id=1, tags=[], solved=False, solution=None)
    puzzle.answers = []
    # The entry's shape and the forced roll are new (2026-12-26: a person's
    # backsolve lines are their own list, chosen a quarter of the time).
    with patch.object(notifier.config, "solve_lines_by_user",
                      {42: {"solve": [], "backsolve": ["Invented for 42."]}}, create=True), \
         patch("bot.core.solve_lines.random.choice", lambda lines: lines[-1]), \
         patch("bot.core.solve_lines.random.random", lambda: 0.0):
        await _service_solve(puzzle, backsolved=True, solver_id=42)
    assert puzzle.solve_line == "Invented for 42."


@pytest.mark.asyncio
async def test_a_backsolved_puzzle_counts_as_solved_for_the_status_command():
    """update_puzzle_field: the two solved labels swap freely on a solved puzzle
    and neither can be set or cleared any other way."""
    svc = _svc()
    puzzle = make_puzzle(id=1, solved=True, status="backsolved")
    with patch("bot.core.puzzle_service.PuzzleJsonDb"):
        with pytest.raises(ValueError):
            await svc.update_puzzle_field(make_hunt(), puzzle, "status", "stuck")
        await svc.update_puzzle_field(make_hunt(), puzzle, "status", "Solved")
    assert puzzle.status == "solved"


# ------------------------------------------------------------------ the bang command
def _bang(puzzle):
    cog = make_cog(puzzle=puzzle, hunt=make_hunt())
    cog.service.solve = AsyncMock(return_value=False)   # stop after the service call
    cog.get_guild = MagicMock(return_value=None)
    ctx = make_ctx()
    ctx.author.display_name = "Ann"
    ctx.author.id = 42
    return cog, ctx


def _callback(name):
    """The command's function under its puzzle-lock decorator."""
    from bot.cogs.puzzles import Puzzles
    return getattr(Puzzles, name).callback.__wrapped__


@pytest.mark.asyncio
@pytest.mark.parametrize("command, backsolved", [("backsolve", True), ("solve", False)])
async def test_the_command_calls_the_one_service_solve(command, backsolved):
    cog, ctx = _bang(make_puzzle(id=1, solved=False))
    await _callback(command)(cog, ctx, solution="blue whale")
    cog.service.solve.assert_awaited_once()
    call = cog.service.solve.await_args
    assert call.args[3] == "blue whale"
    assert call.kwargs == {"solved_by": "Ann", "backsolved": backsolved, "solver_id": 42}


@pytest.mark.asyncio
async def test_backsolve_refuses_what_solve_refuses():
    cog, ctx = _bang(make_puzzle(id=1, solved=True))
    await _callback("backsolve")(cog, ctx, solution="BLUE")
    cog.service.solve.assert_not_awaited()
    assert "already be solved" in ctx.send.await_args.args[0]

    cog, ctx = _bang(None)
    cog.send_not_puzzle_channel = AsyncMock()
    await _callback("backsolve")(cog, ctx, solution="BLUE")
    cog.send_not_puzzle_channel.assert_awaited_once_with(ctx)
    cog.service.solve.assert_not_awaited()

    cog, ctx = _bang(make_puzzle(id=1, solved=False))
    await _callback("backsolve")(cog, ctx, solution="")
    assert "need to give a solution" in ctx.send.await_args.args[0]


def _mutex_wait(command):
    """The `wait` a command's with_puzzle_mutex was given (raises if it has none)."""
    locked = next(c.cell_contents for c in command.callback.__closure__
                  if getattr(c.cell_contents, "__name__", "") == "locked")
    return dict(zip(locked.__code__.co_freevars,
                    (c.cell_contents for c in locked.__closure__)))["wait"]


def test_backsolve_is_locked_and_registered_like_solve():
    from bot.cogs.puzzles import Puzzles
    assert "bs" in Puzzles.backsolve.aliases
    # The same puzzle lock, taken the same way: refuse at once when it is busy.
    assert _mutex_wait(Puzzles.solve) is False
    assert _mutex_wait(Puzzles.backsolve) is False


@pytest.mark.asyncio
async def test_backsolve_short_of_the_count_gets_the_same_prompt():
    cog, ctx = _bang(make_puzzle(id=1, solved=False))
    short = AnswerCountShort(1, 3)
    cog.service.solve = AsyncMock(side_effect=short)
    cog._solve_cut_short = AsyncMock()
    await cog._solve_impl(ctx, "BLUE", backsolved=True)
    assert cog._solve_cut_short.await_args.args[4] is short
    assert cog._solve_cut_short.await_args.kwargs == {"backsolved": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("backsolved", [True, False])
async def test_solve_with_fewer_answers_keeps_the_backsolve(backsolved):
    puzzle = make_puzzle(id=1, solved=False)
    cog, ctx = _bang(puzzle)
    cog._present_answer_write = AsyncMock()
    await cog._write_cut_short(ctx, make_hunt(), puzzle, "BLUE", "solve", backsolved=backsolved)
    assert cog.service.solve.await_args.kwargs == {
        "solved_by": "Ann", "allow_short": True, "backsolved": backsolved, "solver_id": 42}


@pytest.mark.asyncio
async def test_just_adding_the_answer_is_not_a_solve():
    puzzle = make_puzzle(id=1, solved=False)
    cog, ctx = _bang(puzzle)
    cog.service.add_solution = AsyncMock()
    cog._present_answer_write = AsyncMock()
    await cog._write_cut_short(ctx, make_hunt(), puzzle, "BLUE", "add", backsolved=True)
    cog.service.solve.assert_not_awaited()
    cog.service.add_solution.assert_awaited_once()


@pytest.mark.asyncio
async def test_backsolve_posts_the_backsolved_embed_with_the_servers_emoji():
    puzzle = make_puzzle(id=1, solved=False, solution=None)
    cog, ctx = _bang(puzzle)
    wire_answer_notifier(cog, emoji=":e:")
    emoji = MagicMock()
    emoji.name = "backsolved"
    emoji.__str__ = lambda self: "<:backsolved:77>"
    guild = MagicMock(emojis=[emoji])
    guild.get_channel_or_thread.return_value = None
    cog.get_guild = MagicMock(return_value=guild)

    async def _solve(guild, hunt, p, solution, **kw):
        p.solved, p.solution = True, "BLUE"
        p.status = "backsolved" if kw["backsolved"] else "solved"
        p.solved_by = kw["solved_by"]
        return True
    cog.service.solve = AsyncMock(side_effect=_solve)

    with patch("bot.core.solve_lines.random.choice", lambda lines: lines[0]):
        await cog._solve_impl(ctx, "BLUE", backsolved=True)

    embed = ctx.send.await_args_list[0].kwargs["embed"]
    assert embed.title == "PUZZLE BACKSOLVED!"
    assert embed.description == (
        f":e: <:backsolved:77> {BACKSOLVE_LINES[0]} Marked the solution as `BLUE`"
        "\nMarked backsolved by **Ann**")
    # The follow-up and the sheets note are the solve's own.
    assert "!unsolve" in embed.fields[0].value
    assert ctx.send.await_args_list[1].args[0] == ":white_check_mark: Sheets all tidied away."


# ------------------------------------------------------------------ the dashboard route
@pytest.fixture
def web():
    cog = MagicMock()
    for name in ("solve", "add_partial", "change_solution", "add_solution"):
        setattr(cog.service, name, AsyncMock())
    cog.service.notifier.answer_written = AsyncMock()
    app = make_web_app("actions", cog=cog)
    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=9, solved=False, solution=None)
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 42, "username": "ann", "global_name": "Ann"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb",
              MagicMock(**{"get_by_attr.return_value": SimpleNamespace(id=10, uid="U1")})),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
@pytest.mark.parametrize("body, backsolved", [
    ({"backsolved": True}, True), ({"backsolved": False}, False), ({}, False)])
async def test_web_solve_passes_the_tick_and_the_solver(web, body, backsolved):
    resp = await web.client.post("/api/puzzles/9/solve",
                                 json={"solution": "MINE", "mode": "full", **body})
    assert resp.status_code == 200
    assert web.cog.service.solve.await_args.kwargs == {
        "solved_by": "Ann", "allow_short": False, "backsolved": backsolved, "solver_id": 42}


@pytest.mark.asyncio
async def test_web_backsolved_means_nothing_to_a_partial(web):
    resp = await web.client.post(
        "/api/puzzles/9/solve", json={"solution": "MINE", "mode": "partial", "backsolved": True})
    assert resp.status_code == 200
    web.cog.service.solve.assert_not_awaited()
    assert web.cog.service.add_partial.await_args.kwargs == {"by": "Ann"}


# ------------------------------------------------------------------ where the sheet goes
# The four placements a solve chooses between (PuzzleService._enter_solved),
# and the delayed move's worker: a backsolve must take each exactly as a solve.
from tests.test_solve_move_deferred import _patched, _service, _solvable  # noqa: E402
from tests.test_solve_move_worker import NOW, ROW, _World, _kid  # noqa: E402


def _group_file_case():
    kid = _solvable()
    kid.google_sheet_id, kid.shared_file = "GROUPFILE", True
    return make_hunt(), kid


def _mini_case():
    return make_hunt(), _solvable(mini_of=7)


def _delayed_case():
    return make_hunt(), _solvable()


def _immediate_case():
    return make_hunt(solved_sheet_id=""), _solvable()


PLACEMENTS = {
    "group_file": (_group_file_case, "_solve_in_group_file"),
    "mini_in_place": (_mini_case, "mark_solved_in_place"),
    "delayed_move": (_delayed_case, "move_puzzle_to_solved_sheet"),
    "immediate_move": (_immediate_case, "move_puzzle_to_solved_sheet"),
}


async def _placed(case, backsolved):
    """Solve one fresh puzzle; returns what was done with its sheet."""
    patchers, moves = _patched()
    try:
        svc, cog = _service()
        svc._solve_in_group_file = AsyncMock()
        svc._settle_group_file_folder = AsyncMock()
        hunt, kid = case()
        assert await svc.solve(None, hunt, kid, "ANSWER", backsolved=backsolved) is True
        return {
            "status": kid.status,
            "solved": kid.solved,
            "group_file": svc._solve_in_group_file.await_count,
            "in_place": cog.mark_solved_in_place.await_count,
            "move": [(c.args[1:], c.kwargs.get("defer_move"))
                     for c in cog.move_puzzle_to_solved_sheet.await_args_list],
            "scheduled": [c.args[:5] for c in moves.schedule.call_args_list],
        }
    finally:
        for p in patchers:
            p.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(PLACEMENTS))
async def test_a_backsolve_places_the_sheet_exactly_as_a_solve_does(name):
    case, used = PLACEMENTS[name]
    solve = await _placed(case, False)
    back = await _placed(case, True)
    assert (solve.pop("status"), back.pop("status")) == ("solved", "backsolved")
    assert back == solve and back["solved"] is True
    # Guard against agreeing on nothing: each case takes the placement it names.
    took = {"_solve_in_group_file": back["group_file"], "mark_solved_in_place": back["in_place"],
            "move_puzzle_to_solved_sheet": len(back["move"])}
    assert {k for k, n in took.items() if n} == {used}
    assert bool(back["scheduled"]) is (name == "delayed_move")
    if name == "delayed_move":
        assert back["move"] == [((), True)]
        assert back["scheduled"] == [(10, 1, "solve", "SHEET1", "111")]


@pytest.mark.asyncio
async def test_the_delayed_move_carries_a_backsolved_puzzle_across():
    kid, _extra = _kid()
    kid.status = "backsolved"
    with _World(kid) as w:
        moved = await w.svc.apply_due_solve_move(ROW, NOW)
        assert moved is kid
        assert (kid.google_page_id, kid.on_solved_sheet) == ("911", True)
        w.moves.mark_done.assert_called_once_with(77, "ARCHIVE1", "911", NOW)
        w.moves.mark_cancelled.assert_not_called()
        assert kid.status == "backsolved"


@pytest.mark.asyncio
async def test_unsolving_a_backsolved_puzzle_cancels_its_pending_move():
    patchers, moves = _patched()
    try:
        svc, cog = _service()
        kid = _solvable(solved=True, solution="ANSWER", status="backsolved")
        await svc.unsolve(None, make_hunt(), kid)
        moves.cancel_pending.assert_called_once()
        assert moves.cancel_pending.call_args.args[:2] == (1, "solve")
        cog.restore_puzzle_from_solved_sheet.assert_awaited_once()
        assert kid.status == "unsolved" and not kid.solved
    finally:
        for p in patchers:
            p.stop()
