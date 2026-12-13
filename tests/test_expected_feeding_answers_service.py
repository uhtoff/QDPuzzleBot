"""A hand-set Expect keeps its margin over the minis' total (spec "Counts").

`tag_group.expected_feeding_answers` is a total; the service shifts a hand-set
value when a mini is added, removed, changes its own expected count or moves
between groups, and refuses a value below the minis' total. A hidden (Minimeta)
group never stores a value, and an unset value stays unset.

LIVE MySQL (puzzlebot_test), the REAL store, no Discord guild and no Sheets;
each test deletes its own rows in `finally`.
"""

import itertools
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.core.puzzle_service import PuzzleService
from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id, make_hunt

_channels = itertools.count(9_500_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _rows(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    mydb.commit()
    return rows


def _service():
    bot = MagicMock()
    bot.get_cog.return_value = None          # no Sheets: _gsheet_cog -> None
    svc = PuzzleService(bot)
    svc.notifier = MagicMock()
    svc.notifier.board_changed = AsyncMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    return svc


def _hunt():
    return make_hunt(id=live_hunt_id())


def _puzzle(ids, name, *, expected=1, channel=True):
    pid = _exec("INSERT INTO puzzles (hunt_id, name, channel_id, expected_answers)"
                " VALUES (%s, %s, %s, %s)",
                (live_hunt_id(), name, next(_channels) if channel else None, expected))
    ids.append(pid)
    return pid


def _tag(gid, pid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
          (gid, pid, edge))


def _group(groups, name, target, stored, *, gtype="Metapuzzle"):
    gid = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status,"
        " expected_feeding_answers) VALUES (%s, %s, %s, %s, %s, 'active', %s)",
        (name, live_hunt_id(), target, gtype, next(_channels), stored))
    groups.append(gid)
    return gid


def _build(ids, groups, *, stored, counts=(1, 1, 1, 1, 2), label="ExpG"):
    """Parent P is the target of visible group G holding *stored*; its minis
    (one per entry of *counts*, each expecting that many answers) are tagged
    `subpuzzle` into G. Z is a plain feeds member (a target to swap to)."""
    p = _puzzle(ids, f"{label}P")
    g = _group(groups, f"{label}G", p, stored)
    _tag(g, p, "target")
    minis = []
    for i, n in enumerate(counts):
        c = _puzzle(ids, f"{label}C{i}", expected=n)
        _exec("UPDATE puzzles SET parent_puzzle_id = %s WHERE id = %s", (p, c))
        _tag(g, c, SUBPUZZLE_EDGE)
        minis.append(c)
    z = _puzzle(ids, f"{label}Z")
    _tag(g, z, "feeds")
    return dict(p=p, g=g, minis=minis, z=z)


def _cleanup(ids, groups):
    id_list = ", ".join(str(int(i)) for i in ids) or "0"
    # Hidden groups made on the way are found by their target.
    extra = [r[0] for r in _rows(
        f"SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list})")]
    group_list = ", ".join(str(int(i)) for i in [*groups, *extra]) or "0"
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({id_list}) OR tag_group_id IN ({group_list})")
    _exec(f"DELETE FROM rollups WHERE tag_group_id IN ({group_list})")
    _exec(f"DELETE FROM tag_group WHERE id IN ({group_list})")
    _exec(f"UPDATE puzzles SET parent_puzzle_id = NULL WHERE id IN ({id_list})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _stored(gid):
    return TagGroupJsonDb.get_by_attr(id=gid).expected_feeding_answers


def _guild_for(channel_id):
    thread_ids = itertools.count(next(_channels))
    channel = MagicMock()

    async def create_thread(**kw):
        t = MagicMock()
        t.id = next(thread_ids)
        t.name = kw.get("name", "t")
        t.send = AsyncMock()
        return t
    channel.create_thread = create_thread
    guild = MagicMock()
    guild.get_channel.return_value = channel
    return guild


async def _add_mini(svc, s, ids):
    parent = PuzzleJsonDb.get_by_attr(id=s["p"])
    mini = await svc.create_mini(_guild_for(parent.channel_id), _hunt(), parent, "ExpNew")
    ids.append(mini.id)
    return mini


# --- Step 3, 1: the floor ---

async def test_set_below_the_mini_total_is_refused_and_nothing_stored():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=None)          # minis expect 1+1+1+1+2 = 6
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        with pytest.raises(ValueError, match="below_minis"):
            await _service().set_expected_feeding_answers(
                _hunt(), group, 5, confirmed=True)
        assert _stored(s["g"]) is None
    finally:
        _cleanup(ids, groups)


async def test_set_at_or_above_the_floor_is_stored_and_none_clears_it():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=None)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        await svc.set_expected_feeding_answers(_hunt(), group, 8, confirmed=True)
        assert _stored(s["g"]) == 8
        await svc.set_expected_feeding_answers(_hunt(), group, 6, confirmed=True)
        assert _stored(s["g"]) == 6
        await svc.set_expected_feeding_answers(_hunt(), group, None, confirmed=True)
        assert _stored(s["g"]) is None
    finally:
        _cleanup(ids, groups)


