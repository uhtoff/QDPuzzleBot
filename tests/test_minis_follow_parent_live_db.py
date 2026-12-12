"""A parent's minis stay with it when it stops being a visible group's target.

Convert back (convert_to_puzzle), a target swap that keeps or deletes the old
target (make_group_target), and a convert to a targetless Group that demotes the
target (convert_to_type -> _teardown_group_target -> _demote_group_target). Each
of these breaks the link from the minis' group to the parent, so the minis must
be read BEFORE it is broken: get_children reads that link, and a mocked
get_children cannot show the order fault.

LIVE MySQL (puzzlebot_test), the REAL store. Discord is absent (guild None) and
so are Sheets (the bot has no GoogleSheets cog, so _gsheet_cog returns None);
only the notifier, a Discord seam, is a mock. Each test deletes its rows in
`finally`.
"""

import itertools
import time
from unittest.mock import AsyncMock, MagicMock

from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id, make_hunt

# Unique channel ids: tag_group.category_id is UNIQUE.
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


def _puzzle(name, parent=None, puzzle_type=None):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id, parent_puzzle_id, puzzle_type)"
        " VALUES (%s, %s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), parent, puzzle_type),
    )


def _tag(gid, pid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
          (gid, pid, edge))


def _service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None          # no Sheets: _gsheet_cog -> None
    svc = PuzzleService(bot)
    svc.notifier = MagicMock()               # Discord pins and the board push
    svc.notifier.board_changed = AsyncMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    return svc


def _build(ids, groups, *, group_type="Metapuzzle", member=True):
    """P targets visible group G; minis C1, C2 are `subpuzzle`-tagged into G;
    Z (when *member*) is a feeds member of G."""
    p = _puzzle("FollowP", puzzle_type="Minimeta"); ids.append(p)
    c1 = _puzzle("FollowC1", parent=p); ids.append(c1)
    c2 = _puzzle("FollowC2", parent=p); ids.append(c2)
    g = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("FollowG", live_hunt_id(), p, group_type, next(_channels)))
    groups.append(g)
    _tag(g, p, "target")
    _tag(g, c1, SUBPUZZLE_EDGE)
    _tag(g, c2, SUBPUZZLE_EDGE)
    z = None
    if member:
        z = _puzzle("FollowZ"); ids.append(z)
        _tag(g, z, "feeds")
    return dict(p=p, c1=c1, c2=c2, g=g, z=z)


def _cleanup(ids, groups):
    if not ids and not groups:
        return
    id_list = ", ".join(str(int(i)) for i in ids) or "0"
    group_list = ", ".join(str(int(i)) for i in groups) or "0"
    where_groups = (f"id IN ({group_list}) OR target_puzzle_id IN ({id_list})")
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
          f" OR tag_group_id IN (SELECT id FROM (SELECT id FROM tag_group WHERE {where_groups}) x)")
    _exec(f"DELETE FROM rollups WHERE tag_group_id IN"
          f" (SELECT id FROM (SELECT id FROM tag_group WHERE {where_groups}) x)")
    _exec(f"DELETE FROM tag_group WHERE {where_groups}")
    _exec(f"UPDATE puzzles SET parent_puzzle_id = NULL WHERE id IN ({id_list})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _hidden_groups_of(pid):
    return [r[0] for r in _rows(
        "SELECT id FROM tag_group WHERE type = %s AND target_puzzle_id = %s",
        (MINIMETA_GROUP_TYPE, pid))]


def _tag_rows(pid):
    return sorted(_rows("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (pid,)))


def _subpuzzles_into(gid):
    return [r[0] for r in _rows(
        "SELECT puzzle_id FROM tags WHERE tag_group_id = %s AND edge_type = %s",
        (gid, SUBPUZZLE_EDGE))]


def _exists(pid):
    return bool(_rows("SELECT id FROM puzzles WHERE id = %s", (pid,)))


def _assert_minis_in_one_hidden_group_of(s):
    hidden = _hidden_groups_of(s["p"])
    assert len(hidden) == 1, hidden
    for key in ("c1", "c2"):
        assert _tag_rows(s[key]) == [(hidden[0], SUBPUZZLE_EDGE)]
        assert PuzzleJsonDb.get_by_attr(id=s[key]).mini_of == s["p"]
    assert [c.id for c in PuzzleJsonDb.get_children(s["p"])] == [s["c1"], s["c2"]]
    assert _subpuzzles_into(s["g"]) == []


async def test_convert_back_keeps_the_minis_with_their_parent():
    ids, groups = [], []
    try:
        s = _build(ids, groups, member=False)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await _service().convert_to_puzzle(None, make_hunt(id=live_hunt_id()), parent)

        assert not _rows("SELECT id FROM tag_group WHERE id = %s", (s["g"],))
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)


async def test_a_swap_that_keeps_the_old_target_keeps_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        z = PuzzleJsonDb.get_by_attr(id=s["z"])
        await svc.make_group_target(None, make_hunt(id=live_hunt_id()), group, z,
                                    old_target="keep")

        assert TagGroupJsonDb.get_by_attr(id=s["g"]).target_puzzle_id == s["z"]
        assert PuzzleJsonDb.get_by_attr(id=s["c1"]).mini_of == s["p"]
        assert PuzzleJsonDb.get_children(s["z"]) == []
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)


async def test_a_swap_that_deletes_the_old_target_deletes_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        z = PuzzleJsonDb.get_by_attr(id=s["z"])
        _, _, deletion = await svc.make_group_target(
            None, make_hunt(id=live_hunt_id()), group, z, old_target="delete")

        assert deletion is not None
        for key in ("p", "c1", "c2"):
            assert not _exists(s[key]), key
        assert not _rows("SELECT id FROM tag_group WHERE target_puzzle_id = %s", (s["p"],))
        assert not _rows("SELECT id FROM tag_group WHERE hunt_id = %s AND type = %s"
                         " AND name = 'FollowP'", (live_hunt_id(), MINIMETA_GROUP_TYPE))
        assert PuzzleJsonDb.get_children(s["z"]) == []
        assert _subpuzzles_into(s["g"]) == []
        assert TagGroupJsonDb.get_by_attr(id=s["g"]).target_puzzle_id == s["z"]
    finally:
        _cleanup(ids, groups)


async def test_a_convert_to_group_that_demotes_the_target_keeps_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        # guild None: _target_is_bot_made answers False, so the teardown demotes
        # the target (_demote_group_target, no new target) instead of deleting it.
        await _service().convert_to_type(None, make_hunt(id=live_hunt_id()), parent, "Group")

        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        assert group.type == "Group" and not group.target_puzzle_id
        assert _exists(s["p"])
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)
