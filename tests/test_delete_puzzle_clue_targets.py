"""Deleting a puzzle redraws the roll-up tables its clues were on.

A clue (evidence_items row) is deleted with its source puzzle (FK cascade), but
its row stayed on the target's table until that table was next redrawn: the
delete refreshed only the groups the puzzle was TAGGED onto, and a mini holds no
tag (nor does a puzzle whose clue went to a puzzle that became a target later).
Seen on the test site, 2026-12-13.

Mocked section: which groups are redrawn, how often. Live section (MySQL): the
parent's 'informs' tag when its minis' clues go.
"""
import asyncio
import itertools
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from tests.conftest import live_hunt_id, make_hunt, make_puzzle


def _svc():
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc._gsheet_cog = MagicMock(return_value=None)
    svc._safe_delete_channel = AsyncMock(return_value=True)
    svc.refresh_matching_tab_safe = AsyncMock()
    svc.refresh_target = AsyncMock()
    return svc


def _group(gid, target_puzzle_id):
    return SimpleNamespace(id=gid, target_puzzle_id=target_puzzle_id)


def _clue(source, target):
    return SimpleNamespace(source_puzzle_id=source, target_puzzle_id=target)


def _world(groups, clues, parent=None):
    """Patch the DAOs: groups by id and by target puzzle; clues by source."""
    pdb = MagicMock()
    pdb.get_minis.return_value = []
    pdb.get_by_attr.side_effect = lambda **kw: parent if kw.get("id") == getattr(parent, "id", None) else None
    tdb = MagicMock()

    def tg(**kw):
        for g in groups:
            if "id" in kw and g.id == kw["id"]:
                return g
            if "target_puzzle_id" in kw and g.target_puzzle_id == kw["target_puzzle_id"]:
                return g
        return None
    tdb.get_by_attr.side_effect = tg
    edb = MagicMock()
    edb.get_all.side_effect = lambda hid, source_puzzle_id=None, target_puzzle_id=None: [
        c for c in clues if c.source_puzzle_id == source_puzzle_id
        and (target_puzzle_id is None or c.target_puzzle_id == target_puzzle_id)]
    return (patch("bot.core.puzzle_service.PuzzleJsonDb", pdb),
            patch("bot.core.puzzle_service.TagGroupJsonDb", tdb),
            patch("bot.core.puzzle_service.EvidenceJsonDb", edb))


# --- deleting a whole group, and converting one to a bare Group -------------------
#
# Both delete the target and its minis in one go. A mini holds no tag onto the
# group its clue went to, so the per-tag refresh misses it: delete_round redrew
# none of those tables, and the convert redrew them once per mini.

def _target_with_minis_world():
    """Group 5's target (puzzle 1) has minis 10 and 11. Clues: both minis onto
    puzzle 50 (group 7's target), mini 11 onto puzzle 60 (group 8's), and the
    target itself onto puzzle 70 (group 9's)."""
    target = make_puzzle(id=1, name="Target", tags=[5], channel_id=0)
    minis = [make_puzzle(id=10, name="A", mini_of=1, tags=[], channel_id=0),
             make_puzzle(id=11, name="B", mini_of=1, tags=[], channel_id=0)]
    group = SimpleNamespace(id=5, name="G", target_puzzle_id=1, category_id=0,
                            google_sheet_id="")
    groups = [group, _group(7, 50), _group(8, 60), _group(9, 70)]
    clues = [_clue(10, 50), _clue(11, 50), _clue(11, 60), _clue(1, 70)]
    world = _world(groups, clues)
    pdb = world[0].new
    pdb.get_minis.side_effect = lambda pid: list(minis) if pid == 1 else []
    pdb.get_all_from_tag_group.return_value = [target]
    return target, group, world


def _whole_group_svc():
    svc = _svc()
    svc._drop_empty_minimeta_group = MagicMock()
    svc._shift_hand_set_expected = MagicMock()
    svc.refresh_header_links = AsyncMock()
    return svc


@pytest.mark.asyncio
async def test_deleting_a_group_redraws_each_clue_table_of_its_targets_minis_once():
    svc = _whole_group_svc()
    target, group, (p, t, e) = _target_with_minis_world()
    with p, t, e:
        await svc.delete_round(None, make_hunt(), group, keep_puzzles=True)
    # 7 holds a clue from EACH mini: once, not twice, and not never.
    assert sorted(_refreshed(svc)) == [7, 8, 9]


async def _convert_deleting_the_target(svc, world, group, target):
    """Change group 5 to a plain Group, deleting its target."""
    svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock(),
                             refresh_group_info=AsyncMock())
    svc.bulk_re_edge = AsyncMock(return_value="0 members")
    svc.set_source_mode = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc._safe_delete_channel = AsyncMock(return_value=True)
    svc._rehome_minis = MagicMock()
    svc._drop_given_group = MagicMock()
    group.category_id = 900
    target.is_target = True
    guild = MagicMock(categories=[MagicMock(id=900)])
    p, t, e = world
    with p, t, e:
        return await svc.convert_to_type(guild, make_hunt(), target, "Group",
                                         on_target="delete")


