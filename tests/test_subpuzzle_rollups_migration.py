"""Migration 079: roll-up rows keyed by group; hidden groups tidied and in step.

LIVE MySQL (puzzlebot_test). Runs the real statements of 079_subpuzzle_rollups.sql (via
migrate.split_statements) and the CHECK query from its header, each scoped to the puzzles
the test inserts, so other rows in the shared database are never touched. Every test
deletes its rows in `finally`.
"""

import itertools
import pathlib
import time

from bot.store import mydb
from migrate import split_statements
from tests.conftest import live_hunt_id

MIGRATION = pathlib.Path(__file__).resolve().parent.parent / "migrations" / "079_subpuzzle_rollups.sql"

_channels = itertools.count(9_100_000_000_000 + int(time.time()) % 1_000_000 * 1000)

# The column each statement is scoped by, in file order.
_SCOPE_COLUMNS = [
    "h.`target_puzzle_id`",  # 1 merge mixed state
    "g.`target_puzzle_id`",  # 2a delete their tags rows
    "g.`target_puzzle_id`",  # 2b delete the groups
    "r.`target_puzzle_id`",  # 3a drop puzzle-keyed rows
    "r.`target_puzzle_id`",  # 3b move puzzle-keyed rows
    "g.`target_puzzle_id`",  # 4 name and status
]


def _q(sql, args=()):
    cur = mydb.cursor()
    cur.execute(sql, args)
    rows = cur.fetchall() if cur.description else None
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return rows if rows is not None else last


def _puzzle(name, solve_time=None, solved=None):
    if solved is None:
        solved = solve_time is not None
    return _q(
        "INSERT INTO puzzles (hunt_id, name, channel_id, solve_time, solved) VALUES (%s, %s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), solve_time, int(solved)),
    )


def _group(target, type_, name="M79Group", status="active", solve_time=None):
    return _q(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status, solve_time)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (name, live_hunt_id(), target, type_, next(_channels) if type_ != "Minimeta" else None, status, solve_time),
    )


def _tag(group, puzzle, edge):
    _q("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)", (group, puzzle, edge))


def _hidden_group_with_mini(parent):
    """A hidden group on `parent` with a target tag and one mini; returns (group, mini)."""
    mini = _puzzle("M79Mini")
    g = _group(parent, "Minimeta")
    _tag(g, parent, "target")
    _tag(g, mini, "subpuzzle")
    return g, mini


def _rollup(group=None, puzzle=None, last_ok=1, last_error=None, tab=None):
    return _q(
        "INSERT INTO rollups (hunt_id, tag_group_id, target_puzzle_id, last_ok, last_error, tab_page_id)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (live_hunt_id(), group, puzzle, last_ok, last_error, tab),
    )


def _rollups_for(*puzzle_ids):
    """Every rollups row that belongs to these puzzles, by key or by group."""
    id_list = ", ".join(str(int(i)) for i in puzzle_ids)
    return _q(
        "SELECT r.tag_group_id, r.target_puzzle_id, r.last_ok, r.last_error, r.tab_page_id FROM rollups r"
        f" WHERE r.target_puzzle_id IN ({id_list})"
        f" OR r.tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
        " ORDER BY r.tag_group_id, r.id"
    )


