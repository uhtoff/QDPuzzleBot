"""Finished categories go to the end of their own hunt's block, and nothing else moves."""
import asyncio
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import category_order
from tests.conftest import make_hunt, make_puzzle, make_round

schedule = category_order.schedule      # before conftest's autouse stub replaces it

A_MAIN, A_VOICE, B_MAIN, B_ONE = 1, 90, 200, 201
MIDWAY, BIG_TOP, SIDESHOW, PLAIN, BIG_TOP_SOLVED = 11, 12, 13, 14, 15


def _at(hour):
    return datetime.datetime(2026, 12, 27, hour)


class Server:
    """A guild whose bulk position update really moves its categories."""

    def __init__(self, *names_in_order, positions=None):
        self.id = 7
        self.categories = [SimpleNamespace(id=i, name=f"cat-{i}", position=p) for i, p in
                           zip(names_in_order, positions or range(len(names_in_order)))]
        self.channels = {}
        self.requests = 0
        self._state = SimpleNamespace(http=SimpleNamespace(bulk_channel_update=self._update))

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def _update(self, guild_id, payload, *, reason=None):
        assert guild_id == self.id
        self.requests += 1
        new = {entry["id"]: entry["position"] for entry in payload}
        for c in self.categories:
            c.position = new.get(c.id, c.position)

    @property
    def order(self):
        return [c.id for c in sorted(self.categories, key=lambda c: (c.position, c.id))]


class World:
    def __init__(self, monkeypatch, guild):
        self.guild, self.hunt = guild, make_hunt(id=10, name="Hunt A", category_id=A_MAIN)
        self.groups, self.puzzles, self.split, self.main_split = [], [], {}, []
        monkeypatch.setattr(category_order, "_read", lambda hunt_id: (
            self.groups, self.split, [p for p in self.puzzles if p.is_target], self.main_split))

    def target(self, pid, category, solved_at=None, group_home=None):
        """A target puzzle whose channel is in *category*; its group's home is that
        category, or *group_home* (a channel, for a group made in place)."""
        puzzle = make_puzzle(id=pid, is_target=True, solved=solved_at is not None,
                             channel_id=1000 + pid)
        puzzle.solve_time = solved_at
        self.guild.channels[1000 + pid] = SimpleNamespace(category_id=category)
        self.puzzles.append(puzzle)
        self.groups.append(make_round(id=pid, target_puzzle_id=pid,
                                      category_id=group_home or category))
        return puzzle

    async def settle(self, **kwargs):
        return await category_order.settle(self.guild, self.hunt, **kwargs)


def _world(monkeypatch, *order, positions=None):
    return World(monkeypatch, Server(*order, positions=positions))


@pytest.mark.asyncio
async def test_a_finished_category_goes_last_in_its_hunt_and_nothing_else_moves(monkeypatch):
    """Above its hunt's voice category; Hunt B, below, is left alone."""
    w = _world(monkeypatch, A_MAIN, MIDWAY, BIG_TOP, SIDESHOW, A_VOICE, B_MAIN, B_ONE)
    w.target(MIDWAY, MIDWAY, _at(9))
    w.target(BIG_TOP, BIG_TOP)
    w.target(SIDESHOW, SIDESHOW)
    assert await w.settle() is True
    assert w.guild.order == [A_MAIN, BIG_TOP, SIDESHOW, MIDWAY, A_VOICE, B_MAIN, B_ONE]
    assert w.guild.requests == 1
    # Settled: looking again asks Discord for nothing.
    assert await w.settle() is False
    assert w.guild.requests == 1


@pytest.mark.asyncio
async def test_finished_ones_are_in_the_order_they_were_finished(monkeypatch):
    w = _world(monkeypatch, A_MAIN, MIDWAY, BIG_TOP, SIDESHOW, A_VOICE)
    w.target(MIDWAY, MIDWAY, _at(12))
    w.target(BIG_TOP, BIG_TOP, _at(9))
    w.target(SIDESHOW, SIDESHOW)
    await w.settle()
    assert w.guild.order == [A_MAIN, SIDESHOW, BIG_TOP, MIDWAY, A_VOICE]


