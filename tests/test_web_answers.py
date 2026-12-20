"""Web API for multiple answers: the 409 for a cut-short solve, the expected-count
route, per-answer edit/remove, and the answers carried in the hunt payload."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.answers import AnswerCountShort
from bot.store.answer_data import AnswerData
from bot.web import data
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches
from tests.test_hunt_puzzles_payload import HUNT, _Dispatcher, _row


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


@pytest.fixture
def web():
    cog = MagicMock()
    for name in ("solve", "add_partial", "change_solution", "add_solution",
                 "set_expected_answers", "edit_answer", "remove_answer",
                 "refresh_matching_tab_safe"):
        setattr(cog.service, name, AsyncMock())
    cog.service.notifier.answer_written = AsyncMock()

    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    pdb = MagicMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(app=app, client=app.test_client(), cog=cog, pdb=pdb)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_solve_short_returns_409_and_writes_nothing(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9)
    web.cog.service.solve.side_effect = AnswerCountShort(1, 3)

    resp = await web.client.post("/api/puzzles/9/solve", json={"solution": "A", "mode": "full"})

    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "answers_short", "have": 1, "expected": 3}
    web.cog.service.solve.assert_awaited_once()
    assert web.cog.service.solve.await_args.kwargs["allow_short"] is False
    web.cog.service.notifier.answer_written.assert_not_awaited()


@pytest.mark.asyncio
async def test_solve_allow_short_solves(web):
    puzzle = make_puzzle(id=9)
    web.pdb.get_by_attr.return_value = puzzle

    async def _solve(guild, hunt, p, solution, **kw):
        p.solved = True
        p.solution = solution
    web.cog.service.solve.side_effect = _solve

    resp = await web.client.post(
        "/api/puzzles/9/solve", json={"solution": "A", "mode": "full", "allow_short": True})

    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["solved"] is True and body["solution"] == "A"
    assert web.cog.service.solve.await_args.kwargs["allow_short"] is True
    web.cog.service.notifier.answer_written.assert_awaited_once()
    kw = web.cog.service.notifier.answer_written.await_args.kwargs
    assert kw["was_solved"] is False and kw["mode"] == "full"


@pytest.mark.asyncio
async def test_expected_route_validates_count(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9)
    for bad in (0, 51, -1, "x", None, True):
        resp = await web.client.post("/api/puzzles/9/answers/expected", json={"count": bad})
        assert resp.status_code == 400, bad
        assert (await resp.get_json())["error"] == "bad_count"
    web.cog.service.set_expected_answers.assert_not_awaited()

    for count, guess in ((1, False), (50, True), (3, False)):
        web.cog.service.set_expected_answers.reset_mock()
        resp = await web.client.post(
            "/api/puzzles/9/answers/expected", json={"count": count, "guess": guess})
        assert resp.status_code == 200
        args = web.cog.service.set_expected_answers.await_args
        assert args.args[3] == count
        assert args.kwargs["confirmed"] is (not guess)
    resp = await web.client.post("/api/puzzles/9/answers/expected", json={"count": 2})
    assert web.cog.service.set_expected_answers.await_args.kwargs["confirmed"] is True
    body = await resp.get_json()
    assert "solved" in body and body["ok"] is True


@pytest.mark.asyncio
async def test_patch_and_delete_answer_routes(web):
    puzzle = make_puzzle(id=9, solved=True, solution="A / B")
    web.pdb.get_by_attr.return_value = puzzle

    # PATCH ok
    resp = await web.client.patch("/api/puzzles/9/answers/5", json={"answer": " fixed "})
    assert resp.status_code == 200
    args = web.cog.service.edit_answer.await_args
    assert args.args[3] == 5 and args.args[4] == "fixed"
    web.cog.service.notifier.answer_written.assert_awaited_once()

    # PATCH bad answer / unknown id
    web.cog.service.edit_answer.side_effect = ValueError("nope")
    resp = await web.client.patch("/api/puzzles/9/answers/5", json={"answer": "X"})
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "bad_answer"
    resp = await web.client.patch("/api/puzzles/9/answers/5", json={"answer": "  "})
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "bad_answer"
    web.cog.service.edit_answer.side_effect = LookupError("5")
    resp = await web.client.patch("/api/puzzles/9/answers/5", json={"answer": "X"})
    assert resp.status_code == 404 and (await resp.get_json())["error"] == "answer_not_found"

    # DELETE: reopening is reported through "solved"
    async def _remove(guild, hunt, p, answer_id):
        p.solved = False
    web.cog.service.remove_answer.side_effect = _remove
    web.cog.service.notifier.answer_written.reset_mock()
    resp = await web.client.delete("/api/puzzles/9/answers/5")
    assert resp.status_code == 200
    assert (await resp.get_json())["solved"] is False
    kw = web.cog.service.notifier.answer_written.await_args.kwargs
    assert kw["was_solved"] is True and kw["mode"] == "removed"

    web.cog.service.remove_answer.side_effect = LookupError("5")
    resp = await web.client.delete("/api/puzzles/9/answers/5")
    assert resp.status_code == 404 and (await resp.get_json())["error"] == "answer_not_found"

    web.pdb.get_by_attr.return_value = None
    resp = await web.client.delete("/api/puzzles/9/answers/5")
    assert resp.status_code == 404 and (await resp.get_json())["error"] == "puzzle_not_found"


def _solved_two():
    puzzle = make_puzzle(id=9, solved=True, solution="A/B", status="solved")
    puzzle.answers = [AnswerData(id=5, answer="A", position=1),
                      AnswerData(id=6, answer="B", position=2)]
    puzzle.expected_answers = 2
    return puzzle


@pytest.mark.asyncio
async def test_delete_that_would_reopen_returns_409_and_writes_nothing(web):
    web.pdb.get_by_attr.return_value = _solved_two()

    resp = await web.client.delete("/api/puzzles/9/answers/6")

    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "would_reopen", "answer": "B",
                                     "have": 1, "expected": 2}
    web.cog.service.remove_answer.assert_not_awaited()
    web.cog.service.notifier.answer_written.assert_not_awaited()


@pytest.mark.parametrize("how", ["json", "query"])
@pytest.mark.asyncio
async def test_delete_that_would_reopen_proceeds_when_confirmed(web, how):
    web.pdb.get_by_attr.return_value = _solved_two()

    if how == "json":
        resp = await web.client.delete("/api/puzzles/9/answers/6", json={"confirm_reopen": True})
    else:
        resp = await web.client.delete("/api/puzzles/9/answers/6?confirm_reopen=1")

    assert resp.status_code == 200
    web.cog.service.remove_answer.assert_awaited_once()
    assert web.cog.service.remove_answer.await_args.args[3] == 6


@pytest.mark.asyncio
async def test_delete_that_keeps_it_solved_needs_no_confirm(web):
    puzzle = _solved_two()
    puzzle.expected_answers = 1
    web.pdb.get_by_attr.return_value = puzzle

    resp = await web.client.delete("/api/puzzles/9/answers/6")

    assert resp.status_code == 200
    web.cog.service.remove_answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_on_unsolved_no_longer_partial(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9)

    resp = await web.client.post("/api/puzzles/9/solve", json={"solution": "GREY", "mode": "add"})

    assert resp.status_code == 200
    web.cog.service.add_solution.assert_awaited_once()
    assert web.cog.service.add_solution.await_args.kwargs["by"] == "t"
    web.cog.service.add_partial.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_on_solved_still_refused(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9, solved=True, solution="A")
    resp = await web.client.post("/api/puzzles/9/solve", json={"solution": "B", "mode": "partial"})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "already_solved"
    web.cog.service.add_partial.assert_not_awaited()


@pytest.mark.asyncio
async def test_hunt_puzzles_payload_carries_answers():
    out, fake = await _runner(
        main=[_row(id=1, expected_answers=2, expected_answers_confirmed=1),
              _row(id=2, name="Beta")],
        minis=[{"id": 7, "name": "Mini", "solved": 0, "solution": None, "channel_id": 5,
                "mini_of": 2, "expected_answers": 1, "expected_answers_confirmed": 1}],
        # as the query's ORDER BY hands them over: position 1 (id 12) before 2 (id 11)
        answers=[{"id": 12, "puzzle_id": 1, "answer": "FIRST", "position": 1},
                 {"id": 11, "puzzle_id": 1, "answer": "SECOND", "position": 2}],
    )
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["answers"] == [
        {"id": 12, "answer": "FIRST", "position": 1, "feeds_nothing": False, "placements": []},
        {"id": 11, "answer": "SECOND", "position": 2, "feeds_nothing": False, "placements": []},
    ]
    assert by_id[1]["expected_answers"] == 2
    assert by_id[1]["expected_answers_confirmed"] is True
    assert by_id[2]["answers"] == []
    assert by_id[2]["expected_answers"] == 1
    mini = by_id[2]["mini_puzzles"][0]
    assert mini["answers"] == [] and mini["expected_answers"] == 1
    sql = next(q for q in fake.queries if "puzzle_answers" in q)
    assert "ORDER BY a.puzzle_id, a.position, a.id" in sql


async def _runner(**kw):
    fake = _Dispatcher(**kw)
    with patch.object(data, "fetch_all", fake):
        return await data.get_hunt_puzzles(HUNT, "123"), fake


# --- answer_written: presentation follows where the write left the puzzle
# (was web_present_answer_write, S3: the dashboard's twin is gone).

def _present_notifier():
    from bot.core.notifier import DiscordNotifier
    cog = MagicMock()
    cog._apply_solved_move = AsyncMock()
    cog._apply_unsolved_move = AsyncMock()
    bot = MagicMock()
    bot.get_cog.return_value = cog
    n = DiscordNotifier(bot)
    n._emoji = lambda guild: ":x:"
    n.refresh_info = AsyncMock()
    return n, cog


@pytest.mark.asyncio
async def test_present_dispatches_on_solved_transition():
    n, cog = _present_notifier()
    channel = MagicMock(category=MagicMock())
    channel.send = AsyncMock()
    guild = MagicMock(id=99)
    guild.get_channel_or_thread.return_value = channel
    p = make_puzzle(id=9, solved=True, solution="A / B")
    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="add",
                           origin="dashboard")
    assert channel.send.call_args.kwargs["embed"].title == "PUZZLE SOLVED!"
    assert cog._apply_unsolved_move.await_count == 0

    channel.send.reset_mock()
    p = make_puzzle(id=9, solved=False, solution="A")
    p.expected_answers, p.expected_answers_confirmed = 2, True
    p.answers = [AnswerData(id=1, answer="A", position=1)]
    await n.answer_written(guild, MagicMock(), p, was_solved=True, mode="removed",
                           origin="dashboard")
    assert channel.send.call_args.kwargs["embed"].title == "PUZZLE REOPENED"
    cog._apply_unsolved_move.assert_awaited_once()
    n.refresh_info.assert_awaited()

    # still open before and after: the mode's own embed, no channel move
    cog._apply_unsolved_move.reset_mock()
    channel.send.reset_mock()
    await n.answer_written(guild, MagicMock(), p, was_solved=False, mode="answers",
                           origin="dashboard")
    assert channel.send.call_args.kwargs["embed"].title == "ANSWER COUNT UPDATED"
    cog._apply_unsolved_move.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_refuses_empty_solution(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9, solved=False, solution="A")
    resp = await web.client.post("/api/puzzles/9/solve", json={"solution": "  ", "mode": "partial"})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "empty_solution"
    web.cog.service.add_partial.assert_not_awaited()
    web.cog.service.notifier.answer_written.assert_not_awaited()


@pytest.mark.asyncio
async def test_expected_route_accepts_a_mini(web):
    web.pdb.get_by_attr.return_value = make_puzzle(id=9, mini_of=5)
    resp = await web.client.post("/api/puzzles/9/answers/expected", json={"count": 3})
    assert resp.status_code == 200
    args = web.cog.service.set_expected_answers.await_args
    assert args.args[2].id == 9 and args.args[3] == 3


# --- given answers (migration 081): the payload keeps them apart from `answers`.

@pytest.mark.asyncio
async def test_payload_answers_leave_given_rows_out():
    out, fake = await _runner(
        main=[_row(id=1), _row(id=2, name="Beta")],
        minis=[{"id": 7, "name": "Mini", "solved": 0, "solution": None, "channel_id": 5,
                "mini_of": 2, "expected_answers": 1, "expected_answers_confirmed": 1}],
        # the own-answers query is filtered in SQL, so the fake hands over own rows only
        answers=[{"id": 11, "puzzle_id": 1, "answer": "PLUM", "position": 1}],
        given=[{"id": 21, "puzzle_id": 1, "answer": "ARIEL", "position": 1},
               {"id": 22, "puzzle_id": 1, "answer": "BAKER", "position": 2}],
    )
    by_id = {p["id"]: p for p in out}
    puzzle = by_id[1]
    assert [a["answer"] for a in puzzle["answers"]] == ["PLUM"]
    assert [a["answer"] for a in puzzle["given_answers"]] == ["ARIEL", "BAKER"]
    assert set(puzzle["given_answers"][0]) == {
        "id", "answer", "position", "feeds_nothing", "placed_on"}
    assert "given_answers" not in by_id[2]["mini_puzzles"][0]
    own_sql = next(q for q in fake.queries
                   if "FROM puzzle_answers" in q and "`given` = 1" not in q
                   and "answer_placements" not in q)
    placements_sql = next(q for q in fake.queries if "FROM answer_placements" in q)
    assert "a.`given` = 0" in own_sql
    assert "a.`given` = 0" in placements_sql


@pytest.mark.asyncio
async def test_payload_given_answers_is_empty_without_any():
    out, _ = await _runner(main=[_row(id=1), _row(id=2, name="Beta")])
    assert [p["given_answers"] for p in out] == [[], []]
