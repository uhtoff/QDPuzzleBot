"""delete_minis leaves a puzzle exactly as deleting its minis one at a time would.

LIVE MySQL (puzzlebot_test); the test's own rows are deleted in `finally`. Two
identical states are built (a parent that is the target of visible group G, with
two minis tagged `subpuzzle` into G and a feeder Y tagged `feeds`); one is cleared
with delete_minis, the other with delete_mini on each mini in turn. Both must end
with the same group rows and tags, and neither may demote the tab.
"""

import asyncio
import itertools
import time
from unittest.mock import AsyncMock, MagicMock

from bot.core.puzzle_service import PuzzleService
from bot.store import PuzzleJsonDb, mydb
from bot.store.tag_group_data import SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id, make_hunt

_channels = itertools.count(9_400_000_000_000 + int(time.time()) % 1_000_000 * 1000)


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


def _build(hunt, label):
    """parent (target of group G), minis M1 and M2 and feeder Y; returns the ids."""
    def puzzle(name):
        return _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                     (hunt, f"{label}{name}", next(_channels)))
    parent, m1, m2, y = puzzle("Parent"), puzzle("M1"), puzzle("M2"), puzzle("Y")
    g = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
              " VALUES (%s, %s, %s, 'Metapuzzle', %s, 'active')",
              (f"{label}G", hunt, parent, next(_channels)))
    for pid, edge in ((parent, "target"), (m1, SUBPUZZLE_EDGE), (m2, SUBPUZZLE_EDGE), (y, "feeds")):
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (g, pid, edge))
    return {"parent": parent, "minis": [m1, m2], "y": y, "group": g}


def _snapshot(state, label):
    """Group rows and tags around the parent, by name so two states compare."""
    ids = [state["parent"], *state["minis"], state["y"]]
    marks = ", ".join(["%s"] * len(ids))
    strip = lambda name: name.removeprefix(label)  # noqa: E731
    groups = sorted((strip(n), t, strip(pn)) for n, t, pn in _rows(
        "SELECT g.name, g.type, p.name FROM tag_group g"
        " JOIN puzzles p ON p.id = g.target_puzzle_id"
        f" WHERE g.target_puzzle_id IN ({marks})", ids))
    tags = sorted((strip(gn), strip(pn), e) for gn, pn, e in _rows(
        "SELECT g.name, p.name, t.edge_type FROM tags t"
        " JOIN tag_group g ON g.id = t.tag_group_id"
        " JOIN puzzles p ON p.id = t.puzzle_id"
        f" WHERE t.puzzle_id IN ({marks})", ids))
    puzzles = sorted(strip(n) for (n,) in _rows(
        f"SELECT name FROM puzzles WHERE id IN ({marks})", ids))
    return {"groups": groups, "tags": tags, "puzzles": puzzles}


def _service():
    svc = PuzzleService(MagicMock())
    svc._gsheet_cog = MagicMock(return_value=None)
    svc._demote_tab_if_promoted = AsyncMock()
    svc.refresh_target = AsyncMock()
    return svc


def _cleanup(states):
    ids = [i for s in states for i in (s["parent"], *s["minis"], s["y"])]
    marks = ", ".join(str(int(i)) for i in ids)
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({marks})")
    _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({marks})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({marks})")


def test_delete_minis_equals_deleting_each_mini_in_turn():
    hunt_id = live_hunt_id()
    hunt = make_hunt(id=hunt_id)
    built = []
    try:
        all_at_once = _build(hunt_id, "DmA")
        built.append(all_at_once)
        one_by_one = _build(hunt_id, "DmB")
        built.append(one_by_one)

        svc_a = _service()
        parent_a = PuzzleJsonDb.get_by_attr(id=all_at_once["parent"])
        assert asyncio.run(svc_a.delete_minis(None, hunt, parent_a)) == 2

        svc_b = _service()
        for mini_id in one_by_one["minis"]:
            mini = PuzzleJsonDb.get_by_attr(id=mini_id)
            asyncio.run(svc_b.delete_mini(None, hunt, mini))

        after_a = _snapshot(all_at_once, "DmA")
        after_b = _snapshot(one_by_one, "DmB")
        assert after_a == after_b
        # The state itself, not only that the two agree: G stays, with the parent as
        # its target and Y on it; the minis are gone.
        assert after_a["groups"] == [("G", "Metapuzzle", "Parent")]
        assert after_a["tags"] == [("G", "Parent", "target"), ("G", "Y", "feeds")]
        assert after_a["puzzles"] == ["Parent", "Y"]
        # The parent is G's target: its tab stays promoted either way.
        svc_a._demote_tab_if_promoted.assert_not_awaited()
        svc_b._demote_tab_if_promoted.assert_not_awaited()
        svc_a.refresh_target.assert_awaited_once()
    finally:
        if built:
            _cleanup(built)


