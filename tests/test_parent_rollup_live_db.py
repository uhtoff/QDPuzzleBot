"""A hidden group's `rollups` row goes with the group.

remove_minimeta (and every other path that drops a parent's hidden Minimeta group)
does no rollup delete of its own: it relies on the rollups.tag_group_id foreign key
cascading. LIVE MySQL (puzzlebot_test); the test's own rows are deleted in `finally`.
"""

import itertools
import time

from bot.store import TagGroupJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id

_channels = itertools.count(9_300_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _count(sql, params):
    cur = mydb.cursor()
    cur.execute(sql, params)
    n = cur.fetchone()[0]
    cur.close()
    mydb.commit()
    return n


def test_deleting_a_hidden_group_removes_its_rollups_row():
    hunt = live_hunt_id()
    puzzles = []
    try:
        p = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                  (hunt, "RollupCascadeP", next(_channels)))
        puzzles.append(p)
        c = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                  (hunt, "RollupCascadeC", next(_channels)))
        puzzles.append(c)
        h = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
                  " VALUES (%s, %s, %s, %s, 'active')",
                  ("RollupCascadeP", hunt, p, MINIMETA_GROUP_TYPE))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (h, c, SUBPUZZLE_EDGE))
        _exec("INSERT INTO rollups (hunt_id, tag_group_id, last_ok) VALUES (%s, %s, 0)",
              (hunt, h))
        assert _count("SELECT COUNT(*) FROM rollups WHERE tag_group_id = %s", (h,)) == 1

        TagGroupJsonDb.delete(h)

        assert _count("SELECT COUNT(*) FROM rollups WHERE tag_group_id = %s", (h,)) == 0
        assert _count("SELECT COUNT(*) FROM tag_group WHERE id = %s", (h,)) == 0
    finally:
        if puzzles:
            ids = ", ".join(str(int(i)) for i in puzzles)
            _exec(f"DELETE FROM tags WHERE puzzle_id IN ({ids})")
            _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({ids})")
            _exec(f"DELETE FROM puzzles WHERE id IN ({ids})")


def test_a_hidden_groups_rollup_badges_its_puzzle_not_the_board():
    """The two web reads of `rollups`: a hidden group's row is the parent puzzle's
    stale badge (keyed by the group's target) and never a group badge; a visible
    group's row is a group badge and never a puzzle's."""
    import asyncio
    from bot.web import data

    hunt = live_hunt_id()
    puzzles = []
    try:
        p = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                  (hunt, "RollupBadgeP", next(_channels)))
        puzzles.append(p)
        c = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                  (hunt, "RollupBadgeC", next(_channels)))
        puzzles.append(c)
        x = _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                  (hunt, "RollupBadgeX", next(_channels)))
        puzzles.append(x)
        h = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, status)"
                  " VALUES (%s, %s, %s, %s, 'active')",
                  ("RollupBadgeP", hunt, p, MINIMETA_GROUP_TYPE))
        g = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
                  " VALUES (%s, %s, %s, 'Metapuzzle', %s, 'active')",
                  ("RollupBadgeG", hunt, x, next(_channels)))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (h, c, SUBPUZZLE_EDGE))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'target')",
              (g, x))
        _exec("INSERT INTO rollups (hunt_id, tag_group_id, last_ok, last_error)"
              " VALUES (%s, %s, 0, 'hidden down')", (hunt, h))
        _exec("INSERT INTO rollups (hunt_id, tag_group_id, last_ok, last_error)"
              " VALUES (%s, %s, 0, 'visible down')", (hunt, g))

        badges = asyncio.run(data.get_rollups_by_tag_group(hunt))
        assert h not in badges
        assert badges[g]["error"] == "visible down"

        hunt_row = asyncio.run(data.fetch_one("SELECT * FROM hunts WHERE id = %s", (hunt,)))
        board = {q["id"]: q for q in asyncio.run(data.get_hunt_puzzles(hunt_row, None))
                 if q["id"] in (p, x)}
        assert board[p].get("rollup_stale") is True
        assert board[p].get("rollup_error") == "hidden down"
        assert not board[x].get("rollup_stale")
        assert board[x].get("rollup_error") is None
    finally:
        if puzzles:
            ids = ", ".join(str(int(i)) for i in puzzles)
            _exec(f"DELETE FROM tags WHERE puzzle_id IN ({ids})")
            _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({ids})")
            _exec(f"DELETE FROM puzzles WHERE id IN ({ids})")
