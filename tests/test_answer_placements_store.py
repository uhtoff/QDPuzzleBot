"""Multiple answers, stage 3, task 1: answer_placements hydrate + dirty-gated
reconcile, puzzles.feeds_nothing, and the migration 070 backfill.

LIVE MySQL (puzzlebot_test). Each test inserts its own rows and cleans up in a
finally block (placements/answers cascade).
"""

import pathlib

import pytest

from bot.store import PuzzleJsonDb, mydb
from bot.store.answer_data import AnswerData
from migrate import split_statements
from tests.conftest import live_hunt_id

MIGRATION = pathlib.Path(__file__).resolve().parent.parent / "migrations" / "070_answer_placements.sql"


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    rid = cur.lastrowid
    cur.close()
    mydb.commit()
    return rid


def _ap_puzzle(name="ApTest"):
    return _exec("INSERT INTO puzzles (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))


def _ap_group(target_puzzle_id=0):
    return _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id) VALUES (%s, %s)",
                 (live_hunt_id(), target_puzzle_id))


def _ap_answer(pid, text, pos):
    return _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position) VALUES (%s, %s, %s)",
                 (pid, text, pos))


def _ap_place(aid, gid):
    _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)", (aid, gid))


def _ap_edge(pid, gid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
          (gid, pid, edge))


def _ap_rows(pid):
    cur = mydb.cursor()
    cur.execute("SELECT ap.answer_id, ap.tag_group_id FROM answer_placements ap"
                " JOIN puzzle_answers a ON a.id = ap.answer_id WHERE a.puzzle_id = %s", (pid,))
    rows = cur.fetchall()
    cur.close()
    return rows


@pytest.fixture
def cleanup():
    pids, gids = [], []
    yield pids, gids
    for gid in gids:
        _exec("DELETE FROM tag_group WHERE id = %s", (gid,))
    for pid in pids:
        _exec("DELETE FROM tags WHERE puzzle_id = %s", (pid,))
        _exec("DELETE FROM puzzles WHERE id = %s", (pid,))


def test_backfill_places_every_answer_on_every_feeds_target(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    t1, t2, t3 = _ap_puzzle("T1"), _ap_puzzle("T2"), _ap_puzzle("T3")
    pids.extend([t1, t2, t3])
    g1, g2, g3 = _ap_group(t1), _ap_group(t2), _ap_group(t3)
    gids.extend([g1, g2, g3])
    _ap_edge(pid, g1, "feeds"); _ap_edge(pid, g2, "feeds"); _ap_edge(pid, g3, "informs")
    _ap_answer(pid, "A", 1); _ap_answer(pid, "B", 2)
    insert = [s for s in split_statements(MIGRATION.read_text()) if s.lstrip().upper().startswith("INSERT")]
    assert len(insert) == 1
    cur = mydb.cursor()
    cur.execute(insert[0])
    cur.close()
    mydb.commit()
    rows = _ap_rows(pid)
    assert len(rows) == 4
    assert {r[1] for r in rows} == {g1, g2}


def test_hydrate_loads_placements(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    g1, g2 = _ap_group(), _ap_group(); gids.extend([g1, g2])
    a1 = _ap_answer(pid, "A", 1)
    _ap_answer(pid, "B", 2)
    _ap_place(a1, g2); _ap_place(a1, g1)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    assert p.answers[0].placements == sorted([g1, g2])
    assert p.answers[1].placements == []


def test_commit_writes_placements_for_new_answer(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    g1 = _ap_group(); gids.append(g1)
    _ap_answer(pid, "A", 1)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    p.answers.append(AnswerData(answer="NEW", position=2, placements=[g1]))
    p.answers_dirty = True
    PuzzleJsonDb.commit(p)
    p2 = PuzzleJsonDb.get_by_attr(id=pid)
    assert [a.placements for a in p2.answers] == [[], [g1]]


def test_commit_diffs_placements(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    g1, g2 = _ap_group(), _ap_group(); gids.extend([g1, g2])
    a1 = _ap_answer(pid, "A", 1)
    _ap_place(a1, g1)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    p.answers[0].placements = [g2]
    p.answers_dirty = True
    PuzzleJsonDb.commit(p)
    assert PuzzleJsonDb.get_by_attr(id=pid).answers[0].placements == [g2]
    assert _ap_rows(pid) == [(a1, g2)]


def test_commit_skips_placement_on_deleted_group(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    gone, live = _ap_group(), _ap_group(); gids.extend([gone, live])
    _ap_answer(pid, "A", 1)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    _exec("DELETE FROM tag_group WHERE id = %s", (gone,))
    p.answers[0].placements = [gone, live]
    p.answers_dirty = True
    PuzzleJsonDb.commit(p)
    assert PuzzleJsonDb.get_by_attr(id=pid).answers[0].placements == [live]


def test_clean_commit_leaves_placements(cleanup):
    pids, gids = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    g1, g2 = _ap_group(), _ap_group(); gids.extend([g1, g2])
    a1 = _ap_answer(pid, "A", 1)
    _ap_place(a1, g1)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    p.answers[0].placements = [g2]
    PuzzleJsonDb.commit(p)
    assert PuzzleJsonDb.get_by_attr(id=pid).answers[0].placements == [g1]


def test_puzzle_feeds_nothing_round_trips(cleanup):
    pids, _ = cleanup
    pid = _ap_puzzle(); pids.append(pid)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    assert p.feeds_nothing is False
    p.feeds_nothing = True
    PuzzleJsonDb.commit(p)
    assert PuzzleJsonDb.get_by_attr(id=pid).feeds_nothing is True
    p.feeds_nothing = False
    PuzzleJsonDb.commit(p)
    assert PuzzleJsonDb.get_by_attr(id=pid).feeds_nothing is False
