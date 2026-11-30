"""TagGroupJsonDb.get_target_puzzle_ids: one batched query behind
PuzzleService._eligible (LIVE puzzlebot_test, the test_is_target_derivation
convention: FK-valid rows, torn down in finally)."""
from bot.store import TagGroupJsonDb, mydb
from tests.conftest import live_hunt_id


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def test_targets_by_id_with_zero_for_none_and_unknown_absent():
    pid = _exec("INSERT INTO puzzles (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), "TgtIdsTest"))
    targeted = bare = None
    try:
        targeted = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id) VALUES (%s, %s)",
                         (live_hunt_id(), pid))
        bare = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id) VALUES (%s, NULL)",
                     (live_hunt_id(),))
        missing = bare + 100000
        got = TagGroupJsonDb.get_target_puzzle_ids([targeted, bare, missing, targeted])
        assert got == {targeted: pid, bare: 0}
        assert TagGroupJsonDb.get_target_puzzle_ids([]) == {}
    finally:
        for gid in (targeted, bare):
            if gid is not None:
                _exec("DELETE FROM tag_group WHERE id = %s", (gid,))
        _exec("DELETE FROM puzzles WHERE id = %s", (pid,))