def _cleanup(ids):
    id_list = ", ".join(str(int(i)) for i in ids)
    _q(
        f"DELETE FROM rollups WHERE target_puzzle_id IN ({id_list})"
        f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
    )
    _q(
        f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
        f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
    )
    _q(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    _q(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _run_migration(*ids, only=None, skip=()):
    id_list = ", ".join(str(int(i)) for i in ids)
    statements = split_statements(MIGRATION.read_text(encoding="utf-8"))
    assert len(statements) == len(_SCOPE_COLUMNS), statements
    for i, (stmt, column) in enumerate(zip(statements, _SCOPE_COLUMNS)):
        if i not in skip and (only is None or i == only):
            _q(f"{stmt} AND {column} IN ({id_list})")


def _check(*ids):
    lines = MIGRATION.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("-- CHECK ("))
    end = lines.index("-- END CHECK")
    query = " ".join(line[2:].strip() for line in lines[start + 1 : end]).rstrip(";")
    id_list = ", ".join(str(int(i)) for i in ids)
    rows = _q(f"SELECT problem, puzzle_id FROM ({query}) c WHERE c.puzzle_id IN ({id_list}) ORDER BY 1, 2")
    return rows


def _group_ids(pid):
    return [r[0] for r in _q("SELECT id FROM tag_group WHERE target_puzzle_id = %s ORDER BY id", (pid,))]


def test_a_parents_rollup_row_moves_to_its_hidden_group():
    ids = []
    try:
        p = _puzzle("M79Parent"); ids.append(p)
        h, mini = _hidden_group_with_mini(p); ids.append(mini)
        _rollup(puzzle=p, last_ok=0, last_error="x", tab=42)
        assert ("rollup without group", p) in _check(*ids)

        _run_migration(*ids)

        assert _rollups_for(*ids) == [(h, None, 0, "x", 42)]
        assert _check(*ids) == []
    finally:
        _cleanup(ids)


def test_a_visible_targets_puzzle_keyed_row_is_dropped_or_moved():
    ids = []
    try:
        x = _puzzle("M79X"); ids.append(x)
        y = _puzzle("M79Y"); ids.append(y)
        # X: visible group G with a group row AND a puzzle-keyed row; Y: a later visible
        # group G2 plus a hidden group; only a puzzle-keyed row.
        g = _group(x, "Metapuzzle")
        mx = _puzzle("M79MiniX"); ids.append(mx); _tag(g, mx, "subpuzzle")
        _rollup(group=g, last_ok=1, last_error="keep", tab=7)
        _rollup(puzzle=x, last_ok=0, last_error="drop", tab=8)
        h2 = _group(y, "Minimeta")  # lower id than the visible group below
        g2 = _group(y, "Metapuzzle")
        g3 = _group(y, "Metapuzzle")  # a second visible group: the lowest id wins
        assert g3 > g2
        my = _puzzle("M79MiniY"); ids.append(my); _tag(g2, my, "subpuzzle")
        _rollup(puzzle=y, last_ok=0, last_error="move", tab=9)

        _run_migration(*ids)

        assert _rollups_for(x) == [(g, None, 1, "keep", 7)]
        assert _rollups_for(y) == [(g2, None, 0, "move", 9)]  # lowest id among the visible groups
        assert h2 not in _group_ids(y)
    finally:
        _cleanup(ids)


def test_rerun_moves_a_late_puzzle_keyed_row():
    ids = []
    try:
        p = _puzzle("M79Parent"); ids.append(p)
        h, mini = _hidden_group_with_mini(p); ids.append(mini)
        _rollup(group=h, last_ok=1, last_error="group row")
        _run_migration(*ids)
        assert _check(*ids) == []

        _rollup(puzzle=p, last_ok=0, last_error="late")  # the previous code, still serving
        assert ("rollup without group", p) in _check(*ids)
        _run_migration(*ids)

        assert _check(*ids) == []
        assert _rollups_for(p) == [(h, None, 1, "group row", None)]
    finally:
        _cleanup(ids)


def test_empty_and_orphan_hidden_groups_go():
    ids = []
    try:
        e = _puzzle("M79Empty"); ids.append(e)
        ge = _group(e, "Minimeta"); _tag(ge, e, "target")
        gone = _q("SELECT COALESCE(MAX(id), 0) + 1000000 FROM puzzles")[0][0]
        ids.append(gone)
        go = _group(gone, "Minimeta"); _tag(go, e, "target")  # a target tag, no puzzle behind the group
        p = _puzzle("M79Parent"); ids.append(p)
        h, mini = _hidden_group_with_mini(p); ids.append(mini)

        # The explicit tags delete (statement 2a) on its own: the local database cascades,
        # so its own effect is what proves it load-bearing.
        _run_migration(*ids, only=1)
        assert _q("SELECT COUNT(*) FROM tags WHERE tag_group_id IN (%s, %s)", (ge, go)) == [(0,)]
        assert _group_ids(e) == [ge] and _group_ids(gone) == [go]
        assert len(_q("SELECT id FROM tags WHERE tag_group_id = %s", (h,))) == 2

        _run_migration(*ids)

        assert _group_ids(e) == [] and _group_ids(gone) == []
        assert _group_ids(p) == [h]
        assert sorted(_q("SELECT puzzle_id, edge_type FROM tags WHERE tag_group_id = %s", (h,))) == sorted(
            [(p, "target"), (mini, "subpuzzle")]
        )
    finally:
        _cleanup(ids)


def test_mixed_state_is_merged():
    ids = []
    try:
        x = _puzzle("M79X"); ids.append(x)
        h = _group(x, "Minimeta"); _tag(h, x, "target")
        c = _puzzle("M79MiniC"); ids.append(c); _tag(h, c, "subpuzzle")
        g = _group(x, "Metapuzzle"); _tag(g, x, "target")
        _rollup(puzzle=x, last_ok=0, last_error="p", tab=5)
        assert ("hidden and visible group", x) in _check(*ids)

        _run_migration(*ids)

        assert _q("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (c,)) == [(g, "subpuzzle")]
        assert _group_ids(x) == [g]
        assert _rollups_for(x) == [(g, None, 0, "p", 5)]
        assert _check(*ids) == []
    finally:
        _cleanup(ids)


def test_hidden_group_name_and_status_follow_the_puzzle():
    ids = []
    try:
        solved_at = "2026-01-02 03:04:05"
        p = _puzzle("M79New", solve_time=solved_at); ids.append(p)
        h, mini = _hidden_group_with_mini(p); ids.append(mini)
        _q("UPDATE tag_group SET name = 'Old', status = 'active', solve_time = NULL WHERE id = %s", (h,))
        p2 = _puzzle("M79Open"); ids.append(p2)
        h2, mini2 = _hidden_group_with_mini(p2); ids.append(mini2)
        _q("UPDATE tag_group SET name = 'Old2', status = 'solved', solve_time = '2026-01-01 00:00:00' WHERE id = %s", (h2,))
        # A visible group is never renamed.
        v = _puzzle("M79Vis"); ids.append(v)
        gv = _group(v, "Metapuzzle", name="Keep me")
        mv = _puzzle("M79MiniV"); ids.append(mv); _tag(gv, mv, "subpuzzle")
        assert [r[0] for r in _check(*ids)] == ["hidden group out of step", "hidden group out of step"]

        _run_migration(*ids)

        row = _q("SELECT name, status, solve_time FROM tag_group WHERE id = %s", (h,))[0]
        assert (row[0], row[1], str(row[2])) == ("M79New", "solved", solved_at)
        assert _q("SELECT name, status, solve_time FROM tag_group WHERE id = %s", (h2,)) == [("M79Open", "active", None)]
        assert _q("SELECT name FROM tag_group WHERE id = %s", (gv,)) == [("Keep me",)]
        assert _check(*ids) == []
    finally:
        _cleanup(ids)


def test_a_solved_puzzle_without_a_solve_time_makes_its_hidden_group_solved():
    ids = []
    try:
        p = _puzzle("M79Legacy", solved=True); ids.append(p)  # solved = 1, solve_time NULL
        h, mini = _hidden_group_with_mini(p); ids.append(mini)
        _q("UPDATE tag_group SET name = 'M79Legacy' WHERE id = %s", (h,))
        assert ("hidden group out of step", p) in _check(*ids)

        _run_migration(*ids)

        assert _q("SELECT status, solve_time FROM tag_group WHERE id = %s", (h,)) == [("solved", None)]
        assert _check(*ids) == []
    finally:
        _cleanup(ids)



def _cleanup_groups(puzzle_ids, group_ids):
    """For the target-0 cases: their groups are not found by target puzzle."""
    pl = ", ".join(str(int(i)) for i in puzzle_ids)
    gl = ", ".join(str(int(i)) for i in group_ids) or "0"
    _q(f"DELETE FROM tags WHERE puzzle_id IN ({pl}) OR tag_group_id IN ({gl})")
    _q(f"DELETE FROM tag_group WHERE id IN ({gl})")
    _q(f"DELETE FROM puzzles WHERE id IN ({pl})")


def test_a_hidden_group_with_target_0_is_merged_into_nothing():
    """F4: statement 1 must not read target 0 as a puzzle id; bare visible Groups
    have target_puzzle_id 0, so the mini would be moved into one of them."""
    ids, groups = [], []
    try:
        c = _puzzle("M79MiniZero"); ids.append(c)
        h = _group(0, "Minimeta"); groups.append(h)
        _tag(h, c, "subpuzzle")
        bare = _group(0, "Group"); groups.append(bare)   # a candidate at target 0
        first = split_statements(MIGRATION.read_text(encoding="utf-8"))[0]
        # Scoped to this test's one tags row (h's target is 0, which no
        # puzzle-id scope can name).
        _q(f"{first} AND h.`target_puzzle_id` = 0 AND t.`puzzle_id` = {int(c)}")

        assert _q("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (c,)) == [
            (h, "subpuzzle")]
    finally:
        _cleanup_groups(ids, groups)


def test_check_lists_a_subpuzzle_tag_into_a_group_with_no_target():
    ids, groups = [], []
    try:
        c0 = _puzzle("M79MiniT0"); ids.append(c0)
        h0 = _group(0, "Minimeta", name="M79Parent"); groups.append(h0)
        _tag(h0, c0, "subpuzzle")
        cn = _puzzle("M79MiniTNull"); ids.append(cn)
        hn = _group(None, "Metapuzzle"); groups.append(hn)
        _tag(hn, cn, "subpuzzle")
        gone = _puzzle("M79Gone")
        _q("DELETE FROM puzzles WHERE id = %s", (gone,))
        cg = _puzzle("M79MiniTGone"); ids.append(cg)
        hg = _group(gone, "Minimeta", name="M79Gone"); groups.append(hg)
        _tag(hg, cg, "subpuzzle")
        assert _check(*ids) == [("subpuzzle tag without target", c0),
                                ("subpuzzle tag without target", cn),
                                ("subpuzzle tag without target", cg)]

        # Clean: each group targets a real parent, in step with it.
        p = _puzzle("M79Parent"); ids.append(p)
        _q("UPDATE tag_group SET target_puzzle_id = %s, name = 'M79Parent' WHERE id IN (%s, %s, %s)",
           (p, h0, hn, hg))
        _q("DELETE FROM tags WHERE puzzle_id IN (%s, %s)", (cn, cg))
        _q("DELETE FROM tag_group WHERE id IN (%s, %s)", (hn, hg))
        assert _check(*ids) == []
    finally:
        _cleanup_groups(ids, groups)
