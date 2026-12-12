"""Migration 078: every mini gets a `subpuzzle` tag, every parent a Minimeta group.

LIVE MySQL (puzzlebot_test). Runs the real statements of 078_subpuzzle_tags.sql (via
migrate.split_statements) and the CHECK query from its header, each scoped to the
puzzles the test inserts (_scope), so other rows in the shared database are never
touched. Every test deletes its tags, groups and puzzles in `finally`.
"""

import itertools
import pathlib
import time

from bot.store import mydb
from migrate import split_statements
from tests.conftest import live_hunt_id

MIGRATION = pathlib.Path(__file__).resolve().parent.parent / "migrations" / "078_subpuzzle_tags.sql"

# Unique channel ids: tag_group.category_id is UNIQUE.
_channels = itertools.count(9_000_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _insert_puzzle(name, parent=None, puzzle_type=None, solve_time=None):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO puzzles (hunt_id, name, channel_id, parent_puzzle_id, puzzle_type, solve_time)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), parent, puzzle_type, solve_time),
    )
    pid = cur.lastrowid
    cur.close()
    mydb.commit()
    return pid


def _insert_group(target, type_):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("SubTestGroup", live_hunt_id(), target, type_, next(_channels)),
    )
    gid = cur.lastrowid
    cur.close()
    mydb.commit()
    return gid


