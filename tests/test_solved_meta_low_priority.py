"""A solved meta's unsolved feeders show low priority, and so does a puzzle
added to a solved meta -- unless it also feeds a meta that is still open. Nothing is
written to them: each case runs the service, then asks what the hunt now shows."""
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.priority_facts import hunt_priorities
from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
from bot.store.mysqldb import PriorityRows
from tests.conftest import make_hunt, make_puzzle, make_round

PLUM, OLIVE = 100, 200          # target puzzles
PLUM_G, OLIVE_G = 1, 2          # their groups


def _puzzle(pid, feeds=(), informs=(), priority="high", **kw):
    p = make_puzzle(id=pid, name=f"P{pid}", tags=[], **kw)
    p.priority, p.answers = priority, []
    for gid in feeds:
        p.add_edge(gid, "feeds")
    for gid in informs:
        p.add_edge(gid, "informs")
    return p


def _rows(store, groups):
    """The world's objects as PuzzleJsonDb.priority_rows would read them."""
    puzzles = list(store.values())
    answers = [(p, a) for p in puzzles for a in p.answers]
    return PriorityRows(
        puzzles=[{"id": p.id, "name": p.name, "solved": p.solved, "priority": p.priority,
                  "priority_kept": p.priority_kept, "expected_answers": p.expected_answers,
                  "parent": p.mini_of} for p in puzzles],
        groups=[{"id": g.id, "name": g.name, "target_puzzle_id": g.target_puzzle_id,
                 "priority": g.priority} for g in groups.values()],
        tags=[{"puzzle_id": p.id, "tag_group_id": gid, "edge_type": edge}
              for p in puzzles for gid, edges in p.tag_edges.items() for edge in edges],
        answers=[{"id": a.id, "puzzle_id": p.id, "feeds_nothing": a.feeds_nothing} for p, a in answers],
        placements=[{"answer_id": a.id, "tag_group_id": gid} for _, a in answers for gid in a.placements])


def _shows(*puzzles):
    shown = hunt_priorities(10).puzzles
    got = [shown[p.id].priority for p in puzzles]
    return got[0] if len(got) == 1 else got


@contextlib.contextmanager
def _world(*puzzles, plum_solved=False, minis=()):
    """Plum and Olive with their groups, plus *puzzles*, behind patched DAOs."""
    store = {PLUM: _puzzle(PLUM, solved=plum_solved, is_target=True),
             OLIVE: _puzzle(OLIVE, is_target=True)}
    store.update({p.id: p for p in (*puzzles, *minis)})
    groups = {PLUM_G: make_round(id=PLUM_G, target_puzzle_id=PLUM),
              OLIVE_G: make_round(id=OLIVE_G, target_puzzle_id=OLIVE)}
    for g in groups.values():
        g.type = "Metapuzzle"

    def group_by(id=None, target_puzzle_id=None):
        if id is not None:
            return groups.get(id)
        return next((g for g in groups.values() if g.target_puzzle_id == target_puzzle_id), None)

    bot = MagicMock()
    bot.get_cog.return_value = None   # no sheets
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), feeder_answer_changed=AsyncMock(),
                             refresh_info=AsyncMock(), welcome=AsyncMock())
    svc.refresh_targets = AsyncMock(return_value=[])
    svc.refresh_target = AsyncMock()
    svc._refresh_header_if_fed_changed = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.priority_facts.PuzzleJsonDb.priority_rows",
               lambda hunt_id: _rows(store, groups)):
        pdb.get_by_attr.side_effect = lambda id: store.get(id)
        pdb.get_all_from_tag_group.side_effect = (
            lambda gid: [p for p in store.values() if gid in p.tags])
        pdb.get_minis.side_effect = lambda pid: [m for m in minis if m.mini_of == pid]
        tdb.get_by_attr.side_effect = group_by
        tdb.get_minimeta_group.return_value = None
        tdb.get_target_puzzle_ids.side_effect = (
            lambda ids: {i: groups[i].target_puzzle_id for i in ids})
        hdb.get_by_attr.return_value = make_hunt()
        yield svc, store, groups, pdb