@pytest.mark.asyncio
async def test_converting_to_a_bare_group_redraws_each_clue_table_once():
    svc = _whole_group_svc()
    target, group, world = _target_with_minis_world()
    await _convert_deleting_the_target(svc, world, group, target)
    # 5 is the target's own group, as the target leaves it.
    assert sorted(_refreshed(svc)) == [5, 7, 8, 9]


@pytest.mark.asyncio
async def test_a_mini_that_cannot_be_deleted_keeps_its_parent():
    """A mini is never left with no parent (user, 2026-12-13). The parent's
    delete stops at the mini that failed, so the parent stays, with its minis,
    as a loose puzzle, and the reply says how to finish."""
    from bot.core.errors import SheetRefreshError

    svc = _whole_group_svc()
    target, group, world = _target_with_minis_world()
    real_delete = svc.delete_puzzle

    async def failing_delete(guild, hunt, puzzle, **kw):
        if puzzle.id == 10:
            raise RuntimeError("sheets down")
        return await real_delete(guild, hunt, puzzle, **kw)
    svc.delete_puzzle = AsyncMock(side_effect=failing_delete)
    with pytest.raises(SheetRefreshError, match="could not be fully deleted"):
        await _convert_deleting_the_target(svc, world, group, target)
    world[0].new.delete.assert_not_called()             # neither mini nor the parent
    assert (group.type, group.target_puzzle_id) == ("Group", 0)


async def _delete(svc, puzzle, world):
    p, t, e = world
    with p, t, e:
        return await svc.delete_puzzle(None, make_hunt(), puzzle, refresh_parent=False)


def _refreshed(svc):
    return [c.args[1].id for c in svc.refresh_target.await_args_list]


@pytest.mark.asyncio
async def test_a_minis_clue_target_group_is_redrawn_though_the_mini_holds_no_tag():
    svc = _svc()
    mini = make_puzzle(id=5, tags=[], channel_id=None, mini_of=1)
    parent = make_puzzle(id=1, tags=[], channel_id=None)
    world = _world([_group(70, 20), _group(71, 21)], [_clue(5, 20)], parent=parent)

    await _delete(svc, mini, world)

    assert _refreshed(svc) == [70]      # G (target 20) once; the other group untouched


@pytest.mark.asyncio
async def test_a_tagged_puzzle_is_redrawn_once_not_twice():
    svc = _svc()
    g = _group(70, 20)
    plain = make_puzzle(id=5, tags=[], channel_id=None)
    tagged = make_puzzle(id=6, tags=[70], channel_id=None)
    other = _group(71, 21)

    await _delete(svc, plain, _world([g, other], [_clue(5, 20)]))
    assert _refreshed(svc) == [70]

    svc.refresh_target.reset_mock()
    await _delete(svc, tagged, _world([g, other], [_clue(6, 20), _clue(6, 21)]))
    assert sorted(_refreshed(svc)) == [70, 71]      # 70 via its tag only, 71 via the clue


@pytest.mark.asyncio
async def test_a_clue_whose_target_has_no_group_is_skipped_quietly():
    svc = _svc()
    puzzle = make_puzzle(id=5, tags=[], channel_id=None)
    clues = [_clue(5, 99), _clue(5, None)]

    result = await _delete(svc, puzzle, _world([_group(70, 20)], clues))

    assert result is True
    svc.refresh_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_redraw_does_not_stop_the_next_and_surfaces_last():
    svc = _svc()
    puzzle = make_puzzle(id=5, tags=[], channel_id=None)
    world = _world([_group(70, 20), _group(71, 21)], [_clue(5, 20), _clue(5, 21)])

    async def refresh(hunt, group):
        if group.id == 70:
            raise RuntimeError("sheets down")
    svc.refresh_target = AsyncMock(side_effect=refresh)

    with pytest.raises(SheetRefreshError) as caught:
        await _delete(svc, puzzle, world)

    assert _refreshed(svc) == [70, 71]
    assert caught.value.failed_group_ids == [70]
    assert caught.value.channel_deleted is True


@pytest.mark.asyncio
async def test_a_puzzle_without_clues_redraws_nothing_extra():
    svc = _svc()
    puzzle = make_puzzle(id=5, tags=[70], channel_id=None)

    await _delete(svc, puzzle, _world([_group(70, 20)], []))

    assert _refreshed(svc) == [70]


# --- live store: the parent's 'informs' tag, and the batch --------------------

