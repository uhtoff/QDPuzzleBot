"""Given answers, stage 2, task 1: direct store writers for a given answer's placements
on a parent's minis, and the lookup of a parent's minis' hidden groups.

LIVE MySQL (puzzlebot_test). Each test builds its own fixture by SQL and deletes it in a
finally block (answers, placements and tags cascade).
"""

import contextlib

from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from tests.conftest import live_hunt_id


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    rid = cur.lastrowid
    cur.close()
    mydb.commit()
    return rid


def _query(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows


def _puzzle(name):
    return _exec("INSERT INTO puzzles (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))


def _answer(pid, text, pos, given):
    return _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`)"
                 " VALUES (%s, %s, %s, %s)", (pid, text, pos, given))


def _group(name, target):
    return _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, `type`, category_id,"
                 " status) VALUES (%s, %s, %s, 'Minimeta', NULL, 'active')",
                 (name, live_hunt_id(), target))


def _tag(pid, gid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
          (gid, pid, edge))


def _placements(aid):
    return sorted(r[0] for r in _query(
        "SELECT tag_group_id FROM answer_placements WHERE answer_id = %s", (aid,)))


def _feeds_nothing(aid):
    return bool(_query("SELECT feeds_nothing FROM puzzle_answers WHERE id = %s", (aid,))[0][0])


def _given_texts(pid):
    return [r[0] for r in _query(
        "SELECT answer FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 1"
        " ORDER BY position, id", (pid,))]


class _Fx:
    pass


@contextlib.contextmanager
def _fixture():
    f = _Fx()
    pids, gids = [], []
    try:
        f.P = _puzzle("GpParent"); pids.append(f.P)
        f.OTHER = _puzzle("GpOther"); pids.append(f.OTHER)
        f.M1 = _puzzle("GpMini1"); pids.append(f.M1)
        f.M2 = _puzzle("GpMini2"); pids.append(f.M2)
        f.ariel = _answer(f.P, "ARIEL", 1, 1)
        f.baker = _answer(f.P, "BAKER", 2, 1)
        f.plum = _answer(f.P, "PLUM", 1, 0)
        gp = _group("GpParent", f.P); gids.append(gp)
        _tag(f.M1, gp, "subpuzzle")
        _tag(f.M2, gp, "subpuzzle")
        f.G1 = _group("GpMini1", f.M1); gids.append(f.G1)
        f.G2 = _group("GpMini2", f.M2); gids.append(f.G2)
        _tag(f.M1, f.G1, "target")
        _tag(f.M2, f.G2, "target")
        yield f
    finally:
        for gid in gids:
            _exec("DELETE FROM tag_group WHERE id = %s", (gid,))
        for pid in pids:
            _exec("DELETE FROM puzzles WHERE id = %s", (pid,))


def test_place_adds_and_only_moves():
    with _fixture() as f:
        assert PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False) is True
        assert PuzzleJsonDb.place_given(f.P, f.ariel, f.G2, only=False) is True
        assert _placements(f.ariel) == sorted([f.G1, f.G2])
        assert PuzzleJsonDb.place_given(f.P, f.ariel, f.G2, only=True) is True
        assert _placements(f.ariel) == [f.G2]
        assert _placements(f.baker) == []


def test_place_again_changes_nothing():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        assert PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False) is False


def test_place_clears_feeds_nothing():
    with _fixture() as f:
        PuzzleJsonDb.set_given_feeds_nothing(f.P, f.ariel, True)
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        assert _feeds_nothing(f.ariel) is False


def test_feeds_nothing_on_removes_placements_and_off_restores_nothing():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        assert PuzzleJsonDb.set_given_feeds_nothing(f.P, f.ariel, True) is True
        assert (_feeds_nothing(f.ariel), _placements(f.ariel)) == (True, [])
        assert PuzzleJsonDb.set_given_feeds_nothing(f.P, f.ariel, False) is True
        assert _placements(f.ariel) == []


def test_unplace_and_clear():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G2, only=False)
        assert PuzzleJsonDb.unplace_given(f.P, f.ariel, f.G1) is True
        assert PuzzleJsonDb.unplace_given(f.P, f.ariel, f.G1) is False
        assert PuzzleJsonDb.clear_given_placements(f.P, f.ariel) == 1
        assert _placements(f.ariel) == []


def test_writers_refuse_an_own_answer_and_another_puzzles_answer():
    with _fixture() as f:
        assert PuzzleJsonDb.place_given(f.P, f.plum, f.G1, only=False) is False
        assert PuzzleJsonDb.place_given(f.OTHER, f.ariel, f.G1, only=False) is False
        assert PuzzleJsonDb.set_given_feeds_nothing(f.P, f.plum, True) is False
        assert PuzzleJsonDb.unplace_given(f.P, f.plum, f.G1) is False
        assert PuzzleJsonDb.clear_given_placements(f.P, f.plum) == 0
        assert _placements(f.plum) == [] and _feeds_nothing(f.plum) is False


def test_refusal_leaves_an_own_answers_existing_placement_alone():
    with _fixture() as f:
        _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)",
              (f.plum, f.G1))
        assert PuzzleJsonDb.unplace_given(f.P, f.plum, f.G1) is False
        assert PuzzleJsonDb.clear_given_placements(f.P, f.plum) == 0
        assert PuzzleJsonDb.set_given_feeds_nothing(f.P, f.plum, True) is False
        assert _placements(f.plum) == [f.G1]


def test_hydrate_carries_given_placements():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G2, only=False)
        p = PuzzleJsonDb.get_by_attr(id=f.P)
        assert [(a.answer, a.placements) for a in p.given_answers] == [
            ("ARIEL", [f.G2]), ("BAKER", [])]


def test_own_answer_commit_leaves_given_placements_alone():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        p = PuzzleJsonDb.get_by_attr(id=f.P)
        p.answers = []
        p.answers_dirty = True
        PuzzleJsonDb.commit(p)
        assert _placements(f.ariel) == [f.G1]


def test_deleting_the_group_removes_its_placements_and_keeps_the_answer():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        TagGroupJsonDb.delete(f.G1)
        assert _placements(f.ariel) == [] and _given_texts(f.P) == ["ARIEL", "BAKER"]


def test_get_given_groups_is_keyed_by_mini_and_leaves_the_parents_group_out():
    with _fixture() as f:
        assert {m: g.id for m, g in TagGroupJsonDb.get_given_groups(f.P).items()} == {
            f.M1: f.G1, f.M2: f.G2}
        assert TagGroupJsonDb.get_given_groups(f.OTHER) == {}


def test_get_given_answers_carries_the_placements_and_never_an_own_answers():
    with _fixture() as f:
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G2, only=False)
        PuzzleJsonDb.place_given(f.P, f.ariel, f.G1, only=False)
        # an own answer placed on a group: its placement must not show up here
        _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)",
              (f.plum, f.G1))
        got = PuzzleJsonDb.get_given_answers(f.P)
        assert [(a.answer, a.placements) for a in got] == [
            ("ARIEL", sorted([f.G1, f.G2])), ("BAKER", [])]
        assert PuzzleJsonDb.get_given_answers(f.OTHER) == []