@pytest.mark.asyncio
async def test_a_category_waits_for_every_target_in_it(monkeypatch):
    """A second target made in place: its group's home is its channel."""
    w = _world(monkeypatch, A_MAIN, MIDWAY, BIG_TOP)
    w.target(MIDWAY, MIDWAY, _at(9))
    second = w.target(77, MIDWAY, group_home=1077)
    w.target(BIG_TOP, BIG_TOP)
    assert await w.settle() is False
    second.solved, second.solve_time = True, _at(10)
    assert await w.settle() is True
    assert w.guild.order == [A_MAIN, BIG_TOP, MIDWAY]


@pytest.mark.asyncio
async def test_reopening_a_target_brings_its_category_back_above_the_finished_ones(monkeypatch):
    w = _world(monkeypatch, A_MAIN, SIDESHOW, MIDWAY, BIG_TOP, A_VOICE)
    w.target(MIDWAY, MIDWAY, _at(9))
    reopened = w.target(BIG_TOP, BIG_TOP, _at(10))
    w.target(SIDESHOW, SIDESHOW)
    assert await w.settle() is False
    reopened.solved, reopened.solve_time = False, None
    await w.settle()
    assert w.guild.order == [A_MAIN, SIDESHOW, BIG_TOP, MIDWAY, A_VOICE]


@pytest.mark.asyncio
async def test_the_main_category_and_a_group_with_no_target_never_count_as_finished(monkeypatch):
    main_overflow = 2
    w = _world(monkeypatch, A_MAIN, main_overflow, PLAIN, BIG_TOP)
    w.main_split = [A_MAIN, main_overflow]
    w.target(77, A_MAIN, _at(9), group_home=1077)
    w.target(78, main_overflow, _at(9), group_home=1078)
    w.target(79, A_MAIN, _at(9))        # a group whose home IS the main category
    w.groups.append(make_round(id=PLAIN, target_puzzle_id=0, category_id=PLAIN))
    w.target(BIG_TOP, BIG_TOP)
    assert await w.settle() is False


@pytest.mark.asyncio
async def test_a_split_group_moves_together(monkeypatch):
    """Its solved target sits in the '— solved' half; both halves go."""
    w = _world(monkeypatch, A_MAIN, BIG_TOP, BIG_TOP_SOLVED, MIDWAY)
    w.target(BIG_TOP, BIG_TOP_SOLVED, _at(9), group_home=BIG_TOP)
    w.split[BIG_TOP] = [BIG_TOP, BIG_TOP_SOLVED]
    w.target(MIDWAY, MIDWAY)
    await w.settle()
    assert w.guild.order == [A_MAIN, MIDWAY, BIG_TOP, BIG_TOP_SOLVED]


@pytest.mark.asyncio
async def test_tied_positions_still_come_out_in_order(monkeypatch):
    w = _world(monkeypatch, A_MAIN, MIDWAY, BIG_TOP, A_VOICE, positions=[0, 1, 1, 2])
    w.target(MIDWAY, MIDWAY, _at(9))
    w.target(BIG_TOP, BIG_TOP)
    await w.settle()
    assert w.guild.order == [A_MAIN, BIG_TOP, MIDWAY, A_VOICE]


@pytest.mark.asyncio
async def test_a_dry_run_and_an_archived_hunt_move_nothing(monkeypatch):
    w = _world(monkeypatch, A_MAIN, MIDWAY, BIG_TOP)
    w.target(MIDWAY, MIDWAY, _at(9))
    w.target(BIG_TOP, BIG_TOP)
    assert await w.settle(apply=False) is True
    w.hunt.archived = True
    assert await w.settle() is False
    assert w.guild.requests == 0


