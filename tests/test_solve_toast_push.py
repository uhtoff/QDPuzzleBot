"""The solve's line reaches every open dashboard on the board push the solve
already sends (no second event, no request per tab), and the solver's own
dashboard gets it in the solve route's answer."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import CompositeNotifier, NullNotifier
from bot.core.solve_lines import BACKSOLVE_LINES, SOLVE_LINES
from bot.store.answer_data import AnswerData
from tests.conftest import make_hunt, make_puzzle, make_web_app, start_patches, stop_patches


def _svc():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None   # no sheets
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), feeder_answer_changed=AsyncMock())
    return svc


@pytest.fixture(autouse=True)
def _last_line():
    with patch("bot.core.solve_lines.random.choice", lambda lines: lines[-1]):
        yield


def _fresh(**kw):
    p = make_puzzle(id=7, name="Otter", tags=[], solved=False, solution=None, **kw)
    p.answers = []
    return p


# ------------------------------------------------------------------ the service's push
@pytest.mark.asyncio
@pytest.mark.parametrize("backsolved, pool", [(False, SOLVE_LINES), (True, BACKSOLVE_LINES)])
async def test_a_solve_pushes_once_with_its_line(backsolved, pool):
    svc, hunt, puzzle = _svc(), make_hunt(), _fresh()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.solve(None, hunt, puzzle, "MINE", solved_by="Ann", backsolved=backsolved,
                        solver_id=42)
    svc.notifier.board_changed.assert_awaited_once_with(hunt, solved={
        "puzzle_id": 7, "name": "Otter", "line": pool[-1], "backsolved": backsolved,
        "by": "Ann", "solver_id": 42})
    # The same line the channel's embed will show.
    assert puzzle.solve_line == pool[-1]


@pytest.mark.asyncio
async def test_a_partial_that_meets_the_count_pushes_the_line_too():
    svc, hunt = _svc(), make_hunt()
    puzzle = make_puzzle(id=7, name="Otter", tags=[], solved=False, solution="RED",
                         status="partially solved")
    puzzle.answers = [AnswerData(id=1, answer="RED", position=1)]
    puzzle.expected_answers, puzzle.expected_answers_confirmed = 2, True
    svc._enter_solved = AsyncMock(return_value=([], []))
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.add_partial(None, hunt, puzzle, "BLUE", by="Ann")
    svc.notifier.board_changed.assert_awaited_once_with(hunt, solved={
        "puzzle_id": 7, "name": "Otter", "line": SOLVE_LINES[-1], "backsolved": False,
        "by": "Ann", "solver_id": None})


@pytest.mark.asyncio
async def test_a_partial_that_leaves_it_open_pushes_no_line():
    svc, hunt, puzzle = _svc(), make_hunt(), _fresh()
    puzzle.expected_answers, puzzle.expected_answers_confirmed = 3, True
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.add_partial(None, hunt, puzzle, "BLUE", by="Ann")
    svc.notifier.board_changed.assert_awaited_once_with(hunt)


@pytest.mark.asyncio
async def test_the_note_does_not_leak_into_the_next_push():
    svc, hunt = _svc(), make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.solve(None, hunt, _fresh(), "MINE", solved_by="Ann")
        svc.notifier.board_changed.reset_mock()
        solved = make_puzzle(id=8, tags=[], solved=True, solution="X", status="solved")
        await svc.unsolve(None, hunt, solved)
    svc.notifier.board_changed.assert_awaited_once_with(hunt)


@pytest.mark.asyncio
async def test_a_refused_solve_pushes_nothing():
    svc, hunt, puzzle = _svc(), make_hunt(), _fresh()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        assert await svc.solve(None, hunt, puzzle, "", solved_by="Ann") is False
    assert [c.kwargs for c in svc.notifier.board_changed.await_args_list] == [{}]


# ------------------------------------------------------------------ the notifiers
@pytest.mark.asyncio
async def test_composite_passes_the_note_on_and_keeps_a_plain_push_plain():
    child = MagicMock(board_changed=AsyncMock())
    composite = CompositeNotifier([NullNotifier(), child])
    hunt, note = make_hunt(), {"puzzle_id": 7, "line": "x"}
    await composite.board_changed(hunt, solved=note)
    child.board_changed.assert_awaited_once_with(hunt, solved=note)
    child.board_changed.reset_mock()
    await composite.board_changed(hunt)
    child.board_changed.assert_awaited_once_with(hunt)


async def _published(solved=None):
    from bot.web import notifier as web_notifier
    hunt = SimpleNamespace(uid="U1", guild_id=3)
    with patch.object(web_notifier.data, "get_guilds_map",
                      AsyncMock(return_value={3: {"guild_snowflake": "123"}})), \
         patch.object(web_notifier.events, "publish") as publish:
        if solved is None:
            await web_notifier.WebNotifier().board_changed(hunt)
        else:
            await web_notifier.WebNotifier().board_changed(hunt, solved=solved)
    return [c.args[0] for c in publish.call_args_list]


@pytest.mark.asyncio
async def test_the_line_rides_the_one_board_event():
    note = {"puzzle_id": 7, "name": "Otter", "line": "Top marks.", "backsolved": False,
            "by": "Ann", "solver_id": 42}
    assert await _published(note) == [
        {"type": "board", "uid": "U1", "guild_id": 123, "solved": note}]


@pytest.mark.asyncio
async def test_a_plain_board_event_is_unchanged():
    assert await _published() == [{"type": "board", "uid": "U1", "guild_id": 123}]


# ------------------------------------------------------------------ the solver's own answer
@pytest.fixture
def web():
    cog = MagicMock()
    for name in ("solve", "add_partial"):
        setattr(cog.service, name, AsyncMock())
    cog.service.notifier.answer_written = AsyncMock()
    app = make_web_app("actions", cog=cog)
    pdb = MagicMock()
    puzzle = make_puzzle(id=9, solved=False, solution=None)
    pdb.get_by_attr.return_value = puzzle
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 42, "username": "ann"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb",
              MagicMock(**{"get_by_attr.return_value": SimpleNamespace(id=10, uid="U1")})),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, puzzle=puzzle)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_the_solve_route_answers_with_the_line_the_solve_chose(web):
    async def _solve(guild, hunt, p, solution, **kw):
        p.solved, p.solution, p.status = True, solution, "backsolved"
        p.solve_line = "The line the solve chose."
    web.cog.service.solve.side_effect = _solve
    resp = await web.client.post("/api/puzzles/9/solve",
                                 json={"solution": "MINE", "mode": "full", "backsolved": True})
    assert (await resp.get_json())["line"] == "The line the solve chose."


@pytest.mark.asyncio
async def test_no_line_when_the_write_did_not_solve_it(web):
    resp = await web.client.post("/api/puzzles/9/solve",
                                 json={"solution": "MINE", "mode": "partial"})
    assert "line" not in await resp.get_json()
