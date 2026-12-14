"""The store hides `subpuzzle` tags and `Minimeta` groups from every existing read.

LIVE MySQL (puzzlebot_test). Each test inserts its own hunt-scoped rows (as
migration 078 leaves them) and deletes them in `finally`.
"""

import itertools
import time

from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id

# Unique channel ids: tag_group.category_id is UNIQUE.
_channels = itertools.count(9_100_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _puzzle(name):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
        (live_hunt_id(), name, next(_channels)),
    )


def _group(target, type_):
    return _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("HiddenTestGroup", live_hunt_id(), target, type_, next(_channels)),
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


def _build(ids):
    """P (parent of C1, C2), Minimeta group MG; X a Metapuzzle target with feeder F
    and mini M tagged `subpuzzle` into G. Returns a dict of ids."""
    p = _puzzle("HiddenP"); ids.append(p)
    c1 = _puzzle("HiddenC1"); ids.append(c1)
    c2 = _puzzle("HiddenC2"); ids.append(c2)
    mg = _group(p, MINIMETA_GROUP_TYPE)
    _tag(mg, p, "target")
    _tag(mg, c1, SUBPUZZLE_EDGE)
    _tag(mg, c2, SUBPUZZLE_EDGE)
    x = _puzzle("HiddenX"); ids.append(x)
    f = _puzzle("HiddenF"); ids.append(f)
    m = _puzzle("HiddenM"); ids.append(m)
    g = _group(x, "Metapuzzle")
    _tag(g, x, "target")
    _tag(g, f, "feeds")
    _tag(g, m, SUBPUZZLE_EDGE)
    return dict(p=p, c1=c1, c2=c2, mg=mg, x=x, f=f, m=m, g=g)