# --- Step 3, 2, 3, 5: a mini added and removed ---

async def test_a_new_mini_raises_a_hand_set_value_by_its_count_and_deleting_it_lowers_it():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mini = await _add_mini(svc, s, ids)
        assert _stored(s["g"]) == 9
        await svc.delete_mini(None, _hunt(), mini)
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def test_a_new_mini_leaves_an_unset_value_unset():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=None)
        await _add_mini(_service(), s, ids)
        assert _stored(s["g"]) is None
    finally:
        _cleanup(ids, groups)


# --- Step 3, 4: a mini's own count changes ---

async def test_a_minis_own_count_moves_the_hand_set_value_by_the_difference():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mini = PuzzleJsonDb.get_by_attr(id=s["minis"][0])      # expects 1
        await svc.set_expected_answers(None, _hunt(), mini, 3, confirmed=True)
        assert _stored(s["g"]) == 10
        await svc.set_expected_answers(None, _hunt(), mini, 1, confirmed=True)
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def test_a_failed_sheet_refresh_after_the_count_committed_still_moves_the_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()

        async def commit_then_fail(guild, hunt, puzzle, **kw):
            PuzzleJsonDb.commit(puzzle)          # the count is written ...
            raise SheetRefreshError(failed_group_ids=[s["g"]])   # ... then Sheets fails

        svc._finish_answer_write = commit_then_fail
        mini = PuzzleJsonDb.get_by_attr(id=s["minis"][0])      # expects 1
        with pytest.raises(SheetRefreshError):
            await svc.set_expected_answers(None, _hunt(), mini, 3, confirmed=True)
        assert PuzzleJsonDb.get_by_attr(id=mini.id).expected_answers == 3
        assert _stored(s["g"]) == 10
    finally:
        _cleanup(ids, groups)


async def test_a_refusal_before_any_write_leaves_the_value_alone():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        mini = PuzzleJsonDb.get_by_attr(id=s["minis"][0])
        with patch("bot.core.puzzle_service.record_set_expected",
                   side_effect=ValueError("refused")):
            with pytest.raises(ValueError):
                await _service().set_expected_answers(
                    None, _hunt(), mini, 3, confirmed=True)
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


# --- Step 3, 6: delete_minis ---

async def test_delete_minis_ends_at_the_stored_value_minus_the_total_once():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)          # margin 2 over six
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        assert await _service().delete_minis(None, _hunt(), parent) == 5
        assert _stored(s["g"]) == 2
    finally:
        _cleanup(ids, groups)


# --- Step 3, 7 and 8: minis move between groups (examples D and E) ---

async def test_example_d_a_hand_set_group_gains_the_minis_when_their_parent_becomes_its_target():
    ids, groups = [], []
    try:
        parent = _puzzle(ids, "ExpDParent")
        hidden = _group(groups, "ExpDParent", parent, None, gtype=MINIMETA_GROUP_TYPE)
        _tag(hidden, parent, "target")
        for i in range(3):
            c = _puzzle(ids, f"ExpDC{i}")
            _exec("UPDATE puzzles SET parent_puzzle_id = %s WHERE id = %s", (parent, c))
            _tag(hidden, c, SUBPUZZLE_EDGE)
        r = _group(groups, "ExpDR", None, 4, gtype="Group")
        _tag(r, parent, "none")

        group = TagGroupJsonDb.get_by_attr(id=r)
        await _service().make_group_target(
            None, _hunt(), group, PuzzleJsonDb.get_by_attr(id=parent),
            new_type="Metapuzzle")

        assert _stored(r) == 7
        assert not _rows("SELECT id FROM tag_group WHERE id = %s", (hidden,))
    finally:
        _cleanup(ids, groups)


async def test_example_e_a_swap_takes_the_minis_off_the_groups_value_and_the_hidden_group_stores_none():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        z = PuzzleJsonDb.get_by_attr(id=s["z"])
        await _service().make_group_target(None, _hunt(), group, z, old_target="keep")

        assert _stored(s["g"]) == 2
        hidden = TagGroupJsonDb.get_minimeta_group(s["p"])
        assert hidden is not None and hidden.id != s["g"]
        assert hidden.expected_feeding_answers is None
    finally:
        _cleanup(ids, groups)