async def _solve_plum(svc, store):
    svc._enter_solved = AsyncMock(return_value=([], []))
    await svc.solve(None, make_hunt(), store[PLUM], "ANSWER")


# ----------------------------------------------------------- the meta is solved
async def test_solving_a_meta_lowers_its_unsolved_feeders_only():
    unsolved, solved = _puzzle(1, [PLUM_G]), _puzzle(2, [PLUM_G], solved=True)
    both, informer = _puzzle(3, [PLUM_G, OLIVE_G]), _puzzle(4, informs=[PLUM_G])
    elsewhere = _puzzle(5, [OLIVE_G])
    mini = _puzzle(6, mini_of=PLUM)
    with _world(unsolved, solved, both, informer, elsewhere, minis=[mini]) as (svc, store, _, pdb):
        await _solve_plum(svc, store)
        assert _shows(unsolved, solved, both, informer, elsewhere, mini) == [
            "low", "solved", "high", "high", "high", "low"]
        # Only the meta is written to, and one push says all of it. The pins are
        # bot/core/priority_pins.py's (tests/test_priority_pins.py).
        assert {c.args[0].id for c in pdb.commit.call_args_list} == {PLUM}
        pdb.set_priority.assert_not_called()
    assert svc.notifier.board_changed.await_count == 1


async def test_a_puzzle_feeding_two_metas_is_lowered_when_the_second_is_solved():
    both = _puzzle(3, [PLUM_G, OLIVE_G])
    with _world(both) as (svc, store, _, _pdb):
        await _solve_plum(svc, store)
        assert _shows(both) == "high"
        await svc.solve(None, make_hunt(), store[OLIVE], "OTHER")
        assert _shows(both) == "low"


async def test_a_last_partial_answer_that_solves_the_meta_lowers_its_feeders():
    feeder = _puzzle(1, [PLUM_G])
    with _world(feeder) as (svc, store, _, _pdb):
        svc._enter_solved = AsyncMock(return_value=([], []))
        store[PLUM].solved = True
        await svc._finish_answer_write(None, make_hunt(), store[PLUM], was_solved=False,
                                       old_solution="", kind="added", by="Ann")
        assert _shows(feeder) == "low"


async def test_changing_a_solved_metas_answer_leaves_a_raised_priority():
    feeder = _puzzle(1, [PLUM_G])
    feeder.priority_kept = True                    # raised after the meta was solved
    with _world(feeder, plum_solved=True) as (svc, store, _, _pdb):
        await _solve_plum(svc, store)
        assert _shows(feeder) == "high"


async def test_a_feeder_solved_or_retagged_meanwhile_is_left_alone():
    a, b = _puzzle(1, [PLUM_G]), _puzzle(2, [PLUM_G])
    with _world(a, b, plum_solved=True):
        assert _shows(a, b) == ["low", "low"]
        a.solved = True
        b.add_edge(OLIVE_G, "feeds")
        assert _shows(a, b) == ["solved", "high"]


# -------------------------------------------------- added to a solved meta later
@pytest.mark.parametrize("plum_solved, before, edge, solved, kept, expected", [
    (True, [], "feeds", False, False, "low"),
    (False, [], "feeds", False, False, "high"),
    (True, [OLIVE_G], "feeds", False, False, "high"),     # Olive is still open
    (True, [], "informs", False, False, "high"),
    (True, [], "feeds", True, False, "solved"),           # already solved itself
    (True, [PLUM_G], "feeds", False, True, "high"),       # was there already; raised by hand
    (True, [], "feeds", False, True, "low"),              # raised before it joined this one
])
async def test_tagging_into_a_meta(plum_solved, before, edge, solved, kept, expected):
    p = _puzzle(1, before, solved=solved)
    p.priority_kept = kept
    with _world(p, plum_solved=plum_solved) as (svc, _, groups, pdb):
        await svc.tag_with_edge(p, groups[PLUM_G], edge, guild=MagicMock())
        assert _shows(p) == expected
        assert p.priority == "high"                       # what was set is not lost
        assert pdb.clear_priority_kept.call_count == (kept and not before)