def _tag_rows(pid):
    cur = mydb.cursor()
    cur.execute("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (pid,))
    rows = set(cur.fetchall())
    cur.close()
    mydb.commit()
    return rows


def test_hydration_hides_the_new_rows():
    ids = []
    try:
        s = _build(ids)
        p = PuzzleJsonDb.get_by_attr(id=s["p"])
        c1 = PuzzleJsonDb.get_by_attr(id=s["c1"])
        m = PuzzleJsonDb.get_by_attr(id=s["m"])
        assert p.tags == [] and p.tag_edges == {} and p.is_target is False
        assert c1.tags == [] and c1.tag_edges == {}
        assert m.tags == [] and m.tag_edges == {}
        x = PuzzleJsonDb.get_by_attr(id=s["x"])
        f = PuzzleJsonDb.get_by_attr(id=s["f"])
        assert x.is_target is True
        assert x.tag_edges == {s["g"]: {"target"}}
        assert f.tag_edges == {s["g"]: {"feeds"}}
    finally:
        _cleanup(ids)


def test_commit_keeps_hidden_tags():
    ids = []
    try:
        s = _build(ids)
        for key in ("c1", "p", "m"):
            puzzle = PuzzleJsonDb.get_by_attr(id=s[key])
            puzzle.name = puzzle.name + "x"
            PuzzleJsonDb.commit(puzzle)
        assert _tag_rows(s["c1"]) == {(s["mg"], "subpuzzle")}
        assert _tag_rows(s["p"]) == {(s["mg"], "target")}
        assert _tag_rows(s["m"]) == {(s["g"], "subpuzzle")}
    finally:
        _cleanup(ids)


def test_group_reads_hide_minimeta_groups():
    ids = []
    try:
        s = _build(ids)
        listed = [tg.id for tg in TagGroupJsonDb.get_all(live_hunt_id())]
        assert s["g"] in listed and s["mg"] not in listed
        assert TagGroupJsonDb.get_by_attr(target_puzzle_id=s["p"]) is None
        assert TagGroupJsonDb.get_by_attr(id=s["mg"]) is None
        assert TagGroupJsonDb.get_by_attr(target_puzzle_id=s["x"]).id == s["g"]
        assert TagGroupJsonDb.get_minimeta_group(s["p"]).type == "Minimeta"
        assert TagGroupJsonDb.get_minimeta_group(s["p"]).id == s["mg"]
        assert TagGroupJsonDb.get_minimeta_group(s["x"]) is None
        members = [pz.id for pz in PuzzleJsonDb.get_all_from_tag_group(s["g"])]
        assert s["f"] in members and s["x"] in members and s["m"] not in members
        assert PuzzleJsonDb.get_all_from_tag_group(s["mg"]) == []
    finally:
        _cleanup(ids)


def test_subpuzzle_lookups():
    ids = []
    try:
        s = _build(ids)
        assert PuzzleJsonDb.count_subpuzzles(s["mg"]) == 2
        assert PuzzleJsonDb.count_subpuzzles(s["g"]) == 1
        assert PuzzleJsonDb.get_subpuzzle_group_id(s["c1"]) == s["mg"]
        assert PuzzleJsonDb.get_subpuzzle_group_id(s["m"]) == s["g"]
        assert PuzzleJsonDb.get_subpuzzle_group_id(s["f"]) is None
    finally:
        _cleanup(ids)


def test_untyped_groups_stay_visible():
    """tag_group.type is nullable; `type <> 'Minimeta'` alone would hide NULL."""
    ids = []
    try:
        x = _puzzle("HiddenNullX"); ids.append(x)
        g = _exec(
            "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
            " VALUES (%s, %s, %s, NULL, %s, 'active')",
            ("HiddenTestGroup", live_hunt_id(), x, next(_channels)),
        )
        assert TagGroupJsonDb.get_by_attr(target_puzzle_id=x).id == g
        assert g in [tg.id for tg in TagGroupJsonDb.get_all(live_hunt_id())]
        assert PuzzleJsonDb.get_by_attr(id=x).is_target is True
    finally:
        _cleanup(ids)


def _group_row(gid):
    cur = mydb.cursor()
    cur.execute("SELECT type, category_id, status, group_code, target_puzzle_id, name, hunt_id"
                " FROM tag_group WHERE id = %s", (gid,))
    row = cur.fetchone()
    cur.close()
    mydb.commit()
    return row


def test_create_minimeta_group_has_no_home():
    """Two hidden groups both insert: category_id is NULL, which the UNIQUE key allows
    any number of times. A hidden group loaded and committed unchanged stays NULL."""
    ids = []
    try:
        p1 = _puzzle("HiddenNoHome1"); ids.append(p1)
        p2 = _puzzle("HiddenNoHome2"); ids.append(p2)
        g1 = TagGroupJsonDb.create_minimeta_group("HiddenNoHome1", live_hunt_id(), p1)
        g2 = TagGroupJsonDb.create_minimeta_group("HiddenNoHome2", live_hunt_id(), p2)
        assert g1.id and g2.id and g1.id != g2.id
        assert (g1.type, g1.category_id, g1.target_puzzle_id) == (MINIMETA_GROUP_TYPE, None, p1)
        assert _group_row(g1.id) == (MINIMETA_GROUP_TYPE, None, "active", None, p1,
                                     "HiddenNoHome1", live_hunt_id())
        assert _group_row(g2.id) == (MINIMETA_GROUP_TYPE, None, "active", None, p2,
                                     "HiddenNoHome2", live_hunt_id())
        assert TagGroupJsonDb.get_minimeta_group(p2).id == g2.id

        loaded = TagGroupJsonDb.get_minimeta_group(p1)
        assert loaded.category_id is None
        TagGroupJsonDb.commit(loaded)
        assert _group_row(g1.id)[1] is None
    finally:
        _cleanup(ids)


def _named_group(name, target, type_):
    return _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        (name, live_hunt_id(), target, type_, next(_channels)),
    )


def test_duplicate_group_name_check_ignores_hidden_groups():
    """F1: a parent's hidden group carries the parent's name; naming a visible group
    the same must stay allowed. Visible groups (typed and untyped) still clash."""
    from types import SimpleNamespace
    ids = []
    stamp = f"{int(time.time() * 1000)}"
    hidden_name, visible_name, untyped_name = (
        f"DupHidden{stamp}", f"DupVisible{stamp}", f"DupUntyped{stamp}")
    try:
        p = _puzzle("DupP"); ids.append(p)
        x = _puzzle("DupX"); ids.append(x)
        y = _puzzle("DupY"); ids.append(y)
        _named_group(hidden_name, p, MINIMETA_GROUP_TYPE)
        _named_group(visible_name, x, "Metapuzzle")
        _named_group(untyped_name, y, None)
        hunt = SimpleNamespace(id=live_hunt_id())
        assert TagGroupJsonDb.check_duplicates_in_hunt(hidden_name, hunt) is False
        assert TagGroupJsonDb.check_duplicates_in_hunt(visible_name, hunt) is True
        assert TagGroupJsonDb.check_duplicates_in_hunt(untyped_name, hunt) is True
    finally:
        _cleanup(ids)


