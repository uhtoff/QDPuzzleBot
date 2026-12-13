"""A1: an answer longer than the answer column (VARCHAR(250)) is refused before
any mutation. Before the guard the puzzle row was committed solved and the
answer INSERT then failed, leaving a solved puzzle with no answer row.

The limit lives in one constant (bot.core.answers.MAX_ANSWER_LENGTH); the seam
raises AnswerTooLong (a ValueError); the bang side replies and the web side
answers 400."""
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import answers
from bot.core.answers import MAX_ANSWER_LENGTH, AnswerTooLong
from bot.store.answer_data import AnswerData
from tests.conftest import (
    make_cog, make_ctx, make_hunt, make_puzzle, make_web_app, start_patches, stop_patches,
)

TOO_LONG = "A" * (MAX_ANSWER_LENGTH + 1)
JUST_FITS = "B" * MAX_ANSWER_LENGTH


def test_limit_matches_the_answer_column():
    # migrations/064_puzzle_answers.sql: answer VARCHAR(250).
    assert MAX_ANSWER_LENGTH == 250
    assert issubclass(AnswerTooLong, ValueError)


def _one_answer_puzzle():
    p = make_puzzle(solved=False, solution="FIG", status="partially solved")
    p.answers = [AnswerData(id=7, answer="FIG", position=1)]
    p.expected_answers = 2
    p.expected_answers_confirmed = False
    return p


def _fresh():
    return make_puzzle(solved=False, solution=None)


SEAM_WRITERS = [
    ("solve", _fresh, lambda p, t: answers.record_solve(p, t)),
    ("partial", _fresh, lambda p, t: answers.record_partial(p, t)),
    ("add", _fresh, lambda p, t: answers.record_add(p, t)),
    ("change", _one_answer_puzzle, lambda p, t: answers.record_change(p, t)),
    ("edit", _one_answer_puzzle, lambda p, t: answers.record_edit(p, 7, t)),
    # A puzzle whose rows were never loaded: ensure_loaded would build them
    # (a mutation) -- the length check must come first.
    ("solve-unloaded", lambda: make_puzzle(solved=False, solution="FIG"),
     lambda p, t: answers.record_solve(p, t)),
    ("shortfall", _fresh, lambda p, t: answers.solve_shortfall(p, t)),
]


@pytest.mark.parametrize("name,make,write", SEAM_WRITERS, ids=[w[0] for w in SEAM_WRITERS])
def test_seam_refuses_an_over_long_answer_and_mutates_nothing(name, make, write):
    p = make()
    before = copy.deepcopy(p.__dict__)
    with pytest.raises(AnswerTooLong):
        write(p, TOO_LONG)
    assert p.__dict__ == before


@pytest.mark.parametrize("name,make,write", SEAM_WRITERS[:5], ids=[w[0] for w in SEAM_WRITERS[:5]])
def test_seam_accepts_an_answer_at_the_limit(name, make, write):
    write(make(), JUST_FITS)


def test_the_limit_counts_the_stored_text_not_surrounding_spaces():
    p = _fresh()
    answers.record_solve(p, "  " + JUST_FITS.lower() + "  ")
    assert p.answers is not None and p.answers[0].answer == JUST_FITS


# --- the service: nothing committed, nothing mutated ---------------------------

def _service():
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None
    return Puzzles(bot).service


@pytest.fixture
def patched():
    stack, mocks = [], {}
    for name in ("PuzzleJsonDb", "TagGroupJsonDb", "HuntJsonDb", "GuildSettingsDb",
                 "PuzzleAnswersDb"):
        try:
            p = patch(f"bot.core.puzzle_service.{name}")
            mocks[name] = p.start()
        except AttributeError:
            continue
        stack.append(p)
    mocks["TagGroupJsonDb"].get_by_attr.return_value = None
    mocks["HuntJsonDb"].get_by_attr.return_value = make_hunt()
    mocks["GuildSettingsDb"].get.return_value = None
    yield mocks
    for p in stack:
        p.stop()