def _cleanup(ids):
    id_list = ", ".join(str(int(i)) for i in ids)
    cur = mydb.cursor()
    cur.execute(
        f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
        f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
    )
    cur.execute(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    cur.execute(f"UPDATE puzzles SET parent_puzzle_id = NULL WHERE id IN ({id_list})")
    cur.execute(f"DELETE FROM puzzles WHERE id IN ({id_list})")
    cur.close()
    mydb.commit()


def _scope(stmt, ids):
    id_list = ", ".join(str(int(i)) for i in ids)
    if stmt.startswith("INSERT INTO `tag_group`"):
        column = "p.`id`"
    elif "g.`type` = 'Minimeta'" in stmt:
        column = "g.`target_puzzle_id`"
    else:
        column = "c.`id`"
    assert "WHERE" in stmt, stmt
    return f"{stmt} AND {column} IN ({id_list})"


def _run_migration(*ids):
    assert ids
    cur = mydb.cursor()
    statements = split_statements(MIGRATION.read_text(encoding="utf-8"))
    assert len(statements) == 3, statements
    for stmt in statements:
        cur.execute(_scope(stmt, ids))
    cur.close()
    mydb.commit()


def _check_query():
    lines = MIGRATION.read_text(encoding="utf-8").splitlines()
    start = lines.index("-- CHECK (expect no rows after applying, and at any later time until the column is dropped):")
    end = lines.index("-- END CHECK")
    return " ".join(line[2:].strip() for line in lines[start + 1 : end])


def _run_check(*ids):
    id_list = ", ".join(str(int(i)) for i in ids)
    query = _check_query()
    assert query.startswith("SELECT c.id FROM puzzles c") and "GROUP BY" in query
    query = query.replace("GROUP BY", f"WHERE c.id IN ({id_list}) GROUP BY", 1).rstrip(";")
    cur = mydb.cursor()
    cur.execute(query)
    rows = sorted(r[0] for r in cur.fetchall())
    cur.close()
    mydb.commit()
    return rows


def _groups_targeting(pid):
    cur = mydb.cursor()
    cur.execute(
        "SELECT id, type, name, hunt_id, category_id, status, solve_time FROM tag_group"
        " WHERE target_puzzle_id = %s",
        (pid,),
    )
    rows = cur.fetchall()
    cur.close()
    mydb.commit()
    return rows


def _tags(gid):
    cur = mydb.cursor()
    cur.execute("SELECT puzzle_id, edge_type FROM tags WHERE tag_group_id = %s", (gid,))
    rows = set(cur.fetchall())
    cur.close()
    mydb.commit()
    return rows


def _tags_of(pid):
    cur = mydb.cursor()
    cur.execute("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (pid,))
    rows = cur.fetchall()
    cur.close()
    mydb.commit()
    return rows


def test_parent_gets_minimeta_group_and_minis_get_subpuzzle_tags():
    ids = []
    try:
        p = _insert_puzzle("SubTestParent"); ids.append(p)
        c1 = _insert_puzzle("SubTestMini1", parent=p); ids.append(c1)
        c2 = _insert_puzzle("SubTestMini2", parent=p); ids.append(c2)
        p2 = _insert_puzzle("SubTestParent2"); ids.append(p2)
        c3 = _insert_puzzle("SubTestMini3", parent=p2); ids.append(c3)
        lone = _insert_puzzle("SubTestLone", puzzle_type="Minimeta"); ids.append(lone)
        assert _run_check(*ids) == sorted([c1, c2, c3])  # untagged minis are reported

        _run_migration(*ids)

        groups = _groups_targeting(p)
        assert len(groups) == 1
        gid, type_, name, hunt_id, category_id, status, solve_time = groups[0]
        assert (type_, name, hunt_id, status, solve_time) == (
            "Minimeta", "SubTestParent", live_hunt_id(), "active", None,
        )
        assert category_id is None  # a hidden group has no home
        assert _tags(gid) == {(p, "target"), (c1, "subpuzzle"), (c2, "subpuzzle")}
        groups2 = _groups_targeting(p2)
        assert len(groups2) == 1 and groups2[0][1] == "Minimeta"
        assert groups2[0][4] is None  # a second NULL under the UNIQUE key inserts too
        assert _tags(groups2[0][0]) == {(p2, "target"), (c3, "subpuzzle")}
        assert _groups_targeting(lone) == []
        for pid in (c1, c2, lone):
            assert [t for t in _tags_of(pid) if t[0] != gid] == []
        assert _tags_of(lone) == []
        assert _run_check(*ids) == []
    finally:
        _cleanup(ids)


def test_parent_already_a_target_keeps_its_group():
    ids = []
    try:
        x = _insert_puzzle("SubTestTarget"); ids.append(x)
        c1 = _insert_puzzle("SubTestMini1", parent=x); ids.append(c1)
        c2 = _insert_puzzle("SubTestMini2", parent=x); ids.append(c2)
        g = _insert_group(x, "Metapuzzle")

        _run_migration(*ids)

        groups = _groups_targeting(x)
        assert [(row[0], row[1]) for row in groups] == [(g, "Metapuzzle")]
        assert _tags_of(c1) == [(g, "subpuzzle")]
        assert _tags_of(c2) == [(g, "subpuzzle")]
        assert _run_check(*ids) == []
    finally:
        _cleanup(ids)


def test_rerun_is_harmless_and_picks_up_a_late_mini():
    ids = []
    try:
        p = _insert_puzzle("SubTestParent"); ids.append(p)
        c1 = _insert_puzzle("SubTestMini1", parent=p); ids.append(c1)
        _run_migration(*ids)
        c2 = _insert_puzzle("SubTestMini2", parent=p); ids.append(c2)
        assert _run_check(*ids) == [c2]

        _run_migration(*ids)

        groups = _groups_targeting(p)
        assert len(groups) == 1
        assert _tags(groups[0][0]) == {(p, "target"), (c1, "subpuzzle"), (c2, "subpuzzle")}
        assert _run_check(*ids) == []
    finally:
        _cleanup(ids)


def test_solved_parent_group_is_solved():
    ids = []
    try:
        solved_at = "2026-11-01 12:34:56"
        p = _insert_puzzle("SubTestParent", solve_time=solved_at); ids.append(p)
        c1 = _insert_puzzle("SubTestMini1", parent=p); ids.append(c1)

        _run_migration(*ids)

        (group,) = _groups_targeting(p)
        assert group[5] == "solved"
        assert group[6].strftime("%Y-%m-%d %H:%M:%S") == solved_at
    finally:
        _cleanup(ids)


def test_checking_query_reports_a_tag_pointing_at_the_wrong_parent():
    ids = []
    try:
        p = _insert_puzzle("SubTestParent"); ids.append(p)
        q = _insert_puzzle("SubTestOther"); ids.append(q)
        c = _insert_puzzle("SubTestMini", parent=p); ids.append(c)
        _run_migration(*ids)
        assert _run_check(*ids) == []

        cur = mydb.cursor()
        cur.execute("UPDATE puzzles SET parent_puzzle_id = %s WHERE id = %s", (q, c))
        cur.close()
        mydb.commit()

        assert _run_check(*ids) == [c]
    finally:
        _cleanup(ids)


def _group_check_query():
    lines = MIGRATION.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("-- GROUP CHECK ("))
    end = lines.index("-- END GROUP CHECK")
    body = [line for line in lines[start + 1 : end] if line.startswith("--     ")]
    return " ".join(line[2:].strip() for line in body)


def _run_group_check(*ids):
    """The GROUP CHECK query, scoped to groups targeting the test's own puzzles."""
    id_list = ", ".join(str(int(i)) for i in ids)
    query = _group_check_query().rstrip(";")
    assert query.startswith("SELECT 'no subpuzzle tag'") and query.count("UNION ALL") == 3
    cur = mydb.cursor()
    cur.execute(f"SELECT * FROM ({query}) q WHERE q.target_puzzle_id IN ({id_list})")
    rows = sorted(cur.fetchall())
    cur.close()
    mydb.commit()
    return rows


def test_mixed_state_uses_the_visible_group_and_never_adds_a_second_tag():
    """F5: P is targeted by a hidden group (lower id) and a visible one. C1 is already
    tagged into the visible group, C3 into the hidden one, C2 not at all. The migration
    leaves C1 and C3 with their one tag and puts C2 in the VISIBLE group, as
    _subpuzzle_group_for would."""
    ids = []
    try:
        p = _insert_puzzle("SubTestMixedParent"); ids.append(p)
        c1 = _insert_puzzle("SubTestMixed1", parent=p); ids.append(c1)
        c2 = _insert_puzzle("SubTestMixed2", parent=p); ids.append(c2)
        c3 = _insert_puzzle("SubTestMixed3", parent=p); ids.append(c3)
        hidden = _insert_group(p, "Minimeta")
        visible = _insert_group(p, "Metapuzzle")
        assert hidden < visible
        cur = mydb.cursor()
        cur.execute("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'subpuzzle')",
                    (visible, c1))
        cur.execute("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'subpuzzle')",
                    (hidden, c3))
        cur.close()
        mydb.commit()

        _run_migration(*ids)

        assert _tags_of(c1) == [(visible, "subpuzzle")]
        assert _tags_of(c2) == [(visible, "subpuzzle")]
        assert _tags_of(c3) == [(hidden, "subpuzzle")]
        assert sorted(row[0] for row in _groups_targeting(p)) == [hidden, visible]
    finally:
        _cleanup(ids)


def test_group_check_is_clean_after_a_run_and_reports_an_empty_hidden_group():
    """F6: the group-side CHECK returns nothing for a clean run, and reports a hidden
    group whose last subpuzzle tag is deleted."""
    ids = []
    try:
        p = _insert_puzzle("SubTestGroupCheckParent"); ids.append(p)
        c = _insert_puzzle("SubTestGroupCheckMini", parent=p); ids.append(c)
        x = _insert_puzzle("SubTestGroupCheckTarget"); ids.append(x)
        cx = _insert_puzzle("SubTestGroupCheckMiniX", parent=x); ids.append(cx)
        _insert_group(x, "Metapuzzle")

        _run_migration(*ids)
        assert _run_group_check(*ids) == []

        (group,) = _groups_targeting(p)
        cur = mydb.cursor()
        cur.execute("DELETE FROM tags WHERE puzzle_id = %s AND edge_type = 'subpuzzle'", (c,))
        cur.close()
        mydb.commit()

        assert _run_group_check(*ids) == [("no subpuzzle tag", group[0], p)]
    finally:
        _cleanup(ids)
