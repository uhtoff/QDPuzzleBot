"""Every answer write can move a puzzle into or out of the solved state through
PuzzleService._finish_answer_write (solve, partial, add, change, set expected,
remove one, edit one). Patch block follows tests/test_solve_equivalence.py."""
import datetime
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.answers import AnswerCountShort
from bot.store.answer_data import AnswerData
from tests.conftest import make_hunt, make_puzzle, make_round


def _gsheet():
    cog = MagicMock()
    cog.move_puzzle_to_solved_sheet = AsyncMock()
    cog.restore_puzzle_from_solved_sheet = AsyncMock()
    cog.update_solution = AsyncMock()
    cog.compute_insert_index = AsyncMock(return_value=0)
    cog.mini_insert_index = AsyncMock(return_value=0)
    return cog


def _service(gsheet):
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    svc = Puzzles(bot).service
    svc.refresh_target = AsyncMock()
    svc.refresh_targets = AsyncMock(return_value=[])
    svc._refresh_links_to_moved = AsyncMock()
    return svc


@contextmanager
def _db(groups_by_id=None):
    groups_by_id = groups_by_id or {}

    def fake_group_get(**kwargs):
        return groups_by_id.get(list(kwargs.values())[0])

    with patch("bot.cogs.puzzles.PuzzleJsonDb") as mock_pdb, \
         patch("bot.cogs.puzzles.TagGroupJsonDb") as mock_rdb, \
         patch("bot.cogs.puzzles.HuntJsonDb") as mock_hdb, \
         patch("bot.cogs.puzzles.GuildSettingsDb") as mock_gsdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb", mock_pdb), \
         patch("bot.core.puzzle_service.TagGroupJsonDb", mock_rdb), \
         patch("bot.core.puzzle_service.HuntJsonDb", mock_hdb), \
         patch("bot.core.puzzle_service.GuildSettingsDb", mock_gsdb), \
         patch("bot.core.puzzle_service.SheetsJsonDb"):
        mock_rdb.get_by_attr.side_effect = fake_group_get
        mock_pdb.get_by_attr.return_value = None
        mock_pdb.get_all_from_hunt.return_value = []
        mock_hdb.get_by_attr.return_value = make_hunt()
        mock_gsdb.get.return_value = None
        yield mock_pdb


def _with_answers(texts, *, solved, expected, confirmed=True, **kw):
    p = make_puzzle(solved=solved, solution="/".join(texts) or None,
                    status="solved" if solved else ("partially solved" if texts else ""), **kw)
    p.answers = [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
    p.expected_answers = expected
    p.expected_answers_confirmed = confirmed
    if solved:
        p.solve_time = datetime.datetime.now(tz=datetime.timezone.utc)
        p.solved_by = "Bob"
    return p


def _assert_full_solve(gsheet, p, by):
    gsheet.move_puzzle_to_solved_sheet.assert_awaited_once()
    gsheet.restore_puzzle_from_solved_sheet.assert_not_awaited()
    assert p.solved is True
    assert p.status == "solved"
    assert p.solve_time is not None
    assert p.solved_by == by


@pytest.mark.asyncio
async def test_solve_default_count_never_raises_short():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = make_puzzle(solved=False, solution=None)
    with _db():
        assert await svc.solve(None, make_hunt(), p, "kiwi") is True
    assert p.solution == "KIWI"


@pytest.mark.asyncio
async def test_solve_short_raises_before_writing():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A"], solved=False, expected=3)
    with _db() as pdb:
        with pytest.raises(AnswerCountShort) as exc:
            await svc.solve(None, make_hunt(), p, "b")
        pdb.commit.assert_not_called()
    assert (exc.value.have, exc.value.expected) == (2, 3)
    assert [a.answer for a in p.answers] == ["A"]
    assert p.solution == "A"
    assert p.solved is False
    assert p.expected_answers == 3
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()

    with _db():
        assert await svc.solve(None, make_hunt(), p, "b", allow_short=True) is True
    assert [a.answer for a in p.answers] == ["A", "B"]
    assert p.expected_answers == 2
    assert p.solved is True
    gsheet.move_puzzle_to_solved_sheet.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_solution_on_fresh_puzzle_runs_full_solve():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = make_puzzle(solved=False, solution=None)
    with _db():
        await svc.add_solution(None, make_hunt(), p, "kiwi", by="Ann")
    _assert_full_solve(gsheet, p, "Ann")
    assert p.solution == "KIWI"


@pytest.mark.asyncio
async def test_partial_completing_declared_count_runs_full_solve():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A"], solved=False, expected=2)
    with _db():
        await svc.add_partial(None, make_hunt(), p, "b", by="Ann")
    _assert_full_solve(gsheet, p, "Ann")
    assert p.solution == "A/B"


@pytest.mark.asyncio
async def test_raise_count_reopens_keeping_answers():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A", "B"], solved=True, expected=2, id=1, tags=[5])
    group = make_round(id=5, target_puzzle_id=1)
    group.solve_time = datetime.datetime.now(tz=datetime.timezone.utc)
    group.status = "solved"
    with _db({5: group}):
        await svc.set_expected_answers(None, make_hunt(), p, 3, confirmed=True)
    gsheet.restore_puzzle_from_solved_sheet.assert_awaited_once()
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()
    # The restore blanks the header; the kept answers are written back after it.
    gsheet.update_solution.assert_awaited_once_with(p)
    names = [c[0] for c in gsheet.mock_calls]
    assert names.index("update_solution") > names.index("restore_puzzle_from_solved_sheet")
    assert group.solve_time is None
    assert p.solved is False
    assert p.solved_by is None
    assert p.solve_time is None
    assert [a.answer for a in p.answers] == ["A", "B"]
    assert p.status == "partially solved"
    assert p.expected_answers == 3


@pytest.mark.asyncio
async def test_lower_count_solves():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A", "B"], solved=False, expected=3)
    with _db():
        await svc.set_expected_answers(None, make_hunt(), p, 2, confirmed=True, by="Ann")
    _assert_full_solve(gsheet, p, "Ann")
    assert p.expected_answers == 2


@pytest.mark.asyncio
async def test_remove_answer_on_solved_reopens():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A", "B"], solved=True, expected=2)
    with _db():
        await svc.remove_answer(None, make_hunt(), p, 1)
    gsheet.restore_puzzle_from_solved_sheet.assert_awaited_once()
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()
    assert p.solved is False
    assert p.solved_by is None
    assert p.solve_time is None
    assert [a.answer for a in p.answers] == ["B"]
    assert p.solution == "B"
    assert p.expected_answers == 2


@pytest.mark.asyncio
async def test_remove_answer_on_unsolved_refreshes_without_transition():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["A", "B"], solved=False, expected=3)
    with _db() as pdb:
        await svc.remove_answer(None, make_hunt(), p, 2)
        pdb.commit.assert_called()
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()
    gsheet.restore_puzzle_from_solved_sheet.assert_not_awaited()
    # Partials show in the sheet header (user, 2026-11-26): the value is
    # written, the formatting stays unsolved (update_solution is value-only).
    gsheet.update_solution.assert_awaited_once_with(p)
    svc.refresh_targets.assert_awaited_once()
    assert [a.answer for a in p.answers] == ["A"]
    assert p.expected_answers == 3
    assert p.solved is False