async def test_moving_from_an_open_meta_to_a_solved_one_lowers():
    p = _puzzle(1, [OLIVE_G])
    with _world(p, plum_solved=True) as (svc, _, groups, _pdb):
        async def untag(puzzle, group, edge=None, **kw):
            svc._drop_local_edge(puzzle, group, edge)
        svc.untag_from = untag
        await svc.tag_edge_only(p, groups[PLUM_G], "feeds")
        assert _shows(p) == "low"


@pytest.mark.parametrize("plum_solved, group_type, expected", [
    (True, "Metapuzzle", "low"), (False, "Metapuzzle", "medium"), (True, "Capstone", "medium")])
async def test_creating_a_puzzle_in_a_group(plum_solved, group_type, expected):
    guild = MagicMock(channels=[])
    with _world(plum_solved=plum_solved) as (svc, store, groups, pdb), \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>"), True))):
        svc._maybe_relieve_overflow = AsyncMock()
        groups[PLUM_G].type = group_type
        store[PLUM].priority = None                # else an open Plum is followed
        pdb.commit.side_effect = lambda p: setattr(p, "id", 7)
        hunt = make_hunt(url=None, category_id=1, name="H")
        puzzle = await svc.create_puzzle(guild, hunt, groups[PLUM_G], "Newpuz")
        store[7] = puzzle
        puzzle.answers = []
        edge = pdb.tag_puzzle_with_edge.call_args
        puzzle.add_edge(PLUM_G, edge.args[2])
        assert puzzle.priority is None
        assert _shows(puzzle) == expected


@pytest.mark.parametrize("plum_solved, expected", [(True, "low"), (False, "medium")])
async def test_creating_a_mini_under_a_puzzle(plum_solved, expected):
    guild = MagicMock()
    guild.get_channel.return_value.create_thread = AsyncMock(return_value=MagicMock(id=5))
    with _world(plum_solved=plum_solved) as (svc, store, _, pdb):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 7)
        svc.mini_name_taken = MagicMock(return_value=False)
        store[PLUM].priority = None
        svc.refresh_parent_rollup = AsyncMock()
        mini = await svc.create_mini(guild, make_hunt(), store[PLUM], "Mini")
        store[7] = mini
        mini.answers = []
        assert mini.priority is None
        assert _shows(mini) == expected


# ------------------------------------------------- puzzles with several answers
def _multi(expected, placed, feeds):
    """A puzzle expecting *expected* answers; *placed*: per answer in, its groups."""
    p = _puzzle(1, feeds)
    p.expected_answers = expected
    p.answers = [AnswerData(id=i, answer=f"A{i}", position=i, placements=list(gids))
                 for i, gids in enumerate(placed, 1)]
    return p


@pytest.mark.parametrize("expected, placed, feeds, result", [
    (3, [], [PLUM_G], "high"),                     # two could go anywhere
    (3, [[PLUM_G]], [PLUM_G], "high"),             # one placed, two to come
    (2, [], [PLUM_G, OLIVE_G], "low"),             # a solved meta for each
    (2, [[PLUM_G]], [PLUM_G, OLIVE_G], "low"),
    (3, [[PLUM_G]], [PLUM_G, OLIVE_G], "high"),    # one to come has nowhere
    (2, [[]], [PLUM_G, OLIVE_G], "high"),          # an answer in, not placed
])
async def test_several_answers_need_a_solved_meta_each(expected, placed, feeds, result):
    p = _multi(expected, placed, feeds)
    with _world(p, plum_solved=True) as (_svc, store, _, _pdb):
        store[OLIVE].solved = True
        assert _shows(p) == result


async def test_several_answers_all_covered_but_one_meta_still_open():
    p = _multi(2, [[PLUM_G]], [PLUM_G, OLIVE_G])
    with _world(p, plum_solved=True):
        assert _shows(p) == "high"
