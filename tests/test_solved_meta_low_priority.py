"""A solved meta's unsolved feeders go to low priority, and so does a puzzle
added to a solved meta -- unless it also feeds a meta that is still open."""
import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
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
         patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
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


async def _drain(svc):
    while svc._given_matching_tasks:
        await asyncio.gather(*list(svc._given_matching_tasks))


async def _solve_plum(svc, store):
    svc._enter_solved = AsyncMock(return_value=([], []))
    await svc.solve(None, make_hunt(), store[PLUM], "ANSWER")
    await _drain(svc)


# ----------------------------------------------------------- the meta is solved
async def test_solving_a_meta_lowers_its_unsolved_feeders_only():
    unsolved, solved = _puzzle(1, [PLUM_G]), _puzzle(2, [PLUM_G], solved=True)
    both, informer = _puzzle(3, [PLUM_G, OLIVE_G]), _puzzle(4, informs=[PLUM_G])
    elsewhere = _puzzle(5, [OLIVE_G])
    mini = _puzzle(6, mini_of=PLUM)
    with _world(unsolved, solved, both, informer, elsewhere, minis=[mini]) as (svc, store, _, pdb):
        await _solve_plum(svc, store)
        committed = [c.args[0].id for c in pdb.commit.call_args_list]
    assert {p.id: p.priority for p in (unsolved, solved, both, informer, elsewhere, mini)} == {
        1: "low", 2: "high", 3: "high", 4: "high", 5: "high", 6: "low"}
    assert {1, 6} <= set(committed) and not {2, 3, 4, 5} & set(committed)
    # The solve's own push, then one for the lowered feeders.
    assert svc.notifier.board_changed.await_count == 2
    assert {c.args[2].id for c in svc.notifier.refresh_info.await_args_list} == {1, 6}


async def test_a_puzzle_feeding_two_metas_is_lowered_when_the_second_is_solved():
    both = _puzzle(3, [PLUM_G, OLIVE_G])
    with _world(both) as (svc, store, _, _pdb):
        await _solve_plum(svc, store)
        assert both.priority == "high"
        await svc.solve(None, make_hunt(), store[OLIVE], "OTHER")
        await _drain(svc)
    assert both.priority == "low"


async def test_a_last_partial_answer_that_solves_the_meta_lowers_its_feeders():
    feeder = _puzzle(1, [PLUM_G])
    with _world(feeder) as (svc, store, _, _pdb):
        svc._enter_solved = AsyncMock(return_value=([], []))
        store[PLUM].solved = True
        await svc._finish_answer_write(None, make_hunt(), store[PLUM], was_solved=False,
                                       old_solution="", kind="added", by="Ann")
        await _drain(svc)
    assert feeder.priority == "low"


async def test_changing_a_solved_metas_answer_leaves_a_raised_priority():
    feeder = _puzzle(1, [PLUM_G])
    with _world(feeder, plum_solved=True) as (svc, store, _, _pdb):
        await _solve_plum(svc, store)
    assert feeder.priority == "high"


async def test_a_feeder_solved_or_retagged_before_its_turn_is_left_alone():
    a, b = _puzzle(1, [PLUM_G]), _puzzle(2, [PLUM_G])
    with _world(a, b, plum_solved=True) as (svc, store, _, _pdb):
        a.solved = True
        b.add_edge(OLIVE_G, "feeds")
        await svc._lower_feeders(None, make_hunt(), [1, 2])
    assert (a.priority, b.priority) == ("high", "high")
    svc.notifier.board_changed.assert_not_awaited()


# -------------------------------------------------- added to a solved meta later
@pytest.mark.parametrize("plum_solved, before, edge, solved, expected", [
    (True, [], "feeds", False, "low"),
    (False, [], "feeds", False, "high"),
    (True, [OLIVE_G], "feeds", False, "high"),     # Olive is still open
    (True, [], "informs", False, "high"),
    (True, [], "feeds", True, "high"),             # already solved itself
    (True, [PLUM_G], "feeds", False, "high"),      # was there already; raised by hand
])
async def test_tagging_into_a_meta(plum_solved, before, edge, solved, expected):
    p = _puzzle(1, before, solved=solved)
    with _world(p, plum_solved=plum_solved) as (svc, _, groups, pdb):
        seen = []
        pdb.commit.side_effect = lambda x: seen.append(x.priority)
        await svc.tag_with_edge(p, groups[PLUM_G], edge, guild=MagicMock())
    assert p.priority == expected and seen == [expected]
    assert svc.notifier.refresh_info.await_count == (expected == "low")


async def test_moving_from_an_open_meta_to_a_solved_one_lowers():
    p = _puzzle(1, [OLIVE_G])
    with _world(p, plum_solved=True) as (svc, _, groups, _pdb):
        async def untag(puzzle, group, edge=None, **kw):
            svc._drop_local_edge(puzzle, group, edge)
        svc.untag_from = untag
        await svc.tag_edge_only(p, groups[PLUM_G], "feeds")
    assert p.priority == "low"


@pytest.mark.parametrize("plum_solved, group_type, expected", [
    (True, "Metapuzzle", "low"), (False, "Metapuzzle", "medium"), (True, "Capstone", "medium")])
async def test_creating_a_puzzle_in_a_group(plum_solved, group_type, expected):
    guild = MagicMock(channels=[])
    with _world(plum_solved=plum_solved) as (svc, _, groups, pdb), \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>"), True))):
        svc._maybe_relieve_overflow = AsyncMock()
        groups[PLUM_G].type = group_type
        pdb.commit.side_effect = lambda p: setattr(p, "id", 7)
        hunt = make_hunt(url=None, category_id=1, name="H")
        puzzle = await svc.create_puzzle(guild, hunt, groups[PLUM_G], "Newpuz")
    assert puzzle.priority == expected


@pytest.mark.parametrize("plum_solved, expected", [(True, "low"), (False, "medium")])
async def test_creating_a_mini_under_a_puzzle(plum_solved, expected):
    guild = MagicMock()
    guild.get_channel.return_value.create_thread = AsyncMock(return_value=MagicMock(id=5))
    with _world(plum_solved=plum_solved) as (svc, store, _, pdb):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 7)
        svc.mini_name_taken = MagicMock(return_value=False)
        svc.refresh_parent_rollup = AsyncMock()
        mini = await svc.create_mini(guild, make_hunt(), store[PLUM], "Mini")
    assert mini.priority == expected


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
    with _world(p, plum_solved=True) as (svc, store, _, _pdb):
        store[OLIVE].solved = True
        await svc._lower_feeders(None, make_hunt(), [1])
    assert p.priority == result


async def test_several_answers_all_covered_but_one_meta_still_open():
    p = _multi(2, [[PLUM_G]], [PLUM_G, OLIVE_G])
    with _world(p, plum_solved=True) as (svc, *_):
        await svc._lower_feeders(None, make_hunt(), [1])
    assert p.priority == "high"
