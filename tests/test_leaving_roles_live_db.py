"""hunts.leaving_role_ids and its narrow setters (LIVE puzzlebot_test, migration 094)."""
from bot.store import HuntJsonDb, mydb


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _stored(hid):
    return HuntJsonDb.get_by_attr(id=hid).leaving_role_ids


def test_leaving_roles_survive_a_stale_commit_and_clear_only_for_their_own_change():
    hid = _exec("INSERT INTO hunts (name, role_id) VALUES (%s, %s)", ("leaving roles", 20))
    other = _exec("INSERT INTO hunts (name, role_id) VALUES (%s, %s)", ("leaving roles 2", 20))
    try:
        stale = HuntJsonDb.get_by_attr(id=hid)
        assert stale.leaving_role_ids is None
        HuntJsonDb.set_leaving_role_ids(hid, "10,11")
        HuntJsonDb.set_leaving_role_ids(other, "10,11")
        HuntJsonDb.commit(stale)
        assert _stored(hid) == "10,11"

        HuntJsonDb.clear_leaving_role_ids(hid, 30, "10,11")   # another role was picked since
        assert _stored(hid) == "10,11"
        HuntJsonDb.clear_leaving_role_ids(hid, 20, "10")      # more was left behind since
        assert _stored(hid) == "10,11"
        HuntJsonDb.clear_leaving_role_ids(hid, 20, "10,11")
        assert _stored(hid) is None
        assert _stored(other) == "10,11"
    finally:
        _exec("DELETE FROM hunts WHERE id IN (%s, %s)", (hid, other))