@pytest.mark.asyncio
async def test_add_records_created_by_on_every_path():
    hunt = make_hunt()
    with _db():
        svc = _service(_gsheet())
        p1 = make_puzzle(solved=False, solution=None)
        await svc.add_partial(None, hunt, p1, "fig", by="Ann")
        assert [(a.answer, a.created_by) for a in p1.answers] == [("FIG", "Ann")]

        svc = _service(_gsheet())
        p2 = make_puzzle(solved=False, solution=None)
        await svc.add_solution(None, hunt, p2, "kiwi", by="Ann")
        assert [(a.answer, a.created_by) for a in p2.answers] == [("KIWI", "Ann")]

        svc = _service(_gsheet())
        p3 = make_puzzle(solved=False, solution=None)
        await svc.set_expected_answers(None, hunt, p3, 3, confirmed=True, by="Ann")
        await svc.add_solution(None, hunt, p3, "lime", by="Ann")
        assert [(a.answer, a.created_by) for a in p3.answers] == [("LIME", "Ann")]
        assert p3.solved is False


@pytest.mark.asyncio
async def test_partial_staying_unsolved_writes_answers_to_sheet():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = make_puzzle(solved=False, solution=None)
    with _db() as pdb:
        await svc.add_partial(None, make_hunt(), p, "fig")
        pdb.commit.assert_called()
    assert p.solved is False
    assert p.solution == "FIG"
    gsheet.update_solution.assert_awaited_once_with(p)
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()
    svc.refresh_targets.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("texts,solved,expected,new_count", [
    (["A", "B"], True, 2, 1),      # lowering on a solved puzzle stays solved
    (["A"], False, 3, 4),          # raising on an unsolved puzzle stays unsolved
])
async def test_count_change_without_transition_skips_sheet_work(texts, solved, expected, new_count):
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(texts, solved=solved, expected=expected)
    with _db() as pdb:
        await svc.set_expected_answers(None, make_hunt(), p, new_count, confirmed=True)
        pdb.commit.assert_called()
    assert p.solved is solved
    assert p.expected_answers == new_count
    svc.refresh_targets.assert_not_awaited()
    gsheet.update_solution.assert_not_awaited()
    gsheet.move_puzzle_to_solved_sheet.assert_not_awaited()
    gsheet.restore_puzzle_from_solved_sheet.assert_not_awaited()


