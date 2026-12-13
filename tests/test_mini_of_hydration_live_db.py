"""A mini's parent is worked out from its hidden `subpuzzle` tag.

LIVE MySQL (puzzlebot_test). The tag is the only record: migration 080 dropped the
`parent_puzzle_id` column these tests used to set to a value that disagreed with it.
"""

import itertools
import time

from bot.store import PuzzleJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id

_channels = itertools.count(9_200_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _puzzle(name, sheet=""):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id, google_sheet_id)"
        " VALUES (%s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), sheet),
    )


def _group(target, type_):
    return _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("MiniOfTestGroup", live_hunt_id(), target, type_, next(_channels)),
    )


def _tag(gid, pid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)", (gid, pid, edge))


def _cleanup(ids):
    if not ids:
        return
    id_list = ", ".join(str(int(i)) for i in ids)
    _exec(
        f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
        f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
    )
    _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _tag_rows(pid):
    cur = mydb.cursor()
    cur.execute("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (pid,))
    rows = set(cur.fetchall())
    cur.close()
    mydb.commit()
    return rows


def _load(pid):
    return PuzzleJsonDb.get_by_attr(id=pid)


def test_mini_of_comes_from_the_tag():
    ids = []
    try:
        p = _puzzle("MiniOfP"); ids.append(p)
        q = _puzzle("MiniOfQ"); ids.append(q)
        gp = _group(p, MINIMETA_GROUP_TYPE)
        c = _puzzle("MiniOfC"); ids.append(c)
        _tag(gp, c, SUBPUZZLE_EDGE)
        loaded = _load(c)
        assert loaded.mini_of == p and loaded.mini_group_id == gp
        assert loaded.tags == [] and loaded.tag_edges == {}
        for other in (p, q):
            assert _load(other).mini_of is None and _load(other).mini_group_id is None
    finally:
        _cleanup(ids)


def test_is_minimeta_and_get_children_come_from_tags():
    ids = []
    try:
        p = _puzzle("MiniMetaP"); ids.append(p)
        q = _puzzle("MiniMetaQ"); ids.append(q)
        gp = _group(p, MINIMETA_GROUP_TYPE)
        c1 = _puzzle("MiniMetaC1"); ids.append(c1)
        c2 = _puzzle("MiniMetaC2"); ids.append(c2)
        d = _puzzle("MiniMetaD"); ids.append(d)  # no tag: nobody's mini
        _tag(gp, c1, SUBPUZZLE_EDGE)
        _tag(gp, c2, SUBPUZZLE_EDGE)
        assert _load(p).is_minimeta is True
        assert _load(q).is_minimeta is False
        assert [c.id for c in PuzzleJsonDb.get_minis(p)] == [c1, c2]
        assert PuzzleJsonDb.get_minis(q) == []
        assert [c.id for c in PuzzleJsonDb.get_subpuzzle_members(gp)] == [c1, c2]
    finally:
        _cleanup(ids)


def test_a_mini_with_a_visible_tag_is_still_a_mini():
    ids = []
    try:
        p = _puzzle("VisTagP"); ids.append(p)
        q = _puzzle("VisTagQ"); ids.append(q)
        r = _puzzle("VisTagR"); ids.append(r)
        gp = _group(p, MINIMETA_GROUP_TYPE)
        gr = _group(r, "Metapuzzle")
        c = _puzzle("VisTagC"); ids.append(c)
        _tag(gp, c, SUBPUZZLE_EDGE)
        _tag(gr, c, "feeds")
        loaded = _load(c)
        assert loaded.mini_of == p
        assert loaded.tags == [gr]
        assert loaded.tag_edges == {gr: {"feeds"}}
    finally:
        _cleanup(ids)


def test_minis_of_a_visible_groups_target():
    ids = []
    try:
        x = _puzzle("VisGroupX"); ids.append(x)
        g = _group(x, "Metapuzzle")
        _tag(g, x, "target")
        c = _puzzle("VisGroupC"); ids.append(c)
        _tag(g, c, SUBPUZZLE_EDGE)
        loaded = _load(c)
        assert loaded.mini_of == x and loaded.mini_group_id == g
        lx = _load(x)
        assert lx.is_minimeta is True and lx.is_target is True
        assert c not in [pz.id for pz in PuzzleJsonDb.get_all_from_tag_group(g)]
    finally:
        _cleanup(ids)


def test_commit_keeps_the_tag_and_does_not_write_the_new_fields():
    ids = []
    try:
        p = _puzzle("CommitP"); ids.append(p)
        gp = _group(p, MINIMETA_GROUP_TYPE)
        c = _puzzle("CommitC"); ids.append(c)
        _tag(gp, c, SUBPUZZLE_EDGE)
        loaded = _load(c)
        loaded.mini_of = 999999
        loaded.name = "CommitC2"
        PuzzleJsonDb.commit(loaded)
        reloaded = _load(c)
        assert reloaded.name == "CommitC2"
        assert reloaded.mini_of == p
        assert _tag_rows(c) == {(gp, SUBPUZZLE_EDGE)}
    finally:
        _cleanup(ids)


def test_file_owner_and_top_level_lookup_skip_minis_by_tag():
    ids = []
    try:
        sheet = f"MiniOfSheet{next(_channels)}"
        # The mini is inserted FIRST so it has the lower id: only a working mini
        # filter (not ORDER BY id) makes get_file_owner return P.
        c = _puzzle("FileOwnerC", sheet=sheet); ids.append(c)
        p = _puzzle("FileOwnerP", sheet=sheet); ids.append(p)
        gp = _group(p, MINIMETA_GROUP_TYPE)
        _tag(gp, c, SUBPUZZLE_EDGE)
        assert PuzzleJsonDb.get_file_owner(sheet).id == p
        assert PuzzleJsonDb.find_top_level_by_name(live_hunt_id(), "FileOwnerC") is None
        assert PuzzleJsonDb.find_top_level_by_name(live_hunt_id(), "FileOwnerP").id == p
    finally:
        _cleanup(ids)


def test_move_subpuzzle_tag_moves_the_one_tag_and_never_leaves_two_or_none():
    """Review 2026-12-13, finding 1: a mini's tag moves in one statement. From
    group A to group B it ends with exactly one `subpuzzle` tag, in B, and its
    other tags are untouched; a mini with no tag gets one; moving it to where it
    already is changes nothing."""
    ids = []
    try:
        p = _puzzle("MoveP"); ids.append(p)
        q = _puzzle("MoveQ"); ids.append(q)
        r = _puzzle("MoveR"); ids.append(r)
        ga = _group(p, MINIMETA_GROUP_TYPE)
        gb = _group(q, MINIMETA_GROUP_TYPE)
        gr = _group(r, "Metapuzzle")
        c = _puzzle("MoveC"); ids.append(c)
        d = _puzzle("MoveD"); ids.append(d)          # no tag yet
        _tag(ga, c, SUBPUZZLE_EDGE)
        _tag(gr, c, "feeds")

        PuzzleJsonDb.move_subpuzzle_tag(c, gb)
        assert _tag_rows(c) == {(gb, SUBPUZZLE_EDGE), (gr, "feeds")}
        assert _load(c).mini_of == q

        PuzzleJsonDb.move_subpuzzle_tag(c, gb)       # already there
        assert _tag_rows(c) == {(gb, SUBPUZZLE_EDGE), (gr, "feeds")}

        PuzzleJsonDb.move_subpuzzle_tag(d, ga)       # had none
        assert _tag_rows(d) == {(ga, SUBPUZZLE_EDGE)}
        assert _load(d).mini_of == p
    finally:
        _cleanup(ids)