def test_delete_tag_keeps_a_minis_subpuzzle_row():
    """F3: a mini holding a visible edge into its parent's group keeps its hidden
    `subpuzzle` row when that membership is removed."""
    ids = []
    try:
        x = _puzzle("DelTagX"); ids.append(x)
        c = _puzzle("DelTagC"); ids.append(c)
        g = _group(x, "Metapuzzle")
        _tag(g, x, "target")
        _tag(g, c, "feeds")
        _tag(g, c, SUBPUZZLE_EDGE)
        PuzzleJsonDb.delete_tag(c, g)
        assert _tag_rows(c) == {(g, SUBPUZZLE_EDGE)}
        assert _tag_rows(x) == {(g, "target")}
    finally:
        _cleanup(ids)


def test_promoting_a_hidden_group_in_place():
    """F8: a hidden group made visible (type, home, code) is read as an ordinary
    group, keeps its subpuzzle rows, and its minis still show no tags."""
    ids = []
    try:
        p = _puzzle("PromoteP"); ids.append(p)
        c1 = _puzzle("PromoteC1"); ids.append(c1)
        c2 = _puzzle("PromoteC2"); ids.append(c2)
        created = TagGroupJsonDb.create_minimeta_group("PromoteP", live_hunt_id(), p)
        _tag(created.id, p, "target")
        _tag(created.id, c1, SUBPUZZLE_EDGE)
        _tag(created.id, c2, SUBPUZZLE_EDGE)

        group = TagGroupJsonDb.get_minimeta_group(p)
        assert group.id == created.id
        group.type = "Metapuzzle"
        group.category_id = next(_channels)
        group.group_code = TagGroupJsonDb.generate_uid("group_code")
        TagGroupJsonDb.commit(group)

        assert TagGroupJsonDb.get_by_attr(target_puzzle_id=p).id == created.id
        assert TagGroupJsonDb.get_minimeta_group(p) is None
        assert _tag_rows(c1) == {(created.id, SUBPUZZLE_EDGE)}
        assert _tag_rows(c2) == {(created.id, SUBPUZZLE_EDGE)}
        parent = PuzzleJsonDb.get_by_attr(id=p)
        assert parent.is_target is True
        assert parent.tag_edges == {created.id: {"target"}}
        mini = PuzzleJsonDb.get_by_attr(id=c1)
        assert mini.tags == [] and mini.tag_edges == {}
        assert PuzzleJsonDb.get_by_attr(id=c2).tag_edges == {}

        PuzzleJsonDb.commit(parent)
        PuzzleJsonDb.commit(mini)
        assert _tag_rows(p) == {(created.id, "target")}
        assert _tag_rows(c1) == {(created.id, SUBPUZZLE_EDGE)}
        assert _tag_rows(c2) == {(created.id, SUBPUZZLE_EDGE)}
    finally:
        _cleanup(ids)


def test_the_duplicate_name_check_leaves_minis_out_both_ways():
    """User, 2026-12-13: the rule stops the same PUZZLE being added twice. A
    mini's name never blocks a puzzle's, and a mini is never blocked on a rename;
    two ordinary puzzles with one name are still refused."""
    ids = []
    stamp = f"{int(time.time() * 1000)}"
    plain, shared = f"DupPlain{stamp}", f"DupShared{stamp}"
    try:
        parent = _puzzle(f"DupParent{stamp}"); ids.append(parent)
        mini = _puzzle(shared); ids.append(mini)                 # a mini called <shared>
        other = _puzzle(plain); ids.append(other)                # an ordinary puzzle called <plain>
        mg = _group(parent, MINIMETA_GROUP_TYPE)
        _tag(mg, parent, "target")
        _tag(mg, mini, SUBPUZZLE_EDGE)
        hunt_id = live_hunt_id()
        check = PuzzleJsonDb.check_duplicates_in_hunt
        # A new puzzle: only the ordinary puzzle's name is taken.
        assert check(shared, hunt_id) is False
        assert check(plain, hunt_id) is True
        # Renaming an ORDINARY puzzle: a mini's name is free, another puzzle's is not,
        # and its own name never clashes with itself.
        assert check(shared, hunt_id, exclude_puzzle_id=other) is False
        assert check(plain, hunt_id, exclude_puzzle_id=parent) is True
        assert check(plain, hunt_id, exclude_puzzle_id=other) is False
        # Renaming a MINI: never blocked, even onto an ordinary puzzle's name.
        assert check(plain, hunt_id, exclude_puzzle_id=mini) is False
    finally:
        _cleanup(ids)
