"""PuzzleService given-answer seams: write through the store, reload, push the board."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.given import GivenOnMini
from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
from tests.conftest import make_hunt, make_puzzle


def _rows(*pairs):
    return [AnswerData(id=i, answer=t, position=n) for n, (i, t) in enumerate(pairs)]


@pytest.fixture
def db():
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as m:
        m.get_given_answers.return_value = []
        m.update_given_answer.return_value = True
        m.delete_given_answer.return_value = True
        yield m


@pytest.fixture
def notifier():
    n = MagicMock()
    n.board_changed = AsyncMock()
    return n


@pytest.fixture
def service(db, notifier):
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot, notifier=notifier)


async def test_add_writes_through_the_store_and_reloads(service, db):
    rows = _rows((5, "ARIEL"), (6, "BAKER"))
    db.add_given_answers.return_value = rows
    db.get_given_answers.return_value = rows
    puzzle = make_puzzle()
    out = await service.add_given_answers(make_hunt(), puzzle, ["ARIEL", "BAKER"], by="sam")
    db.add_given_answers.assert_called_once_with(puzzle.id, ["ARIEL", "BAKER"], "sam")
    assert out == rows
    assert [a.answer for a in puzzle.given_answers] == ["ARIEL", "BAKER"]


async def test_add_changes_nothing_about_the_puzzles_own_answers(service, db):
    db.add_given_answers.return_value = _rows((5, "ARIEL"), (6, "BAKER"))
    puzzle = make_puzzle(solved=False, solution="")
    puzzle.expected_answers = 1
    puzzle.answers = []
    await service.add_given_answers(make_hunt(), puzzle, ["ARIEL", "BAKER"])
    assert (puzzle.solved, puzzle.solution, puzzle.answers, puzzle.answers_dirty,
            puzzle.expected_answers) == (False, "", [], False, 1)
    db.commit.assert_not_called()


async def test_add_is_refused_on_a_mini(service, db):
    with pytest.raises(GivenOnMini):
        await service.add_given_answers(make_hunt(), make_puzzle(mini_of=7), ["ARIEL"])
    db.add_given_answers.assert_not_called()


async def test_add_with_nothing_writes_nothing(service, db):
    assert await service.add_given_answers(make_hunt(), make_puzzle(), []) == []
    db.add_given_answers.assert_not_called()


async def test_edit_normalises_and_raises_lookup_for_an_unknown_id(service, db):
    puzzle = make_puzzle()
    await service.edit_given_answer(make_hunt(), puzzle, 5, " ariel b ")
    db.update_given_answer.assert_called_once_with(puzzle.id, 5, "ARIEL B")
    db.update_given_answer.return_value = False
    with pytest.raises(LookupError):
        await service.edit_given_answer(make_hunt(), puzzle, 99, "X")
    db.commit.assert_not_called()


async def test_edit_refuses_empty_text(service, db):
    with pytest.raises(ValueError):
        await service.edit_given_answer(make_hunt(), make_puzzle(), 5, "   ")
    db.update_given_answer.assert_not_called()


async def test_edit_is_refused_on_a_mini(service, db):
    with pytest.raises(GivenOnMini):
        await service.edit_given_answer(make_hunt(), make_puzzle(mini_of=7), 5, "X")
    db.update_given_answer.assert_not_called()


async def test_remove_returns_the_text_and_raises_lookup_for_an_unknown_id(service, db):
    db.get_given_answers.return_value = _rows((5, "ARIEL"), (6, "BAKER"))
    puzzle = make_puzzle()
    assert await service.remove_given_answer(make_hunt(), puzzle, 6) == "BAKER"
    db.delete_given_answer.assert_called_once_with(puzzle.id, 6)
    db.delete_given_answer.reset_mock()
    with pytest.raises(LookupError):
        await service.remove_given_answer(make_hunt(), puzzle, 99)
    db.delete_given_answer.assert_not_called()


async def test_remove_is_refused_on_a_mini(service, db):
    with pytest.raises(GivenOnMini):
        await service.remove_given_answer(make_hunt(), make_puzzle(mini_of=7), 6)
    db.delete_given_answer.assert_not_called()


async def test_each_seam_pushes_the_board_once(service, db, notifier):
    hunt, puzzle = make_hunt(), make_puzzle()
    db.add_given_answers.return_value = _rows((5, "ARIEL"))
    await service.add_given_answers(hunt, puzzle, ["ARIEL"])
    notifier.board_changed.assert_awaited_once_with(hunt)

    notifier.board_changed.reset_mock()
    await service.edit_given_answer(hunt, puzzle, 5, "BAKER")
    notifier.board_changed.assert_awaited_once_with(hunt)

    notifier.board_changed.reset_mock()
    db.get_given_answers.return_value = _rows((5, "BAKER"))
    await service.remove_given_answer(hunt, puzzle, 5)
    notifier.board_changed.assert_awaited_once_with(hunt)