from bot.store import PuzzleJsonDb, mydb      # noqa: E402
from bot.store.tag_group_data import SUBPUZZLE_EDGE      # noqa: E402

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


def _live_service():
    svc = PuzzleServiceLive()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc._demote_tab_if_promoted = AsyncMock()
    svc.refresh_target = AsyncMock()
    return svc


def PuzzleServiceLive():
    from bot.core.puzzle_service import PuzzleService
    return PuzzleService(MagicMock())


def _build(hunt, label, minis=2):
    """Parent P (informs-tagged onto G), minis, and target T of group G."""
    def puzzle(name):
        return _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                     (hunt, f"{label}{name}", next(_channels)))
    parent, target = puzzle("Parent"), puzzle("T")
    mini_ids = [puzzle(f"M{i}") for i in range(minis)]
    g = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
              " VALUES (%s, %s, %s, 'Metapuzzle', %s, 'active')",
              (f"{label}G", hunt, target, next(_channels)))
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'target')",
          (g, target))
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'informs')",
          (g, parent))
    h = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
              " VALUES (%s, %s, %s, 'Minimeta', 'active')", (f"{label}H", hunt, parent))
    for m in mini_ids:
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (h, m, SUBPUZZLE_EDGE))
    return {"parent": parent, "target": target, "minis": mini_ids, "group": g, "hidden": h,
            "hunt": hunt}


def _clue_row(state, source):
    return _exec("INSERT INTO evidence_items (hunt_id, source_puzzle_id, target_puzzle_id, note, created_at)"
                 " VALUES (%s, %s, %s, 'c', NOW())", (state["hunt"], source, state["target"]))


def _informs(state):
    return _rows("SELECT 1 FROM tags WHERE tag_group_id = %s AND puzzle_id = %s"
                 " AND edge_type = 'informs'", (state["group"], state["parent"]))


def _cleanup(state):
    ids = [state["parent"], state["target"], *state["minis"]]
    marks = ", ".join(str(int(i)) for i in ids)
    _exec(f"DELETE FROM evidence_items WHERE source_puzzle_id IN ({marks})")
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({marks})")
    _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({marks})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({marks})")


def test_parent_keeps_informs_until_its_last_minis_clue_on_the_target_goes():
    hunt = make_hunt(id=live_hunt_id())
    state = _build(hunt.id, "CtA")
    try:
        a, b = state["minis"]
        _clue_row(state, a)
        _clue_row(state, b)
        svc = _live_service()

        asyncio.run(svc.delete_puzzle(None, hunt, PuzzleJsonDb.get_by_attr(id=a)))
        assert len(_informs(state)) == 1            # B's clue is still on T
        assert _refreshed(svc).count(state["group"]) == 1  # G redrawn for A's clue, once

        svc.refresh_target.reset_mock()
        asyncio.run(svc.delete_puzzle(None, hunt, PuzzleJsonDb.get_by_attr(id=b)))
        assert _informs(state) == []                # nothing of Parent's is on T now
        assert state["group"] in _refreshed(svc)    # untag_from redrew it
        assert _refreshed(svc).count(state["group"]) == 1
    finally:
        _cleanup(state)


def test_parent_keeps_informs_while_its_own_clue_is_on_the_target():
    hunt = make_hunt(id=live_hunt_id())
    state = _build(hunt.id, "CtB")
    try:
        a, b = state["minis"]
        _clue_row(state, a)
        _clue_row(state, b)
        _clue_row(state, state["parent"])
        svc = _live_service()

        for mini in (a, b):
            asyncio.run(svc.delete_puzzle(None, hunt, PuzzleJsonDb.get_by_attr(id=mini)))

        assert len(_informs(state)) == 1
    finally:
        _cleanup(state)


def test_delete_minis_redraws_a_shared_clue_target_once_and_ends_as_one_by_one():
    hunt = make_hunt(id=live_hunt_id())
    batch = _build(hunt.id, "CtC", minis=3)
    single = _build(hunt.id, "CtD", minis=3)
    try:
        for state in (batch, single):
            for m in state["minis"]:
                _clue_row(state, m)
        svc_a, svc_b = _live_service(), _live_service()

        deleted = asyncio.run(svc_a.delete_minis(
            None, hunt, PuzzleJsonDb.get_by_attr(id=batch["parent"])))
        for m in single["minis"]:
            asyncio.run(svc_b.delete_puzzle(None, hunt, PuzzleJsonDb.get_by_attr(id=m)))

        assert deleted == 3
        assert _refreshed(svc_a).count(batch["group"]) == 1       # not three times
        for state in (batch, single):
            assert _informs(state) == []
            assert _rows("SELECT id FROM evidence_items WHERE target_puzzle_id = %s",
                         (state["target"],)) == []
    finally:
        _cleanup(batch)
        _cleanup(single)
