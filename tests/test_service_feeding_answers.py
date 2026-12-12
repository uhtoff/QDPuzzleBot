from unittest.mock import patch

import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from tests.conftest import make_hunt, make_puzzle

GID, TARGET_ID = 7, 100


def _group(gid=GID, target=TARGET_ID, type_="Metapuzzle"):
    g = TagGroupData()
    g.id = gid
    g.name = f"G{gid}"
    g.type = type_
    g.target_puzzle_id = target
    g.expected_feeding_answers = None
    g.expected_feeding_answers_confirmed = False
    return g


def _feeder(pid, feeds=(), solved=False, answers=None):
    p = make_puzzle(id=pid, name=f"P{pid}", solved=solved)
    p.expected_answers = 1
    p.feeds_nothing = False
    p.answers = answers if answers is not None else []
    for g in feeds:
        p.add_edge(g, "feeds")
    return p


@pytest.fixture
def dbs():
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_hunt.return_value = []
        gdb.get_all.return_value = []
        yield pdb, gdb


async def test_set_calls_setter_and_updates_group(dbs):
    pdb, gdb = dbs
    g = _group()
    with patch("bot.core.puzzle_service.logger") as log:
        await PuzzleService(None).set_expected_feeding_answers(
            make_hunt(), g, 6, confirmed=False, by="alice")
    gdb.set_expected_feeding_answers.assert_called_once_with(GID, 6, False)
    assert g.expected_feeding_answers == 6
    assert g.expected_feeding_answers_confirmed is False
    assert "alice" in str(log.info.call_args)


async def test_clear_stores_unknown_confirmed(dbs):
    pdb, gdb = dbs
    g = _group()
    g.expected_feeding_answers = 4
    await PuzzleService(None).set_expected_feeding_answers(make_hunt(), g, None, confirmed=False)
    gdb.set_expected_feeding_answers.assert_called_once_with(GID, None, True)
    assert g.expected_feeding_answers is None
    assert g.expected_feeding_answers_confirmed is True


@pytest.mark.parametrize("group,msg", [
    (_group(type_="Capstone"), "capstone"),     # stored Capstone, no members yet
    (_group(type_="Runaround"), "runaround"),
    (_group(target=0), "no target"),
    (_group(target=None), "no target"),
])
async def test_refuses_non_meta(dbs, group, msg):
    pdb, gdb = dbs
    with pytest.raises(ValueError, match=msg):
        await PuzzleService(None).set_expected_feeding_answers(
            make_hunt(), group, 3, confirmed=True)
    gdb.set_expected_feeding_answers.assert_not_called()


async def test_board_capstone_refused_even_when_stored_as_metapuzzle(dbs):
    # The board calls a target with only informs-tagged members a capstone
    # (derive_meta_kind); !feeders follows the board, not the stored type.
    pdb, gdb = dbs
    g = _group()
    informer = _feeder(1)
    informer.add_edge(GID, "informs")
    pdb.get_all_from_hunt.return_value = [informer]
    with pytest.raises(ValueError, match="capstone"):
        await PuzzleService(None).set_expected_feeding_answers(
            make_hunt(), g, 3, confirmed=True)
    gdb.set_expected_feeding_answers.assert_not_called()


async def test_stored_capstone_with_feeds_members_is_a_meta(dbs):
    pdb, gdb = dbs
    g = _group(type_="Capstone")
    pdb.get_all_from_hunt.return_value = [_feeder(1, feeds=[GID])]
    await PuzzleService(None).set_expected_feeding_answers(make_hunt(), g, 3, confirmed=True)
    gdb.set_expected_feeding_answers.assert_called_once_with(GID, 3, True)


async def test_accepts_a_group_fed_only_by_target_puzzles(dbs):
    """Ruling 1e (user, 2026-12-11): the "metameta" kind takes a count like a meta."""
    pdb, gdb = dbs
    g = _group()
    sub = make_puzzle(id=200, name="sub", is_target=True)
    sub.add_edge(GID, "feeds")
    pdb.get_all_from_hunt.return_value = [sub]
    await PuzzleService(None).set_expected_feeding_answers(
        make_hunt(), g, 3, confirmed=True)
    gdb.set_expected_feeding_answers.assert_called_once_with(GID, 3, True)


def test_method_pushes_board():
    assert getattr(PuzzleService.set_expected_feeding_answers, "_pushes_board", False)


def test_feeding_counts(dbs):
    pdb, gdb = dbs
    g = _group()
    placed = _feeder(1, feeds=[GID], solved=True,
                     answers=[AnswerData(answer="X", placements=[GID])])
    pending = _feeder(2, feeds=[GID])
    pdb.get_all_from_hunt.return_value = [placed, pending]
    gdb.get_all.return_value = [g]
    c = PuzzleService(None).feeding_counts(make_hunt(), g)
    assert (c.group_id, c.assigned, c.pending) == (GID, 1, 1)


def test_target_group_kind(dbs):
    pdb, gdb = dbs
    meta = _group(GID, TARGET_ID)
    cap = _group(8, 101, "Capstone")
    mm = _group(9, 102)
    run = _group(10, 103, "Runaround")
    sub = make_puzzle(id=200, name="sub", is_target=True)
    sub.add_edge(9, "feeds")
    pdb.get_all_from_hunt.return_value = [sub]
    gdb.get_all.return_value = [meta, cap, mm, run]
    svc, hunt = PuzzleService(None), make_hunt()
    assert svc.target_group_kind(hunt, make_puzzle(id=TARGET_ID)) == (meta, "meta")
    assert svc.target_group_kind(hunt, make_puzzle(id=101)) == (cap, "capstone")
    assert svc.target_group_kind(hunt, make_puzzle(id=102)) == (mm, "metameta")
    assert svc.target_group_kind(hunt, make_puzzle(id=103)) == (run, "runaround")
    assert svc.target_group_kind(hunt, make_puzzle(id=555)) == (None, None)