async def test_convert_back_to_a_plain_puzzle_leaves_the_stored_value_of_the_deleted_group_alone():
    """The group is deleted, so nothing is stored anywhere; the hidden group the
    minis land in stays at None."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await _service().convert_to_puzzle(None, _hunt(), parent)
        hidden = TagGroupJsonDb.get_minimeta_group(s["p"])
        assert hidden is not None and hidden.expected_feeding_answers is None
    finally:
        _cleanup(ids, groups)


# --- Every answer write: a hand-set Expect keeps its margin whenever a mini's
# own count changes (user, 2026-12-13: "Yes it should follow"). G is hand-set to
# 8 over minis giving 1+1+1+1+2 = 6; minis[4] expects two. ---

def _p(pid):
    return PuzzleJsonDb.get_by_attr(id=pid)


def _count(pid):
    return _p(pid).expected_answers


async def _solve_with_two(svc, mid):
    """The mini expecting two, solved with two answers (count stays 2)."""
    await svc.add_partial(None, _hunt(), _p(mid), "ONE")
    await svc.solve(None, _hunt(), _p(mid), "TWO")
    assert _p(mid).solved and _count(mid) == 2


async def test_unsolving_the_mini_expecting_two_takes_one_off_the_hand_set_value():
    """The user's example: 8 over 6; unsolve puts that mini's count back to 1, the
    minis give 5, Expect reads 7."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await _solve_with_two(svc, mid)
        assert _stored(s["g"]) == 8
        await svc.unsolve(None, _hunt(), _p(mid))
        assert _count(mid) == 1
        assert _stored(s["g"]) == 7
    finally:
        _cleanup(ids, groups)


async def test_a_solve_cut_short_lowers_the_hand_set_value_by_the_answers_given_up():
    """The cog's "Solve" after AnswerCountShort is solve(allow_short=True): the
    count becomes the answers recorded."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        mid = s["minis"][4]
        await _service().solve(None, _hunt(), _p(mid), "ONLY", allow_short=True)
        assert _count(mid) == 1
        assert _stored(s["g"]) == 7
    finally:
        _cleanup(ids, groups)


async def test_a_partial_past_an_undeclared_count_raises_the_hand_set_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        mid = s["minis"][0]                          # expects 1, not declared
        await _service().add_partial(None, _hunt(), _p(mid), "ONE")
        assert _count(mid) == 2
        assert _stored(s["g"]) == 9
    finally:
        _cleanup(ids, groups)


async def test_an_answer_added_to_a_solved_mini_raises_the_hand_set_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][0]
        await svc.solve(None, _hunt(), _p(mid), "ONE")
        assert _stored(s["g"]) == 8
        await svc.add_solution(None, _hunt(), _p(mid), "TWO")
        assert _count(mid) == 2
        assert _stored(s["g"]) == 9
    finally:
        _cleanup(ids, groups)


async def test_removing_and_editing_an_answer_keep_the_count_and_the_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await _solve_with_two(svc, mid)
        first, second = _p(mid).answers
        await svc.edit_answer(None, _hunt(), _p(mid), first.id, "UNO")
        assert _count(mid) == 2 and _stored(s["g"]) == 8
        await svc.remove_answer(None, _hunt(), _p(mid), second.id)
        assert not _p(mid).solved                    # reopened, count kept
        assert _count(mid) == 2 and _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def test_a_remove_that_heals_a_stored_count_moves_the_value_by_the_heal():
    """A row stored solved with fewer answers than its count (old data) is healed
    on load by any write: here the remove lowers 2 to 1."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await svc.solve(None, _hunt(), _p(mid), "ONLY", allow_short=True)
        assert _stored(s["g"]) == 7
        _exec("UPDATE puzzles SET expected_answers = 2 WHERE id = %s", (mid,))
        only = _p(mid).answers[0]
        await svc.remove_answer(None, _hunt(), _p(mid), only.id)
        assert _count(mid) == 1
        assert _stored(s["g"]) == 6
    finally:
        _cleanup(ids, groups)


async def test_changing_a_solved_single_answer_minis_answer_keeps_the_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][0]
        await svc.solve(None, _hunt(), _p(mid), "ONE")
        await svc.change_solution(None, _hunt(), _p(mid), "UNO")
        assert _count(mid) == 1 and _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def _op_unsolve_after_two(svc, minis):
    await _solve_with_two(svc, minis[4])
    await svc.unsolve(None, _hunt(), _p(minis[4]))


async def _op_solve_short(svc, minis):
    await svc.solve(None, _hunt(), _p(minis[4]), "ONLY", allow_short=True)


async def _op_partial_raise(svc, minis):
    await svc.add_partial(None, _hunt(), _p(minis[0]), "ONE")


async def _op_add_raise(svc, minis):
    await svc.solve(None, _hunt(), _p(minis[0]), "ONE")
    await svc.add_solution(None, _hunt(), _p(minis[0]), "TWO")