SERVICE_WRITERS = [
    ("solve", _fresh, lambda s, p, t: s.solve(None, make_hunt(), p, t)),
    ("partial", _fresh, lambda s, p, t: s.add_partial(None, make_hunt(), p, t)),
    ("add", _fresh, lambda s, p, t: s.add_solution(None, make_hunt(), p, t)),
    ("change", _one_answer_puzzle, lambda s, p, t: s.change_solution(None, make_hunt(), p, t)),
    ("edit", _one_answer_puzzle, lambda s, p, t: s.edit_answer(None, make_hunt(), p, 7, t)),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,make,write", SERVICE_WRITERS, ids=[w[0] for w in SERVICE_WRITERS])
async def test_service_refuses_before_any_write(patched, name, make, write):
    p = make()
    before = copy.deepcopy(p.__dict__)
    with pytest.raises(AnswerTooLong):
        await write(_service(), p, TOO_LONG)
    patched["PuzzleJsonDb"].commit.assert_not_called()
    assert p.__dict__ == before


# --- the bang edge: a reply, no presentation ------------------------------------

def _wire(cog):
    cog.get_guild = lambda ctx: MagicMock()
    cog.info = AsyncMock()
    cog.move_to_solved = AsyncMock()
    cog._present_answer_write = AsyncMock()
    cog._warn_stale_sheets = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    too_long = AnswerTooLong(MAX_ANSWER_LENGTH + 1)
    for name in ("solve", "add_partial", "change_solution", "add_solution"):
        setattr(cog.service, name, AsyncMock(side_effect=too_long))
    # !solve_mini finds the mini by number, then writes it through service.solve.
    cog.service.mini_by_number = MagicMock(return_value=_fresh())
    return cog


def _sent(ctx):
    return [str(c.args[0]) for c in ctx.send.call_args_list if c.args]


BANG = [
    ("solve", _fresh, lambda cog, ctx: cog.solve.callback(cog, ctx, solution=TOO_LONG)),
    ("partial", _fresh, lambda cog, ctx: cog.partial.callback(cog, ctx, answer=TOO_LONG)),
    ("change_solution", _one_answer_puzzle,
     lambda cog, ctx: cog.change_solution.callback(cog, ctx, answer=TOO_LONG)),
    ("add_answer", _one_answer_puzzle,
     lambda cog, ctx: cog.add_answer.callback(cog, ctx, answer=TOO_LONG)),
    ("solve_mini", _fresh, lambda cog, ctx: cog.solve_mini.callback(cog, ctx, 1, TOO_LONG)),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,make,run", BANG, ids=[b[0] for b in BANG])
async def test_bang_replies_with_the_limit(name, make, run):
    cog = _wire(make_cog(puzzle=make()))
    ctx = make_ctx()
    # !solve_mini re-reads the mini under its own lock, from the cog's PuzzleJsonDb.
    with patch("bot.cogs.puzzles.PuzzleJsonDb",
               MagicMock(**{"get_by_attr.return_value": _fresh()})):
        await run(cog, ctx)
    sent = _sent(ctx)
    assert any(f"{MAX_ANSWER_LENGTH} characters" in s and s.startswith(":x:") for s in sent), sent
    cog._present_answer_write.assert_not_awaited()   # the solve presentation too (S3)
    cog.info.assert_not_awaited()


# --- the web edge: 400 answer_too_long -----------------------------------------

def _web_ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


@pytest.fixture
def web():
    cog = MagicMock()
    too_long = AnswerTooLong(MAX_ANSWER_LENGTH + 1)
    for name in ("solve", "add_partial", "change_solution", "add_solution", "edit_answer"):
        setattr(cog.service, name, AsyncMock(side_effect=too_long))
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.service.notifier.answer_written = AsyncMock()
    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    pdb = MagicMock()
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_web_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, pdb=pdb, audit=audit)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,make", [
    ("full", _fresh), ("partial", _fresh), ("change", _one_answer_puzzle), ("add", _fresh),
])
async def test_web_solve_route_answers_400(web, mode, make):
    web.pdb.get_by_attr.return_value = make()
    resp = await web.client.post("/api/puzzles/9/solve",
                                 json={"solution": TOO_LONG, "mode": mode})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "answer_too_long", "max": MAX_ANSWER_LENGTH}
    web.cog.service.notifier.answer_written.assert_not_awaited()
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_web_answer_edit_answers_400(web):
    web.pdb.get_by_attr.return_value = _one_answer_puzzle()
    resp = await web.client.patch("/api/puzzles/9/answers/7", json={"answer": TOO_LONG})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "answer_too_long"
    web.cog.service.notifier.answer_written.assert_not_awaited()