@pytest.mark.asyncio
async def test_tab_hunt_restore_failure_still_commits_and_reports():
    """A failed sheet restore in a tab hunt (e.g. a Sheets 429) must not skip
    the commit: the reopen is applied and the failure comes back as a
    SheetRefreshError naming the puzzle, as the files branch does."""
    from bot.core.errors import SheetRefreshError

    gsheet = _gsheet()
    gsheet.restore_puzzle_from_solved_sheet = AsyncMock(side_effect=RuntimeError("429"))
    svc = _service(gsheet)
    p = _with_answers(["A", "B"], solved=True, expected=2, id=7)
    hunt = make_hunt()
    assert getattr(hunt, "sheet_mode", "tabs") == "tabs"
    with _db() as pdb:
        with pytest.raises(SheetRefreshError) as exc:
            await svc.remove_answer(None, hunt, p, 1)
        pdb.commit.assert_called_with(p)
    assert exc.value.failed_puzzle_ids == [7]
    assert p.solved is False


@pytest.mark.asyncio
async def test_a_mini_takes_an_expected_answer_count():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = make_puzzle(solved=False, solution=None, mini_of=5)
    with _db() as pdb:
        await svc.set_expected_answers(None, make_hunt(), p, 3, confirmed=True)
        pdb.commit.assert_called()
    assert p.expected_answers == 3


@pytest.mark.asyncio
async def test_solve_mini_by_number_adds_the_second_answer_and_solves():
    gsheet = _gsheet()
    svc = _service(gsheet)
    mini = _with_answers(["ALPHA"], solved=False, expected=2, id=11, mini_of=3)
    with _db() as pdb:
        pdb.get_minis.return_value = [mini]
        await svc.solve_mini_by_number(None, make_hunt(), 3, 1, "beta", solved_by="Ann")
    assert [a.answer for a in mini.answers] == ["ALPHA", "BETA"]
    assert mini.solved is True


@pytest.mark.asyncio
async def test_solve_mini_by_number_refuses_a_complete_mini_as_solve_does():
    gsheet = _gsheet()
    svc = _service(gsheet)
    mini = _with_answers(["ALPHA"], solved=True, expected=1, id=11, mini_of=3)
    with _db() as pdb:
        pdb.get_minis.return_value = [mini]
        with pytest.raises(ValueError, match="^This puzzle appears to already be solved$"):
            await svc.solve_mini_by_number(None, make_hunt(), 3, 1, "BETA")
        pdb.commit.assert_not_called()
    assert [a.answer for a in mini.answers] == ["ALPHA"]


@pytest.mark.asyncio
async def test_reopen_with_no_answers_left_skips_the_header_write():
    gsheet = _gsheet()
    svc = _service(gsheet)
    p = _with_answers(["KIWI"], solved=True, expected=1)
    with _db():
        await svc.remove_answer(None, make_hunt(), p, p.answers[0].id)
    assert p.solved is False
    gsheet.restore_puzzle_from_solved_sheet.assert_awaited_once()
    # The restore already put the empty/"Unsolved" header back.
    gsheet.update_solution.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("write", ["change_solution", "edit_answer"])
async def test_changing_a_solved_minis_answer_refreshes_its_minimetas_rollup(write):
    """No solved/unsolved transition, so only this branch can carry the new
    answer onto the minimeta's own roll-up table (no tag-group refresh reaches it)."""
    gsheet = _gsheet()
    svc = _service(gsheet)
    svc.refresh_parent_rollup = AsyncMock()
    minimeta = make_puzzle(id=50, name="The Minimeta")
    mini = _with_answers(["OLD"], solved=True, expected=1, id=71, mini_of=50)
    hunt = make_hunt()
    with _db() as pdb:
        pdb.get_by_attr.side_effect = lambda **kw: minimeta if kw == {"id": 50} else None
        if write == "change_solution":
            await svc.change_solution(None, hunt, mini, "NEW")
        else:
            await svc.edit_answer(None, hunt, mini, 1, "NEW")
    assert [a.answer for a in mini.answers] == ["NEW"]
    assert mini.solved is True
    svc.refresh_parent_rollup.assert_awaited_once_with(hunt, minimeta)


@pytest.mark.asyncio
async def test_a_failed_minimeta_refresh_does_not_fail_the_answer_change():
    gsheet = _gsheet()
    svc = _service(gsheet)
    svc.refresh_parent_rollup = AsyncMock(side_effect=RuntimeError("sheets down"))
    minimeta = make_puzzle(id=50, name="The Minimeta")
    mini = _with_answers(["OLD"], solved=True, expected=1, id=71, mini_of=50)
    with _db() as pdb:
        pdb.get_by_attr.side_effect = lambda **kw: minimeta if kw == {"id": 50} else None
        await svc.change_solution(None, make_hunt(), mini, "NEW")
        pdb.commit.assert_called_with(mini)
    gsheet.update_solution.assert_awaited_once_with(mini)


@pytest.mark.asyncio
async def test_changing_an_ordinary_puzzles_answer_touches_no_minimeta():
    gsheet = _gsheet()
    svc = _service(gsheet)
    svc.refresh_parent_rollup = AsyncMock()
    p = _with_answers(["OLD"], solved=True, expected=1)
    with _db():
        await svc.change_solution(None, make_hunt(), p, "NEW")
    svc.refresh_parent_rollup.assert_not_awaited()