def test_an_unpromoted_parents_hidden_group_goes_with_its_minis():
    hunt_id = live_hunt_id()
    hunt = make_hunt(id=hunt_id)
    parent = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                   (hunt_id, "DmHiddenParent", next(_channels)))
    minis = [_exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                   (hunt_id, f"DmHiddenM{i}", next(_channels))) for i in range(3)]
    state = {"parent": parent, "minis": minis, "y": parent}
    try:
        h = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
                  " VALUES (%s, %s, %s, 'Minimeta', 'active')", ("DmHiddenParent", hunt_id, parent))
        for mini in minis:
            _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
                  (h, mini, SUBPUZZLE_EDGE))
        svc = _service()

        deleted = asyncio.run(svc.delete_minis(
            None, hunt, PuzzleJsonDb.get_by_attr(id=parent)))

        assert deleted == 3
        assert _rows("SELECT id FROM tag_group WHERE id = %s", (h,)) == []
        assert _rows("SELECT id FROM puzzles WHERE id IN (%s, %s, %s)", tuple(minis)) == []
        svc._demote_tab_if_promoted.assert_awaited_once()
        svc.refresh_target.assert_not_awaited()
    finally:
        _cleanup([state])


# --- F1: a Sheets failure settling the parent surfaces, last, after the DB work ---

def _hidden_parent(hunt_id, label, count):
    parent = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                   (hunt_id, f"{label}Parent", next(_channels)))
    minis = [_exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                   (hunt_id, f"{label}M{i}", next(_channels))) for i in range(count)]
    h = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
              " VALUES (%s, %s, %s, 'Minimeta', 'active')", (f"{label}Parent", hunt_id, parent))
    for mini in minis:
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (h, mini, SUBPUZZLE_EDGE))
    return {"parent": parent, "minis": minis, "y": parent, "group": h}


def test_delete_mini_with_a_failing_parent_rollup_refresh_still_deletes_and_surfaces():
    import pytest
    from bot.core.errors import SheetRefreshError
    hunt_id = live_hunt_id()
    hunt = make_hunt(id=hunt_id)
    state = _build(hunt_id, "DmF1a")
    try:
        svc = _service()
        svc.refresh_target = AsyncMock(side_effect=RuntimeError("sheets down"))
        mini = PuzzleJsonDb.get_by_attr(id=state["minis"][0])

        with pytest.raises(SheetRefreshError) as caught:
            asyncio.run(svc.delete_mini(None, hunt, mini))

        assert caught.value.failed_group_ids == [state["group"]]
        assert _rows("SELECT id FROM puzzles WHERE id = %s", (state["minis"][0],)) == []
        assert len(_rows("SELECT id FROM puzzles WHERE id = %s", (state["minis"][1],))) == 1
    finally:
        _cleanup([state])


def test_last_mini_of_an_unpromoted_parent_with_a_failing_demote_surfaces():
    import pytest
    from bot.core.errors import SheetRefreshError
    hunt_id = live_hunt_id()
    hunt = make_hunt(id=hunt_id)
    state = _hidden_parent(hunt_id, "DmF1b", 1)
    try:
        svc = _service()
        svc._demote_tab_if_promoted = AsyncMock(side_effect=RuntimeError("sheets down"))
        mini = PuzzleJsonDb.get_by_attr(id=state["minis"][0])

        with pytest.raises(SheetRefreshError) as caught:
            asyncio.run(svc.delete_mini(None, hunt, mini))

        # The group and its roll-up row went with the mini: only this error records it.
        assert caught.value.stale_target_tab_ids == [state["parent"]]
        assert _rows("SELECT id FROM tag_group WHERE id = %s", (state["group"],)) == []
        assert _rows("SELECT id FROM puzzles WHERE id = %s", (state["minis"][0],)) == []
    finally:
        _cleanup([state])


def test_delete_minis_with_a_failing_final_settle_deletes_all_and_surfaces():
    import pytest
    from bot.core.errors import SheetRefreshError
    hunt_id = live_hunt_id()
    hunt = make_hunt(id=hunt_id)
    state = _build(hunt_id, "DmF1c")
    try:
        svc = _service()
        svc.refresh_target = AsyncMock(side_effect=RuntimeError("sheets down"))
        parent = PuzzleJsonDb.get_by_attr(id=state["parent"])

        with pytest.raises(SheetRefreshError) as caught:
            asyncio.run(svc.delete_minis(None, hunt, parent))

        assert caught.value.deleted == 2
        assert caught.value.failed_group_ids == [state["group"]]
        assert _rows("SELECT id FROM puzzles WHERE id IN (%s, %s)", tuple(state["minis"])) == []
    finally:
        _cleanup([state])