@pytest.mark.asyncio
async def test_several_triggers_cost_one_look_and_a_refusal_is_swallowed(monkeypatch):
    import bot.store
    hunt = make_hunt(id=10)
    monkeypatch.setattr(category_order, "SETTLE_DELAY", 0)
    monkeypatch.setattr(bot.store, "HuntJsonDb", MagicMock(get_by_attr=MagicMock(return_value=hunt)))
    settle = AsyncMock(side_effect=RuntimeError("Discord said no"))
    monkeypatch.setattr(category_order, "settle", settle)
    schedule(None, hunt)
    for _ in range(3):
        schedule("guild", hunt)
    await asyncio.gather(*category_order._running)
    settle.assert_awaited_once_with("guild", hunt)
    # The failure did not leave the hunt stuck: the next trigger looks again.
    schedule("guild", hunt)
    await asyncio.gather(*category_order._running)
    assert settle.await_count == 2


# --- what starts a look ------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("is_target,looks", [(True, 1), (False, 0)])
async def test_solving_and_reopening_a_target_each_start_a_look(is_target, looks):
    from tests.test_service_answer_transitions import _db, _gsheet, _service
    svc, guild, hunt = _service(_gsheet()), MagicMock(), make_hunt()
    puzzle = make_puzzle(is_target=is_target)
    with _db():
        await svc.solve(guild, hunt, puzzle, "ANSWER")
        assert category_order.schedule.call_count == looks
        await svc.unsolve(guild, hunt, puzzle)
    assert category_order.schedule.call_count == 2 * looks


@pytest.mark.asyncio
async def test_a_group_gaining_or_losing_its_target_starts_a_look():
    from tests import test_make_group_target as made
    svc = made._service()
    await made._run(svc, made._group("Group", target_puzzle_id=0), made._new_member(),
                    new_type="Metapuzzle")
    # Without the demote's own trigger: a promote has no old target to clear.
    assert category_order.schedule.call_count == 1
    with patch("bot.core.puzzle_service.PuzzleJsonDb"):
        await svc._clear_target_status(MagicMock(), make_hunt(), made._old_target(), [])
    assert category_order.schedule.call_count == 2


# --- the database read, for real ---------------------------------------------

def test_the_read_finds_the_hunts_groups_and_only_real_targets():
    """LIVE MySQL (puzzlebot_test). A puzzle with minis is the target of a hidden
    group only, and must not count as a target puzzle."""
    import time
    from bot.store import mydb
    from bot.store.tag_group_data import MINIMETA_GROUP_TYPE
    from tests.conftest import live_hunt_id

    def execute(sql, params=()):
        cur = mydb.cursor()
        cur.execute(sql, params)
        last = cur.lastrowid
        cur.close()
        mydb.commit()
        return last

    hunt, base, ids = live_hunt_id(), 9_400_000_000_000 + int(time.time() * 1000) % 10**11, []
    try:
        for n, kind in enumerate(("Metapuzzle", MINIMETA_GROUP_TYPE)):
            pid = execute("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                          (hunt, f"CategoryOrder{n}", base + n))
            ids.append(pid)
            gid = execute("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
                          " VALUES (%s, %s, %s, %s, 'active')", (f"CategoryOrder{n}", hunt, pid, kind))
            if n == 0:
                visible = gid
                execute("INSERT INTO tag_group_category (group_id, category_id, role, seq)"
                        " VALUES (%s, %s, 'unsolved', 0)", (gid, base + 50))
        groups, split, targets, _main = category_order._read(hunt)
        assert [g.id for g in groups if g.target_puzzle_id in ids] == [visible]
        assert split[visible] == [base + 50]
        assert [p.id for p in targets if p.id in ids] == [ids[0]]
    finally:
        marks = ", ".join(str(int(i)) for i in ids) or "0"
        execute(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({marks})")
        execute(f"DELETE FROM puzzles WHERE id IN ({marks})")
