"""tag_group.expected_feeding_answers(+_confirmed) and its setter (LIVE puzzlebot_test)."""
from bot.store import TagGroupJsonDb, mydb
from bot.store.tag_group_data import TagGroupData
from tests.conftest import live_hunt_id


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _group(name):
    return _exec("INSERT INTO tag_group (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))


def _drop(gid):
    _exec("DELETE FROM tag_group WHERE id = %s", (gid,))


def test_set_expected_round_trips():
    gid = _group("efa1")
    try:
        TagGroupJsonDb.set_expected_feeding_answers(gid, 6, False)
        g = TagGroupJsonDb.get_by_attr(id=gid)
        assert g.expected_feeding_answers == 6
        assert g.expected_feeding_answers_confirmed is False
    finally:
        _drop(gid)


def test_clear_to_unknown():
    gid = _group("efa2")
    try:
        TagGroupJsonDb.set_expected_feeding_answers(gid, 6, False)
        TagGroupJsonDb.set_expected_feeding_answers(gid, None, True)
        g = TagGroupJsonDb.get_by_attr(id=gid)
        assert g.expected_feeding_answers is None
        assert g.expected_feeding_answers_confirmed is True
    finally:
        _drop(gid)


def test_new_group_defaults():
    g = TagGroupData(name="efa3", hunt_id=live_hunt_id())
    TagGroupJsonDb.commit(g)
    try:
        got = TagGroupJsonDb.get_by_attr(id=g.id)
        assert got.expected_feeding_answers is None
        assert got.expected_feeding_answers_confirmed is True
    finally:
        _drop(g.id)


def test_group_commit_does_not_write_expected_fields():
    gid = _group("efa4")
    try:
        stale = TagGroupJsonDb.get_by_attr(id=gid)
        TagGroupJsonDb.set_expected_feeding_answers(gid, 6, False)
        TagGroupJsonDb.commit(stale)
        g = TagGroupJsonDb.get_by_attr(id=gid)
        assert g.expected_feeding_answers == 6
        assert g.expected_feeding_answers_confirmed is False
    finally:
        _drop(gid)