_OPS = [_op_unsolve_after_two, _op_solve_short, _op_partial_raise, _op_add_raise]


@pytest.mark.parametrize("op", _OPS, ids=lambda f: f.__name__)
async def test_with_nothing_stored_a_count_change_stores_nothing(op):
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=None)
        await op(_service(), s["minis"])
        assert _stored(s["g"]) is None
    finally:
        _cleanup(ids, groups)


@pytest.mark.parametrize("op", _OPS, ids=lambda f: f.__name__)
async def test_a_hidden_group_stores_nothing_when_a_count_changes(op):
    ids, groups = [], []
    try:
        parent = _puzzle(ids, "ExpHParent")
        hidden = _group(groups, "ExpHParent", parent, None, gtype=MINIMETA_GROUP_TYPE)
        _tag(hidden, parent, "target")
        minis = []
        for i, n in enumerate((1, 1, 1, 1, 2)):
            c = _puzzle(ids, f"ExpHC{i}", expected=n)
            _exec("UPDATE puzzles SET parent_puzzle_id = %s WHERE id = %s", (parent, c))
            _tag(hidden, c, SUBPUZZLE_EDGE)
            minis.append(c)
        await op(_service(), minis)
        # Read raw: the store's group reads leave hidden groups out.
        assert _rows("SELECT expected_feeding_answers FROM tag_group WHERE id = %s",
                     (hidden,)) == [(None,)]
    finally:
        _cleanup(ids, groups)


async def test_an_unsolve_that_commits_then_raises_sheet_refresh_error_still_moves_the_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await _solve_with_two(svc, mid)
        real_leave = svc._leave_solved

        async def leave_then_fail(*a, **kw):
            await real_leave(*a, **kw)               # the count is committed ...
            return [s["g"]], []                       # ... then a meta sheet fails

        svc._leave_solved = leave_then_fail
        with pytest.raises(SheetRefreshError):
            await svc.unsolve(None, _hunt(), _p(mid))
        assert _count(mid) == 1
        assert _stored(s["g"]) == 7
    finally:
        _cleanup(ids, groups)


async def test_an_unsolve_failing_before_its_commit_leaves_the_value_alone():
    """record_unsolve has already set the object's count to 1, but nothing was
    written: the value follows the stored count, not the object."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await _solve_with_two(svc, mid)
        svc._leave_solved = AsyncMock(side_effect=RuntimeError("before the commit"))
        with pytest.raises(RuntimeError):
            await svc.unsolve(None, _hunt(), _p(mid))
        assert _count(mid) == 2
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def test_solving_and_unsolving_a_plain_feeder_never_moves_the_value():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        await svc.solve(None, _hunt(), _p(s["z"]), "ZED")
        await svc.add_solution(None, _hunt(), _p(s["z"]), "ZEDTWO")
        assert _count(s["z"]) == 2
        await svc.unsolve(None, _hunt(), _p(s["z"]))
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)


async def test_a_failing_read_in_the_seam_never_hides_the_writes_own_error(caplog):
    """The unsolve commits, then a meta sheet fails; the seam's closing store read
    raises too. SheetRefreshError is what surfaces, and the miss is logged."""
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        svc = _service()
        mid = s["minis"][4]
        await _solve_with_two(svc, mid)
        real_leave = svc._leave_solved

        async def leave_then_fail(*a, **kw):
            await real_leave(*a, **kw)
            return [s["g"]], []

        svc._leave_solved = leave_then_fail
        real_read = PuzzleJsonDb.stored_expected_answers
        reads = []

        def read_then_fail(pid):
            reads.append(pid)
            if len(reads) > 1:
                raise RuntimeError("store gone")
            return real_read(pid)

        with patch("bot.core.puzzle_service.PuzzleJsonDb.stored_expected_answers",
                   side_effect=read_then_fail):
            with pytest.raises(SheetRefreshError):
                await svc.unsolve(None, _hunt(), _p(mid))
        assert len(reads) == 2
        assert f"hand-set Expect not shifted for mini {mid}" in caplog.text
        assert _count(mid) == 1                       # the write itself committed
    finally:
        _cleanup(ids, groups)


async def test_a_write_leaving_the_count_unchanged_never_reads_the_group():
    ids, groups = [], []
    try:
        s = _build(ids, groups, stored=8)
        mid = s["minis"][0]                           # expects 1
        with patch("bot.core.puzzle_service.TagGroupJsonDb",
                   wraps=TagGroupJsonDb) as dao:
            await _service().set_expected_answers(None, _hunt(), _p(mid), 1, confirmed=True)
        assert ((), {"id": s["g"]}) not in [tuple(c) for c in dao.get_by_attr.call_args_list]
        assert _stored(s["g"]) == 8
    finally:
        _cleanup(ids, groups)
